/*! talking-avatar.js: drop-in talking avatar web component. MIT License.
 *
 *   <script src="/avatar/talking-avatar.js"></script>
 *   <talking-avatar></talking-avatar>
 *
 * Attributes: endpoint, name, lang, stt="auto|server|browser", mic="off", input="off", log="off",
 *             credentials
 * Properties: history, context, headers, state (read-only)
 * Methods:    send(text), speak(text), stop(), reset()
 * Events:     avatar-message, avatar-transcript, avatar-sentence, avatar-reply, avatar-state,
 *             avatar-error
 * Styling:    --avatar-size, --avatar-skin, --avatar-feature, --avatar-lips, --avatar-accent,
 *             --avatar-muted, --avatar-input-bg, --avatar-input-border, --avatar-input-text,
 *             and ::part(face | status | log | form | input | mic | send)
 * Wire format: see PROTOCOL.md.
 */
(() => {
  if (customElements.get("talking-avatar")) return;

  // Default endpoint: the folder this script was served from, so a page that loads
  // /avatar/talking-avatar.js talks to /avatar/chat with no configuration.
  const SCRIPT_BASE = document.currentScript && document.currentScript.src
    ? new URL(".", document.currentScript.src).href.replace(/\/$/, "")
    : "";

  const TEMPLATE = `
<style>
  :host {
    --avatar-size: 220px; --avatar-skin: #f1c9a5; --avatar-feature: #222; --avatar-lips: #7a2a2a;
    --avatar-accent: #3b6fe0; --avatar-muted: #888;
    --avatar-input-bg: #1c1c1c; --avatar-input-border: #333; --avatar-input-text: #eee;
    display: flex; flex-direction: column; align-items: center; gap: 12px;
    font-family: system-ui, sans-serif; width: 100%; max-width: 560px;
  }
  :host([hidden]) { display: none; }
  svg { width: var(--avatar-size); height: var(--avatar-size); }
  .skin { fill: var(--avatar-skin); } .eye { fill: var(--avatar-feature); } #mouth { fill: var(--avatar-lips); }
  #status { min-height: 18px; color: var(--avatar-muted); font-size: 13px; }
  #log { width: 100%; max-height: 240px; overflow-y: auto; font-size: 15px; line-height: 1.5; }
  #log:empty { display: none; }
  .who { font-weight: 600; margin-right: 4px; }
  .you .who { color: var(--avatar-accent); } .err { color: #e06666; }
  form { display: flex; gap: 8px; width: 100%; }
  input { flex: 1; min-width: 0; padding: 10px; border-radius: 8px; border: 1px solid var(--avatar-input-border);
          background: var(--avatar-input-bg); color: var(--avatar-input-text); font: inherit; }
  button { padding: 10px 14px; border-radius: 8px; border: 0; background: var(--avatar-accent);
           color: #fff; cursor: pointer; font: inherit; }
  button.rec { background: #d33; }
  [hidden] { display: none !important; }
</style>
<svg viewBox="0 0 200 200" part="face" role="img" aria-label="Talking avatar">
  <circle class="skin" cx="100" cy="100" r="90"/>
  <ellipse class="eye" cx="68" cy="82" rx="9" ry="9"/><ellipse class="eye" cx="132" cy="82" rx="9" ry="9"/>
  <ellipse id="mouth" cx="100" cy="140" rx="24" ry="3"/>
</svg>
<div id="status" part="status" aria-live="polite"></div>
<div id="log" part="log" aria-live="polite"></div>
<form part="form">
  <input id="text" part="input" placeholder="Type, or press the mic and talk" autocomplete="off" aria-label="Message">
  <button type="button" id="mic" part="mic">Mic</button>
  <button part="send">Send</button>
</form>`;

  const STATUS = { thinking: "thinking...", listening: "listening...", transcribing: "transcribing..." };
  const SILENCE_MS = 1200;          // stop recording after this much quiet following speech
  const NO_SPEECH_MS = 8000;        // give up if nothing is said
  const MAX_RECORDING_MS = 30000;
  const MIN_RECORDING_BYTES = 1000; // smaller is just a file header: no audio was captured

  // Parse a fetch body of newline-delimited JSON into objects.
  async function* ndjson(body) {
    const reader = body.getReader(), dec = new TextDecoder();
    let buf = "";
    try {
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        let i;
        while ((i = buf.indexOf("\n")) >= 0) {
          const line = buf.slice(0, i).trim();
          buf = buf.slice(i + 1);
          if (line) yield JSON.parse(line);
        }
      }
      if (buf.trim()) yield JSON.parse(buf);
    } finally {
      reader.cancel().catch(() => {});
    }
  }

  class TalkingAvatar extends HTMLElement {
    static get observedAttributes() { return ["mic", "input", "log", "stt", "endpoint"]; }

    constructor() {
      super();
      const root = this.attachShadow({ mode: "open" });
      root.innerHTML = TEMPLATE;
      const $ = (s) => root.querySelector(s);
      this._el = {
        mouth: $("#mouth"), eyes: [...root.querySelectorAll(".eye")], status: $("#status"),
        log: $("#log"), form: $("form"), text: $("#text"), mic: $("#mic"),
      };
      /** Conversation so far, sent with each message. Set to [] (or call reset()) to forget. */
      this.history = [];
      /** Any JSON object sent with each message; the server's reply function can read it. */
      this.context = undefined;
      /** Extra request headers, e.g. { Authorization: "Bearer ..." }. */
      this.headers = {};
      this._state = "idle";
      this._queue = [];
      this._playing = false;
      this._config = {};

      this._el.form.addEventListener("submit", (e) => {
        e.preventDefault();
        const text = this._el.text.value;
        this._el.text.value = "";
        this.send(text);
      });
      this._SR = window.SpeechRecognition || window.webkitSpeechRecognition;
      this._el.mic.addEventListener("click", () => this._toggleMic());
    }

    connectedCallback() { this._applyAttrs(); this._startBlink(); this._loadConfig(); }

    disconnectedCallback() {
      this.stop();
      clearTimeout(this._blinkTimer);
      cancelAnimationFrame(this._raf);
      this._raf = null;
      if (this._ctx) { this._ctx.close().catch(() => {}); this._ctx = null; }
    }

    attributeChangedCallback(name) {
      if (name === "endpoint" && this.isConnected) this._loadConfig();
      this._applyAttrs();
    }

    get endpoint() { return (this.getAttribute("endpoint") ?? SCRIPT_BASE).replace(/\/+$/, ""); }
    get state() { return this._state; }

    /** Send a user message to the bot and speak the reply. Interrupts any current reply. */
    send(text) {
      const message = String(text ?? "").trim();
      if (!message) return Promise.resolve();
      this._emit("avatar-message", { text: message });
      this._addLine("you", "You", message);
      return this._run("chat", { message, history: this.history.slice(), context: this.context }, message);
    }

    /** Speak fixed text (no bot call), e.g. a greeting. Not added to history. */
    speak(text) {
      const t = String(text ?? "").trim();
      return t ? this._run("speak", { text: t }, null) : Promise.resolve();
    }

    /** Stop talking and cancel the reply in progress. */
    stop() {
      if (this._abort) { this._abort.abort(); this._abort = null; }
      if (this._recording) { const r = this._recording; this._recording = null; r.cancel(); }
      if (this._rec) this._rec.abort();
      this._queue.length = 0;
      if (this._audio) { const a = this._audio; this._audio = null; a.pause(); }
      this._playing = false;
      this._setState("idle");
    }

    /** Stop, clear the transcript and forget the conversation. */
    reset() { this.stop(); this.history = []; this._el.log.textContent = ""; }

    // --- internals ------------------------------------------------------------------

    async _run(path, body, userMessage) {
      this.stop();
      this._ensureAudio();
      const ctrl = (this._abort = new AbortController());
      this._setState("thinking");
      let full = "", line = null;
      try {
        const r = await fetch(`${this.endpoint}/${path}`, {
          method: "POST",
          headers: { "Content-Type": "application/json", ...this.headers },
          body: JSON.stringify(body),
          signal: ctrl.signal,
          credentials: this._credentials,
        });
        if (!r.ok) throw new Error(`The avatar server returned ${r.status}.`);
        for await (const msg of ndjson(r.body)) {
          if (msg.error) throw new Error(msg.error);
          if (msg.done) break;
          full += (full ? " " : "") + msg.text;
          line = line || this._addLine("bot", this.getAttribute("name") || "Avatar", "");
          line.lastChild.textContent = full;
          this._emit("avatar-sentence", { text: msg.text });
          if (msg.audio_b64) this._enqueue(`data:${msg.mime || "audio/mpeg"};base64,${msg.audio_b64}`);
        }
        if (userMessage !== null && full) {
          this.history.push({ role: "user", content: userMessage }, { role: "assistant", content: full });
        }
        this._emit("avatar-reply", { text: full });
      } catch (e) {
        if (e.name === "AbortError") return;
        this._fail(e.message);
      } finally {
        if (this._abort === ctrl) {
          this._abort = null;
          if (!this._playing) this._setState("idle");
        }
      }
    }

    // Audio must be unlocked during a user gesture, so this runs on send/mic click.
    _ensureAudio() {
      if (!this._ctx) {
        const Ctx = window.AudioContext || window.webkitAudioContext;
        if (!Ctx) return;
        this._ctx = new Ctx();
        this._analyser = this._ctx.createAnalyser();
        this._analyser.fftSize = 256;
        this._analyser.connect(this._ctx.destination);
      }
      if (this._ctx.state === "suspended") this._ctx.resume().catch(() => {});
      if (!this._raf) this._animateMouth();
    }

    _enqueue(src) {
      this._queue.push(src);
      if (!this._playing) this._playNext();
    }

    _playNext() {
      const src = this._queue.shift();
      if (!src) {
        this._playing = false;
        this._audio = null;
        this._setState(this._abort ? "thinking" : "idle");
        return;
      }
      this._playing = true;
      this._setState("speaking");
      const a = (this._audio = new Audio(src));
      if (this._ctx) this._ctx.createMediaElementSource(a).connect(this._analyser);
      const next = () => { if (this._audio === a) this._playNext(); };
      a.onended = a.onerror = next;
      a.play().catch(next);
    }

    // Mouth opening follows the loudness of the audio being played.
    _animateMouth() {
      if (!this._analyser) return;
      const buf = new Uint8Array(this._analyser.frequencyBinCount);
      const tick = () => {
        let peak = 0;
        if (this._playing) {
          this._analyser.getByteTimeDomainData(buf);
          for (const v of buf) peak = Math.max(peak, Math.abs(v - 128));
        }
        this._el.mouth.setAttribute("ry", 3 + Math.min(peak / 128, 1) * 26);
        this._raf = requestAnimationFrame(tick);
      };
      tick();
    }

    _startBlink() {
      clearTimeout(this._blinkTimer);
      const setEyes = (ry) => this._el.eyes.forEach((e) => e.setAttribute("ry", ry));
      const blink = () => {
        setEyes(1);
        this._blinkTimer = setTimeout(() => {
          setEyes(9);
          this._blinkTimer = setTimeout(blink, 2000 + Math.random() * 3000);
        }, 120);
      };
      this._blinkTimer = setTimeout(blink, 1500);
    }

    // --- mic: server speech-to-text when the server offers it, else the browser's own ---

    _micMode() {
      const pref = this.getAttribute("stt") || "auto";
      const canRecord = !!(window.MediaRecorder && navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
      if (pref !== "browser" && this._config.stt && canRecord) return "server";
      if (pref !== "server" && this._SR) return "browser";
      return null;
    }

    _toggleMic() {
      if (this._rec) { this._rec.stop(); return; }                // browser recognition: finish now
      if (this._recording) { this._recording.finish(); return; }  // recording: stop and transcribe
      const mode = this._micMode();
      if (mode === "server") this._recordForServer();
      else if (mode === "browser") this._browserRecognition();
    }

    async _recordForServer() {
      this.stop();
      this._ensureAudio();
      const session = (this._recording = { cancelled: false, finish() {}, cancel() { this.cancelled = true; } });
      this._el.mic.classList.add("rec");
      this._setState("listening");
      let stream;
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
      } catch (e) {
        if (this._recording === session) this._recording = null;
        this._el.mic.classList.remove("rec");
        if (!session.cancelled) this._fail("Microphone access was blocked or no microphone was found.");
        return;
      }
      if (session.cancelled) { stream.getTracks().forEach((t) => t.stop()); return; }

      const type = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/mp4"].find((t) => MediaRecorder.isTypeSupported(t));
      const recorder = new MediaRecorder(stream, type ? { mimeType: type } : undefined);
      const chunks = [];
      recorder.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };

      // Voice activity detection: stop by itself once the user goes quiet after speaking.
      let source = null, analyser = null;
      if (this._ctx) {
        source = this._ctx.createMediaStreamSource(stream);
        analyser = this._ctx.createAnalyser();
        analyser.fftSize = 1024;
        source.connect(analyser);
      }
      const buf = new Float32Array(1024), started = performance.now();
      let heard = !analyser, manual = false, lastLoud = started, floor = Infinity;
      const stopRecorder = () => { if (recorder.state !== "inactive") recorder.stop(); };
      const timer = setInterval(() => {
        const now = performance.now();
        if (analyser) {
          analyser.getFloatTimeDomainData(buf);
          let sum = 0;
          for (const v of buf) sum += v * v;
          const rms = Math.sqrt(sum / buf.length);
          floor = Math.min(rms, floor + 0.0005);  // slowly-adapting background noise level
          if (rms > Math.max(0.012, floor * 3)) { heard = true; lastLoud = now; }
        }
        if ((heard && analyser && now - lastLoud > SILENCE_MS) || (!heard && now - started > NO_SPEECH_MS) ||
            now - started > MAX_RECORDING_MS) stopRecorder();
      }, 100);

      recorder.onstop = () => {
        clearInterval(timer);
        if (source) source.disconnect();
        stream.getTracks().forEach((t) => t.stop());
        if (this._recording === session) this._recording = null;
        this._el.mic.classList.remove("rec");
        if (session.cancelled) return;
        const blob = new Blob(chunks, { type: recorder.mimeType || type || "audio/webm" });
        if ((!heard && !manual) || blob.size < MIN_RECORDING_BYTES) return this._didntCatch();
        this._transcribe(blob);
      };
      session.finish = () => { manual = true; stopRecorder(); };
      session.cancel = () => { session.cancelled = true; stopRecorder(); };
      recorder.start();
    }

    async _transcribe(blob) {
      const ctrl = (this._abort = new AbortController());
      this._setState("transcribing");
      try {
        const lang = this.getAttribute("lang");
        const url = `${this.endpoint}/transcribe` + (lang ? `?lang=${encodeURIComponent(lang)}` : "");
        const r = await fetch(url, {
          method: "POST",
          headers: { ...this.headers, "Content-Type": blob.type },
          body: blob,
          signal: ctrl.signal,
          credentials: this._credentials,
        });
        const data = await r.json().catch(() => ({}));
        if (!r.ok || data.error) throw new Error(data.error || `The avatar server returned ${r.status}.`);
        if (this._abort !== ctrl) return;
        this._abort = null;
        if (data.text) {
          this._emit("avatar-transcript", { text: data.text });
          this.send(data.text);
        } else {
          this._didntCatch();
        }
      } catch (e) {
        if (e.name === "AbortError") return;
        if (this._abort === ctrl) this._abort = null;
        this._fail(e.message);
      }
    }

    async _loadConfig() {
      const endpoint = this.endpoint;
      if (this._configFor === endpoint) return;
      this._configFor = endpoint;
      this._config = {};
      try {
        const r = await fetch(`${endpoint}/config`, { credentials: this._credentials, headers: this.headers });
        const config = r.ok ? await r.json() : {};
        if (this._configFor === endpoint) this._config = config;
      } catch (e) { /* older or non-Python backend without /config: browser mic only */ }
      this._applyAttrs();
    }

    _browserRecognition() {
      const rec = (this._rec = new this._SR());
      rec.lang = this.getAttribute("lang") || navigator.language || "en-US";
      rec.onresult = (e) => this.send(e.results[0][0].transcript);
      rec.onerror = (e) => {
        if (e.error !== "no-speech" && e.error !== "aborted") {
          this._emit("avatar-error", { message: `Speech recognition failed: ${e.error}` });
        }
      };
      rec.onend = () => {
        this._rec = null;
        this._el.mic.classList.remove("rec");
        if (this._state === "listening") this._setState("idle");
      };
      this.stop();
      this._ensureAudio();
      this._el.mic.classList.add("rec");
      this._setState("listening");
      rec.start();
    }

    _applyAttrs() {
      const off = (name) => this.getAttribute(name) === "off";
      this._el.form.hidden = off("input");
      this._el.log.hidden = off("log");
      this._el.mic.hidden = off("mic") || !this._micMode();
    }

    _didntCatch() {
      this._setState("idle");
      this._el.status.textContent = "Didn't catch that, try again.";
    }

    get _credentials() { return this.getAttribute("credentials") || "same-origin"; }

    _fail(message) {
      this._addLine("err", "Error", message);
      this._emit("avatar-error", { message });
      this._setState("idle");
    }

    _addLine(cls, who, text) {
      const d = document.createElement("div");
      d.className = cls;
      const w = document.createElement("span");
      w.className = "who";
      w.textContent = who + ":";
      d.append(w, document.createTextNode(text));
      this._el.log.appendChild(d);
      this._el.log.scrollTop = this._el.log.scrollHeight;
      return d;
    }

    _setState(state) {
      if (state === this._state) return;
      this._state = state;
      this._el.status.textContent = STATUS[state] || "";
      this._emit("avatar-state", { state });
    }

    _emit(name, detail) {
      this.dispatchEvent(new CustomEvent(name, { detail, bubbles: true, composed: true }));
    }
  }

  customElements.define("talking-avatar", TalkingAvatar);
})();
