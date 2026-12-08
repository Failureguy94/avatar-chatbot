"""Turn whatever a reply function returns into a stream of speakable sentences."""

import inspect
import re
from typing import Any, AsyncIterator

# A sentence ends at . ! ? followed by whitespace, or at a line break. Requiring the
# whitespace means "3.5" or "e.g." arriving mid-token don't split early.
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")


async def as_chunks(result: Any) -> AsyncIterator[str]:
    """Normalize a reply into an async stream of text chunks.

    Accepts a str, an async iterator of str (e.g. LLM tokens), a sync iterable of str,
    or an awaitable resolving to any of those.
    """
    if inspect.isawaitable(result):
        result = await result
    if result is None:
        return
    if isinstance(result, str):
        yield result
    elif hasattr(result, "__aiter__"):
        async for chunk in result:
            if chunk:
                yield str(chunk)
    else:
        for chunk in result:
            if chunk:
                yield str(chunk)


async def split_sentences(chunks: AsyncIterator[str]) -> AsyncIterator[str]:
    """Re-chunk a text stream into complete sentences, yielding each one as soon as it ends."""
    buf = ""
    async for chunk in chunks:
        buf += chunk
        *done, buf = _SENTENCE_END.split(buf)
        for s in done:
            if s.strip():
                yield s.strip()
    if buf.strip():
        yield buf.strip()
