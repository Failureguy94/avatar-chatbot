# Avatar Chatbot

A talking avatar chatbot: you speak or type, an LLM replies, and the avatar says it out loud.

```
mic/text -> browser STT -> FastAPI /api/chat -> Claude (streamed) -> per-sentence TTS (mp3) -> browser queues + plays -> avatar mouth moves
```

## Run

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # add your ANTHROPIC_API_KEY
cd backend && uvicorn app:app --reload
```

Open http://127.0.0.1:8000 (use Chrome or Edge for mic input).

## Layout

- `backend/app.py`: FastAPI server and `/api/chat` endpoint
- `backend/llm.py`: LLM call (Claude, model set via `LLM_MODEL`)
- `backend/tts.py`: text-to-speech (edge-tts, free, no key)
- `frontend/index.html`: UI, browser speech recognition, volume-driven cartoon avatar

## Roadmap

1. ~~Stream LLM tokens and TTS audio to cut latency.~~ Done: replies stream sentence by sentence as NDJSON.
2. Swap the cartoon face for a realistic one: HeyGen/D-ID/Tavus APIs (easiest) or open-source LivePortrait / SadTalker / Wav2Lip (self-hosted, needs a GPU).
3. Swap in better TTS (ElevenLabs, OpenAI) and server-side STT (Whisper) for browsers without speech recognition.
4. Switch the transport to WebRTC for real-time conversation.
