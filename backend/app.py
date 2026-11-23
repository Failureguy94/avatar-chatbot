import base64
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

load_dotenv()

from llm import generate_reply  # noqa: E402
from tts import synthesize  # noqa: E402

FRONTEND = Path(__file__).resolve().parent.parent / "frontend"

app = FastAPI(title="Avatar Chatbot")


class Turn(BaseModel):
    role: str  # "user" | "assistant"
    content: str


class ChatRequest(BaseModel):
    message: str
    history: list[Turn] = []


@app.post("/api/chat")
async def chat(req: ChatRequest):
    reply = generate_reply(req.message, [t.model_dump() for t in req.history])
    audio = await synthesize(reply)
    return {"reply": reply, "audio_b64": base64.b64encode(audio).decode()}


@app.get("/")
def index():
    return FileResponse(FRONTEND / "index.html")


app.mount("/static", StaticFiles(directory=FRONTEND), name="static")
