/* Music Assistant Telegram Mini App — Phase 2 Remote Control */
(function () {
  "use strict";

  const TOKEN_KEY = "ma_tg_token";
  const PLAYER_KEY = "ma_tg_player_id";
  const REMOTE_ID_KEY = "ma_tg_remote_id";
  const SENDSPIN_CLIENT_KEY = "ma_tg_sendspin_client_id";
  const MAX_IMAGE_CACHE = 80;

  function parseHashConfig(hashStr, searchStr, startParam) {
    const rawHash = (
      hashStr !== undefined ? hashStr : typeof location !== "undefined" ? location.hash : ""
    ).replace(/^#/, "");
    const rawSearch = (
      searchStr !== undefined ? searchStr : typeof location !== "undefined" ? location.search : ""
    ).replace(/^\?/, "");
    const hashParams = rawHash ? new URLSearchParams(rawHash) : null;
    const searchParams = rawSearch ? new URLSearchParams(rawSearch) : null;
    const rid = ((hashParams && hashParams.get("rid")) || "").trim();
    const mountRaw = ((hashParams && hashParams.get("mount")) || "").trim();
    const mount = mountRaw ? "/" + mountRaw.replace(/^\/+|\/+$/g, "") : "";
    let joinCode = (
      (hashParams && hashParams.get("join")) ||
      (searchParams && searchParams.get("join")) ||
      ""
    ).trim();
    if (!joinCode && typeof startParam === "string" && startParam.startsWith("party_")) {
      joinCode = startParam.slice("party_".length).trim();
    }
    return { rid: rid, mount: mount, joinCode: joinCode };
  }

  const tgStartParam =
    typeof window !== "undefined" &&
    window.Telegram &&
    window.Telegram.WebApp &&
    window.Telegram.WebApp.initDataUnsafe
      ? window.Telegram.WebApp.initDataUnsafe.start_param || ""
      : "";
  const hashConfig = parseHashConfig(undefined, undefined, tgStartParam);
  const currentHost = typeof location !== "undefined" ? location.hostname : "";
  const currentPath = typeof location !== "undefined" ? location.pathname : "/telegram/app";
  const isHostedStatic = currentHost.endsWith(".github.io");
  const mountBase =
    hashConfig.rid || isHostedStatic
      ? hashConfig.mount || "/telegram"
      : currentPath.replace(/\/(?:app)?\/?$/, "") || "/telegram";

  const state = {
    tg: null,
    token: "",
    remoteId: hashConfig.rid,
    joinCode: hashConfig.joinCode,
    isGuest: false,
    transportMode: hashConfig.rid || isHostedStatic ? "webrtc" : "direct",
    transport: null,
    ws: null,
    connected: false,
    authenticated: false,
    msgSeq: 0,
    pending: new Map(),
    imageCache: new Map(),
    reconnectDelay: 1000,
    reconnectTimer: null,
    players: [],
    queues: new Map(),
    queueItems: [],
    selectedPlayerId: "",
    searchFilter: "all",
    searchTimer: null,
    draggingSeek: false,
    draggingVol: false,
    elapsedTimer: null,
    toastTimer: null,
    authRetried: false,
    currentTab: "viewPlayer",
    playbackBusy: false,
    inForeground: true,
    sendspinEnabled: true,
    sendspinPlayer: null,
    sendspinClientId: "",
  };

  const el = {};

  function cacheElements() {
    [
      "playerPickerBtn",
      "connDot",
      "activePlayerName",
      "activePlayerState",
      "guestBadge",
      "btnListenHere",
      "sendspinBanner",
      "sendspinStatusText",
      "artImg",
      "artFallback",
      "trackTitle",
      "trackSubtitle",
      "seekSlider",
      "timeElapsed",
      "timeDuration",
      "btnShuffle",
      "btnPrev",
      "btnPlayPause",
      "iconPlay",
      "iconPause",
      "iconSpinner",
      "btnNext",
      "btnRepeat",
      "repeatBadge",
      "btnMute",
      "iconVol",
      "iconMuted",
      "volSlider",
      "volLabel",
      "queueHeader",
      "btnClearQueue",
      "queueList",
      "searchInput",
      "searchChips",
      "searchHeader",
      "searchList",
      "miniPlayer",
      "miniThumbWrap",
      "miniTitle",
      "miniSub",
      "miniPlayPause",
      "miniIconPlay",
      "miniIconPause",
      "miniSpinner",
      "playerSheet",
      "playerList",
      "closePlayerSheet",
      "authOverlay",
      "loginForm",
      "directCredsSection",
      "remoteAuthSection",
      "loginUser",
      "loginPass",
      "remoteIdInput",
      "remoteTokenInput",
      "joinCodeInput",
      "authMessage",
      "toast",
    ].forEach(function (id) {
      el[id] = document.getElementById(id);
    });
  }

  function setVisible(node, visible) {
    if (!node) return;
    if (visible) {
      node.removeAttribute("hidden");
    } else {
      node.setAttribute("hidden", "");
    }
  }

  function getEffectivePlaybackState(queue, player) {
    if (player && player.playback_state && player.playback_state !== "unknown") {
      return player.playback_state;
    }
    if (queue && queue.state && queue.state !== "unknown") {
      return queue.state;
    }
    return "idle";
  }

  function haptic(style) {
    const hf = state.tg && state.tg.HapticFeedback;
    if (hf && typeof hf.impactOccurred === "function") {
      try {
        hf.impactOccurred(style || "light");
      } catch (_) {}
    }
  }

  function hapticNotification(type) {
    const hf = state.tg && state.tg.HapticFeedback;
    if (hf && typeof hf.notificationOccurred === "function") {
      try {
        hf.notificationOccurred(type || "success");
      } catch (_) {}
    }
  }

  function showToast(msg, variant) {
    if (!el.toast) return;
    el.toast.textContent = msg;
    el.toast.classList.remove("success", "error");
    if (variant === "success" || variant === "error") {
      el.toast.classList.add(variant);
    }
    el.toast.hidden = false;
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(function () {
      el.toast.hidden = true;
    }, 2400);
  }

  function switchTab(targetTab) {
    state.currentTab = targetTab;
    document.querySelectorAll(".tab-btn").forEach(function (b) {
      b.classList.toggle("active", b.dataset.tab === targetTab);
    });
    document.querySelectorAll(".view").forEach(function (v) {
      v.classList.toggle("active", v.id === targetTab);
    });
    renderMiniPlayer();
  }

  function setPlayBusy(busy, label) {
    state.playbackBusy = Boolean(busy);
    if (el.btnPlayPause) {
      el.btnPlayPause.classList.toggle("is-busy", state.playbackBusy);
    }
    if (el.miniPlayPause) {
      el.miniPlayPause.classList.toggle("is-busy", state.playbackBusy);
    }
    if (state.playbackBusy) {
      setVisible(el.iconPlay, false);
      setVisible(el.iconPause, false);
      setVisible(el.iconSpinner, true);
      setVisible(el.miniIconPlay, false);
      setVisible(el.miniIconPause, false);
      setVisible(el.miniSpinner, true);
      if (label && el.activePlayerState) {
        el.activePlayerState.textContent = label;
        el.activePlayerState.classList.remove("is-playing");
        el.activePlayerState.classList.add("is-loading");
      }
    } else {
      setVisible(el.iconSpinner, false);
      setVisible(el.miniSpinner, false);
      renderPlayerBar();
      renderNowPlaying();
    }
  }

  function runBusyControl(buttonEl, fn) {
    if (buttonEl && buttonEl.classList.contains("is-busy")) {
      return Promise.resolve();
    }
    if (buttonEl) {
      buttonEl.classList.add("is-busy");
    }
    return Promise.resolve()
      .then(fn)
      .finally(function () {
        if (buttonEl) {
          buttonEl.classList.remove("is-busy");
        }
      });
  }

  function setConnStatus(status) {
    el.connDot.classList.remove("online", "offline");
    const modeLabel = state.transportMode === "webrtc" ? "WebRTC" : "Direct";
    if (status === "online") {
      el.connDot.classList.add("online");
      el.connDot.title = "Connected (" + modeLabel + ")";
    } else if (status === "offline") {
      el.connDot.classList.add("offline");
      el.connDot.title = "Disconnected (" + modeLabel + ")";
    } else {
      el.connDot.title = "Connecting (" + modeLabel + ")";
    }
  }

  function storageGet(key) {
    return new Promise(function (resolve) {
      const sec = state.tg && state.tg.SecureStorage;
      if (sec && typeof sec.getItem === "function") {
        let settled = false;
        const timer = setTimeout(function () {
          if (!settled) {
            settled = true;
            resolve(window.localStorage.getItem(key) || "");
          }
        }, 1200);
        try {
          sec.getItem(key, function (err, value) {
            if (settled) return;
            settled = true;
            clearTimeout(timer);
            if (!err && typeof value === "string" && value) {
              resolve(value);
            } else {
              resolve(window.localStorage.getItem(key) || "");
            }
          });
          return;
        } catch (_) {
          clearTimeout(timer);
        }
      }
      resolve(window.localStorage.getItem(key) || "");
    });
  }

  function storageSet(key, val) {
    try {
      window.localStorage.setItem(key, val);
    } catch (_) {}
    const sec = state.tg && state.tg.SecureStorage;
    if (sec && typeof sec.setItem === "function") {
      try {
        sec.setItem(key, val, function () {});
      } catch (_) {}
    }
  }

  function storageRemove(key) {
    try {
      window.localStorage.removeItem(key);
    } catch (_) {}
    const sec = state.tg && state.tg.SecureStorage;
    if (sec && typeof sec.removeItem === "function") {
      try {
        sec.removeItem(key, function () {});
      } catch (_) {}
    }
  }

  function deviceGet(key) {
    return new Promise(function (resolve) {
      const dev = state.tg && state.tg.DeviceStorage;
      if (dev && typeof dev.getItem === "function") {
        let settled = false;
        const timer = setTimeout(function () {
          if (!settled) {
            settled = true;
            resolve(window.localStorage.getItem(key) || "");
          }
        }, 800);
        try {
          dev.getItem(key, function (err, value) {
            if (settled) return;
            settled = true;
            clearTimeout(timer);
            resolve(!err && typeof value === "string" && value ? value : window.localStorage.getItem(key) || "");
          });
          return;
        } catch (_) {
          clearTimeout(timer);
        }
      }
      resolve(window.localStorage.getItem(key) || "");
    });
  }

  function deviceSet(key, val) {
    try {
      window.localStorage.setItem(key, val);
    } catch (_) {}
    const dev = state.tg && state.tg.DeviceStorage;
    if (dev && typeof dev.setItem === "function") {
      try {
        dev.setItem(key, val, function () {});
      } catch (_) {}
    }
  }

  async function getOrCreateSendspinClientId() {
    if (state.sendspinClientId) return state.sendspinClientId;
    let cid = (await deviceGet(SENDSPIN_CLIENT_KEY)).trim();
    if (!cid) {
      const rand = Math.floor(Math.random() * 0xffffffff)
        .toString(16)
        .padStart(8, "0");
      cid = "ma-tg-" + rand;
      deviceSet(SENDSPIN_CLIENT_KEY, cid);
    }
    state.sendspinClientId = cid;
    return cid;
  }

  function updateSendspinUI(status) {
    const active = status && status !== "idle";
    if (el.btnListenHere) {
      el.btnListenHere.classList.toggle("active", Boolean(active));
    }
    if (el.sendspinBanner) {
      setVisible(el.sendspinBanner, Boolean(active));
    }
    if (el.sendspinStatusText && active) {
      const labels = {
        connecting: "Connecting in-app audio...",
        connected: "Listening here · foreground only (ready)",
        streaming: "Listening here · foreground audio playing",
        paused: "Audio paused while Telegram is in background",
      };
      el.sendspinStatusText.textContent = labels[status] || "Listening here · foreground only";
    }
  }

  async function detectSendspinAvailability() {
    if (typeof document !== "undefined") {
      const meta = document.querySelector('meta[name="ma-sendspin-enabled"]');
      if (meta && meta.content === "false") {
        state.sendspinEnabled = false;
      }
    }
    if (state.transportMode === "webrtc" && state.transport && typeof state.transport.proxyFetch === "function") {
      try {
        const resp = await state.transport.proxyFetch("GET", mountBase + "/health", {});
        if (resp && resp.ok) {
          const info = resp.json();
          if (typeof info.sendspin_enabled === "boolean") {
            state.sendspinEnabled = info.sendspin_enabled;
          }
        }
      } catch (_) {}
    }
    if (el.btnListenHere) {
      setVisible(el.btnListenHere, Boolean(state.sendspinEnabled));
    }
  }

  async function toggleSendspinPlayback() {
    if (!state.sendspinEnabled) {
      showToast("In-app Sendspin audio is disabled in settings.");
      return;
    }
    if (!state.authenticated) {
      showToast("Connect to Music Assistant first.", "error");
      return;
    }
    if (state.sendspinPlayer && state.sendspinPlayer.active) {
      state.sendspinPlayer.stop();
      showToast("Stopped in-app audio");
      return;
    }
    if (typeof window.MaSendspinPlayer !== "function") {
      showToast("Sendspin audio module unavailable.", "error");
      return;
    }
    const clientId = await getOrCreateSendspinClientId();
    if (!state.sendspinPlayer) {
      state.sendspinPlayer = new window.MaSendspinPlayer({
        clientId: clientId,
        name: "Telegram Mini App",
        onStatusChange: updateSendspinUI,
        onResumeNeeded: function () {
          showToast("Tap Listen Here to resume audio");
        },
      });
    }
    state.sendspinPlayer.unlockAudioContext();
    try {
      if (state.transportMode === "webrtc") {
        await state.sendspinPlayer.start({ mode: "webrtc", transport: state.transport });
      } else {
        const wsProto = location.protocol === "https:" ? "wss://" : "ws://";
        await state.sendspinPlayer.start({
          mode: "direct",
          wsUrl: wsProto + location.host + "/sendspin",
          token: state.token,
        });
      }
      state.selectedPlayerId = clientId;
      storageSet(PLAYER_KEY, clientId);
      showToast("In-app audio active (foreground only)", "success");
    } catch (err) {
      showToast((err && err.message) || "Failed to start in-app audio", "error");
    }
  }

  function formatTime(seconds) {
    if (!Number.isFinite(seconds) || seconds < 0) return "0:00";
    const total = Math.floor(seconds);
    const hrs = Math.floor(total / 3600);
    const mins = Math.floor((total % 3600) / 60);
    const secs = total % 60;
    const pad = secs < 10 ? "0" + secs : String(secs);
    if (hrs > 0) {
      const mPad = mins < 10 ? "0" + mins : String(mins);
      return hrs + ":" + mPad + ":" + pad;
    }
    return mins + ":" + pad;
  }

  function resolveImageUrl(item, size) {
    if (!item) return "";
    const candidates = [
      item.image,
      item.media_item && item.media_item.image,
      item.metadata && Array.isArray(item.metadata.images) ? item.metadata.images[0] : null,
      item.media_item &&
      item.media_item.metadata &&
      Array.isArray(item.media_item.metadata.images)
        ? item.media_item.metadata.images[0]
        : null,
    ];
    for (const img of candidates) {
      if (!img) continue;
      if (typeof img === "string") return img;
      if (img.proxy_id) {
        return "/imageproxy/" + encodeURIComponent(img.proxy_id) + "?size=" + size + "&fmt=webp";
      }
      if (img.remotely_accessible && typeof img.path === "string" && img.path.startsWith("http")) {
        return img.path;
      }
    }
    if (item.current_media && typeof item.current_media.image_url === "string") {
      return item.current_media.image_url;
    }
    return "";
  }

  function setImageSource(imgEl, url, onReady, onEmpty) {
    if (!url) {
      imgEl.dataset.pendingUrl = "";
      if (typeof onEmpty === "function") onEmpty();
      return;
    }
    imgEl.dataset.pendingUrl = url;
    if (state.transportMode !== "webrtc" || !url.startsWith("/")) {
      imgEl.src = url;
      if (typeof onReady === "function") onReady();
      return;
    }
    const cached = state.imageCache.get(url);
    if (cached) {
      imgEl.src = cached;
      if (typeof onReady === "function") onReady();
      return;
    }
    if (!state.transport || !state.authenticated || typeof state.transport.proxyFetch !== "function") {
      if (typeof onEmpty === "function") onEmpty();
      return;
    }
    state.transport
      .proxyFetch("GET", url, { Accept: "image/webp,image/*,*/*" })
      .then(function (resp) {
        if (!resp.ok) throw new Error("Image HTTP " + resp.status);
        const blobUrl = URL.createObjectURL(resp.blob());
        if (state.imageCache.size >= MAX_IMAGE_CACHE) {
          const oldestKey = state.imageCache.keys().next().value;
          const oldestUrl = state.imageCache.get(oldestKey);
          state.imageCache.delete(oldestKey);
          if (oldestUrl) URL.revokeObjectURL(oldestUrl);
        }
        state.imageCache.set(url, blobUrl);
        if (imgEl.dataset.pendingUrl === url) {
          imgEl.src = blobUrl;
          if (typeof onReady === "function") onReady();
        }
      })
      .catch(function () {
        if (imgEl.dataset.pendingUrl === url && typeof onEmpty === "function") {
          onEmpty();
        }
      });
  }

  function formatArtists(mediaItem) {
    if (!mediaItem) return "";
    if (Array.isArray(mediaItem.artists) && mediaItem.artists.length > 0) {
      return mediaItem.artists
        .map(function (a) {
          return a && a.name ? a.name : "";
        })
        .filter(Boolean)
        .join(", ");
    }
    if (mediaItem.artist_str) return mediaItem.artist_str;
    return "";
  }

  function isTransportOpen() {
    if (state.transportMode === "webrtc") {
      return Boolean(
        state.transport &&
        state.transport.apiChannel &&
        state.transport.apiChannel.readyState === "open"
      );
    }
    return Boolean(state.ws && state.ws.readyState === WebSocket.OPEN);
  }

  function sendCommand(command, args) {
    if (!isTransportOpen()) {
      return Promise.reject(new Error("Connection is not ready"));
    }
    const messageId = String(++state.msgSeq);
    const payload = { message_id: messageId, command: command };
    if (args !== undefined) payload.args = args;
    return new Promise(function (resolve, reject) {
      const timer = setTimeout(function () {
        state.pending.delete(messageId);
        reject(new Error("Request timed out: " + command));
      }, 15000);
      state.pending.set(messageId, { resolve: resolve, reject: reject, timer: timer });
      try {
        const serialized = JSON.stringify(payload);
        if (state.transportMode === "webrtc") {
          state.transport.send(serialized);
        } else {
          state.ws.send(serialized);
        }
      } catch (err) {
        state.pending.delete(messageId);
        clearTimeout(timer);
        reject(err);
      }
    });
  }

  async function exchangeJoinCode(code) {
    const cleanCode = String(code || "").trim();
    if (!cleanCode) return "";
    let status = 0;
    let data = {};
    if (state.transportMode === "webrtc") {
      if (!state.transport) throw new Error("WebRTC transport not connected");
      const proxyResp = await state.transport.proxyFetch("POST", mountBase + "/party/join", {
        "X-Telegram-Join-Code": cleanCode,
      });
      status = proxyResp.status;
      try {
        data = proxyResp.json();
      } catch (_) {
        data = {};
      }
    } else {
      const resp = await fetch(mountBase + "/party/join", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Telegram-Join-Code": cleanCode,
        },
        body: JSON.stringify({ code: cleanCode }),
      });
      status = resp.status;
      data = await resp.json().catch(function () {
        return {};
      });
    }
    if (status < 200 || status >= 300 || !data.token) {
      throw new Error(data.error || "Party join failed (" + status + ")");
    }
    state.isGuest = data.role === "guest";
    storageSet(TOKEN_KEY, data.token);
    return data.token;
  }

  async function exchangeInitData() {
    if (!state.tg || !state.tg.initData) return "";
    let status = 0;
    let data = {};
    if (state.transportMode === "webrtc") {
      if (!state.transport) throw new Error("WebRTC transport not connected");
      const proxyResp = await state.transport.proxyFetch("POST", mountBase + "/auth", {
        "X-Telegram-Init-Data": state.tg.initData,
      });
      status = proxyResp.status;
      try {
        data = proxyResp.json();
      } catch (_) {
        data = {};
      }
    } else {
      const resp = await fetch(mountBase + "/auth", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Telegram-Init-Data": state.tg.initData,
        },
        body: JSON.stringify({ init_data: state.tg.initData }),
      });
      status = resp.status;
      data = await resp.json().catch(function () {
        return {};
      });
    }
    if (status < 200 || status >= 300 || !data.token) {
      throw new Error(data.error || "Telegram auth failed (" + status + ")");
    }
    storageSet(TOKEN_KEY, data.token);
    return data.token;
  }

  async function ensureToken() {
    if (state.joinCode) {
      const code = state.joinCode;
      state.joinCode = "";
      return await exchangeJoinCode(code);
    }
    const token = await storageGet(TOKEN_KEY);
    if (token) return token;
    if (state.tg && state.tg.initData) {
      return await exchangeInitData();
    }
    return "";
  }

  function showAuthOverlay(message) {
    const isWebRtc = state.transportMode === "webrtc";
    if (el.directCredsSection) el.directCredsSection.hidden = isWebRtc;
    if (el.remoteAuthSection) el.remoteAuthSection.hidden = !isWebRtc;
    if (isWebRtc && el.remoteIdInput && state.remoteId && !el.remoteIdInput.value) {
      el.remoteIdInput.value = state.remoteId;
    }
    el.authMessage.textContent =
      message ||
      (isWebRtc
        ? "Enter your Music Assistant Remote ID (and access token outside Telegram)."
        : "Sign in with your Music Assistant credentials.");
    el.authOverlay.hidden = false;
  }

  function hideAuthOverlay() {
    el.authOverlay.hidden = true;
  }

  function handleIncomingRawMessage(rawData) {
    let msg;
    try {
      msg = JSON.parse(rawData);
    } catch (_) {
      return;
    }
    if (msg.message_id && state.pending.has(msg.message_id)) {
      const entry = state.pending.get(msg.message_id);
      state.pending.delete(msg.message_id);
      clearTimeout(entry.timer);
      if (msg.error_code !== undefined) {
        entry.reject(new Error(msg.details || "Command error " + msg.error_code));
      } else {
        entry.resolve(msg.result);
      }
      return;
    }
    if (msg.event) {
      handleServerEvent(msg.event, msg.object_id, msg.data);
    }
  }

  function handleTransportClosed() {
    state.connected = false;
    state.authenticated = false;
    for (const entry of state.pending.values()) {
      clearTimeout(entry.timer);
      entry.reject(new Error("Connection closed"));
    }
    state.pending.clear();
    setConnStatus("offline");
    const canReconnect =
      state.transportMode === "webrtc" ? Boolean(state.remoteId) : Boolean(state.token);
    if (canReconnect) {
      clearTimeout(state.reconnectTimer);
      state.reconnectTimer = setTimeout(function () {
        state.reconnectDelay = Math.min(state.reconnectDelay * 2, 8000);
        connectWebSocket();
      }, state.reconnectDelay);
    }
  }

  async function authenticateConnectedTransport(closeFn) {
    if (!state.token) {
      try {
        state.token = await ensureToken();
      } catch (err) {
        setConnStatus("offline");
        showAuthOverlay(err.message);
        return;
      }
    }
    if (!state.token) {
      setConnStatus("offline");
      showAuthOverlay();
      return;
    }
    try {
      const authResult = await sendCommand("auth", { token: state.token });
      state.authenticated = true;
      state.authRetried = false;
      state.reconnectDelay = 1000;
      const role = authResult && authResult.user && authResult.user.role;
      state.isGuest = state.isGuest || role === "guest";
      if (el.guestBadge) setVisible(el.guestBadge, state.isGuest);
      setConnStatus("online");
      hideAuthOverlay();
      detectSendspinAvailability();
      await refreshAllState();
    } catch (err) {
      state.authenticated = false;
      setConnStatus("offline");
      storageRemove(TOKEN_KEY);
      state.token = "";
      if (!state.authRetried && state.tg && state.tg.initData) {
        state.authRetried = true;
        if (state.transportMode === "webrtc") {
          await authenticateConnectedTransport(closeFn);
        } else {
          closeFn();
          await connectWebSocket();
        }
        return;
      }
      showAuthOverlay(err.message || "Authentication failed.");
    }
  }

  async function connectWebRTC() {
    if (!state.remoteId) {
      state.remoteId = (await storageGet(REMOTE_ID_KEY)).trim();
    } else {
      storageSet(REMOTE_ID_KEY, state.remoteId);
    }
    if (!state.remoteId) {
      setConnStatus("offline");
      showAuthOverlay("Enter your Music Assistant Remote ID (Settings -> System -> Remote Access).");
      return;
    }
    if (typeof window.MaWebRtcTransport !== "function") {
      setConnStatus("offline");
      showAuthOverlay("WebRTC transport module failed to load.");
      return;
    }
    if (state.transport) {
      try {
        state.transport.close();
      } catch (_) {}
      state.transport = null;
    }
    setConnStatus("connecting");
    const transport = new window.MaWebRtcTransport({
      remoteId: state.remoteId,
      onMessage: handleIncomingRawMessage,
      onClose: handleTransportClosed,
    });
    state.transport = transport;
    try {
      await transport.connect();
      state.connected = true;
      await authenticateConnectedTransport(function () {
        transport.close();
      });
    } catch (err) {
      state.connected = false;
      setConnStatus("offline");
      showToast((err && err.message) || "WebRTC connection failed", "error");
      handleTransportClosed();
    }
  }

  async function connectWebSocket() {
    if (state.transportMode === "webrtc") {
      await connectWebRTC();
      return;
    }
    if (state.ws && (state.ws.readyState === WebSocket.OPEN || state.ws.readyState === WebSocket.CONNECTING)) {
      return;
    }
    setConnStatus("connecting");
    if (!state.token) {
      try {
        state.token = await ensureToken();
      } catch (err) {
        setConnStatus("offline");
        showAuthOverlay(err.message);
        return;
      }
    }
    if (!state.token) {
      setConnStatus("offline");
      showAuthOverlay("Enter your Music Assistant credentials.");
      return;
    }

    const wsProto = location.protocol === "https:" ? "wss://" : "ws://";
    const ws = new WebSocket(wsProto + location.host + "/ws");
    state.ws = ws;

    ws.onopen = async function () {
      state.connected = true;
      await authenticateConnectedTransport(function () {
        ws.close();
      });
    };

    ws.onmessage = function (event) {
      handleIncomingRawMessage(event.data);
    };

    ws.onclose = function () {
      handleTransportClosed();
    };
  }

  function handleServerEvent(eventName, objectId, data) {
    if (eventName === "player_updated" || eventName === "player_added") {
      if (data && data.player_id) {
        upsertPlayer(data);
        renderPlayerBar();
        renderNowPlaying();
        renderPlayerList();
      }
    } else if (eventName === "player_removed" && objectId) {
      state.players = state.players.filter(function (p) {
        return p.player_id !== objectId;
      });
      ensureSelectedPlayer();
      renderPlayerBar();
      renderNowPlaying();
      renderPlayerList();
    } else if ((eventName === "queue_updated" || eventName === "queue_added") && data && data.queue_id) {
      state.queues.set(data.queue_id, data);
      const activeQ = getActiveQueue();
      if (activeQ && activeQ.queue_id === data.queue_id) {
        renderPlayerBar();
        renderNowPlaying();
      }
    } else if (eventName === "queue_items_updated" && data && data.queue_id) {
      state.queues.set(data.queue_id, data);
      const activeQ = getActiveQueue();
      if (activeQ && activeQ.queue_id === data.queue_id) {
        fetchQueueItems(data.queue_id);
      }
    } else if (eventName === "queue_time_updated" && objectId && typeof data === "number") {
      const q = state.queues.get(objectId);
      if (q) {
        q.elapsed_time = data;
        const activeQ = getActiveQueue();
        if (activeQ && activeQ.queue_id === objectId && !state.draggingSeek) {
          updateSeekUI(data, getTrackDuration(activeQ, getActivePlayer()));
        }
      }
    }
  }

  function upsertPlayer(player) {
    const idx = state.players.findIndex(function (p) {
      return p.player_id === player.player_id;
    });
    if (idx >= 0) {
      state.players[idx] = player;
    } else {
      state.players.push(player);
    }
  }

  function ensureSelectedPlayer() {
    const available = state.players.filter(function (p) {
      return p.available !== false && p.enabled !== false;
    });
    const pool = available.length > 0 ? available : state.players;
    if (
      state.selectedPlayerId &&
      pool.some(function (p) {
        return p.player_id === state.selectedPlayerId;
      })
    ) {
      return;
    }
    const playing = pool.find(function (p) {
      return p.playback_state === "playing";
    });
    const chosen = playing || pool[0];
    state.selectedPlayerId = chosen ? chosen.player_id : "";
  }

  function getActivePlayer() {
    return (
      state.players.find(function (p) {
        return p.player_id === state.selectedPlayerId;
      }) || null
    );
  }

  function getActiveQueue() {
    const player = getActivePlayer();
    if (!player) return null;
    if (player.active_source && state.queues.has(player.active_source)) {
      return state.queues.get(player.active_source);
    }
    return state.queues.get(player.player_id) || null;
  }

  function getTrackDuration(queue, player) {
    const item = queue && queue.current_item;
    const media = (item && (item.media_item || item)) || (player && player.current_media);
    return Number((item && item.duration) || (media && media.duration) || 0);
  }

  async function refreshAllState() {
    const savedPlayer = await storageGet(PLAYER_KEY);
    if (savedPlayer && !state.selectedPlayerId) {
      state.selectedPlayerId = savedPlayer;
    }
    const [players, queues] = await Promise.all([
      sendCommand("players/all"),
      sendCommand("player_queues/all"),
    ]);
    state.players = Array.isArray(players) ? players : [];
    state.queues.clear();
    if (Array.isArray(queues)) {
      queues.forEach(function (q) {
        if (q && q.queue_id) state.queues.set(q.queue_id, q);
      });
    }
    ensureSelectedPlayer();
    renderPlayerBar();
    renderNowPlaying();
    renderPlayerList();

    const activeQ = getActiveQueue();
    if (activeQ) {
      await fetchQueueItems(activeQ.queue_id);
    } else {
      state.queueItems = [];
      renderQueue();
    }

    if (!el.searchInput.value.trim()) {
      await loadRecentlyPlayed();
    }
  }

  async function fetchQueueItems(queueId) {
    try {
      const items = await sendCommand("player_queues/items", {
        queue_id: queueId,
        limit: 100,
        offset: 0,
      });
      state.queueItems = Array.isArray(items) ? items : [];
      renderQueue();
    } catch (_) {}
  }

  async function loadRecentlyPlayed() {
    try {
      const items = await sendCommand("music/recently_played_items", { limit: 20 });
      el.searchHeader.textContent = "Recently Played";
      renderMediaList(el.searchList, Array.isArray(items) ? items : []);
    } catch (_) {}
  }

  async function runSearch(query) {
    const trimmed = query.trim();
    if (!trimmed) {
      await loadRecentlyPlayed();
      return;
    }
    el.searchHeader.textContent = "Searching...";
    const mediaTypes =
      state.searchFilter === "all"
        ? ["track", "album", "artist", "playlist"]
        : [state.searchFilter];
    try {
      const res = await sendCommand("music/search", {
        search_query: trimmed,
        media_types: mediaTypes,
        limit: 15,
      });
      const combined = [];
      if (res) {
        ["tracks", "albums", "artists", "playlists"].forEach(function (bucket) {
          if (Array.isArray(res[bucket])) {
            res[bucket].forEach(function (item) {
              combined.push(item);
            });
          }
        });
      }
      el.searchHeader.textContent = "Results (" + combined.length + ")";
      renderMediaList(el.searchList, combined);
    } catch (err) {
      showToast(err.message || "Search failed", "error");
    }
  }

  function renderPlayerBar() {
    const player = getActivePlayer();
    el.activePlayerState.classList.remove("is-playing", "is-loading");
    if (!player) {
      el.activePlayerName.textContent = "No players found";
      el.activePlayerState.textContent = state.authenticated ? "Ready" : "Connecting";
      return;
    }
    el.activePlayerName.textContent = player.display_name || player.name || player.player_id;
    if (state.playbackBusy) {
      el.activePlayerState.textContent = "Starting...";
      el.activePlayerState.classList.add("is-loading");
      return;
    }
    const playbackState = getEffectivePlaybackState(getActiveQueue(), player);
    el.activePlayerState.textContent = playbackState;
    if (playbackState === "playing") {
      el.activePlayerState.classList.add("is-playing");
    }
  }

  function renderMiniPlayer() {
    if (!el.miniPlayer) return;
    const player = getActivePlayer();
    const queue = getActiveQueue();
    const item = queue && queue.current_item;
    const media = (item && (item.media_item || item)) || (player && player.current_media);

    if (state.currentTab === "viewPlayer" || !media) {
      el.miniPlayer.hidden = true;
      document.body.classList.remove("has-mini-player");
      return;
    }

    const title = media.name || media.title || "Nothing playing";
    const artist = formatArtists(media) || media.artist || "";
    const playbackState = getEffectivePlaybackState(queue, player);
    const isPlaying = playbackState === "playing";

    el.miniTitle.textContent = title;
    el.miniSub.textContent = artist || playbackState;

    const artUrl = resolveImageUrl(item || media || player, 160);
    el.miniThumbWrap.textContent = "";
    if (artUrl) {
      const img = document.createElement("img");
      img.alt = "";
      setImageSource(
        img,
        artUrl,
        function () {
          el.miniThumbWrap.textContent = "";
          el.miniThumbWrap.appendChild(img);
        },
        function () {
          el.miniThumbWrap.textContent = "♪";
        }
      );
      if (img.src) {
        el.miniThumbWrap.appendChild(img);
      } else {
        el.miniThumbWrap.textContent = "♪";
      }
    } else {
      el.miniThumbWrap.textContent = "♪";
    }

    if (state.playbackBusy) {
      setVisible(el.miniIconPlay, false);
      setVisible(el.miniIconPause, false);
      setVisible(el.miniSpinner, true);
    } else {
      setVisible(el.miniSpinner, false);
      setVisible(el.miniIconPlay, !isPlaying);
      setVisible(el.miniIconPause, isPlaying);
    }
    if (el.miniPlayPause) {
      el.miniPlayPause.setAttribute("aria-label", isPlaying ? "Pause" : "Play");
      el.miniPlayPause.classList.toggle("is-playing", isPlaying);
    }

    el.miniPlayer.hidden = false;
    document.body.classList.add("has-mini-player");
  }

  function renderNowPlaying() {
    const player = getActivePlayer();
    const queue = getActiveQueue();
    const item = queue && queue.current_item;
    const media = (item && (item.media_item || item)) || (player && player.current_media);

    const title = (media && (media.name || media.title)) || "Nothing playing";
    const artist = formatArtists(media) || (media && media.artist) || "";
    const album = (media && media.album && (media.album.name || media.album)) || "";
    const subtitle = [artist, typeof album === "string" ? album : ""].filter(Boolean).join(" — ");

    el.trackTitle.textContent = title;
    el.trackSubtitle.textContent = subtitle || (player ? "Select a track from Search" : "No active player");

    const artUrl = resolveImageUrl(item || media || player, 512);
    setImageSource(
      el.artImg,
      artUrl,
      function () {
        el.artImg.hidden = false;
        el.artFallback.hidden = true;
      },
      function () {
        el.artImg.hidden = true;
        el.artFallback.hidden = false;
      }
    );

    const playbackState = getEffectivePlaybackState(queue, player);
    const isPlaying = playbackState === "playing";
    if (state.playbackBusy) {
      setVisible(el.iconPlay, false);
      setVisible(el.iconPause, false);
      setVisible(el.iconSpinner, true);
    } else {
      setVisible(el.iconSpinner, false);
      setVisible(el.iconPlay, !isPlaying);
      setVisible(el.iconPause, isPlaying);
    }
    if (el.btnPlayPause) {
      el.btnPlayPause.setAttribute("aria-label", isPlaying ? "Pause" : "Play");
      el.btnPlayPause.classList.toggle("is-playing", isPlaying);
    }

    renderMiniPlayer();

    const elapsed = Number((queue && queue.elapsed_time) || (player && player.elapsed_time) || 0);
    const duration = getTrackDuration(queue, player);
    if (!state.draggingSeek) {
      updateSeekUI(elapsed, duration);
    }

    const shuffleOn = Boolean(queue && queue.shuffle_enabled);
    el.btnShuffle.classList.toggle("active", shuffleOn);

    const repeatMode = (queue && queue.repeat_mode) || "off";
    el.btnRepeat.classList.toggle("active", repeatMode !== "off");
    el.repeatBadge.hidden = repeatMode !== "one";

    const vol = player && typeof player.volume_level === "number" ? Math.round(player.volume_level) : 0;
    const muted = Boolean(player && player.volume_muted);
    if (!state.draggingVol) {
      el.volSlider.value = String(vol);
      el.volLabel.textContent = vol + "%";
    }
    setVisible(el.iconVol, !muted);
    setVisible(el.iconMuted, muted);
  }

  function updateSeekUI(elapsed, duration) {
    el.timeElapsed.textContent = formatTime(elapsed);
    el.timeDuration.textContent = formatTime(duration);
    if (duration > 0) {
      el.seekSlider.max = String(Math.floor(duration));
      el.seekSlider.value = String(Math.min(Math.floor(elapsed), Math.floor(duration)));
      el.seekSlider.disabled = false;
    } else {
      el.seekSlider.max = "100";
      el.seekSlider.value = "0";
      el.seekSlider.disabled = true;
    }
  }

  function buildThumb(url, fallbackSymbol) {
    if (url) {
      const img = document.createElement("img");
      img.className = "row-thumb";
      img.alt = "";
      img.loading = "lazy";
      setImageSource(img, url);
      return img;
    }
    const box = document.createElement("div");
    box.className = "row-thumb";
    box.textContent = fallbackSymbol || "♪";
    return box;
  }

  function renderQueue() {
    const queue = getActiveQueue();
    const items = state.queueItems || [];
    el.queueHeader.textContent = "Queue (" + items.length + ")";
    el.queueList.textContent = "";

    if (!items.length) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = "Queue is empty.";
      el.queueList.appendChild(empty);
      return;
    }

    const currentIndex = queue ? queue.current_index : -1;
    items.forEach(function (qItem, idx) {
      const media = qItem.media_item || qItem;
      const row = document.createElement("div");
      row.className = "list-row" + (idx === currentIndex ? " active" : "");

      row.appendChild(buildThumb(resolveImageUrl(qItem, 160), "♪"));

      const meta = document.createElement("div");
      meta.className = "row-meta";
      const title = document.createElement("div");
      title.className = "row-title";
      title.textContent = media.name || qItem.name || "Unknown track";
      const sub = document.createElement("div");
      sub.className = "row-sub";
      const artistStr = formatArtists(media);
      const durStr = qItem.duration ? formatTime(qItem.duration) : "";
      sub.textContent = [artistStr, durStr].filter(Boolean).join(" · ") || "Queue item";
      meta.appendChild(title);
      meta.appendChild(sub);
      row.appendChild(meta);

      row.addEventListener("click", function () {
        if (!queue || row.classList.contains("is-busy")) return;
        const itemTitle = media.name || qItem.name || "track";
        haptic("light");
        row.classList.add("is-busy");
        showToast("Starting: " + itemTitle);
        setPlayBusy(true, "Starting...");
        sendCommand("player_queues/play_index", {
          queue_id: queue.queue_id,
          index: qItem.queue_item_id || idx,
        })
          .then(function () {
            hapticNotification("success");
            showToast("Playing: " + itemTitle, "success");
            switchTab("viewPlayer");
          })
          .catch(function (err) {
            hapticNotification("error");
            showToast(err.message || "Failed to start track", "error");
          })
          .finally(function () {
            row.classList.remove("is-busy");
            setPlayBusy(false);
          });
      });

      el.queueList.appendChild(row);
    });
  }

  function renderMediaList(container, items) {
    container.textContent = "";
    if (!items.length) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = "No items found.";
      container.appendChild(empty);
      return;
    }

    items.forEach(function (item) {
      const row = document.createElement("div");
      row.className = "list-row";
      row.appendChild(buildThumb(resolveImageUrl(item, 160), "♫"));

      const meta = document.createElement("div");
      meta.className = "row-meta";
      const title = document.createElement("div");
      title.className = "row-title";
      title.textContent = item.name || "Untitled";
      const sub = document.createElement("div");
      sub.className = "row-sub";
      const artistStr = formatArtists(item);
      const typeLabel = item.media_type ? String(item.media_type) : "";
      sub.textContent = [typeLabel, artistStr].filter(Boolean).join(" · ");
      meta.appendChild(title);
      meta.appendChild(sub);
      row.appendChild(meta);

      const addBtn = document.createElement("button");
      addBtn.type = "button";
      addBtn.className = "row-action";
      addBtn.textContent = "+";
      addBtn.title = "Add to queue";
      addBtn.addEventListener("click", function (ev) {
        ev.stopPropagation();
        playOrEnqueue(item, "add", row, addBtn);
      });
      row.appendChild(addBtn);

      row.addEventListener("click", function () {
        playOrEnqueue(item, "play", row, null);
      });

      container.appendChild(row);
    });
  }

  function playOrEnqueue(item, option, rowEl, actionBtn) {
    if ((rowEl && rowEl.classList.contains("is-busy")) || (actionBtn && actionBtn.classList.contains("is-busy"))) {
      return;
    }
    const queue = getActiveQueue();
    const player = getActivePlayer();
    const targetId = (queue && queue.queue_id) || (player && player.player_id);
    if (!targetId) {
      showToast("Select a player first.", "error");
      return;
    }
    const mediaRef = item.uri || item;
    const itemTitle = item.name || "track";
    haptic("medium");

    if (rowEl) rowEl.classList.add("is-busy");
    let prevActionText = "+";
    if (actionBtn) {
      prevActionText = actionBtn.textContent;
      actionBtn.classList.add("is-busy");
      actionBtn.textContent = "";
      const sp = document.createElement("span");
      sp.className = "spinner small";
      actionBtn.appendChild(sp);
    }

    if (option === "play") {
      setPlayBusy(true, "Starting...");
      showToast("Starting: " + itemTitle);
    } else {
      showToast("Adding to queue...");
    }

    sendCommand("player_queues/play_media", {
      queue_id: targetId,
      media: mediaRef,
      option: option,
    })
      .then(function () {
        hapticNotification("success");
        showToast(option === "add" ? "Added to queue" : "Playing: " + itemTitle, "success");
        if (option === "play") {
          switchTab("viewPlayer");
        }
      })
      .catch(function (err) {
        hapticNotification("error");
        showToast(err.message || "Playback failed", "error");
      })
      .finally(function () {
        if (rowEl) rowEl.classList.remove("is-busy");
        if (actionBtn) {
          actionBtn.classList.remove("is-busy");
          actionBtn.textContent = prevActionText;
        }
        if (option === "play") {
          setPlayBusy(false);
        }
      });
  }

  function renderPlayerList() {
    el.playerList.textContent = "";
    const sorted = state.players.slice().sort(function (a, b) {
      const an = (a.display_name || a.name || "").toLowerCase();
      const bn = (b.display_name || b.name || "").toLowerCase();
      return an.localeCompare(bn);
    });

    if (!sorted.length) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = "No players registered.";
      el.playerList.appendChild(empty);
      return;
    }

    sorted.forEach(function (p) {
      const row = document.createElement("div");
      row.className = "list-row" + (p.player_id === state.selectedPlayerId ? " active" : "");
      row.appendChild(buildThumb("", "🔊"));

      const meta = document.createElement("div");
      meta.className = "row-meta";
      const title = document.createElement("div");
      title.className = "row-title";
      title.textContent = p.display_name || p.name || p.player_id;
      const sub = document.createElement("div");
      sub.className = "row-sub";
      const vol = typeof p.volume_level === "number" ? Math.round(p.volume_level) + "%" : "";
      const avail = p.available === false ? "offline" : p.playback_state || "idle";
      sub.textContent = [avail, vol].filter(Boolean).join(" · ");
      meta.appendChild(title);
      meta.appendChild(sub);
      row.appendChild(meta);

      row.addEventListener("click", function () {
        haptic("light");
        state.selectedPlayerId = p.player_id;
        storageSet(PLAYER_KEY, p.player_id);
        el.playerSheet.hidden = true;
        renderPlayerBar();
        renderNowPlaying();
        renderPlayerList();
        const activeQ = getActiveQueue();
        if (activeQ) {
          fetchQueueItems(activeQ.queue_id);
        } else {
          state.queueItems = [];
          renderQueue();
        }
      });

      el.playerList.appendChild(row);
    });
  }

  function bindUIEvents() {
    document.querySelectorAll(".tab-btn").forEach(function (btn) {
      btn.addEventListener("click", function () {
        haptic("light");
        switchTab(btn.dataset.tab);
      });
    });

    if (el.miniPlayer) {
      el.miniPlayer.addEventListener("click", function () {
        haptic("light");
        switchTab("viewPlayer");
      });
      el.miniPlayer.addEventListener("keydown", function (ev) {
        if (ev.key === "Enter" || ev.key === " ") {
          ev.preventDefault();
          haptic("light");
          switchTab("viewPlayer");
        }
      });
    }

    function triggerPlayPause() {
      const player = getActivePlayer();
      if (!player || state.playbackBusy) return;
      haptic("medium");
      setPlayBusy(true, "Sending...");
      sendCommand("players/cmd/play_pause", { player_id: player.player_id })
        .catch(function (err) {
          hapticNotification("error");
          showToast(err.message || "Command failed", "error");
        })
        .finally(function () {
          setPlayBusy(false);
        });
    }

    if (el.miniPlayPause) {
      el.miniPlayPause.addEventListener("click", function (ev) {
        ev.stopPropagation();
        triggerPlayPause();
      });
    }

    el.playerPickerBtn.addEventListener("click", function () {
      haptic("light");
      renderPlayerList();
      el.playerSheet.hidden = false;
    });

    if (el.btnListenHere) {
      el.btnListenHere.addEventListener("click", function () {
        haptic("medium");
        toggleSendspinPlayback();
      });
    }

    el.closePlayerSheet.addEventListener("click", function () {
      el.playerSheet.hidden = true;
    });

    el.playerSheet.addEventListener("click", function (ev) {
      if (ev.target === el.playerSheet) el.playerSheet.hidden = true;
    });

    el.btnPlayPause.addEventListener("click", triggerPlayPause);

    el.btnPrev.addEventListener("click", function () {
      const player = getActivePlayer();
      if (!player) return;
      haptic("light");
      runBusyControl(el.btnPrev, function () {
        return sendCommand("players/cmd/previous", { player_id: player.player_id })
          .then(function () {
            showToast("Previous track");
          })
          .catch(function (err) {
            hapticNotification("error");
            showToast(err.message || "Command failed", "error");
          });
      });
    });

    el.btnNext.addEventListener("click", function () {
      const player = getActivePlayer();
      if (!player) return;
      haptic("light");
      runBusyControl(el.btnNext, function () {
        return sendCommand("players/cmd/next", { player_id: player.player_id })
          .then(function () {
            showToast("Next track");
          })
          .catch(function (err) {
            hapticNotification("error");
            showToast(err.message || "Command failed", "error");
          });
      });
    });

    el.btnShuffle.addEventListener("click", function () {
      const queue = getActiveQueue();
      if (!queue) return;
      haptic("light");
      const nextVal = !queue.shuffle_enabled;
      runBusyControl(el.btnShuffle, function () {
        return sendCommand("player_queues/shuffle", {
          queue_id: queue.queue_id,
          shuffle_enabled: nextVal,
        })
          .then(function () {
            showToast(nextVal ? "Shuffle on" : "Shuffle off");
          })
          .catch(function (err) {
            hapticNotification("error");
            showToast(err.message || "Command failed", "error");
          });
      });
    });

    el.btnRepeat.addEventListener("click", function () {
      const queue = getActiveQueue();
      if (!queue) return;
      haptic("light");
      const order = ["off", "all", "one"];
      const cur = queue.repeat_mode || "off";
      const nextMode = order[(order.indexOf(cur) + 1) % order.length];
      runBusyControl(el.btnRepeat, function () {
        return sendCommand("player_queues/repeat", {
          queue_id: queue.queue_id,
          repeat_mode: nextMode,
        })
          .then(function () {
            showToast("Repeat: " + nextMode);
          })
          .catch(function (err) {
            hapticNotification("error");
            showToast(err.message || "Command failed", "error");
          });
      });
    });

    el.btnMute.addEventListener("click", function () {
      const player = getActivePlayer();
      if (!player) return;
      haptic("light");
      const nextMuted = !player.volume_muted;
      runBusyControl(el.btnMute, function () {
        return sendCommand("players/cmd/volume_mute", {
          player_id: player.player_id,
          muted: nextMuted,
        })
          .then(function () {
            showToast(nextMuted ? "Muted" : "Unmuted");
          })
          .catch(function (err) {
            hapticNotification("error");
            showToast(err.message || "Command failed", "error");
          });
      });
    });

    el.seekSlider.addEventListener("input", function () {
      state.draggingSeek = true;
      el.timeElapsed.textContent = formatTime(Number(el.seekSlider.value));
    });

    el.seekSlider.addEventListener("change", function () {
      state.draggingSeek = false;
      const queue = getActiveQueue();
      if (!queue) return;
      sendCommand("player_queues/seek", {
        queue_id: queue.queue_id,
        position: Number(el.seekSlider.value),
      }).catch(function (err) {
        showToast(err.message);
      });
    });

    el.volSlider.addEventListener("input", function () {
      state.draggingVol = true;
      el.volLabel.textContent = el.volSlider.value + "%";
    });

    el.volSlider.addEventListener("change", function () {
      state.draggingVol = false;
      const player = getActivePlayer();
      if (!player) return;
      sendCommand("players/cmd/volume_set", {
        player_id: player.player_id,
        volume_level: Number(el.volSlider.value),
      }).catch(function (err) {
        showToast(err.message);
      });
    });

    el.btnClearQueue.addEventListener("click", function () {
      const queue = getActiveQueue();
      if (!queue) return;
      haptic("medium");
      runBusyControl(el.btnClearQueue, function () {
        return sendCommand("player_queues/clear", { queue_id: queue.queue_id })
          .then(function () {
            hapticNotification("success");
            showToast("Queue cleared", "success");
          })
          .catch(function (err) {
            hapticNotification("error");
            showToast(err.message || "Failed to clear queue", "error");
          });
      });
    });

    el.searchInput.addEventListener("input", function () {
      clearTimeout(state.searchTimer);
      const q = el.searchInput.value;
      state.searchTimer = setTimeout(function () {
        runSearch(q);
      }, 300);
    });

    el.searchChips.querySelectorAll(".chip").forEach(function (chip) {
      chip.addEventListener("click", function () {
        haptic("light");
        state.searchFilter = chip.dataset.type || "all";
        el.searchChips.querySelectorAll(".chip").forEach(function (c) {
          c.classList.toggle("active", c === chip);
        });
        runSearch(el.searchInput.value);
      });
    });

    el.loginForm.addEventListener("submit", async function (ev) {
      ev.preventDefault();
      const enteredJoinCode = el.joinCodeInput ? el.joinCodeInput.value.trim() : "";
      if (enteredJoinCode) {
        state.joinCode = enteredJoinCode;
        state.token = "";
        if (state.transportMode === "webrtc") {
          const rid = el.remoteIdInput ? el.remoteIdInput.value.trim() : "";
          if (!rid && !state.remoteId) {
            el.authMessage.textContent = "Remote ID is required (e.g. MA-XXXX-XXXX).";
            return;
          }
          if (rid) {
            state.remoteId = rid;
            storageSet(REMOTE_ID_KEY, rid);
          }
        }
        hideAuthOverlay();
        await connectWebSocket();
        return;
      }
      if (state.transportMode === "webrtc") {
        const rid = el.remoteIdInput ? el.remoteIdInput.value.trim() : "";
        const manualToken = el.remoteTokenInput ? el.remoteTokenInput.value.trim() : "";
        if (!rid) {
          el.authMessage.textContent = "Remote ID is required (e.g. MA-XXXX-XXXX).";
          return;
        }
        state.remoteId = rid;
        storageSet(REMOTE_ID_KEY, rid);
        if (manualToken) {
          state.token = manualToken;
          storageSet(TOKEN_KEY, manualToken);
        }
        hideAuthOverlay();
        await connectWebSocket();
        return;
      }
      const username = el.loginUser.value.trim();
      const password = el.loginPass.value;
      if (!username || !password) {
        el.authMessage.textContent = "Username and password are required.";
        return;
      }
      el.authMessage.textContent = "Signing in...";
      try {
        const resp = await fetch("/auth/login", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            provider_id: "builtin",
            credentials: {
              username: username,
              password: password,
            },
            device_name: "Telegram Mini App",
          }),
        });
        const data = await resp.json().catch(function () {
          return {};
        });
        if (!resp.ok || !data.token) {
          throw new Error(data.error || "Invalid credentials");
        }
        state.token = data.token;
        storageSet(TOKEN_KEY, data.token);
        hideAuthOverlay();
        await connectWebSocket();
      } catch (err) {
        el.authMessage.textContent = err.message || "Sign-in failed.";
      }
    });
  }

  function startElapsedTicker() {
    clearInterval(state.elapsedTimer);
    state.elapsedTimer = setInterval(function () {
      if (!state.inForeground || state.draggingSeek || !state.authenticated) return;
      const queue = getActiveQueue();
      const player = getActivePlayer();
      const playbackState = getEffectivePlaybackState(queue, player);
      if (playbackState !== "playing") return;
      const duration = getTrackDuration(queue, player);
      if (queue && typeof queue.elapsed_time === "number") {
        queue.elapsed_time = Math.min(queue.elapsed_time + 1, duration || queue.elapsed_time + 1);
        updateSeekUI(queue.elapsed_time, duration);
      }
    }, 1000);
  }

  function handleForegroundChange(isForeground) {
    state.inForeground = Boolean(isForeground);
    if (state.sendspinPlayer) {
      state.sendspinPlayer.handleVisibilityChange(state.inForeground);
    }
    if (state.inForeground) {
      if (!state.connected) {
        connectWebSocket();
      } else if (state.authenticated) {
        refreshAllState().catch(function () {});
      }
    }
  }

  function initTelegramSDK() {
    const tg = window.Telegram && window.Telegram.WebApp;
    state.tg = tg || null;
    if (tg) {
      if (typeof tg.ready === "function") tg.ready();
      if (typeof tg.expand === "function") tg.expand();
      if (typeof tg.disableVerticalSwipes === "function") tg.disableVerticalSwipes();
      if (typeof tg.requestFullscreen === "function") {
        try {
          tg.requestFullscreen();
        } catch (_) {}
      }
      if (typeof tg.onEvent === "function") {
        tg.onEvent("activated", function () {
          handleForegroundChange(true);
        });
        tg.onEvent("deactivated", function () {
          handleForegroundChange(false);
        });
      }
    }
    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", function () {
        handleForegroundChange(document.visibilityState !== "hidden");
      });
    }
  }

  const globalTarget = typeof window !== "undefined" ? window : globalThis;
  globalTarget.MaMiniAppHelpers = {
    parseHashConfig: parseHashConfig,
  };

  if (typeof document !== "undefined") {
    document.addEventListener("DOMContentLoaded", function () {
      cacheElements();
      detectSendspinAvailability();
      initTelegramSDK();
      bindUIEvents();
      startElapsedTicker();
      connectWebSocket();
    });
  }
})();
