/* Music Assistant 2.11 WebRTC Signaling & DataChannel Transport */
(function () {
  "use strict";

  const DEFAULT_SIGNALING_URL = "wss://signaling.music-assistant.io/ws";
  const DEFAULT_ICE_SERVERS = [
    { urls: "stun:stun.l.google.com:19302" },
    { urls: "stun:stun.cloudflare.com:3478" },
  ];
  const DATA_CHANNEL_CHUNK_SIZE = 64 * 1024;
  const DATA_CHANNEL_CHUNK_OVERHEAD = 128;

  function base64ToBytes(b64) {
    const bin = atob(b64);
    const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) {
      out[i] = bin.charCodeAt(i);
    }
    return out;
  }

  function bytesToBase64(bytes) {
    let bin = "";
    const step = 8192;
    for (let i = 0; i < bytes.length; i += step) {
      bin += String.fromCharCode.apply(null, Array.from(bytes.subarray(i, i + step)));
    }
    return btoa(bin);
  }

  function hexToBytes(hex) {
    if (!hex) return new Uint8Array(0);
    const clean = hex.length % 2 === 0 ? hex : "0" + hex;
    const out = new Uint8Array(clean.length / 2);
    for (let i = 0; i < out.length; i++) {
      out[i] = parseInt(clean.substr(i * 2, 2), 16);
    }
    return out;
  }

  function buildProxyResponse(status, headers, bytes) {
    const normalizedHeaders = headers || {};
    const contentType =
      normalizedHeaders["content-type"] ||
      normalizedHeaders["Content-Type"] ||
      "application/octet-stream";
    return {
      ok: status >= 200 && status < 300,
      status: Number(status || 500),
      headers: normalizedHeaders,
      bytes: bytes,
      text: function () {
        return new TextDecoder().decode(bytes);
      },
      json: function () {
        return JSON.parse(new TextDecoder().decode(bytes));
      },
      blob: function () {
        return new Blob([bytes], { type: contentType });
      },
    };
  }

  class MaWebRtcTransport {
    constructor(options) {
      this.remoteId = String((options && options.remoteId) || "").trim();
      this.signalingUrl = (options && options.signalingUrl) || DEFAULT_SIGNALING_URL;
      this.onMessage = (options && options.onMessage) || function () {};
      this.onClose = (options && options.onClose) || function () {};

      this.ws = null;
      this.pc = null;
      this.apiChannel = null;
      this.proxyChannel = null;
      this.sendspinChannel = null;
      this.sessionId = null;
      this.remoteDescriptionSet = false;
      this.iceCandidateBuffer = [];
      this.chunkGroups = new Map();
      this.chunkSeq = 0;
      this.proxySeq = 0;
      this.apiProxyPending = new Map();
      this.proxyChain = Promise.resolve();
      this.activeProxy = null;
      this.closed = false;
      this.closeNotified = false;
    }

    async connect() {
      if (!this.remoteId) {
        throw new Error("Remote ID is required");
      }
      if (typeof RTCPeerConnection !== "function") {
        throw new Error("WebRTC is not supported in this browser");
      }

      const iceServers = await this._connectSignaling();
      this.pc = new RTCPeerConnection({
        iceServers: Array.isArray(iceServers) && iceServers.length ? iceServers : DEFAULT_ICE_SERVERS,
        iceCandidatePoolSize: 4,
      });

      this.pc.onicecandidate = (ev) => {
        if (ev.candidate && this.ws && this.ws.readyState === WebSocket.OPEN) {
          this.ws.send(
            JSON.stringify({
              type: "ice-candidate",
              remoteId: this.remoteId,
              sessionId: this.sessionId,
              data: ev.candidate.toJSON
                ? ev.candidate.toJSON()
                : {
                    candidate: ev.candidate.candidate,
                    sdpMid: ev.candidate.sdpMid,
                  },
            })
          );
        }
      };

      this.pc.onconnectionstatechange = () => {
        if (!this.pc) return;
        const st = this.pc.connectionState;
        if (st === "failed" || st === "closed" || st === "disconnected") {
          this._notifyClose(st);
        }
      };

      this.apiChannel = this.pc.createDataChannel("ma-api", { ordered: true });
      this.proxyChannel = this.pc.createDataChannel("http_proxy", { ordered: true });
      this.proxyChannel.binaryType = "arraybuffer";
      this._bindApiChannel(this.apiChannel);
      this._bindProxyChannel(this.proxyChannel);

      const channelReady = new Promise((resolve, reject) => {
        const timer = setTimeout(() => {
          reject(new Error("WebRTC connection timed out"));
        }, 20000);

        const prevOpen = this.apiChannel.onopen;
        this.apiChannel.onopen = () => {
          clearTimeout(timer);
          if (typeof prevOpen === "function") prevOpen();
          resolve();
        };

        this.apiChannel.onerror = () => {
          clearTimeout(timer);
          reject(new Error("WebRTC data channel error"));
        };
      });

      const offer = await this.pc.createOffer();
      await this.pc.setLocalDescription(offer);
      this._sendSignaling({
        type: "offer",
        remoteId: this.remoteId,
        sessionId: this.sessionId,
        data: { type: offer.type, sdp: offer.sdp },
      });

      await channelReady;
    }

    send(text) {
      if (!this.apiChannel || this.apiChannel.readyState !== "open") {
        throw new Error("WebRTC channel is not open");
      }
      const bytes = new TextEncoder().encode(text);
      const sctpLimit = (this.pc && this.pc.sctp && this.pc.sctp.maxMessageSize) || DATA_CHANNEL_CHUNK_SIZE;
      const limit = Math.min(DATA_CHANNEL_CHUNK_SIZE, sctpLimit);
      if (bytes.length <= limit) {
        this.apiChannel.send(text);
        return;
      }
      const pieceSize = Math.max(1024, Math.floor((limit - DATA_CHANNEL_CHUNK_OVERHEAD) / 4) * 3);
      const groupId = ++this.chunkSeq;
      const count = Math.ceil(bytes.length / pieceSize);
      for (let seq = 0; seq < count; seq++) {
        const slice = bytes.subarray(seq * pieceSize, (seq + 1) * pieceSize);
        this.apiChannel.send(
          JSON.stringify({
            type: "__chunk__",
            id: groupId,
            seq: seq,
            count: count,
            b64: bytesToBase64(slice),
          })
        );
      }
    }

    proxyFetch(method, path, headers) {
      if (this.proxyChannel && this.proxyChannel.readyState === "open") {
        const run = this.proxyChain.then(() => this._sendOnProxyChannel(method, path, headers));
        this.proxyChain = run.catch(function () {});
        return run;
      }
      return this._sendProxyOnApiChannel(method, path, headers);
    }

    openSendspinChannel(handlers) {
      if (!this.pc || this.closed) {
        return Promise.reject(new Error("WebRTC peer connection is not ready"));
      }
      if (this.sendspinChannel && this.sendspinChannel.readyState === "open") {
        return Promise.resolve(this.sendspinChannel);
      }
      this.closeSendspinChannel();
      const ch = this.pc.createDataChannel("sendspin", { ordered: true });
      ch.binaryType = "arraybuffer";
      this.sendspinChannel = ch;
      const onMessage = (handlers && handlers.onMessage) || function () {};
      const onBinary = (handlers && handlers.onBinary) || function () {};
      const onClose = (handlers && handlers.onClose) || function () {};

      return new Promise((resolve, reject) => {
        let settled = false;
        const timer = setTimeout(() => {
          if (!settled) {
            settled = true;
            this.closeSendspinChannel();
            reject(new Error("Sendspin DataChannel timed out"));
          }
        }, 12000);

        ch.onopen = () => {
          if (!settled) {
            settled = true;
            clearTimeout(timer);
            resolve(ch);
          }
        };
        ch.onerror = () => {
          if (!settled) {
            settled = true;
            clearTimeout(timer);
            reject(new Error("Sendspin DataChannel failed"));
          }
        };
        ch.onclose = () => {
          if (this.sendspinChannel === ch) {
            this.sendspinChannel = null;
          }
          onClose();
        };
        ch.onmessage = async (event) => {
          if (typeof event.data === "string") {
            onMessage(event.data);
            return;
          }
          let buf = event.data;
          if (typeof Blob !== "undefined" && buf instanceof Blob) {
            buf = await buf.arrayBuffer();
          }
          if (buf instanceof ArrayBuffer) {
            onBinary(buf);
          }
        };
      });
    }

    sendSendspin(data) {
      if (!this.sendspinChannel || this.sendspinChannel.readyState !== "open") {
        throw new Error("Sendspin DataChannel is not open");
      }
      this.sendspinChannel.send(data);
    }

    closeSendspinChannel() {
      try {
        if (this.sendspinChannel) this.sendspinChannel.close();
      } catch (_) {}
      this.sendspinChannel = null;
    }

    close() {
      this.closed = true;
      if (this.activeProxy) {
        clearTimeout(this.activeProxy.timer);
        this.activeProxy.reject(new Error("WebRTC transport closed"));
        this.activeProxy = null;
      }
      for (const pending of this.apiProxyPending.values()) {
        clearTimeout(pending.timer);
        pending.reject(new Error("WebRTC transport closed"));
      }
      this.apiProxyPending.clear();
      this.chunkGroups.clear();

      try {
        if (this.apiChannel) this.apiChannel.close();
      } catch (_) {}
      try {
        if (this.proxyChannel) this.proxyChannel.close();
      } catch (_) {}
      this.closeSendspinChannel();
      try {
        if (this.pc) this.pc.close();
      } catch (_) {}
      try {
        if (this.ws) this.ws.close();
      } catch (_) {}
      this.apiChannel = null;
      this.proxyChannel = null;
      this.pc = null;
      this.ws = null;
      this._notifyClose("closed");
    }

    _notifyClose(reason) {
      if (this.closeNotified) return;
      this.closeNotified = true;
      try {
        this.onClose(reason);
      } catch (_) {}
    }

    _sendSignaling(payload) {
      if (this.ws && this.ws.readyState === WebSocket.OPEN) {
        this.ws.send(JSON.stringify(payload));
      }
    }

    _connectSignaling() {
      return new Promise((resolve, reject) => {
        let settled = false;
        const timer = setTimeout(() => {
          if (!settled) {
            settled = true;
            reject(new Error("Signaling handshake timed out"));
          }
        }, 20000);

        const fail = (err) => {
          if (settled) return;
          settled = true;
          clearTimeout(timer);
          reject(err instanceof Error ? err : new Error(String(err || "Signaling error")));
        };

        try {
          this.ws = new WebSocket(this.signalingUrl);
        } catch (err) {
          fail(err);
          return;
        }

        this.ws.onopen = () => {
          this._sendSignaling({ type: "connect-request", remoteId: this.remoteId });
        };

        this.ws.onerror = () => {
          fail(new Error("Signaling WebSocket connection failed"));
        };

        this.ws.onclose = () => {
          if (!settled) {
            fail(new Error("Signaling connection closed before ready"));
          }
        };

        this.ws.onmessage = async (event) => {
          let msg;
          try {
            msg = JSON.parse(event.data);
          } catch (_) {
            return;
          }
          if (msg.type === "connected") {
            this.sessionId = msg.sessionId || null;
            if (!settled) {
              settled = true;
              clearTimeout(timer);
              resolve(msg.iceServers || DEFAULT_ICE_SERVERS);
            }
          } else if (msg.type === "answer" && msg.data && this.pc) {
            try {
              await this.pc.setRemoteDescription(msg.data);
              this.remoteDescriptionSet = true;
              while (this.iceCandidateBuffer.length > 0) {
                const candidate = this.iceCandidateBuffer.shift();
                try {
                  await this.pc.addIceCandidate(candidate);
                } catch (_) {}
              }
            } catch (err) {
              this._notifyClose(String(err));
            }
          } else if (msg.type === "ice-candidate" && msg.data && this.pc) {
            if (this.remoteDescriptionSet) {
              try {
                await this.pc.addIceCandidate(msg.data);
              } catch (_) {}
            } else {
              this.iceCandidateBuffer.push(msg.data);
            }
          } else if (msg.type === "peer-disconnected") {
            this._notifyClose("peer-disconnected");
          } else if (msg.type === "error") {
            fail(new Error(msg.error || "Signaling error"));
          }
        };
      });
    }

    _bindApiChannel(channel) {
      channel.onclose = () => this._notifyClose("api-channel-closed");
      channel.onmessage = (event) => {
        const raw = typeof event.data === "string" ? event.data : "";
        if (!raw) return;
        let parsed = null;
        try {
          parsed = JSON.parse(raw);
        } catch (_) {
          return;
        }
        if (parsed && parsed.type === "__chunk__") {
          this._handleChunkFrame(parsed);
          return;
        }
        if (parsed && parsed.type === "http-proxy-response" && this.apiProxyPending.has(parsed.id)) {
          const entry = this.apiProxyPending.get(parsed.id);
          this.apiProxyPending.delete(parsed.id);
          clearTimeout(entry.timer);
          entry.resolve(buildProxyResponse(parsed.status, parsed.headers, hexToBytes(parsed.body)));
          return;
        }
        this.onMessage(raw);
      };
    }

    _handleChunkFrame(frame) {
      const id = frame.id;
      if (!this.chunkGroups.has(id)) {
        this.chunkGroups.set(id, { count: frame.count, parts: new Array(frame.count), received: 0 });
      }
      const group = this.chunkGroups.get(id);
      if (group.parts[frame.seq] === undefined) {
        group.parts[frame.seq] = base64ToBytes(frame.b64 || "");
        group.received += 1;
      }
      if (group.received < group.count) return;
      this.chunkGroups.delete(id);

      let total = 0;
      for (const p of group.parts) total += p.length;
      const merged = new Uint8Array(total);
      let offset = 0;
      for (const p of group.parts) {
        merged.set(p, offset);
        offset += p.length;
      }
      const text = new TextDecoder().decode(merged);
      let maybeObj = null;
      try {
        maybeObj = JSON.parse(text);
      } catch (_) {}
      if (maybeObj && maybeObj.type === "http-proxy-response" && this.apiProxyPending.has(maybeObj.id)) {
        const entry = this.apiProxyPending.get(maybeObj.id);
        this.apiProxyPending.delete(maybeObj.id);
        clearTimeout(entry.timer);
        entry.resolve(buildProxyResponse(maybeObj.status, maybeObj.headers, hexToBytes(maybeObj.body)));
        return;
      }
      this.onMessage(text);
    }

    _bindProxyChannel(channel) {
      channel.onmessage = async (event) => {
        const active = this.activeProxy;
        if (!active) return;

        if (typeof event.data === "string") {
          let hdr;
          try {
            hdr = JSON.parse(event.data);
          } catch (_) {
            return;
          }
          if (hdr.type !== "http-proxy-response" || hdr.id !== active.id) return;
          active.status = hdr.status;
          active.headers = hdr.headers || {};
          active.expectedSize = Number(hdr.size || 0);
          active.chunks = [];
          active.receivedSize = 0;
          if (active.expectedSize === 0) {
            this._finishActiveProxy(new Uint8Array(0));
          }
          return;
        }

        let buf = event.data;
        if (buf instanceof Blob) {
          buf = await buf.arrayBuffer();
        }
        const chunk = new Uint8Array(buf);
        active.chunks.push(chunk);
        active.receivedSize += chunk.length;
        if (active.expectedSize !== null && active.receivedSize >= active.expectedSize) {
          const full = new Uint8Array(active.receivedSize);
          let off = 0;
          for (const part of active.chunks) {
            full.set(part, off);
            off += part.length;
          }
          this._finishActiveProxy(full.subarray(0, active.expectedSize));
        }
      };
    }

    _finishActiveProxy(bytes) {
      const active = this.activeProxy;
      if (!active) return;
      this.activeProxy = null;
      clearTimeout(active.timer);
      active.resolve(buildProxyResponse(active.status, active.headers, bytes));
    }

    _sendOnProxyChannel(method, path, headers) {
      if (!this.proxyChannel || this.proxyChannel.readyState !== "open") {
        return this._sendProxyOnApiChannel(method, path, headers);
      }
      const reqId = "px_" + ++this.proxySeq;
      return new Promise((resolve, reject) => {
        const timer = setTimeout(() => {
          if (this.activeProxy && this.activeProxy.id === reqId) {
            this.activeProxy = null;
          }
          reject(new Error("WebRTC HTTP proxy timed out"));
        }, 20000);
        this.activeProxy = {
          id: reqId,
          status: 500,
          headers: {},
          expectedSize: null,
          chunks: [],
          receivedSize: 0,
          timer: timer,
          resolve: resolve,
          reject: reject,
        };
        this.proxyChannel.send(
          JSON.stringify({
            type: "http-proxy-request",
            id: reqId,
            method: method || "GET",
            path: path,
            headers: headers || {},
          })
        );
      });
    }

    _sendProxyOnApiChannel(method, path, headers) {
      const reqId = "apx_" + ++this.proxySeq;
      return new Promise((resolve, reject) => {
        const timer = setTimeout(() => {
          this.apiProxyPending.delete(reqId);
          reject(new Error("WebRTC HTTP proxy timed out"));
        }, 20000);
        this.apiProxyPending.set(reqId, { resolve: resolve, reject: reject, timer: timer });
        try {
          this.send(
            JSON.stringify({
              type: "http-proxy-request",
              id: reqId,
              method: method || "GET",
              path: path,
              headers: headers || {},
            })
          );
        } catch (err) {
          this.apiProxyPending.delete(reqId);
          clearTimeout(timer);
          reject(err);
        }
      });
    }
  }

  const globalTarget = typeof window !== "undefined" ? window : globalThis;
  globalTarget.MaWebRtcTransport = MaWebRtcTransport;
  globalTarget.MaWebRtcHelpers = {
    base64ToBytes: base64ToBytes,
    bytesToBase64: bytesToBase64,
    hexToBytes: hexToBytes,
    buildProxyResponse: buildProxyResponse,
  };
})();
