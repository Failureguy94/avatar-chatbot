import asyncio
import base64
import json
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

load_dotenv()

from llm import stream_sentences  # noqa: E402
from tts import synthesize  # noqa: E402

FRONTEND = Path(__file__).resolve().parent.parent / "frontend"

app = FastAPI(title="Avatar Chatbot")


class Turn(BaseModel):
    role: str  # "user" | "assistant"
    content: str


class ChatRequest(BaseModel):
    message: str
    history: list[Turn] = []


def _line(text: str, audio: bytes) -> str:
    return json.dumps({"text": text, "audio_b64": base64.b64encode(audio).decode()}) + "\n"


@app.post("/api/chat")
async def chat(req: ChatRequest):
    """Stream newline-delimited JSON: one {text, audio_b64} object per sentence.

    TTS for sentence N runs while Claude is still writing sentence N+1, so the
    browser can start playing after the first sentence instead of the whole reply.
    """
    history = [t.model_dump() for t in req.history]

    async def events():
        pending = None  # (text, tts_task) for the sentence not yet sent
        try:
            async for sentence in stream_sentences(req.message, history):
                task = asyncio.create_task(synthesize(sentence))
                if pending is not None:  # send the previous sentence, keeping order
                    yield _line(pending[0], await pending[1])
                pending = (sentence, task)
            if pending is not None:
                yield _line(pending[0], await pending[1])
        except Exception as e:  # surface errors to the client instead of a dead stream
            yield json.dumps({"error": str(e)}) + "\n"

    return StreamingResponse(events(), media_type="application/x-ndjson")


@app.get("/")
def index():
    return FileResponse(FRONTEND / "index.html")


app.mount("/static", StaticFiles(directory=FRONTEND), name="static")
