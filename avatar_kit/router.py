"""FastAPI router that gives any chatbot a talking avatar.

    app.include_router(avatar_router(reply=my_bot), prefix="/avatar")

exposes POST /avatar/chat, POST /avatar/speak, GET /avatar/config, GET /avatar/talking-avatar.js,
and POST /avatar/transcribe when a speech-to-text engine is given.
See PROTOCOL.md for the wire format.
"""

import asyncio
import base64
import inspect
import json
import logging
import re
from pathlib import Path
from typing import Any, AsyncIterator, Awaitable, Callable, Literal, Optional, Union

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from .sentences import as_chunks, split_sentences
from .stt import STT, AudioDecodeError, FunctionSTT
from .tts import TTS, EdgeTTS, FunctionTTS

log = logging.getLogger("avatar_kit")

WIDGET = Path(__file__).resolve().parent / "static" / "talking-avatar.js"

ReplyFn = Callable[..., Any]
_DEFAULT = object()


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=20_000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4_000)
    history: list[Turn] = Field(default=[], max_length=200)
    context: Optional[dict[str, Any]] = None


class SpeakRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4_000)


def _line(obj: dict) -> str:
    return json.dumps(obj) + "\n"


def _wants(fn: ReplyFn) -> set[str]:
    """Which optional keyword arguments (request, context) the reply function accepts."""
    params = inspect.signature(fn).parameters
    if any(p.kind is p.VAR_KEYWORD for p in params.values()):
        return {"request", "context"}
    return {name for name in ("request", "context") if name in params}


def avatar_router(
    reply: ReplyFn,
    *,
    tts: Union[TTS, Callable[[str], Awaitable[bytes]], None] = _DEFAULT,  # type: ignore[assignment]
    stt: Union[STT, Callable[[bytes, str, Optional[str]], Awaitable[str]], None] = None,
    max_history: int = 20,
    max_audio_bytes: int = 10 * 1024 * 1024,
    debug: bool = False,
) -> APIRouter:
    """Build the avatar endpoints around your own reply function.

    reply: `reply(message, history)` returning a str, an (async) iterator of text chunks,
        or an awaitable of either. `history` is a list of {"role", "content"} dicts.
        Declare a `request` parameter to receive the FastAPI Request (auth, user id) and/or
        a `context` parameter to receive the widget's `context` object.
    tts: a TTS engine (default: free EdgeTTS), an `async fn(text) -> bytes`, or None to
        send text only.
    stt: a speech-to-text engine (e.g. `WhisperSTT()`) or an `async fn(audio, mime, language)
        -> str`. When set, the widget records the mic and transcribes on the server, so voice
        input works in every browser. When None, the widget uses the browser's own speech
        recognition where available (Chrome, Edge, Safari).
    max_audio_bytes: largest recording accepted by /transcribe.
    max_history: how many past turns to pass to `reply` (the client may send more).
    debug: send exception messages to the browser. Leave off in production: errors are
        logged server-side and the browser only sees a generic message.
    """
    if tts is _DEFAULT:
        tts = EdgeTTS()
    elif tts is not None and not isinstance(tts, TTS):
        tts = FunctionTTS(tts)
    if stt is not None and not isinstance(stt, STT):
        stt = FunctionSTT(stt)
    wants = _wants(reply)
    router = APIRouter()

    def error(status: int, public: str, exc: Optional[Exception] = None) -> JSONResponse:
        return JSONResponse({"error": str(exc) if (debug and exc) else public}, status_code=status)

    async def synth(text: str) -> Optional[str]:
        if tts is None:
            return None
        return base64.b64encode(await tts.synthesize(text)).decode()

    def stream(sentences: AsyncIterator[str]) -> StreamingResponse:
        async def events():
            # TTS for sentence N runs while the bot is still producing sentence N+1, so
            # the browser can start talking after the first sentence.
            pending = None  # (text, tts task) not yet sent

            async def flush():
                nonlocal pending
                text, task = pending
                pending = None
                return _line({"text": text, "audio_b64": await task, "mime": tts and tts.mime})

            try:
                async for sentence in sentences:
                    task = asyncio.create_task(synth(sentence))
                    if pending is not None:
                        yield await flush()
                    pending = (sentence, task)
                if pending is not None:
                    yield await flush()
                yield _line({"done": True})
            except Exception as e:
                log.exception("avatar reply failed")
                if pending is not None:  # the bot failed, but this sentence was complete
                    try:
                        yield await flush()
                    except Exception:
                        log.exception("avatar TTS failed")
                yield _line({"error": str(e) if debug else "Sorry, the avatar could not reply."})

        return StreamingResponse(events(), media_type="application/x-ndjson")

    @router.post("/chat")
    async def chat(req: ChatRequest, request: Request):
        history = [t.model_dump() for t in req.history if t.content.strip()]
        history = history[-max_history:] if max_history > 0 else []
        kwargs = {}
        if "request" in wants:
            kwargs["request"] = request
        if "context" in wants:
            kwargs["context"] = req.context or {}

        async def sentences():
            async for s in split_sentences(as_chunks(reply(req.message, history, **kwargs))):
                yield s

        return stream(sentences())

    @router.post("/speak")
    async def speak(req: SpeakRequest):
        """Say fixed text without calling the bot (greetings, notifications)."""
        return stream(split_sentences(as_chunks(req.text)))

    @router.get("/config")
    def config():
        """What this server supports, so the widget can pick the right mic mode."""
        return {"protocol": 1, "stt": stt is not None, "tts": tts is not None}

    if stt is not None:

        @router.post("/transcribe")
        async def transcribe(request: Request, lang: Optional[str] = None):
            """Raw audio body (any format the engine decodes, e.g. audio/webm) -> {"text"}."""
            audio = bytearray()
            async for chunk in request.stream():
                audio += chunk
                if len(audio) > max_audio_bytes:
                    return error(413, "That recording is too long.")
            if not audio:
                return error(400, "No audio received.")
            # "en-US" -> "en"; ignore anything that doesn't look like a language code.
            m = re.fullmatch(r"([A-Za-z]{2,3})(?:[-_].*)?", lang or "")
            language = m.group(1).lower() if m else None
            mime = request.headers.get("content-type", "application/octet-stream")
            try:
                text = await stt.transcribe(bytes(audio), mime, language)
            except AudioDecodeError as e:
                log.warning("avatar transcription: %s (%s, %d bytes)", e, mime, len(audio))
                return error(422, "Couldn't read that recording, please try again.", e)
            except Exception as e:
                log.exception("avatar transcription failed")
                return error(500, "Sorry, the avatar could not understand that audio.", e)
            return {"text": (text or "").strip()}

    @router.get("/talking-avatar.js")
    def widget():
        return FileResponse(WIDGET, media_type="text/javascript")

    return router
