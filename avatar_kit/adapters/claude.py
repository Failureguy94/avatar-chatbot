"""Ready-made reply function backed by Claude. Needs `pip install anthropic` and ANTHROPIC_API_KEY."""

from typing import AsyncIterator, Optional

SPOKEN_STYLE = (
    "You are a friendly talking avatar. Reply in short, natural spoken sentences "
    "(1-3 sentences). No markdown, no lists, no emojis: your words are read aloud."
)


def claude_reply(
    model: str = "claude-sonnet-5-5",
    system: str = SPOKEN_STYLE,
    max_tokens: int = 300,
    client=None,
):
    """Return a reply function for `avatar_router` that streams Claude's answer.

    client: an `anthropic.AsyncAnthropic` instance (defaults to one reading ANTHROPIC_API_KEY).
    """
    state: dict = {"client": client}

    async def reply(message: str, history: list[dict]) -> AsyncIterator[str]:
        if state["client"] is None:
            import anthropic

            state["client"] = anthropic.AsyncAnthropic()
        messages = history + [{"role": "user", "content": message}]
        async with state["client"].messages.stream(
            model=model, max_tokens=max_tokens, system=system, messages=messages
        ) as stream:
            async for token in stream.text_stream:
                yield token

    return reply
