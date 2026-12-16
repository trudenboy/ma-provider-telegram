/* Music Assistant Sendspin v1 Browser Audio Player (Foreground Solo Playout) */
const AUDIO_CHUNK_TYPE = 4;
const BINARY_HEADER_BYTES = 9;
const DEFAULT_BUFFER_CAPACITY = 524288;
const READY_TIMEOUT_MS = 12000;

function parseBinaryHeader(buffer) {
  if (!buffer || buffer.byteLength < BINARY_HEADER_BYTES) {
    return null;
  }
  const view = new DataView(buffer);
  return {
    messageType: view.getUint8(0),
    payloadBytes: new Uint8Array(buffer, BINARY_HEADER_BYTES),
  };
}

function decodePcm16LeToChannels(payloadBytes, channels) {
  const chCount = Math.max(1, Number(channels || 2));
  const totalSamples = Math.floor(payloadBytes.byteLength / 2);
  const frames = Math.floor(totalSamples / chCount);
  const out = [];
  for (let ch = 0; ch < chCount; ch++) {
    out.push(new Float32Array(frames));
  }
  const dv = new DataView(
    payloadBytes.buffer,
    payloadBytes.byteOffset,
    payloadBytes.byteLength
  );
  for (let i = 0; i < frames; i++) {
    for (let ch = 0; ch < chCount; ch++) {
      const byteOff = (i * chCount + ch) * 2;
      const sample = dv.getInt16(byteOff, true);
      out[ch][i] = sample < 0 ? sample / 32768 : sample / 32767;
    }
  }
  return out;
}

function formatPlatformLabel(platform) {
  const key = String(platform || "").trim().toLowerCase();
  const map = {
    ios: "iOS",
    android: "Android",
    macos: "macOS",
    tdesktop: "Desktop",
    unigram: "Desktop",
    web: "Web",
    weba: "Web",
    webk: "Web",
  };
  return map[key] || "Browser";
}

function buildDefaultDeviceName(opts) {
  const user = opts && opts.user;
  const isGuest = Boolean(opts && opts.isGuest);
  const platform = opts && opts.platform;
  const clientId = String((opts && opts.clientId) || "");
  const hexPart = clientId.replace(/^ma-tg-/, "").slice(0, 4);
  const suffixTag = hexPart ? "#" + hexPart : "";

  let who = "";
  if (isGuest) {
    who = "Guest";
  } else if (user && typeof user.first_name === "string" && user.first_name.trim()) {
    who = user.first_name.trim();
  } else if (user && typeof user.username === "string" && user.username.trim()) {
    who = "@" + user.username.trim();
  }

  const platLabel = formatPlatformLabel(platform);
  if (!who) {
    return suffixTag ? "Telegram · " + platLabel + " (" + suffixTag + ")" : "Telegram · " + platLabel;
  }
  const meta = suffixTag ? platLabel + " · " + suffixTag : platLabel;
  return "Telegram · " + who + " (" + meta + ")";
}

function resolveDeviceName(opts) {
  const rawCustom = String((opts && opts.customName) || "").trim();
  if (rawCustom) {
    return rawCustom.slice(0, 48);
  }
  return buildDefaultDeviceName(opts);
}

function buildClientHello(clientId, name) {
  const cleanName = name || "Telegram Mini App";
  return {
    type: "client/hello",
    payload: {
      client_id: clientId,
      name: cleanName,
      version: 1,
      supported_roles: ["player@v1"],
      device_info: {
        product_name: cleanName,
        manufacturer: "Music Assistant",
        software_version: "1.2.0",
      },
      "player@v1_support": {
        supported_formats: [
          { codec: "pcm", channels: 2, sample_rate: 48000, bit_depth: 16 },
          { codec: "pcm", channels: 2, sample_rate: 44100, bit_depth: 16 },
        ],
        buffer_capacity: DEFAULT_BUFFER_CAPACITY,
        supported_commands: ["volume", "mute"],
      },
    },
  };
}

function buildClientState(volume, muted, available = true) {
  return {
    type: "client/state",
    payload: {
      available: Boolean(available),
      player: {
        volume: Math.max(0, Math.min(100, Math.round(Number(volume ?? 100)))),
        muted: Boolean(muted),
        static_delay_ms: 0,
        required_lead_time_ms: 250,
        min_buffer_ms: 150,
      },
    },
  };
}

class MaSendspinPlayer {
  constructor(options = {}) {
    this.clientId = options.clientId || "ma-tg-web";
    this.name = options.name || "Telegram Mini App";
    this.onStatusChange = options.onStatusChange || function () {};
    this.onResumeNeeded = options.onResumeNeeded || function () {};
    this.WebSocketClass = options.WebSocketClass || null;
    this.AudioContextClass = options.AudioContextClass || null;

    this.active = false;
    this.status = "idle";
    this.volume = 100;
    this.muted = false;
    this.streamFormat = null;
    this.pauseInBackground = options.pauseInBackground !== false;

    this.audioCtx = null;
    this.gainNode = null;
    this.nextPlayTime = 0;
    this.ws = null;
    this.transport = null;
    this.mode = "direct";

    this._activeSources = new Set();
    this._readyTimer = null;
    this._readyResolve = null;
    this._readyReject = null;
    this._helloReceived = false;
  }

  setDeviceName(name) {
    const cleaned = String(name || "").trim().slice(0, 48);
    if (cleaned) {
      this.name = cleaned;
    }
  }

  setIdentity(clientId, name) {
    if (clientId) {
      this.clientId = String(clientId);
    }
    if (name) {
      this.setDeviceName(name);
    }
  }

  setPauseInBackground(enabled) {
    this.pauseInBackground = enabled !== false;
  }

  unlockAudioContext() {
    const Ctor =
      this.AudioContextClass ||
      (typeof window !== "undefined" && (window.AudioContext || window.webkitAudioContext));
    if (!Ctor) return false;
    if (!this.audioCtx || this.audioCtx.state === "closed") {
      this.audioCtx = new Ctor();
      this.audioCtx.onstatechange = () => {
        this._handleAudioContextStateChange();
      };
      this.gainNode = this.audioCtx.createGain();
      this.gainNode.connect(this.audioCtx.destination);
      this._applyGain();
    }
    if (this.audioCtx.state !== "running" && typeof this.audioCtx.resume === "function") {
      this.audioCtx.resume().catch(function () {});
    }
    return true;
  }

  async start(options = {}) {
    this.stop();
    this.active = true;
    this.mode = options.mode || "direct";
    this.transport = options.transport || null;
    const token = options.token || "";
    const wsUrl = options.wsUrl || "";
    const WebSocketCtor = options.WebSocketClass || this.WebSocketClass;
    this.unlockAudioContext();
    this._setStatus("connecting");

    const readyPromise = this._beginReadyWait();
    try {
      if (this.mode === "webrtc") {
        if (!this.transport || typeof this.transport.openSendspinChannel !== "function") {
          throw new Error("WebRTC transport is not connected");
        }
        await this.transport.openSendspinChannel({
          onMessage: (txt) => this._handleTextMessage(txt),
          onBinary: (buf) => this._handleBinaryFrame(buf),
          onClose: () => {
            if (this.active) {
              this.stop();
            }
          },
        });
        this._sendJson(buildClientHello(this.clientId, this.name));
      } else {
        await this._connectDirectWebSocket(wsUrl, token, WebSocketCtor);
      }
      await readyPromise;
    } catch (err) {
      this._settleReady(err instanceof Error ? err : new Error(String(err || "Sendspin failed")));
      this.stop();
      throw err;
    }
  }

  stop() {
    const wasActive = this.active;
    if (wasActive) {
      this._sendJson({ type: "client/goodbye", payload: { reason: "user_request" } });
    }
    this.active = false;
    this.streamFormat = null;
    this._helloReceived = false;
    this._settleReady(new Error("Sendspin player stopped"));
    this._flushAudio();

    if (this.ws) {
      try {
        this.ws.onopen = null;
        this.ws.onmessage = null;
        this.ws.onerror = null;
        this.ws.onclose = null;
        this.ws.close();
      } catch (_) {}
      this.ws = null;
    }
    const transport = this.transport;
    this.transport = null;
    if (transport && typeof transport.closeSendspinChannel === "function") {
      try {
        transport.closeSendspinChannel();
      } catch (_) {}
    }

    if (this.audioCtx) {
      try {
        this.audioCtx.onstatechange = null;
        this.audioCtx.close();
      } catch (_) {}
      this.audioCtx = null;
      this.gainNode = null;
    }
    if (wasActive || this.status !== "idle") {
      this._setStatus("idle");
    }
  }

  handleVisibilityChange(isForeground) {
    if (!this.active) return;
    if (!isForeground) {
      if (!this.pauseInBackground) {
        return;
      }
      this._flushAudio();
      if (this._helloReceived) {
        this._sendJson(buildClientState(this.volume, this.muted, false));
      }
      if (
        this.audioCtx &&
        this.audioCtx.state === "running" &&
        typeof this.audioCtx.suspend === "function"
      ) {
        this.audioCtx.suspend().catch(function () {});
      }
      this._setStatus("paused");
      return;
    }
    if (
      !this.pauseInBackground &&
      this.audioCtx &&
      this.audioCtx.state === "running" &&
      this.status !== "paused"
    ) {
      return;
    }
    this.nextPlayTime = 0;
    if (!this.audioCtx) {
      if (this._helloReceived) {
        this._sendJson(buildClientState(this.volume, this.muted, true));
      }
      this._setStatus(this.streamFormat ? "streaming" : "connected");
      return;
    }
    if (this.audioCtx.state !== "running" && typeof this.audioCtx.resume === "function") {
      this.audioCtx
        .resume()
        .then(() => {
          if (this.audioCtx && this.audioCtx.state === "running") {
            if (this._helloReceived) {
              this._sendJson(buildClientState(this.volume, this.muted, true));
            }
            this._setStatus(this.streamFormat ? "streaming" : "connected");
          } else {
            if (this._helloReceived) {
              this._sendJson(buildClientState(this.volume, this.muted, false));
            }
            this.onResumeNeeded();
          }
        })
        .catch(() => {
          if (this._helloReceived) {
            this._sendJson(buildClientState(this.volume, this.muted, false));
          }
          this.onResumeNeeded();
        });
    } else {
      if (this._helloReceived) {
        this._sendJson(buildClientState(this.volume, this.muted, true));
      }
      this._setStatus(this.streamFormat ? "streaming" : "connected");
    }
  }

  _handleAudioContextStateChange() {
    if (!this.active || !this.audioCtx) return;
    const ctxState = this.audioCtx.state;
    if (ctxState === "running") {
      if (this.status === "paused") {
        this.nextPlayTime = 0;
        if (this._helloReceived) {
          this._sendJson(buildClientState(this.volume, this.muted, true));
        }
        this._setStatus(this.streamFormat ? "streaming" : "connected");
      }
      return;
    }
    if ((ctxState === "suspended" || ctxState === "interrupted") && !this.pauseInBackground) {
      this._flushAudio();
      if (this._helloReceived) {
        this._sendJson(buildClientState(this.volume, this.muted, false));
      }
      this._setStatus("paused");
    }
  }

  _beginReadyWait() {
    this._clearReadyWait();
    return new Promise((resolve, reject) => {
      this._readyResolve = resolve;
      this._readyReject = reject;
      this._readyTimer = setTimeout(() => {
        this._settleReady(new Error("Sendspin server/hello timed out"));
      }, READY_TIMEOUT_MS);
    });
  }

  _clearReadyWait() {
    if (this._readyTimer) {
      clearTimeout(this._readyTimer);
      this._readyTimer = null;
    }
  }

  _settleReady(err) {
    this._clearReadyWait();
    const resolve = this._readyResolve;
    const reject = this._readyReject;
    this._readyResolve = null;
    this._readyReject = null;
    if (err) {
      if (reject) reject(err);
    } else if (resolve) {
      resolve();
    }
  }

  _connectDirectWebSocket(wsUrl, token, WebSocketCtor) {
    const WsClass = WebSocketCtor || (typeof WebSocket !== "undefined" ? WebSocket : null);
    if (!WsClass) {
      return Promise.reject(new Error("WebSocket API is unavailable"));
    }
    return new Promise((resolve, reject) => {
      let authed = false;
      let settled = false;
      const timer = setTimeout(() => {
        if (!settled) {
          settled = true;
          reject(new Error("Sendspin WebSocket timed out"));
        }
      }, READY_TIMEOUT_MS);

      let ws;
      try {
        ws = new WsClass(wsUrl);
      } catch (err) {
        clearTimeout(timer);
        reject(err instanceof Error ? err : new Error("Failed to open Sendspin WebSocket"));
        return;
      }

      ws.binaryType = "arraybuffer";
      this.ws = ws;

      ws.onopen = () => {
        ws.send(JSON.stringify({ type: "auth", token: token, client_id: this.clientId }));
      };

      ws.onerror = () => {
        if (!settled) {
          settled = true;
          clearTimeout(timer);
          reject(new Error("Sendspin WebSocket connection failed"));
        }
      };

      ws.onclose = () => {
        if (!settled) {
          settled = true;
          clearTimeout(timer);
          reject(new Error("Sendspin connection closed"));
        }
        this._settleReady(new Error("Sendspin connection closed"));
        if (this.active) {
          this.stop();
        }
      };

      ws.onmessage = async (event) => {
        if (typeof event.data === "string") {
          if (!authed) {
            let msg = null;
            try {
              msg = JSON.parse(event.data);
            } catch (_) {}
            if (msg && msg.type === "auth_ok") {
              authed = true;
              settled = true;
              clearTimeout(timer);
              this._sendJson(buildClientHello(this.clientId, this.name));
              resolve();
              return;
            }
          }
          this._handleTextMessage(event.data);
          return;
        }
        let buf = event.data;
        if (typeof Blob !== "undefined" && buf instanceof Blob) {
          buf = await buf.arrayBuffer();
        }
        if (buf instanceof ArrayBuffer) {
          this._handleBinaryFrame(buf);
        }
      };
    });
  }

  _setStatus(status) {
    this.status = status;
    try {
      this.onStatusChange(status);
    } catch (_) {}
  }

  _sendText(text) {
    if (this.mode === "webrtc" && this.transport) {
      this.transport.sendSendspin(text);
    } else if (this.ws && this.ws.readyState === (this.ws.OPEN || 1)) {
      this.ws.send(text);
    }
  }

  _sendJson(obj) {
    try {
      this._sendText(JSON.stringify(obj));
    } catch (_) {}
  }

  _flushAudio() {
    this.nextPlayTime = 0;
    for (const src of this._activeSources) {
      try {
        src.onended = null;
        src.stop();
        src.disconnect();
      } catch (_) {}
    }
    this._activeSources.clear();
  }

  _applyGain() {
    if (!this.gainNode || !this.audioCtx) return;
    const gain = this.muted ? 0 : Math.max(0, Math.min(1, this.volume / 100));
    this.gainNode.gain.setValueAtTime(gain, this.audioCtx.currentTime);
  }

  _handleTextMessage(raw) {
    let msg;
    try {
      msg = JSON.parse(raw);
    } catch (_) {
      return;
    }
    if (!msg || !msg.type) return;
    const payload = msg.payload || {};

    if (msg.type === "server/hello") {
      this._helloReceived = true;
      this._sendJson(buildClientState(this.volume, this.muted, true));
      this._setStatus(this.streamFormat ? "streaming" : "connected");
      this._settleReady(null);
    } else if (msg.type === "stream/start" && payload.player) {
      this.streamFormat = {
        codec: payload.player.codec || "pcm",
        sampleRate: Number(payload.player.sample_rate || 48000),
        channels: Number(payload.player.channels || 2),
        bitDepth: Number(payload.player.bit_depth || 16),
      };
      this.nextPlayTime = 0;
      this._setStatus("streaming");
    } else if (msg.type === "stream/clear") {
      this._flushAudio();
    } else if (msg.type === "stream/end") {
      this.streamFormat = null;
      this._flushAudio();
      if (this.active) {
        this._setStatus("connected");
      }
    } else if (msg.type === "server/command" && payload.player) {
      const pCmd = payload.player;
      if (pCmd.command === "volume" && typeof pCmd.volume === "number") {
        this.volume = Math.max(0, Math.min(100, Math.round(pCmd.volume)));
        this._applyGain();
        this._sendJson(buildClientState(this.volume, this.muted, true));
      } else if (pCmd.command === "mute" && typeof pCmd.mute === "boolean") {
        this.muted = pCmd.mute;
        this._applyGain();
        this._sendJson(buildClientState(this.volume, this.muted, true));
      }
    }
  }

  _handleBinaryFrame(buffer) {
    if (!this.active || !this.audioCtx || !this.gainNode || !this.streamFormat) return;
    if (this.audioCtx.state !== "running") return;
    const frame = parseBinaryHeader(buffer);
    if (!frame || frame.messageType !== AUDIO_CHUNK_TYPE) return;

    const fmt = this.streamFormat;
    if (fmt.codec !== "pcm") return;
    const channels = decodePcm16LeToChannels(frame.payloadBytes, fmt.channels);
    const frameCount = channels[0] ? channels[0].length : 0;
    if (!frameCount) return;

    const audioBuf = this.audioCtx.createBuffer(fmt.channels, frameCount, fmt.sampleRate);
    for (let ch = 0; ch < fmt.channels; ch++) {
      audioBuf.copyToChannel(channels[ch], ch);
    }

    const now = this.audioCtx.currentTime;
    if (this.nextPlayTime < now + 0.015 || this.nextPlayTime > now + 1.5) {
      this.nextPlayTime = now + 0.08;
    }
    const src = this.audioCtx.createBufferSource();
    src.buffer = audioBuf;
    src.connect(this.gainNode);
    this._activeSources.add(src);
    src.onended = () => {
      this._activeSources.delete(src);
    };
    src.start(this.nextPlayTime);
    this.nextPlayTime += audioBuf.duration;
  }
}

const MEDIA_SESSION_ACTIONS = ["play", "pause", "previoustrack", "nexttrack", "stop"];

function syncMediaSession(mediaSession, MediaMetadataCtor, info, handlers) {
  if (!mediaSession) return false;
  const details = info || {};
  const playbackState =
    details.playbackState === "playing" || details.playbackState === "paused"
      ? details.playbackState
      : "none";
  try {
    mediaSession.playbackState = playbackState;
  } catch (_) {}

  const meta = {
    title: String(details.title || "Music Assistant"),
    artist: String(details.artist || ""),
    album: String(details.album || ""),
  };
  if (typeof details.artworkUrl === "string" && details.artworkUrl.trim()) {
    meta.artwork = [{ src: details.artworkUrl.trim() }];
  }
  try {
    mediaSession.metadata = MediaMetadataCtor ? new MediaMetadataCtor(meta) : meta;
  } catch (_) {}

  if (
    typeof mediaSession.setPositionState === "function" &&
    Number.isFinite(details.duration) &&
    details.duration > 0
  ) {
    const rawPos = Number.isFinite(details.position) ? details.position : 0;
    const clampedPos = Math.max(0, Math.min(details.duration, rawPos));
    try {
      mediaSession.setPositionState({
        duration: details.duration,
        playbackRate: playbackState === "playing" ? 1 : 0,
        position: clampedPos,
      });
    } catch (_) {}
  }

  if (handlers && typeof mediaSession.setActionHandler === "function") {
    for (const action of MEDIA_SESSION_ACTIONS) {
      const fn = typeof handlers[action] === "function" ? handlers[action] : null;
      try {
        mediaSession.setActionHandler(action, fn);
      } catch (_) {}
    }
  }
  return true;
}

function clearMediaSession(mediaSession) {
  if (!mediaSession) return;
  try {
    mediaSession.playbackState = "none";
  } catch (_) {}
  try {
    mediaSession.metadata = null;
  } catch (_) {}
  if (typeof mediaSession.setActionHandler === "function") {
    for (const action of MEDIA_SESSION_ACTIONS) {
      try {
        mediaSession.setActionHandler(action, null);
      } catch (_) {}
    }
  }
}

export {
  MaSendspinPlayer,
  parseBinaryHeader,
  decodePcm16LeToChannels,
  buildClientHello,
  buildClientState,
  formatPlatformLabel,
  buildDefaultDeviceName,
  resolveDeviceName,
  syncMediaSession,
  clearMediaSession,
};
