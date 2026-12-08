# avatar-kit

Give **any** chatbot a talking avatar. You keep your bot; the kit adds the face, the voice and the mic.

```
mic/text ─▶ <talking-avatar> ─▶ POST /avatar/chat ─▶ your reply function ─▶ per-sentence TTS ─▶ avatar speaks
```

- **Frontend:** one web component, no build step, works in plain HTML, React, Vue, WordPress, anything.
- **Backend:** a FastAPI router. You pass it a function that returns text; it handles sentence
  streaming, text-to-speech (free Edge voices by default), optional speech-to-text (local Whisper
  on CPU, so the mic works in every browser) and the wire protocol.
- **Not on Python?** Implement the small streaming protocol in [PROTOCOL.md](PROTOCOL.md) and use the widget as is.

## Install

```bash
pip install "avatar-kit[claude] @ git+https://github.com/Failureguy94/avatar-chatbot"
# extras: [claude], [openai], [whisper] (server-side speech-to-text); combine like [claude,whisper]
```

## Use it in 3 steps

**1. Mount the router with your bot** (any LLM, RAG pipeline, rules, an existing chatbot...):

```python
from fastapi import FastAPI
from avatar_kit import avatar_router

async def my_bot(message: str, history: list[dict]):
    yield "Hello! "                 # yield chunks as they're produced (LLM tokens are fine),
    yield "You said " + message     # or just `return "a string"` from a normal function

app = FastAPI()
app.include_router(avatar_router(reply=my_bot), prefix="/avatar")
```

Or use a ready-made adapter:

```python
from avatar_kit.adapters.claude import claude_reply   # needs ANTHROPIC_API_KEY
from avatar_kit.adapters.openai import openai_reply   # needs OPENAI_API_KEY

app.include_router(avatar_router(reply=claude_reply(model="claude-sonnet-5-5")), prefix="/avatar")
```

**2. Add the widget to any page:**

```html
<script src="/avatar/talking-avatar.js"></script>
<talking-avatar name="Ava"></talking-avatar>
```

**3. Run your app.** That's it.

## Backend options

```python
avatar_router(
    reply=my_bot,
    tts=EdgeTTS(voice="en-GB-SoniaNeural"),  # any `edge-tts --list-voices` voice; or None for text only;
                                             # or your own `async def tts(text) -> bytes`
    stt=WhisperSTT("base", preload=True),    # server-side speech-to-text; None = browser's own
    max_history=20,                          # past turns passed to your bot
    debug=False,                             # True sends exception text to the browser
)
```

Your reply function can also ask for extra arguments by naming them:

```python
async def my_bot(message, history, request: Request, context: dict):
    user = request.headers.get("authorization")   # auth, cookies, user id...
    page = context.get("page")                    # whatever the page set on the widget
```

Endpoints (under your prefix): `POST /chat`, `POST /speak` (say fixed text, no bot call),
`POST /transcribe` (only when `stt` is set), `GET /config`, `GET /talking-avatar.js`.

### Voice input (speech-to-text)

| | Browser (default, `stt=None`) | Server (`stt=WhisperSTT()`) |
|---|---|---|
| Works in | Chrome, Edge, Safari | Every modern browser (Firefox, Brave, mobile...) |
| Audio goes to | the browser vendor's cloud | your server only |
| Cost / setup | none | `pip install "avatar-kit[whisper]"`, CPU is fine |

`WhisperSTT` runs [faster-whisper](https://github.com/SYSTRAN/faster-whisper) locally, no GPU
or API key needed. The model downloads once on first use (`tiny` ~75 MB, `base` ~145 MB,
`small` ~480 MB); `preload=True` loads it at startup so the first user doesn't wait. On a
modern CPU, `base` transcribes a short sentence in under a second. The widget records until the
user goes quiet (or presses Mic again), uploads the clip, then sends the text to your bot.

Bring another engine (OpenAI, Deepgram...) by passing `stt=async_fn(audio, mime, language) -> str`.

## Widget options

| Attribute | Default | |
|---|---|---|
| `endpoint` | folder the script was loaded from | Base URL of the router, e.g. `https://api.example.com/avatar` |
| `name` | `Avatar` | Name shown in the transcript |
| `lang` | auto-detect (server) / browser language | Speech-recognition language hint, e.g. `hi-IN` |
| `stt` | `auto` | `server`, `browser`, or `auto` (server when the backend offers it) |
| `mic="off"` / `input="off"` / `log="off"` | on | Hide the mic button / text box / transcript |
| `credentials` | `same-origin` | `include` to send cookies cross-origin |

```js
const avatar = document.querySelector("talking-avatar");
avatar.send("Hi!");                  // ask the bot and speak the reply
avatar.speak("Welcome back!");       // speak fixed text
avatar.stop(); avatar.reset();       // stop talking / also forget the conversation
avatar.context = { page: "pricing" };              // sent to your bot with each message
avatar.headers = { Authorization: "Bearer ..." };  // extra request headers
avatar.addEventListener("avatar-reply", (e) => console.log(e.detail.text));
// events: avatar-message, avatar-transcript, avatar-sentence, avatar-reply, avatar-error,
//         avatar-state (idle | listening | transcribing | thinking | speaking)
```

Styling: CSS variables `--avatar-size`, `--avatar-skin`, `--avatar-feature`, `--avatar-lips`,
`--avatar-accent`, `--avatar-muted`, `--avatar-input-bg`, `--avatar-input-border`,
`--avatar-input-text`, and `::part(face|status|log|form|input|mic|send)`.

```css
talking-avatar { --avatar-size: 140px; --avatar-accent: #0a7; }
```

Browsers only allow audio after a user action, so call `send()` / `speak()` from a click
or after the user has typed or pressed the mic.

## Production notes

- `/chat` calls your bot (and possibly a paid LLM) for anyone who can reach it. Put it behind
  your auth (the `request` argument) and/or a rate limiter.
- Widget on a different domain than the backend? Add FastAPI's `CORSMiddleware` for that origin.
- Requests are capped at 4,000 characters per message and 200 history turns; recordings at
  10 MB (`max_audio_bytes`). `/transcribe` uses your server's CPU, so rate-limit it too.
- The mic needs HTTPS (or localhost).

## Examples

```bash
pip install -e ".[dev,whisper]"
uvicorn examples.custom_bot:app --reload   # no API key needed
cp .env.example .env                       # add ANTHROPIC_API_KEY, then:
uvicorn examples.claude_bot:app --reload
```

Open http://127.0.0.1:8000. Run the tests with `pytest`.

## Roadmap

1. ~~Stream replies sentence by sentence.~~ Done.
2. ~~Reusable kit: web component + FastAPI router + protocol.~~ Done.
3. ~~Server-side speech-to-text (faster-whisper on CPU) so the mic works in every browser.~~ Done.
4. Better avatar rendered in the browser (3D head with blendshapes, no GPU server needed).
5. Optional paid upgrades behind the same interfaces: ElevenLabs/OpenAI voices, HeyGen/D-ID photoreal faces.
6. Publish to npm (widget) and PyPI (backend).
