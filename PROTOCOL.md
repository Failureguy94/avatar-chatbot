# Wire protocol (v1)

The `<talking-avatar>` widget talks to any backend that implements these endpoints, relative
to the widget's `endpoint` attribute. The Python `avatar_router` is one implementation.

## `POST {endpoint}/chat`

Request (JSON):

```json
{
  "message": "What's the weather like?",
  "history": [
    {"role": "user", "content": "Hi"},
    {"role": "assistant", "content": "Hello! How can I help?"}
  ],
  "context": {"page": "pricing"}
}
```

`history` holds earlier completed turns, oldest first. `context` is whatever the page set on
`avatar.context`; it may be absent.

Response: `Content-Type: application/x-ndjson`, one JSON object per line, flushed as soon as
each is ready.

```
{"text": "It's sunny today.", "audio_b64": "<base64 audio>", "mime": "audio/mpeg"}
{"text": "Perfect for a walk!", "audio_b64": "<base64 audio>", "mime": "audio/mpeg"}
{"done": true}
```

- One line per sentence, in speaking order. Send the first sentence as soon as its audio is
  ready, so the avatar starts talking before the whole reply exists.
- `audio_b64` may be `null` (text only); `mime` is any type the browser's `<audio>` can play.
- End with `{"done": true}`.
- On failure, send `{"error": "message to show the user"}` and end the stream. Lines sent
  before the error are still spoken.
- Non-2xx responses are shown as a generic error.

## `POST {endpoint}/speak`

Request: `{"text": "Welcome back!"}`. Response: same stream as `/chat`, speaking the given text
without calling the bot.

## `GET {endpoint}/config`

Optional. Tells the widget what the server supports:

```json
{"protocol": 1, "stt": true, "tts": true}
```

If this endpoint is missing or fails, the widget assumes `stt: false`.

## `POST {endpoint}/transcribe?lang=en-US`

Only needed when `/config` says `"stt": true`. The request body is the raw recording, with
`Content-Type` set to its format (usually `audio/webm;codecs=opus`, `audio/ogg;codecs=opus` in
Firefox, `audio/mp4` in Safari). `lang` is an optional hint from the widget's `lang` attribute.

Response: `{"text": "what the user said"}`. Empty `text` means nothing intelligible was heard.
Errors: a non-2xx status with `{"error": "message to show the user"}`. The Python
implementation returns 400 (empty body), 413 (too large) and 422 (unreadable audio).

## `GET {endpoint}/talking-avatar.js`

Optional: serves the widget script. Without it, host the file from
`avatar_kit/static/talking-avatar.js` yourself and set the widget's `endpoint` attribute.
