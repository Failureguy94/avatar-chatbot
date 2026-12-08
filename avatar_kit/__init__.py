"""avatar_kit: give any chatbot a talking avatar.

    from avatar_kit import avatar_router
    app.include_router(avatar_router(reply=my_bot), prefix="/avatar")

Then on any page: <script src="/avatar/talking-avatar.js"></script><talking-avatar></talking-avatar>
"""

from .router import avatar_router
from .sentences import as_chunks, split_sentences
from .stt import STT, AudioDecodeError, FunctionSTT, WhisperSTT
from .tts import TTS, EdgeTTS, FunctionTTS

__all__ = ["avatar_router", "as_chunks", "split_sentences", "TTS", "EdgeTTS", "FunctionTTS", "STT", "WhisperSTT", "FunctionSTT", "AudioDecodeError"]
__version__ = "0.1.0"
