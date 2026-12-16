/* Music Assistant Telegram Mini App */
import { createStorageAdapter, TransportSession } from "./transport.js";
import {
  MaSendspinPlayer,
  clearMediaSession,
  resolveDeviceName,
  syncMediaSession,
} from "./sendspin.js";

const TOKEN_KEY = "ma_tg_token";
  const PLAYER_KEY = "ma_tg_player_id";
  const REMOTE_ID_KEY = "ma_tg_remote_id";
  const SENDSPIN_CLIENT_KEY = "ma_tg_sendspin_client_id";
  const SENDSPIN_NAME_KEY = "ma_tg_sendspin_device_name";
  const SENDSPIN_BG_KEY = "ma_tg_sendspin_background";
  const MAX_IMAGE_CACHE = 80;

  function parseBoolPref(raw, defaultValue = false) {
    if (typeof raw === "boolean") return raw;
    if (typeof raw !== "string") return Boolean(defaultValue);
    const clean = raw.trim().toLowerCase();
    if (clean === "1" || clean === "true") return true;
    if (clean === "0" || clean === "false") return false;
    return Boolean(defaultValue);
  }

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

  function createPartyTokenBucket(limit, refillMinutes, nowMs) {
    const now = typeof nowMs === "number" ? nowMs : Date.now();
    const numericLimit = Number(limit) || 0;
    const capped = numericLimit > 0 ? Math.floor(numericLimit) : 0;
    const refill = capped > 0 ? Math.max(0, Number(refillMinutes) || 0) : 0;
    return {
      remaining: capped,
      limit: capped,
      refillMinutes: refill,
      lastRefillMs: now,
    };
  }

  function refreshPartyTokenBucket(bucket, nowMs) {
    if (!bucket) return null;
    const now = typeof nowMs === "number" ? nowMs : Date.now();
    let remaining = bucket.remaining;
    let lastRefillMs = bucket.lastRefillMs;
    if (bucket.limit > 0 && bucket.refillMinutes > 0 && now > lastRefillMs) {
      const intervalMs = bucket.refillMinutes * 60000;
      const gained = Math.floor((now - lastRefillMs) / intervalMs);
      if (gained > 0) {
        remaining = Math.min(bucket.limit, remaining + gained);
        lastRefillMs += gained * intervalMs;
      }
    }
    return {
      remaining: remaining,
      limit: bucket.limit,
      refillMinutes: bucket.refillMinutes,
      lastRefillMs: lastRefillMs,
    };
  }

  function consumePartyToken(bucket, nowMs) {
    const updated = refreshPartyTokenBucket(bucket, nowMs);
    if (!updated) {
      return { allowed: true, bucket: null };
    }
    if (updated.remaining > 0) {
      return {
        allowed: true,
        bucket: {
          remaining: updated.remaining - 1,
          limit: updated.limit,
          refillMinutes: updated.refillMinutes,
          lastRefillMs: updated.lastRefillMs,
        },
      };
    }
    return { allowed: false, bucket: updated };
  }

  function resolvePartyUiMode(authUser) {
    const isGuest = Boolean(authUser && authUser.role === "guest");
    return {
      partyUi: isGuest,
      maPartyPlugin: Boolean(isGuest && authUser.username === "party_guest"),
    };
  }

  function shouldActivateMaPartyUi(authUser) {
    return resolvePartyUiMode(authUser).maPartyPlugin;
  }

  function shouldUpgradeGuestSessionToTelegramUser(opts) {
    return Boolean(opts && !opts.joinCode && opts.isGuest && opts.hasInitData);
  }

  function isPlayerAvailable(player) {
    return Boolean(
      player && player.player_id && player.available !== false && player.enabled !== false
    );
  }

  function sortPlayersForPicker(players, ownClientId) {
    if (!Array.isArray(players)) return [];
    return players.slice().sort(function (a, b) {
      const aAvail = isPlayerAvailable(a);
      const bAvail = isPlayerAvailable(b);
      if (aAvail !== bAvail) return aAvail ? -1 : 1;
      if (ownClientId) {
        const aOwn = a && a.player_id === ownClientId;
        const bOwn = b && b.player_id === ownClientId;
        if (aOwn !== bOwn) return aOwn ? -1 : 1;
      }
      const an = ((a && (a.display_name || a.name || a.player_id)) || "").toLowerCase();
      const bn = ((b && (b.display_name || b.name || b.player_id)) || "").toLowerCase();
      return an.localeCompare(bn);
    });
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

  const transportMode = hashConfig.rid || isHostedStatic ? "webrtc" : "direct";

  const state = {
    tg: null,
    isGuest: false,
    connected: false,
    authenticated: false,
    imageCache: new Map(),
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
    currentTab: "viewPlayer",
    playbackBusy: false,
    inForeground: true,
    sendspinEnabled: true,
    sendspinKeepBackground: false,
    sendspinPlayer: null,
    sendspinClientId: "",
    customDeviceName: "",
    playerSheetMode: "select",
    partyModeActive: false,
    maPartyPluginActive: false,
    partyConfig: null,
    partyPlayerId: "",
    partyBuckets: { add: null, boost: null, skip: null },
  };

  const storage = createStorageAdapter({
    getTg: function () {
      return state.tg;
    },
  });

  const session = new TransportSession({
    mode: transportMode,
    mountBase: mountBase,
    storage: storage,
    tokenKey: TOKEN_KEY,
    remoteIdKey: REMOTE_ID_KEY,
    initialRemoteId: hashConfig.rid,
    initialJoinCode: hashConfig.joinCode,
    getInitData: function () {
      return (state.tg && state.tg.initData) || "";
    },
    getWsUrl: function () {
      const wsProto = location.protocol === "https:" ? "wss://" : "ws://";
      return wsProto + location.host + "/ws";
    },
    getSendspinWsUrl: function () {
      const wsProto = location.protocol === "https:" ? "wss://" : "ws://";
      return wsProto + location.host + "/sendspin";
    },
    shouldUpgradeGuest: shouldUpgradeGuestSessionToTelegramUser,
    onStatus: function (status) {
      state.connected = session.connected;
      state.authenticated = session.authenticated;
      setConnStatus(status);
    },
    onEvent: function (eventName, objectId, data) {
      handleServerEvent(eventName, objectId, data);
    },
    onAuthRequired: function (message) {
      state.connected = session.connected;
      state.authenticated = session.authenticated;
      showAuthOverlay(message);
    },
    onAuthenticated: async function ({ user, isGuest }) {
      state.connected = true;
      state.authenticated = true;
      state.isGuest = isGuest;
      const partyMode = resolvePartyUiMode(user);
      state.partyModeActive = partyMode.partyUi;
      state.maPartyPluginActive = partyMode.maPartyPlugin;
      if (el.guestBadge) setVisible(el.guestBadge, state.isGuest);
      hideAuthOverlay();
      detectSendspinAvailability();
      if (partyMode.maPartyPlugin) {
        await loadPartyModeConfig();
      } else {
        state.partyConfig = null;
        state.partyBuckets = { add: null, boost: null, skip: null };
      }
      applyPartyModeUI();
      renderPartyBanner();
    },
    onReady: function () {
      return refreshAllState();
    },
    onDisconnected: function () {
      state.connected = false;
      state.authenticated = false;
    },
    onForegroundRefresh: function () {
      return refreshAllState();
    },
    onToast: function (msg, variant) {
      showToast(msg, variant);
    },
  });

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
      "btnToggleBgAudio",
      "partyBanner",
      "partyTitleText",
      "partyTokensText",
      "btnPartySkip",
      "partyGuestActions",
      "btnPartyRequestSong",
      "btnPartyViewQueue",
      "tabLabelPlayer",
      "tabLabelQueue",
      "tabLabelSearch",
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
      "btnTransferQueue",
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
      "playerSheetTitle",
      "deviceNameBar",
      "deviceNameInput",
      "btnSaveDeviceName",
      "bgAudioRow",
      "bgAudioToggle",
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
    const modeLabel = session.mode === "webrtc" ? "WebRTC" : "Direct";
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

  async function getOrCreateSendspinClientId() {
    if (state.sendspinClientId) return state.sendspinClientId;
    let cid = (await storage.getDevice(SENDSPIN_CLIENT_KEY)).trim();
    if (!cid) {
      const rand = Math.floor(Math.random() * 0xffffffff)
        .toString(16)
        .padStart(8, "0");
      cid = "ma-tg-" + rand;
      storage.setDevice(SENDSPIN_CLIENT_KEY, cid);
    }
    state.sendspinClientId = cid;
    return cid;
  }

  function getEffectiveSendspinDeviceName(clientId) {
    const user =
      state.tg && state.tg.initDataUnsafe && state.tg.initDataUnsafe.user
        ? state.tg.initDataUnsafe.user
        : null;
    const platform = state.tg && state.tg.platform ? state.tg.platform : "";
    return resolveDeviceName({
      customName: state.customDeviceName,
      user: user,
      isGuest: state.isGuest,
      platform: platform,
      clientId: clientId,
    });
  }

  function syncBackgroundAudioUI() {
    const keepBg = Boolean(state.sendspinKeepBackground);
    if (el.bgAudioToggle) {
      el.bgAudioToggle.checked = keepBg;
    }
    if (el.btnToggleBgAudio) {
      el.btnToggleBgAudio.textContent = keepBg ? "BG: On" : "BG: Off";
      el.btnToggleBgAudio.classList.toggle("active", keepBg);
      el.btnToggleBgAudio.setAttribute("aria-pressed", keepBg ? "true" : "false");
    }
    if (el.btnListenHere) {
      el.btnListenHere.title = keepBg
        ? "Listen on this device (background allowed)"
        : "Listen on this device (foreground only)";
    }
  }

  function setSendspinBackgroundAllowed(enabled, silent) {
    state.sendspinKeepBackground = Boolean(enabled);
    storage.setDevice(SENDSPIN_BG_KEY, state.sendspinKeepBackground ? "1" : "0");
    if (state.sendspinPlayer) {
      state.sendspinPlayer.setPauseInBackground(!state.sendspinKeepBackground);
    }
    syncBackgroundAudioUI();
    if (state.sendspinPlayer && state.sendspinPlayer.active) {
      updateSendspinUI(state.sendspinPlayer.status);
    }
    if (!silent) {
      showToast(
        state.sendspinKeepBackground
          ? "Background audio enabled (OS/WebView may still pause when locked)"
          : "Background audio disabled (foreground only)"
      );
    }
  }

  async function initSendspinIdentity() {
    await getOrCreateSendspinClientId();
    state.customDeviceName = (await storage.getDevice(SENDSPIN_NAME_KEY)).trim();
    const rawBg = await storage.getDevice(SENDSPIN_BG_KEY);
    state.sendspinKeepBackground = parseBoolPref(rawBg, false);
    if (state.sendspinPlayer) {
      state.sendspinPlayer.setPauseInBackground(!state.sendspinKeepBackground);
    }
    syncBackgroundAudioUI();
    if (el.deviceNameInput) {
      el.deviceNameInput.value = state.customDeviceName;
      el.deviceNameInput.placeholder = getEffectiveSendspinDeviceName(state.sendspinClientId);
    }
  }

  function ensureSendspinPlayer(clientId) {
    const cid = clientId || state.sendspinClientId || "ma-tg-web";
    const deviceName = getEffectiveSendspinDeviceName(cid);
    if (!state.sendspinPlayer) {
      state.sendspinPlayer = new MaSendspinPlayer({
        clientId: cid,
        name: deviceName,
        pauseInBackground: !state.sendspinKeepBackground,
        onStatusChange: updateSendspinUI,
        onResumeNeeded: function () {
          showToast("Tap Listen Here to resume audio");
        },
      });
    } else {
      state.sendspinPlayer.setIdentity(cid, deviceName);
      state.sendspinPlayer.setPauseInBackground(!state.sendspinKeepBackground);
    }
    return state.sendspinPlayer;
  }

  async function startSendspinConnection(clientId) {
    const player = ensureSendspinPlayer(clientId);
    player.unlockAudioContext();
    const startOpts = session.getSendspinStartOptions();
    if (!startOpts) {
      throw new Error("Connection is not ready");
    }
    await player.start(startOpts);
  }

  function updateMediaSession(artworkOverride) {
    const ms = typeof navigator !== "undefined" ? navigator.mediaSession : null;
    if (!ms) return;
    if (!state.sendspinPlayer || !state.sendspinPlayer.active) {
      clearMediaSession(ms);
      return;
    }
    const player = getActivePlayer();
    const queue = getActiveQueue();
    const item = queue && queue.current_item;
    const media = (item && (item.media_item || item)) || (player && player.current_media);
    const title = (media && (media.name || media.title)) || "Music Assistant";
    const artist = formatArtists(media) || (media && media.artist) || "";
    const album = (media && media.album && (media.album.name || media.album)) || "";
    const playbackStateRaw = getEffectivePlaybackState(queue, player);
    const playbackState =
      playbackStateRaw === "playing"
        ? "playing"
        : playbackStateRaw === "paused"
          ? "paused"
          : "none";
    const elapsed = Number((queue && queue.elapsed_time) || (player && player.elapsed_time) || 0);
    const duration = getTrackDuration(queue, player);
    let artworkUrl = "";
    if (typeof artworkOverride === "string") {
      artworkUrl = artworkOverride;
    } else if (el.artImg && !el.artImg.hidden && el.artImg.src) {
      artworkUrl = el.artImg.src;
    }

    const activePlayerId = player && player.player_id;
    const canControl = Boolean(activePlayerId && !state.partyModeActive);
    const handlers = {
      play: canControl
        ? function () {
            ensureSendspinPlayer().unlockAudioContext();
            sendCommand("players/cmd/play", { player_id: activePlayerId }).catch(function () {});
          }
        : null,
      pause: canControl
        ? function () {
            sendCommand("players/cmd/pause", { player_id: activePlayerId }).catch(function () {});
          }
        : null,
      previoustrack: canControl
        ? function () {
            sendCommand("players/cmd/previous", { player_id: activePlayerId }).catch(
              function () {}
            );
          }
        : null,
      nexttrack: canControl
        ? function () {
            sendCommand("players/cmd/next", { player_id: activePlayerId }).catch(function () {});
          }
        : null,
      stop: function () {
        if (state.sendspinPlayer && state.sendspinPlayer.active) {
          toggleSendspinPlayback();
        }
      },
    };

    const metaCtor = typeof MediaMetadata !== "undefined" ? MediaMetadata : null;
    syncMediaSession(
      ms,
      metaCtor,
      {
        title: title,
        artist: artist,
        album: typeof album === "string" ? album : "",
        artworkUrl: artworkUrl,
        playbackState: playbackState,
        duration: duration,
        position: elapsed,
      },
      handlers
    );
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
      const keepBg = Boolean(state.sendspinKeepBackground);
      const labels = keepBg
        ? {
            connecting: "Connecting in-app audio...",
            connected: "Listening here · background allowed (ready)",
            streaming: "Listening here · background audio allowed",
            paused: "Audio paused by OS · return or tap Listen Here",
          }
        : {
            connecting: "Connecting in-app audio...",
            connected: "Listening here · foreground only (ready)",
            streaming: "Listening here · foreground audio playing",
            paused: "Audio paused while Telegram is in background",
          };
      el.sendspinStatusText.textContent =
        labels[status] ||
        (keepBg ? "Listening here · background allowed" : "Listening here · foreground only");
    }
    updateMediaSession();
  }

  async function detectSendspinAvailability() {
    if (typeof document !== "undefined") {
      const meta = document.querySelector('meta[name="ma-sendspin-enabled"]');
      if (meta && meta.content === "false") {
        state.sendspinEnabled = false;
      }
    }
    const proxyTransport = session.getProxyTransport();
    if (session.mode === "webrtc" && proxyTransport && typeof proxyTransport.proxyFetch === "function") {
      try {
        const resp = await proxyTransport.proxyFetch("GET", mountBase + "/health", {});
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
    if (el.deviceNameBar) {
      setVisible(el.deviceNameBar, Boolean(state.sendspinEnabled));
    }
    if (el.bgAudioRow) {
      setVisible(el.bgAudioRow, Boolean(state.sendspinEnabled));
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
      if (state.partyModeActive && state.maPartyPluginActive && state.sendspinClientId) {
        sendCommand("party/stop_listen_in", { web_player_id: state.sendspinClientId }).catch(
          function () {}
        );
      }
      const ownPlayer = state.players.find(function (p) {
        return p && p.player_id === state.sendspinClientId;
      });
      if (ownPlayer) {
        ownPlayer.available = false;
      }
      if (state.selectedPlayerId === state.sendspinClientId) {
        ensureSelectedPlayer();
        renderPlayerBar();
        renderNowPlaying();
      }
      renderPlayerList();
      showToast("Stopped in-app audio");
      return;
    }
    // Unlock AudioContext synchronously in the click gesture before awaiting storage/network.
    ensureSendspinPlayer().unlockAudioContext();
    const clientId = await getOrCreateSendspinClientId();
    try {
      await startSendspinConnection(clientId);
      if (state.partyModeActive && state.maPartyPluginActive) {
        await sendCommand("party/listen_in", { web_player_id: clientId }).catch(function () {});
      }
      if (!state.partyModeActive) {
        state.selectedPlayerId = clientId;
      }
      storage.setDevice(PLAYER_KEY, clientId);
      showToast(
        state.sendspinKeepBackground
          ? "In-app audio active (background allowed)"
          : "In-app audio active (foreground only)",
        "success"
      );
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
    if (session.mode !== "webrtc" || !url.startsWith("/")) {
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
    const proxyTransport = session.getProxyTransport();
    if (!proxyTransport || !session.authenticated || typeof proxyTransport.proxyFetch !== "function") {
      if (typeof onEmpty === "function") onEmpty();
      return;
    }
    proxyTransport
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

  function sendCommand(command, args) {
    return session.sendCommand(command, args);
  }

  function showAuthOverlay(message) {
    const isWebRtc = session.mode === "webrtc";
    if (el.directCredsSection) el.directCredsSection.hidden = isWebRtc;
    if (el.remoteAuthSection) el.remoteAuthSection.hidden = !isWebRtc;
    if (isWebRtc && el.remoteIdInput && session.remoteId && !el.remoteIdInput.value) {
      el.remoteIdInput.value = session.remoteId;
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

  function handleServerEvent(eventName, objectId, data) {
    if (eventName === "player_updated" || eventName === "player_added") {
      if (data && data.player_id) {
        const prevPlayerId = state.selectedPlayerId;
        upsertPlayer(data);
        if (!prevPlayerId || (data.player_id === prevPlayerId && !isPlayerAvailable(data))) {
          ensureSelectedPlayer();
        }
        renderPlayerBar();
        renderNowPlaying();
        renderPlayerList();
        if (state.selectedPlayerId && state.selectedPlayerId !== prevPlayerId) {
          const activeQ = getActiveQueue();
          if (activeQ) {
            fetchQueueItems(activeQ.queue_id);
          } else {
            state.queueItems = [];
            renderQueue();
          }
        }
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
    const available = state.players.filter(isPlayerAvailable);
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
    const savedPlayer = await storage.getDevice(PLAYER_KEY);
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
    el.activePlayerState.classList.remove("is-playing", "is-loading", "is-offline");
    if (!player) {
      el.activePlayerName.textContent = "No players found";
      el.activePlayerState.textContent = state.authenticated ? "Ready" : "Connecting";
      return;
    }
    el.activePlayerName.textContent = player.display_name || player.name || player.player_id;
    if (!isPlayerAvailable(player)) {
      el.activePlayerState.textContent = "offline";
      el.activePlayerState.classList.add("is-offline");
      return;
    }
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
        updateMediaSession(el.artImg.src);
      },
      function () {
        el.artImg.hidden = true;
        el.artFallback.hidden = false;
        updateMediaSession("");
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
    updateMediaSession();
  }

  function updateSeekUI(elapsed, duration) {
    el.timeElapsed.textContent = formatTime(elapsed);
    el.timeDuration.textContent = formatTime(duration);
    if (duration > 0) {
      el.seekSlider.max = String(Math.floor(duration));
      el.seekSlider.value = String(Math.min(Math.floor(elapsed), Math.floor(duration)));
      el.seekSlider.disabled = Boolean(state.partyModeActive);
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
    el.queueHeader.textContent = (state.partyModeActive ? "Party Queue (" : "Queue (") + items.length + ")";
    el.queueList.textContent = "";

    if (!items.length) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = "Queue is empty.";
      el.queueList.appendChild(empty);
      return;
    }

    const currentIndex = queue ? queue.current_index : -1;
    const reqColor = (state.partyConfig && state.partyConfig.request_badge_color) || "";
    const boostColor = (state.partyConfig && state.partyConfig.boost_badge_color) || "";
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
      const attrs = qItem.extra_attributes || {};
      if (attrs.party_boosted) {
        const badge = document.createElement("span");
        badge.className = "queue-badge boosted";
        badge.textContent = "⚡ Boosted";
        if (boostColor) badge.style.background = boostColor;
        title.appendChild(badge);
      } else if (attrs.party_requested || attrs.party_guest) {
        const badge = document.createElement("span");
        badge.className = "queue-badge";
        badge.textContent = "🎉 Guest";
        if (reqColor) badge.style.background = reqColor;
        title.appendChild(badge);
      }
      const sub = document.createElement("div");
      sub.className = "row-sub";
      const artistStr = formatArtists(media);
      const durStr = qItem.duration ? formatTime(qItem.duration) : "";
      sub.textContent = [artistStr, durStr].filter(Boolean).join(" · ") || "Queue item";
      meta.appendChild(title);
      meta.appendChild(sub);
      row.appendChild(meta);

      const canBoost =
        state.partyModeActive &&
        (!state.partyConfig || state.partyConfig.enable_boost !== false) &&
        idx > currentIndex &&
        Boolean(qItem.queue_item_id);
      if (canBoost) {
        const boostBtn = document.createElement("button");
        boostBtn.type = "button";
        boostBtn.className = "row-action";
        boostBtn.textContent = "⬆";
        boostBtn.title = "Boost track";
        boostBtn.addEventListener("click", function (ev) {
          ev.stopPropagation();
          partyBoostQueueItem(qItem, boostBtn);
        });
        row.appendChild(boostBtn);
      }

      row.addEventListener("click", function () {
        if (state.partyModeActive) return;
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

      const actionsWrap = document.createElement("div");
      actionsWrap.className = "row-actions";

      if (state.partyModeActive) {
        if (!state.partyConfig || state.partyConfig.enable_add_queue !== false) {
          const addBtn = document.createElement("button");
          addBtn.type = "button";
          addBtn.className = "row-action";
          addBtn.textContent = "+";
          addBtn.title = "Request track";
          addBtn.addEventListener("click", function (ev) {
            ev.stopPropagation();
            partyAddToQueue(item, false, row, addBtn);
          });
          actionsWrap.appendChild(addBtn);
        }
        if (!state.partyConfig || state.partyConfig.enable_boost !== false) {
          const boostAddBtn = document.createElement("button");
          boostAddBtn.type = "button";
          boostAddBtn.className = "row-action";
          boostAddBtn.textContent = "⚡";
          boostAddBtn.title = "Boost track";
          boostAddBtn.addEventListener("click", function (ev) {
            ev.stopPropagation();
            partyAddToQueue(item, true, row, boostAddBtn);
          });
          actionsWrap.appendChild(boostAddBtn);
        }
        if (actionsWrap.childNodes.length) {
          row.appendChild(actionsWrap);
        }
        row.addEventListener("click", function () {
          if (!state.partyConfig || state.partyConfig.enable_add_queue !== false) {
            partyAddToQueue(item, false, row, null);
          }
        });
      } else {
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
      }

      container.appendChild(row);
    });
  }

  function initPartyBuckets(config) {
    if (!config || config.enable_rate_limiting === false) {
      state.partyBuckets = { add: null, boost: null, skip: null };
      return;
    }
    const now = Date.now();
    state.partyBuckets = {
      add:
        config.enable_add_queue !== false
          ? createPartyTokenBucket(config.add_queue_limit || 0, config.add_queue_refill_minutes || 0, now)
          : createPartyTokenBucket(0, 0, now),
      boost:
        config.enable_boost !== false
          ? createPartyTokenBucket(config.boost_limit || 0, config.boost_refill_minutes || 0, now)
          : createPartyTokenBucket(0, 0, now),
      skip:
        config.enable_skip_song !== false
          ? createPartyTokenBucket(config.skip_song_limit || 0, config.skip_song_refill_minutes || 0, now)
          : createPartyTokenBucket(0, 0, now),
    };
  }

  function renderPartyBanner() {
    if (!el.partyBanner) return;
    if (!state.partyModeActive) {
      setVisible(el.partyBanner, false);
      return;
    }
    const cfg = state.partyConfig || {};
    if (!state.maPartyPluginActive) {
      if (el.partyTitleText) el.partyTitleText.textContent = "🎉 Party Mode";
      if (el.partyTokensText) el.partyTokensText.textContent = "Guest DJ · Request & boost songs";
      if (el.btnPartySkip) setVisible(el.btnPartySkip, false);
      setVisible(el.partyBanner, true);
      return;
    }
    if (el.partyTitleText) {
      el.partyTitleText.textContent = "🎉 " + (cfg.party_name || "Party Mode");
    }
    if (el.partyTokensText) {
      if (cfg.enable_rate_limiting === false) {
        el.partyTokensText.textContent = "Unlimited guest requests";
      } else {
        const now = Date.now();
        const parts = [];
        if (cfg.enable_add_queue !== false && state.partyBuckets.add) {
          const b = refreshPartyTokenBucket(state.partyBuckets.add, now);
          parts.push("Add: " + b.remaining + "/" + b.limit);
        }
        if (cfg.enable_boost !== false && state.partyBuckets.boost) {
          const b = refreshPartyTokenBucket(state.partyBuckets.boost, now);
          parts.push("Boost: " + b.remaining + "/" + b.limit);
        }
        if (cfg.enable_skip_song && state.partyBuckets.skip) {
          const b = refreshPartyTokenBucket(state.partyBuckets.skip, now);
          parts.push("Skip: " + b.remaining + "/" + b.limit);
        }
        el.partyTokensText.textContent = parts.join(" · ") || "Guest Mode";
      }
    }
    if (el.btnPartySkip) {
      setVisible(el.btnPartySkip, Boolean(cfg.enable_skip_song));
    }
    setVisible(el.partyBanner, true);
  }

  function applyPartyModeUI() {
    const active = Boolean(state.partyModeActive);
    if (typeof document !== "undefined" && document.body && document.body.classList) {
      document.body.classList.toggle("party-mode", active);
    }
    if (el.seekSlider) {
      el.seekSlider.disabled = active;
    }
    if (el.partyGuestActions) setVisible(el.partyGuestActions, active);
    if (el.btnClearQueue) setVisible(el.btnClearQueue, !active);
    if (el.btnTransferQueue) setVisible(el.btnTransferQueue, !active);
    if (el.deviceNameBar) setVisible(el.deviceNameBar, !active && Boolean(state.sendspinEnabled));
    if (el.bgAudioRow) setVisible(el.bgAudioRow, !active && Boolean(state.sendspinEnabled));
    if (el.tabLabelPlayer) el.tabLabelPlayer.textContent = active ? "Party" : "Player";
    if (el.tabLabelQueue) el.tabLabelQueue.textContent = active ? "Party Queue" : "Queue";
    if (el.tabLabelSearch) el.tabLabelSearch.textContent = active ? "Request" : "Search";
    if (el.searchInput) {
      el.searchInput.placeholder = active
        ? "Search a song to request..."
        : "Search tracks, albums, artists...";
    }
  }

  async function loadPartyModeConfig() {
    const results = await Promise.allSettled([
      sendCommand("party/config", {}),
      sendCommand("party/player", {}),
    ]);
    const cfgRes = results[0];
    const playerRes = results[1];
    if (cfgRes.status === "fulfilled" && cfgRes.value && typeof cfgRes.value === "object") {
      state.maPartyPluginActive = true;
      state.partyConfig = cfgRes.value;
      if (playerRes.status === "fulfilled" && playerRes.value) {
        const resolvedPlayerId =
          typeof playerRes.value === "string" ? playerRes.value : playerRes.value.player_id || "";
        if (resolvedPlayerId) {
          state.partyPlayerId = resolvedPlayerId;
          state.selectedPlayerId = resolvedPlayerId;
        }
      }
      initPartyBuckets(state.partyConfig);
    } else {
      state.maPartyPluginActive = false;
      state.partyConfig = null;
      state.partyBuckets = { add: null, boost: null, skip: null };
    }
  }

  function partyAddToQueue(item, boost, rowEl, actionBtn) {
    if ((rowEl && rowEl.classList.contains("is-busy")) || (actionBtn && actionBtn.classList.contains("is-busy"))) {
      return;
    }
    const mediaRef = item.uri || item;
    if (!state.maPartyPluginActive) {
      const queue = getActiveQueue();
      const player = getActivePlayer();
      const targetId = (queue && queue.queue_id) || (player && player.player_id);
      if (!targetId) {
        showToast("Select a player first.", "error");
        return;
      }
      haptic("medium");
      if (rowEl) rowEl.classList.add("is-busy");
      if (actionBtn) actionBtn.classList.add("is-busy");
      sendCommand("telegram/party/add_to_queue", {
        queue_id: targetId,
        uri: mediaRef,
        boost: Boolean(boost),
      })
        .then(function () {
          hapticNotification("success");
          showToast(boost ? "Boosted (playing next)" : "Requested for party queue", "success");
        })
        .catch(function (err) {
          hapticNotification("error");
          showToast((err && err.message) || "Party request failed", "error");
        })
        .finally(function () {
          if (rowEl) rowEl.classList.remove("is-busy");
          if (actionBtn) actionBtn.classList.remove("is-busy");
        });
      return;
    }
    const bucketKey = boost ? "boost" : "add";
    const prevBucket = state.partyBuckets[bucketKey];
    if (prevBucket) {
      const check = consumePartyToken(prevBucket, Date.now());
      if (!check.allowed) {
        hapticNotification("error");
        showToast(boost ? "No boost tokens remaining yet" : "No request tokens remaining yet", "error");
        renderPartyBanner();
        return;
      }
      state.partyBuckets[bucketKey] = check.bucket;
      renderPartyBanner();
    }
    haptic("medium");
    if (rowEl) rowEl.classList.add("is-busy");
    if (actionBtn) actionBtn.classList.add("is-busy");
    sendCommand("party/add_to_queue", {
      uri: mediaRef,
      boost: Boolean(boost),
    })
      .then(function () {
        hapticNotification("success");
        showToast(boost ? "Boosted in party queue" : "Requested for party queue", "success");
      })
      .catch(function (err) {
        if (prevBucket) {
          state.partyBuckets[bucketKey] = prevBucket;
          renderPartyBanner();
        }
        hapticNotification("error");
        showToast((err && err.message) || "Party request failed", "error");
      })
      .finally(function () {
        if (rowEl) rowEl.classList.remove("is-busy");
        if (actionBtn) actionBtn.classList.remove("is-busy");
      });
  }

  function partyBoostQueueItem(qItem, actionBtn) {
    if (!qItem || !qItem.queue_item_id || (actionBtn && actionBtn.classList.contains("is-busy"))) return;
    if (!state.maPartyPluginActive) {
      const queue = getActiveQueue();
      const player = getActivePlayer();
      const targetId = (queue && queue.queue_id) || (player && player.player_id);
      if (!targetId) return;
      haptic("medium");
      if (actionBtn) actionBtn.classList.add("is-busy");
      sendCommand("telegram/party/boost_queue_item", {
        queue_id: targetId,
        queue_item_id: qItem.queue_item_id,
      })
        .then(function () {
          hapticNotification("success");
          showToast("Track boosted!", "success");
        })
        .catch(function (err) {
          hapticNotification("error");
          showToast((err && err.message) || "Boost failed", "error");
        })
        .finally(function () {
          if (actionBtn) actionBtn.classList.remove("is-busy");
        });
      return;
    }
    const prevBucket = state.partyBuckets.boost;
    if (prevBucket) {
      const check = consumePartyToken(prevBucket, Date.now());
      if (!check.allowed) {
        hapticNotification("error");
        showToast("No boost tokens remaining yet", "error");
        renderPartyBanner();
        return;
      }
      state.partyBuckets.boost = check.bucket;
      renderPartyBanner();
    }
    haptic("medium");
    if (actionBtn) actionBtn.classList.add("is-busy");
    sendCommand("party/boost_queue_item", {
      queue_item_id: qItem.queue_item_id,
    })
      .then(function () {
        hapticNotification("success");
        showToast("Track boosted!", "success");
      })
      .catch(function (err) {
        if (prevBucket) {
          state.partyBuckets.boost = prevBucket;
          renderPartyBanner();
        }
        hapticNotification("error");
        showToast((err && err.message) || "Boost failed", "error");
      })
      .finally(function () {
        if (actionBtn) actionBtn.classList.remove("is-busy");
      });
  }

  function partySkipTrack() {
    if (!state.partyModeActive || !el.btnPartySkip) return;
    const prevBucket = state.partyBuckets.skip;
    if (prevBucket) {
      const check = consumePartyToken(prevBucket, Date.now());
      if (!check.allowed) {
        hapticNotification("error");
        showToast("No skip tokens remaining yet", "error");
        renderPartyBanner();
        return;
      }
      state.partyBuckets.skip = check.bucket;
      renderPartyBanner();
    }
    haptic("medium");
    runBusyControl(el.btnPartySkip, function () {
      return sendCommand("party/skip", {})
        .then(function () {
          hapticNotification("success");
          showToast("Skipped track", "success");
        })
        .catch(function (err) {
          if (prevBucket) {
            state.partyBuckets.skip = prevBucket;
            renderPartyBanner();
          }
          hapticNotification("error");
          showToast((err && err.message) || "Skip failed", "error");
        });
    });
  }

  function playOrEnqueue(item, option, rowEl, actionBtn) {
    if ((rowEl && rowEl.classList.contains("is-busy")) || (actionBtn && actionBtn.classList.contains("is-busy"))) {
      return;
    }
    const queue = getActiveQueue();
    const player = getActivePlayer();
    if (!player) {
      showToast("Select a player first.", "error");
      return;
    }
    if (!isPlayerAvailable(player)) {
      showToast("Selected player is offline. Choose an online player.", "error");
      return;
    }
    const targetId = (queue && queue.queue_id) || player.player_id;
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

  function getTransferablePlayers(players, sourcePlayerId) {
    if (!Array.isArray(players)) return [];
    return players.filter(function (p) {
      return p.player_id !== sourcePlayerId && isPlayerAvailable(p);
    });
  }

  function transferQueueTo(targetPlayer) {
    const queue = getActiveQueue();
    const activePlayer = getActivePlayer();
    const sourceId = (queue && queue.queue_id) || (activePlayer && activePlayer.player_id);
    if (!sourceId || !targetPlayer || sourceId === targetPlayer.player_id) return;
    if (!isPlayerAvailable(targetPlayer)) {
      hapticNotification("warning");
      showToast("Target player is offline.", "error");
      return;
    }
    const targetName = targetPlayer.display_name || targetPlayer.name || targetPlayer.player_id;
    haptic("medium");
    showToast("Transferring to " + targetName + "...");
    sendCommand("player_queues/transfer", {
      source_queue_id: sourceId,
      target_queue_id: targetPlayer.player_id,
    })
      .then(function () {
        hapticNotification("success");
        state.selectedPlayerId = targetPlayer.player_id;
        storage.setDevice(PLAYER_KEY, targetPlayer.player_id);
        el.playerSheet.hidden = true;
        renderPlayerBar();
        renderNowPlaying();
        renderPlayerList();
        fetchQueueItems(targetPlayer.player_id);
        showToast("Transferred to " + targetName, "success");
      })
      .catch(function (err) {
        hapticNotification("error");
        showToast((err && err.message) || "Queue transfer failed", "error");
      });
  }

  function renderPlayerList() {
    el.playerList.textContent = "";
    const isTransferMode = state.playerSheetMode === "transfer";
    const pool = isTransferMode
      ? getTransferablePlayers(state.players, state.selectedPlayerId)
      : state.players;
    const sorted = sortPlayersForPicker(pool, state.sendspinClientId);

    if (!sorted.length) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = isTransferMode ? "No other players available." : "No players registered.";
      el.playerList.appendChild(empty);
      return;
    }

    sorted.forEach(function (p) {
      const offline = !isPlayerAvailable(p);
      const isOwnDevice = Boolean(state.sendspinClientId && p.player_id === state.sendspinClientId);
      const row = document.createElement("div");
      row.className =
        "list-row" +
        (p.player_id === state.selectedPlayerId ? " active" : "") +
        (offline ? " is-offline" : "");
      if (offline) {
        row.setAttribute("aria-disabled", "true");
      }
      row.appendChild(buildThumb("", "🔊"));

      const meta = document.createElement("div");
      meta.className = "row-meta";
      const title = document.createElement("div");
      title.className = "row-title";
      title.textContent = p.display_name || p.name || p.player_id;
      if (isOwnDevice) {
        const selfBadge = document.createElement("span");
        selfBadge.className = "this-device-badge";
        selfBadge.textContent = "This device";
        title.appendChild(selfBadge);
      }
      if (offline) {
        const offlineBadge = document.createElement("span");
        offlineBadge.className = "offline-badge";
        offlineBadge.textContent = "Offline";
        title.appendChild(offlineBadge);
      }
      const sub = document.createElement("div");
      sub.className = "row-sub";
      const vol = typeof p.volume_level === "number" ? Math.round(p.volume_level) + "%" : "";
      if (offline) {
        sub.textContent = isOwnDevice ? "Offline · Tap Listen Here to connect" : "Offline";
      } else {
        const avail = p.playback_state || "idle";
        sub.textContent = [avail, vol].filter(Boolean).join(" · ");
      }
      meta.appendChild(title);
      meta.appendChild(sub);
      row.appendChild(meta);

      if (!isTransferMode && !state.partyModeActive && !offline && p.player_id !== state.selectedPlayerId) {
        const xferBtn = document.createElement("button");
        xferBtn.type = "button";
        xferBtn.className = "row-action xfer-btn";
        xferBtn.textContent = "⇄";
        xferBtn.title = "Transfer queue here";
        xferBtn.setAttribute("aria-label", "Transfer queue to " + (p.display_name || p.name || p.player_id));
        xferBtn.addEventListener("click", function (ev) {
          ev.stopPropagation();
          transferQueueTo(p);
        });
        row.appendChild(xferBtn);
      }

      row.addEventListener("click", function () {
        if (offline) {
          hapticNotification("warning");
          showToast(
            isOwnDevice
              ? "Tap Listen Here to activate this device."
              : "Player is offline and cannot be selected."
          );
          return;
        }
        if (isTransferMode) {
          transferQueueTo(p);
          return;
        }
        haptic("light");
        state.selectedPlayerId = p.player_id;
        storage.setDevice(PLAYER_KEY, p.player_id);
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
      if (state.partyModeActive) return;
      haptic("light");
      state.playerSheetMode = "select";
      if (el.playerSheetTitle) el.playerSheetTitle.textContent = "Select Player";
      if (el.deviceNameBar) setVisible(el.deviceNameBar, Boolean(state.sendspinEnabled));
      if (el.bgAudioRow) setVisible(el.bgAudioRow, Boolean(state.sendspinEnabled));
      if (el.deviceNameInput) {
        el.deviceNameInput.value = state.customDeviceName;
        if (state.sendspinClientId) {
          el.deviceNameInput.placeholder = getEffectiveSendspinDeviceName(state.sendspinClientId);
        }
      }
      renderPlayerList();
      el.playerSheet.hidden = false;
    });

    if (el.btnSaveDeviceName) {
      el.btnSaveDeviceName.addEventListener("click", async function () {
        const nextName = el.deviceNameInput ? el.deviceNameInput.value.trim().slice(0, 48) : "";
        state.customDeviceName = nextName;
        storage.setDevice(SENDSPIN_NAME_KEY, nextName);
        if (el.deviceNameInput && state.sendspinClientId) {
          el.deviceNameInput.placeholder = getEffectiveSendspinDeviceName(state.sendspinClientId);
        }
        if (state.sendspinPlayer && state.sendspinPlayer.active && state.sendspinClientId) {
          try {
            await startSendspinConnection(state.sendspinClientId);
            showToast("Device renamed & reconnected", "success");
          } catch (err) {
            showToast((err && err.message) || "Failed to reconnect Sendspin", "error");
          }
        } else {
          showToast(nextName ? "Device name saved" : "Using auto device name", "success");
        }
      });
    }

    if (el.btnListenHere) {
      el.btnListenHere.addEventListener("click", function () {
        haptic("medium");
        toggleSendspinPlayback();
      });
    }

    if (el.btnToggleBgAudio) {
      el.btnToggleBgAudio.addEventListener("click", function () {
        haptic("light");
        setSendspinBackgroundAllowed(!state.sendspinKeepBackground, false);
      });
    }

    if (el.bgAudioToggle) {
      el.bgAudioToggle.addEventListener("change", function () {
        haptic("light");
        setSendspinBackgroundAllowed(Boolean(el.bgAudioToggle.checked), false);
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

    if (el.btnTransferQueue) {
      el.btnTransferQueue.addEventListener("click", function () {
        if (state.partyModeActive) return;
        haptic("light");
        state.playerSheetMode = "transfer";
        if (el.playerSheetTitle) el.playerSheetTitle.textContent = "Transfer Queue";
        if (el.deviceNameBar) setVisible(el.deviceNameBar, false);
        if (el.bgAudioRow) setVisible(el.bgAudioRow, false);
        renderPlayerList();
        el.playerSheet.hidden = false;
      });
    }

    if (el.btnPartySkip) {
      el.btnPartySkip.addEventListener("click", partySkipTrack);
    }

    if (el.btnPartyRequestSong) {
      el.btnPartyRequestSong.addEventListener("click", function () {
        haptic("light");
        switchTab("viewSearch");
        if (el.searchInput) el.searchInput.focus();
      });
    }

    if (el.btnPartyViewQueue) {
      el.btnPartyViewQueue.addEventListener("click", function () {
        haptic("light");
        switchTab("viewQueue");
      });
    }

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
        const rid = el.remoteIdInput ? el.remoteIdInput.value.trim() : "";
        if (session.mode === "webrtc" && !rid && !session.remoteId) {
          el.authMessage.textContent = "Remote ID is required (e.g. MA-XXXX-XXXX).";
          return;
        }
        hideAuthOverlay();
        await session.applyJoinCode(enteredJoinCode, { remoteId: rid });
        return;
      }
      if (session.mode === "webrtc") {
        const rid = el.remoteIdInput ? el.remoteIdInput.value.trim() : "";
        const manualToken = el.remoteTokenInput ? el.remoteTokenInput.value.trim() : "";
        if (!rid) {
          el.authMessage.textContent = "Remote ID is required (e.g. MA-XXXX-XXXX).";
          return;
        }
        hideAuthOverlay();
        await session.applyRemoteCredentials({ remoteId: rid, token: manualToken });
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
        hideAuthOverlay();
        await session.applyDirectToken(data.token);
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
    session.handleForegroundChange(state.inForeground);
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

  if (typeof document !== "undefined") {
    document.addEventListener("DOMContentLoaded", function () {
      cacheElements();
      detectSendspinAvailability();
      initTelegramSDK();
      initSendspinIdentity();
      bindUIEvents();
      startElapsedTicker();
      session.connect();
    });
  }

export {
  parseBoolPref,
  parseHashConfig,
  createPartyTokenBucket,
  consumePartyToken,
  isPlayerAvailable,
  sortPlayersForPicker,
  getTransferablePlayers,
  resolvePartyUiMode,
  shouldActivateMaPartyUi,
  shouldUpgradeGuestSessionToTelegramUser,
};
