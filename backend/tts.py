import os

import edge_tts

VOICE = os.getenv("TTS_VOICE", "en-US-AriaNeural")


async def synthesize(text: str) -> bytes:
    """Return MP3 bytes. Swap this for ElevenLabs/OpenAI TTS if you want better voices."""
    audio = bytearray()
    async for chunk in edge_tts.Communicate(text, VOICE).stream():
        if chunk["type"] == "audio":
            audio += chunk["data"]
    return bytes(audio)
