"""Talking avatar backed by Claude.

    pip install -e ".[dev,whisper]"
    cp .env.example .env   # add ANTHROPIC_API_KEY
    uvicorn examples.claude_bot:app --reload
"""

import os
from importlib.util import find_spec
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import FileResponse

from avatar_kit import EdgeTTS, WhisperSTT, avatar_router
from avatar_kit.adapters.claude import claude_reply

load_dotenv()

app = FastAPI()
app.include_router(
    avatar_router(
        reply=claude_reply(model=os.getenv("LLM_MODEL", "claude-sonnet-5-5")),
        tts=EdgeTTS(voice=os.getenv("TTS_VOICE", "en-US-AriaNeural")),
        stt=WhisperSTT(os.getenv("WHISPER_MODEL", "base"), preload=True) if find_spec("faster_whisper") else None,
    ),
    prefix="/avatar",
)


@app.get("/")
def index():
    return FileResponse(Path(__file__).parent / "index.html")
