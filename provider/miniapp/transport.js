/* Music Assistant Telegram Mini App — Transport & Session Seam */
import { MaWebRtcTransport } from "./webrtc.js";

function safeStorageCall(storage, method, ...args) {
  if (!storage || typeof storage[method] !== "function") return null;
  try {
    return storage[method](...args);
  } catch (_) {
    return null;
  }
}

export function createStorageAdapter({ getTg, localStorage: localOverride } = {}) {
  function resolveLocal() {
    if (localOverride !== undefined) return localOverride;
    if (typeof window !== "undefined") {
      try {
        return window.localStorage || null;
      } catch (_) {
        return null;
      }
    }
    if (typeof globalThis !== "undefined" && globalThis.localStorage) {
      return globalThis.localStorage;
    }
    return null;
  }

  function resolveTg() {
    if (typeof getTg === "function") return getTg();
    return null;
  }

  function readLocal(key) {
    const val = safeStorageCall(resolveLocal(), "getItem", key);
    return typeof val === "string" ? val : "";
  }

  function writeLocal(key, val) {
    safeStorageCall(resolveLocal(), "setItem", key, String(val));
  }

  function removeLocal(key) {
    safeStorageCall(resolveLocal(), "removeItem", key);
  }

  function readAsyncStore(store, key, timeoutMs) {
    return new Promise((resolve) => {
      if (store && typeof store.getItem === "function") {
        let settled = false;
        const timer = setTimeout(() => {
          if (!settled) {
            settled = true;
            resolve(readLocal(key));
          }
        }, timeoutMs);
        try {
          store.getItem(key, (err, value) => {
            if (settled) return;
            settled = true;
            clearTimeout(timer);
            if (!err && typeof value === "string" && value) {
              resolve(value);
            } else {
              resolve(readLocal(key));
            }
          });
          return;
        } catch (_) {
          clearTimeout(timer);
        }
      }
      resolve(readLocal(key));
    });
  }

  return {
    async getSecret(key) {
      const tg = resolveTg();
      return readAsyncStore(tg && tg.SecureStorage, key, 1200);
    },

    setSecret(key, val) {
      const tg = resolveTg();
      const sec = tg && tg.SecureStorage;
      if (sec && typeof sec.setItem === "function") {
        // Avoid leaving plaintext secrets in localStorage when SecureStorage stores them.
        removeLocal(key);
        try {
          sec.setItem(key, String(val), () => {});
          return;
        } catch (_) {}
      }
      writeLocal(key, val);
    },

    removeSecret(key) {
      return new Promise((resolve) => {
        removeLocal(key);
        const tg = resolveTg();
        const sec = tg && tg.SecureStorage;
        if (sec && typeof sec.removeItem === "function") {
          let settled = false;
          const timer = setTimeout(() => {
            if (!settled) {
              settled = true;
              resolve();
            }
          }, 800);
          try {
            sec.removeItem(key, () => {
              if (settled) return;
              settled = true;
              clearTimeout(timer);
              resolve();
            });
            return;
          } catch (_) {
            clearTimeout(timer);
          }
        }
        resolve();
      });
    },

    async getDevice(key) {
      const tg = resolveTg();
      return readAsyncStore(tg && tg.DeviceStorage, key, 800);
    },

    setDevice(key, val) {
      writeLocal(key, val);
      const tg = resolveTg();
      const dev = tg && tg.DeviceStorage;
      if (dev && typeof dev.setItem === "function") {
        try {
          dev.setItem(key, String(val), () => {});
        } catch (_) {}
      }
    },
  };
}

export async function exchangeAuthRequest({
  mode,
  transport,
  mountBase,
  path,
  headers,
  body,
  fetchImpl,
} = {}) {
  const fullPath = String(mountBase || "") + String(path || "");
  if (mode === "webrtc") {
    if (!transport || typeof transport.proxyFetch !== "function") {
      throw new Error("WebRTC transport not connected");
    }
    const proxyResp = await transport.proxyFetch("POST", fullPath, headers || {});
    let data = {};
    try {
      data = proxyResp.json();
    } catch (_) {
      data = {};
    }
    return { status: proxyResp.status, ok: Boolean(proxyResp.ok), data: data };
  }

  const doFetch = fetchImpl || (typeof fetch === "function" ? fetch : null);
  if (!doFetch) {
    throw new Error("Fetch API is unavailable");
  }
  const resp = await doFetch(fullPath, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(headers || {}) },
    body: JSON.stringify(body || {}),
  });
  let data = {};
  try {
    data = await resp.json();
  } catch (_) {
    data = {};
  }
  return { status: resp.status, ok: Boolean(resp.ok), data: data };
}

export class DirectWsAdapter {
  constructor({ url, onMessage, onClose, fetchImpl, WebSocketClass } = {}) {
    this.mode = "direct";
    this.url = url;
    this.onMessage = onMessage || (() => {});
    this.onClose = onClose || (() => {});
    this.fetchImpl = fetchImpl;
    this.WebSocketClass =
      WebSocketClass || (typeof WebSocket !== "undefined" ? WebSocket : null);
    this._ws = null;
    this._closed = false;
  }

  isOpen() {
    const openState = this.WebSocketClass ? this.WebSocketClass.OPEN : 1;
    return Boolean(this._ws && this._ws.readyState === openState);
  }

  connect() {
    if (this.isOpen()) {
      return Promise.resolve();
    }
    if (!this.WebSocketClass) {
      return Promise.reject(new Error("WebSocket API is unavailable"));
    }
    this.close({ silent: true });
    this._closed = false;

    return new Promise((resolve, reject) => {
      let settled = false;
      const ws = new this.WebSocketClass(this.url);
      this._ws = ws;

      ws.onopen = () => {
        if (this._ws !== ws || this._closed) return;
        settled = true;
        resolve();
      };

      ws.onmessage = (event) => {
        if (this._ws !== ws || this._closed) return;
        this.onMessage(event.data);
      };

      ws.onerror = () => {
        if (!settled) {
          settled = true;
          reject(new Error("WebSocket connection failed"));
        }
      };

      ws.onclose = () => {
        const wasCurrent = this._ws === ws;
        if (wasCurrent) {
          this._ws = null;
        }
        if (!settled) {
          settled = true;
          reject(new Error("WebSocket closed before opening"));
          return;
        }
        if (wasCurrent && !this._closed) {
          this._closed = true;
          this.onClose();
        }
      };
    });
  }

  send(serialized) {
    if (!this.isOpen()) {
      throw new Error("Connection is not ready");
    }
    this._ws.send(serialized);
  }

  async proxyFetch(method, path, headers, body) {
    const doFetch = this.fetchImpl || (typeof fetch === "function" ? fetch : null);
    if (!doFetch) {
      throw new Error("Fetch API is unavailable");
    }
    return doFetch(path, {
      method: method,
      headers: headers || {},
      body: body,
    });
  }

  getSendspinOptions(token, sendspinWsUrl) {
    return {
      mode: "direct",
      wsUrl: sendspinWsUrl,
      token: token,
    };
  }

  close({ silent = false } = {}) {
    if (silent) {
      this._closed = true;
    }
    const ws = this._ws;
    this._ws = null;
    if (ws) {
      ws.onopen = null;
      ws.onmessage = null;
      ws.onerror = null;
      if (silent) {
        ws.onclose = null;
      }
      try {
        ws.close();
      } catch (_) {}
    }
    if (!silent && !this._closed) {
      this._closed = true;
      this.onClose();
    }
  }
}

export class WebRtcAdapter {
  constructor({ remoteId, signalingUrl, onMessage, onClose, TransportClass } = {}) {
    this.mode = "webrtc";
    this.remoteId = remoteId;
    this.signalingUrl = signalingUrl;
    this.onMessage = onMessage || (() => {});
    this.onClose = onClose || (() => {});
    this.TransportClass = TransportClass || MaWebRtcTransport;
    this._transport = null;
    this._closed = false;
  }

  isOpen() {
    return Boolean(this._transport && this._transport.isOpen());
  }

  async connect() {
    this.close({ silent: true });
    this._closed = false;
    const transport = new this.TransportClass({
      remoteId: this.remoteId,
      signalingUrl: this.signalingUrl,
      onMessage: (raw) => {
        if (this._transport === transport && !this._closed) {
          this.onMessage(raw);
        }
      },
      onClose: () => {
        if (this._transport === transport && !this._closed) {
          this._transport = null;
          this._closed = true;
          this.onClose();
        }
      },
    });
    this._transport = transport;
    try {
      await transport.connect();
    } catch (err) {
      if (this._transport === transport) {
        transport.close({ silent: true });
        this._transport = null;
      }
      throw err;
    }
  }

  send(serialized) {
    if (!this.isOpen()) {
      throw new Error("Connection is not ready");
    }
    this._transport.send(serialized);
  }

  proxyFetch(method, path, headers, body) {
    if (!this._transport) {
      return Promise.reject(new Error("WebRTC transport not connected"));
    }
    return this._transport.proxyFetch(method, path, headers, body);
  }

  getSendspinOptions() {
    return {
      mode: "webrtc",
      transport: this._transport,
    };
  }

  close({ silent = false } = {}) {
    if (silent) {
      this._closed = true;
    }
    const transport = this._transport;
    this._transport = null;
    if (transport) {
      try {
        transport.close({ silent: true });
      } catch (_) {}
    }
    if (!silent && !this._closed) {
      this._closed = true;
      this.onClose();
    }
  }
}

export class TransportSession {
  constructor(opts = {}) {
    this.mode = opts.mode === "webrtc" ? "webrtc" : "direct";
    this.mountBase = opts.mountBase || "/telegram";
    this.storage = opts.storage || createStorageAdapter();
    this.tokenKey = opts.tokenKey || "ma_tg_token";
    this.remoteIdKey = opts.remoteIdKey || "ma_tg_remote_id";
    this.getInitData = opts.getInitData || (() => "");
    this.getWsUrl = opts.getWsUrl || (() => "");
    this.getSendspinWsUrl = opts.getSendspinWsUrl || (() => "");
    this.fetchImpl = opts.fetchImpl;
    this.WebSocketClass = opts.WebSocketClass;
    this.WebRtcTransportClass = opts.WebRtcTransportClass || MaWebRtcTransport;
    this.shouldUpgradeGuest = opts.shouldUpgradeGuest || (() => false);
    this.commandTimeoutMs = opts.commandTimeoutMs || 15000;
    this.foregroundDebounceMs = opts.foregroundDebounceMs ?? 120;

    this.onStatus = opts.onStatus || (() => {});
    this.onEvent = opts.onEvent || (() => {});
    this.onAuthRequired = opts.onAuthRequired || (() => {});
    this.onAuthenticated = opts.onAuthenticated || (async () => {});
    this.onReady = opts.onReady || (async () => {});
    this.onDisconnected = opts.onDisconnected || (() => {});
    this.onForegroundRefresh = opts.onForegroundRefresh || (async () => {});
    this.onToast = opts.onToast || (() => {});

    this.token = opts.initialToken || "";
    this.remoteId = opts.initialRemoteId || "";
    this.joinCode = opts.initialJoinCode || "";
    this.startedWithJoinCode = Boolean(this.joinCode);
    this.isGuest = false;
    this.connected = false;
    this.authenticated = false;

    this._adapter = null;
    this._connectPromise = null;
    this._reconnectTimer = null;
    this._reconnectDelay = 1000;
    this._authRetried = false;
    this._awaitingManualAuth = false;
    this._msgSeq = 0;
    this._pending = new Map();
    this._foregroundTimer = null;
  }

  isOpen() {
    return Boolean(this._adapter && this._adapter.isOpen());
  }

  getProxyTransport() {
    return this.mode === "webrtc" && this._adapter ? this._adapter._transport || this._adapter : null;
  }

  getSendspinStartOptions() {
    if (!this._adapter) return null;
    return this._adapter.getSendspinOptions(this.token, this.getSendspinWsUrl());
  }

  sendCommand(command, args) {
    if (!this.isOpen()) {
      return Promise.reject(new Error("Connection is not ready"));
    }
    const messageId = String(++this._msgSeq);
    const payload = { message_id: messageId, command: command };
    if (args !== undefined) payload.args = args;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this._pending.delete(messageId);
        reject(new Error("Request timed out: " + command));
      }, this.commandTimeoutMs);
      this._pending.set(messageId, { resolve, reject, timer });
      try {
        this._adapter.send(JSON.stringify(payload));
      } catch (err) {
        this._pending.delete(messageId);
        clearTimeout(timer);
        reject(err);
      }
    });
  }

  async connect() {
    if (this._connectPromise) {
      return this._connectPromise;
    }
    this._clearReconnectTimer();
    this._connectPromise = this._connectInternal().finally(() => {
      this._connectPromise = null;
    });
    return this._connectPromise;
  }

  disconnect({ silent = true } = {}) {
    this._clearReconnectTimer();
    clearTimeout(this._foregroundTimer);
    this._foregroundTimer = null;
    this._rejectPending("Connection closed");
    this.connected = false;
    this.authenticated = false;
    const adapter = this._adapter;
    this._adapter = null;
    if (adapter) {
      adapter.close({ silent: true });
    }
    if (!silent) {
      this.onStatus("offline");
      this.onDisconnected();
    }
  }

  async applyJoinCode(code, { remoteId } = {}) {
    this.joinCode = String(code || "").trim();
    this.startedWithJoinCode = Boolean(this.joinCode);
    this.token = "";
    this._awaitingManualAuth = false;
    this._authRetried = false;
    if (remoteId) {
      this.remoteId = String(remoteId).trim();
      this.storage.setSecret(this.remoteIdKey, this.remoteId);
    }
    this.disconnect({ silent: true });
    await this.connect();
  }

  async applyRemoteCredentials({ remoteId, token } = {}) {
    this.remoteId = String(remoteId || "").trim();
    this.storage.setSecret(this.remoteIdKey, this.remoteId);
    this.joinCode = "";
    this.startedWithJoinCode = false;
    this.isGuest = false;
    this._awaitingManualAuth = false;
    this._authRetried = false;
    if (token) {
      this.token = String(token).trim();
      this.storage.setSecret(this.tokenKey, this.token);
    }
    this.disconnect({ silent: true });
    await this.connect();
  }

  async applyDirectToken(token) {
    this.token = String(token || "").trim();
    this.joinCode = "";
    this.startedWithJoinCode = false;
    this.isGuest = false;
    this._awaitingManualAuth = false;
    this._authRetried = false;
    if (this.token) {
      this.storage.setSecret(this.tokenKey, this.token);
    }
    this.disconnect({ silent: true });
    await this.connect();
  }

  handleForegroundChange(inForeground) {
    clearTimeout(this._foregroundTimer);
    if (!inForeground) return;
    const run = () => {
      if (!this.connected) {
        if (!this._awaitingManualAuth) {
          this.connect().catch(() => {});
        }
      } else if (this.authenticated) {
        Promise.resolve(this.onForegroundRefresh()).catch(() => {});
      }
    };
    if (this.foregroundDebounceMs <= 0) {
      run();
      return;
    }
    this._foregroundTimer = setTimeout(run, this.foregroundDebounceMs);
  }

  _clearReconnectTimer() {
    if (this._reconnectTimer) {
      clearTimeout(this._reconnectTimer);
      this._reconnectTimer = null;
    }
  }

  _rejectPending(reason) {
    for (const entry of this._pending.values()) {
      clearTimeout(entry.timer);
      entry.reject(new Error(reason));
    }
    this._pending.clear();
  }

  _buildAdapter() {
    if (this.mode === "webrtc") {
      return new WebRtcAdapter({
        remoteId: this.remoteId,
        TransportClass: this.WebRtcTransportClass,
        onMessage: (raw) => this._handleIncomingRaw(raw),
        onClose: () => this._handleUnexpectedClose(),
      });
    }
    return new DirectWsAdapter({
      url: this.getWsUrl(),
      fetchImpl: this.fetchImpl,
      WebSocketClass: this.WebSocketClass,
      onMessage: (raw) => this._handleIncomingRaw(raw),
      onClose: () => this._handleUnexpectedClose(),
    });
  }

  async _exchangeJoinCode(code, adapter) {
    const cleanCode = String(code || "").trim();
    if (!cleanCode) return "";
    const resp = await exchangeAuthRequest({
      mode: this.mode,
      transport: adapter,
      mountBase: this.mountBase,
      path: "/party/join",
      headers: { "X-Telegram-Join-Code": cleanCode },
      body: { code: cleanCode },
      fetchImpl: this.fetchImpl,
    });
    if (resp.status >= 400 && resp.status < 500) {
      this.joinCode = "";
    }
    if (!resp.ok || !resp.data.token) {
      throw new Error(resp.data.error || "Party join failed (" + resp.status + ")");
    }
    // Keep joinCode until exchange succeeds, and keep guest token out of TOKEN_KEY.
    this.joinCode = "";
    this.isGuest = resp.data.role === "guest";
    return resp.data.token;
  }

  async _exchangeInitData(adapter) {
    const initData = this.getInitData();
    if (!initData) return "";
    const resp = await exchangeAuthRequest({
      mode: this.mode,
      transport: adapter,
      mountBase: this.mountBase,
      path: "/auth",
      headers: { "X-Telegram-Init-Data": initData },
      body: { init_data: initData },
      fetchImpl: this.fetchImpl,
    });
    if (!resp.ok || !resp.data.token) {
      throw new Error(resp.data.error || "Telegram auth failed (" + resp.status + ")");
    }
    this.isGuest = false;
    this.startedWithJoinCode = false;
    this.storage.setSecret(this.tokenKey, resp.data.token);
    return resp.data.token;
  }

  async _ensureToken(adapter) {
    if (this.joinCode) {
      return await this._exchangeJoinCode(this.joinCode, adapter);
    }
    const stored = (await this.storage.getSecret(this.tokenKey)).trim();
    if (stored) {
      return stored;
    }
    if (this.getInitData()) {
      return await this._exchangeInitData(adapter);
    }
    return "";
  }

  async _connectInternal() {
    if (this.mode === "webrtc") {
      if (!this.remoteId) {
        this.remoteId = (await this.storage.getSecret(this.remoteIdKey)).trim();
      } else {
        this.storage.setSecret(this.remoteIdKey, this.remoteId);
      }
      if (!this.remoteId) {
        this._awaitingManualAuth = true;
        this.onStatus("offline");
        this.onAuthRequired(
          "Enter your Music Assistant Remote ID (Settings -> System -> Remote Access)."
        );
        return;
      }
      this.onStatus("connecting");
      const adapter = this._buildAdapter();
      this._adapter = adapter;
      try {
        await adapter.connect();
        this.connected = true;
        await this._authenticate(adapter);
      } catch (err) {
        if (this._adapter === adapter) {
          this.connected = false;
          this.authenticated = false;
          adapter.close({ silent: true });
          this._adapter = null;
          this.onStatus("offline");
          this.onToast((err && err.message) || "WebRTC connection failed", "error");
          if (!this._awaitingManualAuth) {
            this._scheduleReconnect();
          }
        }
      }
      return;
    }

    if (this.connected && this.authenticated && this.isOpen()) {
      return;
    }
    this.onStatus("connecting");
    if (!this.token) {
      try {
        this.token = await this._ensureToken(null);
      } catch (err) {
        this._awaitingManualAuth = true;
        this.onStatus("offline");
        this.onAuthRequired(err.message);
        return;
      }
    }
    if (!this.token) {
      this._awaitingManualAuth = true;
      this.onStatus("offline");
      this.onAuthRequired("Enter your Music Assistant credentials.");
      return;
    }

    const adapter = this._buildAdapter();
    this._adapter = adapter;
    try {
      await adapter.connect();
      if (this._adapter !== adapter) {
        adapter.close({ silent: true });
        return;
      }
      this.connected = true;
      await this._authenticate(adapter);
    } catch (err) {
      if (this._adapter === adapter) {
        this.connected = false;
        this.authenticated = false;
        adapter.close({ silent: true });
        this._adapter = null;
        this.onStatus("offline");
        this.onToast((err && err.message) || "WebSocket connection failed", "error");
        if (!this._awaitingManualAuth) {
          this._scheduleReconnect();
        }
      }
    }
  }

  async _authenticate(adapter) {
    if (!this.token) {
      try {
        this.token = await this._ensureToken(adapter);
      } catch (err) {
        this._closeOnAuthFailure(adapter, err.message);
        return;
      }
    }
    if (!this.token) {
      this._closeOnAuthFailure(adapter, "");
      return;
    }

    let authResult;
    try {
      authResult = await this.sendCommand("auth", { token: this.token });
    } catch (err) {
      await this._recoverOrPromptAuthFailure(adapter, err);
      return;
    }

    const authUser = authResult && authResult.user;
    const role = authUser && authUser.role;
    const hasInitData = Boolean(this.getInitData());
    if (
      !this._authRetried &&
      this.shouldUpgradeGuest({
        joinCode: this.startedWithJoinCode,
        isGuest: role === "guest",
        hasInitData: hasInitData,
      })
    ) {
      this._authRetried = true;
      this.isGuest = false;
      await this.storage.removeSecret(this.tokenKey);
      try {
        this.token = await this._exchangeInitData(adapter);
        if (this.token) {
          if (this.mode === "webrtc") {
            await this._authenticate(adapter);
          } else {
            this.disconnect({ silent: true });
            await this._connectInternal();
          }
          return;
        }
      } catch (_) {}
    }

    const isGuestUser = role === "guest";
    this.isGuest = this.isGuest || isGuestUser;
    if (!isGuestUser) {
      this.isGuest = false;
      this.startedWithJoinCode = false;
    }
    this.authenticated = true;
    this._authRetried = false;
    this._awaitingManualAuth = false;
    this._reconnectDelay = 1000;
    this._clearReconnectTimer();
    this.onStatus("online");

    await Promise.resolve(
      this.onAuthenticated({
        user: authUser,
        isGuest: this.isGuest,
      })
    );

    // Run initial hydration outside auth catch so transient state-load errors keep the valid token.
    try {
      await Promise.resolve(this.onReady());
    } catch (readyErr) {
      this.onToast((readyErr && readyErr.message) || "Failed to refresh state", "error");
    }
  }

  _closeOnAuthFailure(adapter, message) {
    this.authenticated = false;
    this.connected = false;
    this._awaitingManualAuth = true;
    this._clearReconnectTimer();
    if (this._adapter === adapter) {
      this._adapter = null;
    }
    if (adapter) {
      adapter.close({ silent: true });
    }
    this.onStatus("offline");
    this.onAuthRequired(message || "");
  }

  async _recoverOrPromptAuthFailure(adapter, err) {
    const wasGuest = this.isGuest;
    this.authenticated = false;
    this.token = "";
    this.isGuest = false;
    if (!wasGuest) {
      await this.storage.removeSecret(this.tokenKey);
    }

    if (!this._authRetried && !this.startedWithJoinCode && this.getInitData()) {
      this._authRetried = true;
      try {
        this.token = await this._exchangeInitData(adapter);
        if (this.token) {
          if (this.mode === "webrtc") {
            await this._authenticate(adapter);
          } else {
            this.disconnect({ silent: true });
            await this._connectInternal();
          }
          return;
        }
      } catch (exchangeErr) {
        this._closeOnAuthFailure(
          adapter,
          (exchangeErr && exchangeErr.message) ||
            (err && err.message) ||
            "Authentication failed."
        );
        return;
      }
    }

    this._closeOnAuthFailure(adapter, (err && err.message) || "Authentication failed.");
  }

  _handleIncomingRaw(rawData) {
    let msg;
    try {
      msg = JSON.parse(rawData);
    } catch (_) {
      return;
    }
    if (msg.message_id && this._pending.has(msg.message_id)) {
      const entry = this._pending.get(msg.message_id);
      this._pending.delete(msg.message_id);
      clearTimeout(entry.timer);
      if (msg.error_code !== undefined) {
        entry.reject(new Error(msg.details || "Command error " + msg.error_code));
      } else {
        entry.resolve(msg.result);
      }
      return;
    }
    if (msg.event) {
      this.onEvent(msg.event, msg.object_id, msg.data);
    }
  }

  _handleUnexpectedClose() {
    this.connected = false;
    this.authenticated = false;
    this._adapter = null;
    this._rejectPending("Connection closed");
    this.onStatus("offline");
    this.onDisconnected();
    if (!this._awaitingManualAuth) {
      this._scheduleReconnect();
    }
  }

  _scheduleReconnect() {
    const canReconnect =
      this.mode === "webrtc" ? Boolean(this.remoteId) : Boolean(this.token);
    if (!canReconnect || this._awaitingManualAuth) {
      return;
    }
    this._clearReconnectTimer();
    this._reconnectTimer = setTimeout(() => {
      this._reconnectTimer = null;
      this._reconnectDelay = Math.min(this._reconnectDelay * 2, 8000);
      this.connect().catch(() => {});
    }, this._reconnectDelay);
  }
}
