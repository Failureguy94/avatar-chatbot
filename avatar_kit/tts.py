"""Text-to-speech engines. Any object with `mime` and `async synthesize(text) -> bytes` works."""

from typing import Awaitable, Callable, Protocol, runtime_checkable


@runtime_checkable
class TTS(Protocol):
    mime: str

    async def synthesize(self, text: str) -> bytes: ...


class EdgeTTS:
    """Free Microsoft Edge voices via edge-tts. No API key needed.

    List voices with `edge-tts --list-voices`.
    """

    mime = "audio/mpeg"

    def __init__(self, voice: str = "en-US-AriaNeural", rate: str = "+0%", pitch: str = "+0Hz"):
        self.voice, self.rate, self.pitch = voice, rate, pitch

    async def synthesize(self, text: str) -> bytes:
        import edge_tts

        audio = bytearray()
        communicate = edge_tts.Communicate(text, self.voice, rate=self.rate, pitch=self.pitch)
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio += chunk["data"]
        return bytes(audio)


class FunctionTTS:
    """Wrap a plain `async def fn(text) -> bytes` as a TTS engine."""

    def __init__(self, fn: Callable[[str], Awaitable[bytes]], mime: str = "audio/mpeg"):
        self.fn, self.mime = fn, mime

    async def synthesize(self, text: str) -> bytes:
        return await self.fn(text)
