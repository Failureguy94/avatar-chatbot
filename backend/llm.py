import os

import anthropic

MODEL = os.getenv("LLM_MODEL", "claude-sonnet-5-5")
SYSTEM = (
    "You are a friendly talking avatar. Reply in short, natural spoken sentences "
    "(1-3 sentences). No markdown, no lists, no emojis: your words are read aloud."
)

_client = None


def generate_reply(message: str, history: list[dict]) -> str:
    global _client
    if _client is None:
        _client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY
    messages = history + [{"role": "user", "content": message}]
    resp = _client.messages.create(
        model=MODEL, max_tokens=300, system=SYSTEM, messages=messages
    )
    return "".join(b.text for b in resp.content if b.type == "text")
