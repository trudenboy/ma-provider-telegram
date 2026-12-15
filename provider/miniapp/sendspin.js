/* Music Assistant Sendspin v1 Browser Audio Player (Foreground Mini App) */
(function () {
  "use strict";

  const AUDIO_CHUNK_TYPE = 4;
  const BINARY_HEADER_BYTES = 9;
  const DEFAULT_BUFFER_CAPACITY = 524288;
  const TIME_SYNC_INTERVAL_MS = 5000;

  function parseBinaryHeader(buffer) {
    if (!buffer || buffer.byteLength < BINARY_HEADER_BYTES) {
      return null;
    }
    const view = new DataView(buffer);
    const messageType = view.getUint8(0);
    let timestampUs = 0;
    if (typeof view.getBigInt64 === "function") {
      timestampUs = Number(view.getBigInt64(1, false));
    } else {
      const hi = view.getInt32(1, false);
      const lo = view.getUint32(5, false);
      timestampUs = hi * 4294967296 + lo;
    }
    return {
      messageType: messageType,
      timestampUs: timestampUs,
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

  function decodePcm24LeToChannels(payloadBytes, channels) {
    const chCount = Math.max(1, Number(channels || 2));
    const frames = Math.floor(payloadBytes.byteLength / (3 * chCount));
    const out = [];
    for (let ch = 0; ch < chCount; ch++) {
      out.push(new Float32Array(frames));
    }
    for (let i = 0; i < frames; i++) {
      for (let ch = 0; ch < chCount; ch++) {
        const off = (i * chCount + ch) * 3;
        let val =
          payloadBytes[off] | (payloadBytes[off + 1] << 8) | (payloadBytes[off + 2] << 16);
        if (val & 0x800000) val |= ~0xffffff;
        out[ch][i] = val / 8388608;
      }
    }
    return out;
  }

  function computeClockOffsetUs(t1, t2, t3, t4) {
    return Math.round(((t2 - t1) + (t3 - t4)) / 2);
  }

  function buildClientHello(clientId, name) {
    return {
      type: "client/hello",
      payload: {
        client_id: clientId,
        name: name || "Telegram Mini App",
        version: 1,
        supported_roles: ["player@v1"],
        device_info: {
          product_name: "Telegram Mini App",
          manufacturer: "Music Assistant",
          software_version: "1.0.0",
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

  function buildClientState(volume, muted) {
    return {
      type: "client/state",
      payload: {
        available: true,
        player: {
          volume: Math.max(0, Math.min(100, Math.round(Number(volume ?? 100)))),
          muted: Boolean(muted),
          static_delay_ms: 0,
        },
      },
    };
  }

  class MaSendspinPlayer {
    constructor(options) {
      this.clientId = (options && options.clientId) || "ma-tg-web";
      this.name = (options && options.name) || "Telegram Mini App";
      this.onStatusChange = (options && options.onStatusChange) || function () {};
      this.onResumeNeeded = (options && options.onResumeNeeded) || function () {};

      this.active = false;
      this.status = "idle";
      this.volume = 100;
      this.muted = false;
      this.streamFormat = null;
      this.clockOffsetUs = 0;

      this.audioCtx = null;
      this.gainNode = null;
      this.nextPlayTime = 0;
      this.ws = null;
      this.transport = null;
      this.mode = "direct";
      this.timeSyncTimer = null;
    }

    unlockAudioContext() {
      const Ctor =
        typeof window !== "undefined" && (window.AudioContext || window.webkitAudioContext);
      if (!Ctor) return false;
      if (!this.audioCtx || this.audioCtx.state === "closed") {
        this.audioCtx = new Ctor();
        this.gainNode = this.audioCtx.createGain();
        this.gainNode.connect(this.audioCtx.destination);
        this._applyGain();
      }
      if (this.audioCtx.state === "suspended" && typeof this.audioCtx.resume === "function") {
        this.audioCtx.resume().catch(function () {});
      }
      return true;
    }

    async start(options) {
      this.stop();
      this.active = true;
      this.mode = (options && options.mode) || "direct";
      this.transport = (options && options.transport) || null;
      const token = (options && options.token) || "";
      const wsUrl = (options && options.wsUrl) || "";
      this.unlockAudioContext();
      this._setStatus("connecting");

      if (this.mode === "webrtc") {
        if (!this.transport || typeof this.transport.openSendspinChannel !== "function") {
          this.stop();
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
        this._startClockSync();
        this._setStatus("connected");
        return;
      }

      await this._connectDirectWebSocket(wsUrl, token);
    }

    stop() {
      const wasActive = this.active;
      this.active = false;
      this.streamFormat = null;
      this.nextPlayTime = 0;
      clearInterval(this.timeSyncTimer);
      this.timeSyncTimer = null;

      if (this.ws) {
        try {
          this.ws.onclose = null;
          this.ws.close();
        } catch (_) {}
        this.ws = null;
      }
      if (this.transport && typeof this.transport.closeSendspinChannel === "function") {
        this.transport.closeSendspinChannel();
      }
      this.transport = null;

      if (this.audioCtx) {
        try {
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
      if (!this.active || !this.audioCtx) return;
      if (!isForeground) {
        if (this.audioCtx.state === "running" && typeof this.audioCtx.suspend === "function") {
          this.audioCtx.suspend().catch(function () {});
        }
        this._setStatus("paused");
        return;
      }
      this.nextPlayTime = 0;
      if (this.audioCtx.state === "suspended" && typeof this.audioCtx.resume === "function") {
        this.audioCtx
          .resume()
          .then(() => {
            if (this.audioCtx && this.audioCtx.state === "running") {
              this._setStatus(this.streamFormat ? "streaming" : "connected");
            } else {
              this.onResumeNeeded();
            }
          })
          .catch(() => {
            this.onResumeNeeded();
          });
      } else {
        this._setStatus(this.streamFormat ? "streaming" : "connected");
      }
    }

    _connectDirectWebSocket(wsUrl, token) {
      return new Promise((resolve, reject) => {
        let authed = false;
        let settled = false;
        const timer = setTimeout(() => {
          if (!settled) {
            settled = true;
            this.stop();
            reject(new Error("Sendspin WebSocket timed out"));
          }
        }, 12000);

        const ws = new WebSocket(wsUrl);
        ws.binaryType = "arraybuffer";
        this.ws = ws;

        ws.onopen = () => {
          ws.send(JSON.stringify({ type: "auth", token: token, client_id: this.clientId }));
        };

        ws.onerror = () => {
          if (!settled) {
            settled = true;
            clearTimeout(timer);
            this.stop();
            reject(new Error("Sendspin WebSocket connection failed"));
          }
        };

        ws.onclose = () => {
          if (!settled) {
            settled = true;
            clearTimeout(timer);
            reject(new Error("Sendspin connection closed"));
          }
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
                this._startClockSync();
                this._setStatus("connected");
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
      } else if (this.ws && this.ws.readyState === WebSocket.OPEN) {
        this.ws.send(text);
      }
    }

    _sendJson(obj) {
      try {
        this._sendText(JSON.stringify(obj));
      } catch (_) {}
    }

    _startClockSync() {
      clearInterval(this.timeSyncTimer);
      const sendTime = () => {
        this._sendJson({
          type: "client/time",
          payload: { client_transmitted: Math.round(Date.now() * 1000) },
        });
      };
      sendTime();
      this.timeSyncTimer = setInterval(sendTime, TIME_SYNC_INTERVAL_MS);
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
        this._sendJson(buildClientState(this.volume, this.muted));
      } else if (msg.type === "server/time") {
        const t4 = Math.round(Date.now() * 1000);
        if (
          typeof payload.client_transmitted === "number" &&
          typeof payload.server_received === "number" &&
          typeof payload.server_transmitted === "number"
        ) {
          this.clockOffsetUs = computeClockOffsetUs(
            payload.client_transmitted,
            payload.server_received,
            payload.server_transmitted,
            t4
          );
        }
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
        this.nextPlayTime = 0;
      } else if (msg.type === "stream/end") {
        this.streamFormat = null;
        this.nextPlayTime = 0;
        if (this.active) {
          this._setStatus("connected");
        }
      } else if (msg.type === "server/command" && payload.player) {
        const pCmd = payload.player;
        if (pCmd.command === "volume" && typeof pCmd.volume === "number") {
          this.volume = Math.max(0, Math.min(100, Math.round(pCmd.volume)));
          this._applyGain();
          this._sendJson(buildClientState(this.volume, this.muted));
        } else if (pCmd.command === "mute" && typeof pCmd.mute === "boolean") {
          this.muted = pCmd.mute;
          this._applyGain();
          this._sendJson(buildClientState(this.volume, this.muted));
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
      const channels =
        fmt.bitDepth === 24
          ? decodePcm24LeToChannels(frame.payloadBytes, fmt.channels)
          : decodePcm16LeToChannels(frame.payloadBytes, fmt.channels);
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
      src.start(this.nextPlayTime);
      this.nextPlayTime += audioBuf.duration;
    }
  }

  const globalTarget = typeof window !== "undefined" ? window : globalThis;
  globalTarget.MaSendspinPlayer = MaSendspinPlayer;
  globalTarget.MaSendspinHelpers = {
    parseBinaryHeader: parseBinaryHeader,
    decodePcm16LeToChannels: decodePcm16LeToChannels,
    decodePcm24LeToChannels: decodePcm24LeToChannels,
    computeClockOffsetUs: computeClockOffsetUs,
    buildClientHello: buildClientHello,
    buildClientState: buildClientState,
  };
})();
