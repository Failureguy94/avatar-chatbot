"""Ready-made reply function backed by OpenAI. Needs `pip install openai` and OPENAI_API_KEY."""

from typing import AsyncIterator

from .claude import SPOKEN_STYLE


def openai_reply(model: str = "gpt-4o-mini", system: str = SPOKEN_STYLE, max_tokens: int = 300, client=None):
    """Return a reply function for `avatar_router` that streams an OpenAI chat completion.

    client: an `openai.AsyncOpenAI` instance (defaults to one reading OPENAI_API_KEY).
    """
    state: dict = {"client": client}

    async def reply(message: str, history: list[dict]) -> AsyncIterator[str]:
        if state["client"] is None:
            import openai

            state["client"] = openai.AsyncOpenAI()
        messages = [{"role": "system", "content": system}, *history, {"role": "user", "content": message}]
        stream = await state["client"].chat.completions.create(
            model=model, max_tokens=max_tokens, messages=messages, stream=True
        )
        async for chunk in stream:
            if chunk.choices and chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content

    return reply
