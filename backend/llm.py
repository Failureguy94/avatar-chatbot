import os
import re
from typing import AsyncIterator

import anthropic

MODEL = os.getenv("LLM_MODEL", "claude-sonnet-5-5")
SYSTEM = (
    "You are a friendly talking avatar. Reply in short, natural spoken sentences "
    "(1-3 sentences). No markdown, no lists, no emojis: your words are read aloud."
)

_client = None

# A sentence ends at . ! ? followed by whitespace (so "3.5" or "e.g." mid-token don't split early).
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def _client_() -> anthropic.AsyncAnthropic:
    global _client
    if _client is None:
        _client = anthropic.AsyncAnthropic()  # reads ANTHROPIC_API_KEY
    return _client


async def stream_sentences(message: str, history: list[dict]) -> AsyncIterator[str]:
    """Stream the reply from Claude and yield it one complete sentence at a time."""
    messages = history + [{"role": "user", "content": message}]
    buf = ""
    async with _client_().messages.stream(
        model=MODEL, max_tokens=300, system=SYSTEM, messages=messages
    ) as stream:
        async for token in stream.text_stream:
            buf += token
            *done, buf = _SENTENCE_END.split(buf)
            for s in done:
                if s.strip():
                    yield s.strip()
    if buf.strip():
        yield buf.strip()
