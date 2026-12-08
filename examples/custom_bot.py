"""Talking avatar around your own logic: no LLM, no API key.

    pip install -e ".[dev,whisper]"
    uvicorn examples.custom_bot:app --reload

Replace `reply` with anything: a call to your existing chatbot, a RAG pipeline, a
database lookup, rules. Return a string, or yield text chunks as they're produced.
"""

import re
from datetime import datetime
from importlib.util import find_spec
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from avatar_kit import WhisperSTT, avatar_router


async def reply(message: str, history: list[dict]):
    words = set(re.findall(r"[a-z]+", message.lower()))
    if "time" in words:
        yield f"It's {datetime.now():%H:%M} right now."
    elif words & {"hi", "hello", "hey"}:
        yield "Hello! I'm a talking avatar with no language model behind me. "
        yield "Ask me the time, or say anything and I'll repeat it."
    else:
        yield f"You said: {message.rstrip('.!? ')}. That's message number {len(history) // 2 + 1}."


# Server-side speech-to-text (any browser) if faster-whisper is installed: pip install -e ".[whisper]"
stt = WhisperSTT("base", preload=True) if find_spec("faster_whisper") else None

app = FastAPI()
app.include_router(avatar_router(reply=reply, stt=stt), prefix="/avatar")


@app.get("/")
def index():
    return FileResponse(Path(__file__).parent / "index.html")
