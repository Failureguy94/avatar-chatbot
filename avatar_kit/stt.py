"""Speech-to-text engines. Any object with `async transcribe(audio, mime, language) -> str` works."""

import asyncio
import io
import logging
import threading
from typing import Awaitable, Callable, Optional, Protocol, runtime_checkable

log = logging.getLogger("avatar_kit")


@runtime_checkable
class STT(Protocol):
    async def transcribe(self, audio: bytes, mime: str, language: Optional[str] = None) -> str: ...


class AudioDecodeError(ValueError):
    """The uploaded audio could not be decoded (empty, truncated or unsupported format)."""


def decode_audio(audio: bytes, sampling_rate: int = 16000):
    """Decode any container/codec PyAV understands (webm, ogg, mp4, mp3, wav...) to mono float32.

    faster-whisper has its own decoder, but some releases pass options newer PyAV versions
    reject, so we decode here and hand Whisper plain samples.
    """
    import av
    import numpy as np

    resampler = av.AudioResampler(format="s16", layout="mono", rate=sampling_rate)
    parts = []
    try:
        with av.open(io.BytesIO(audio), mode="r") as container:
            for frame in container.decode(audio=0):
                for out in resampler.resample(frame):
                    parts.append(out.to_ndarray().reshape(-1))
            for out in resampler.resample(None):  # flush
                parts.append(out.to_ndarray().reshape(-1))
    except (av.error.FFmpegError, IndexError) as e:  # IndexError: no audio stream
        raise AudioDecodeError(f"could not decode audio: {e}") from e
    if not parts:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(parts).astype(np.float32) / 32768.0


class WhisperSTT:
    """Local speech-to-text with faster-whisper. Runs on CPU, no API key.

    Needs `pip install "avatar-kit[whisper]"`. The model is downloaded from Hugging Face on
    first use (tiny ~75 MB, base ~145 MB, small ~480 MB) and cached.

    model: "tiny", "base", "small", "medium", "large-v3", or a local path. On a CPU, "base"
        is a good speed/accuracy trade-off; "small" is noticeably more accurate but slower.
    language: force a language code ("en", "hi"...). If None, the browser's hint is used
        when given, otherwise Whisper detects the language.
    preload: load the model in a background thread right away instead of on the first
        request, so the first user doesn't wait for the download.
    """

    def __init__(
        self,
        model: str = "base",
        *,
        device: str = "cpu",
        compute_type: str = "int8",
        language: Optional[str] = None,
        beam_size: int = 1,
        vad_filter: bool = True,
        cpu_threads: int = 0,
        preload: bool = False,
    ):
        self.model_name, self.device, self.compute_type = model, device, compute_type
        self.language, self.beam_size, self.vad_filter, self.cpu_threads = language, beam_size, vad_filter, cpu_threads
        self._model = None
        self._lock = threading.Lock()
        if preload:
            threading.Thread(target=self._load, daemon=True, name="whisper-preload").start()

    def _load(self):
        with self._lock:
            if self._model is None:
                from faster_whisper import WhisperModel

                log.info("loading Whisper model %r on %s", self.model_name, self.device)
                self._model = WhisperModel(
                    self.model_name, device=self.device, compute_type=self.compute_type, cpu_threads=self.cpu_threads
                )
        return self._model

    def _run(self, audio: bytes, language: Optional[str]) -> str:
        model = self._load()
        samples = decode_audio(audio)
        if samples.size < 1600:  # under 0.1 s: nothing to transcribe
            return ""
        try:
            segments, _ = model.transcribe(
                samples, language=language, beam_size=self.beam_size, vad_filter=self.vad_filter
            )
            segments = list(segments)  # the work happens while iterating
        except ValueError:
            if language is None:
                raise
            return self._run(audio, None)  # unsupported language hint: fall back to detection
        return " ".join(s.text.strip() for s in segments).strip()

    async def transcribe(self, audio: bytes, mime: str, language: Optional[str] = None) -> str:
        return await asyncio.to_thread(self._run, audio, self.language or language)


class FunctionSTT:
    """Wrap a plain `async def fn(audio, mime, language) -> str` as an STT engine."""

    def __init__(self, fn: Callable[[bytes, str, Optional[str]], Awaitable[str]]):
        self.fn = fn

    async def transcribe(self, audio: bytes, mime: str, language: Optional[str] = None) -> str:
        return await self.fn(audio, mime, language)
