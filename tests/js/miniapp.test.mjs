import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import {
  consumePartyToken,
  createPartyTokenBucket,
  getTransferablePlayers,
  isPlayerAvailable,
  parseBoolPref,
  parseHashConfig,
  resolvePartyUiMode,
  shouldActivateMaPartyUi,
  shouldUpgradeGuestSessionToTelegramUser,
  sortPlayersForPicker,
} from "../../provider/miniapp/app.js";
import {
  MaSendspinPlayer,
  buildClientHello,
  buildClientState,
  buildDefaultDeviceName,
  clearMediaSession,
  decodePcm16LeToChannels,
  formatPlatformLabel,
  parseBinaryHeader,
  resolveDeviceName,
  syncMediaSession,
} from "../../provider/miniapp/sendspin.js";
import {
  DirectWsAdapter,
  TransportSession,
  WebRtcAdapter,
  createStorageAdapter,
  exchangeAuthRequest,
} from "../../provider/miniapp/transport.js";
import {
  MaWebRtcTransport,
  base64ToBytes,
  buildProxyResponse,
  bytesToBase64,
  hexToBytes,
} from "../../provider/miniapp/webrtc.js";

const HERE = dirname(fileURLToPath(import.meta.url));
const MINIAPP_DIR = resolve(HERE, "..", "..", "provider", "miniapp");

function createFakeWsClass({ onInstance }) {
  return class FakeWebSocket {
    static CONNECTING = 0;
    static OPEN = 1;
    static CLOSING = 2;
    static CLOSED = 3;

    constructor(url) {
      this.url = url;
      this.readyState = FakeWebSocket.CONNECTING;
      this.sent = [];
      this.closed = false;
      this.onopen = null;
      this.onmessage = null;
      this.onerror = null;
      this.onclose = null;
      if (onInstance) onInstance(this);
      queueMicrotask(() => {
        if (this.closed) return;
        this.readyState = FakeWebSocket.OPEN;
        if (this.onopen) this.onopen();
      });
    }

    send(data) {
      this.sent.push(JSON.parse(data));
    }

    close() {
      this.closed = true;
      this.readyState = FakeWebSocket.CLOSED;
      if (this.onclose) this.onclose();
    }
  };
}

test("all miniapp assets listed in assets.json exist and JS modules load natively", async () => {
  const manifest = JSON.parse(readFileSync(resolve(MINIAPP_DIR, "assets.json"), "utf8"));
  const files = manifest.assets.map((entry) => entry.file);
  assert.deepEqual(files, ["app.css", "transport.js", "webrtc.js", "sendspin.js", "app.js"]);
  for (const file of files) {
    assert.ok(existsSync(resolve(MINIAPP_DIR, file)), `Missing asset ${file}`);
    if (file.endsWith(".js")) {
      const mod = await import(`../../provider/miniapp/${file}`);
      assert.ok(Object.keys(mod).length > 0, `Expected exports in ${file}`);
    }
  }
});

test("MaWebRtcTransport helpers encode/decode base64, hex, and proxy response", () => {
  const sample = new Uint8Array([0, 1, 127, 128, 255]);
  const b64 = bytesToBase64(sample);
  assert.deepEqual(Array.from(base64ToBytes(b64)), Array.from(sample));
  assert.deepEqual(Array.from(hexToBytes("00017f80ff")), Array.from(sample));
  assert.deepEqual(Array.from(hexToBytes("")), []);

  const jsonBytes = new TextEncoder().encode(JSON.stringify({ ok: true }));
  const resp = buildProxyResponse(200, { "content-type": "application/json" }, jsonBytes);
  assert.equal(resp.ok, true);
  assert.equal(resp.status, 200);
  assert.equal(resp.text(), '{"ok":true}');
  assert.deepEqual(resp.json(), { ok: true });
  assert.equal(resp.blob().type, "application/json");
});

test("MaWebRtcTransport fragments large send() frames and validates __chunk__ bounds", () => {
  const received = [];
  let closedEvents = 0;
  const transport = new MaWebRtcTransport({
    remoteId: "MA-TEST-1234",
    onMessage: (raw) => received.push(raw),
    onClose: () => {
      closedEvents += 1;
    },
  });

  const sentFrames = [];
  transport.pc = { sctp: { maxMessageSize: 1800 } };
  transport.apiChannel = {
    readyState: "open",
    send: (frame) => sentFrames.push(frame),
  };
  transport._bindApiChannel(transport.apiChannel);

  const bigPayload = JSON.stringify({ msg: "x".repeat(4000) });
  transport.send(bigPayload);
  assert.ok(sentFrames.length >= 3, "expected payload to fragment into >= 3 __chunk__ frames");

  // Out-of-bounds chunks should be ignored cleanly without crashing
  transport.apiChannel.onmessage({
    data: JSON.stringify({ type: "__chunk__", id: "bad1", seq: 0, count: 999, b64: "abc" }),
  });
  transport.apiChannel.onmessage({
    data: JSON.stringify({ type: "__chunk__", id: "bad2", seq: 3, count: 2, b64: "abc" }),
  });

  for (const frame of sentFrames) {
    transport.apiChannel.onmessage({ data: frame });
  }
  assert.deepEqual(received, [bigPayload]);

  // Silent close suppresses onClose callback
  transport.close({ silent: true });
  assert.equal(closedEvents, 0);
});

test("MaWebRtcTransport binary http_proxy channel reassembles header + ArrayBuffer chunks", async () => {
  const transport = new MaWebRtcTransport({ remoteId: "MA-TEST-1234" });

  const sentProxy = [];
  transport.proxyChannel = {
    readyState: "open",
    send: (raw) => sentProxy.push(JSON.parse(raw)),
  };
  transport._bindProxyChannel(transport.proxyChannel);

  const reqPromise = transport.proxyFetch("POST", "/telegram/auth", {
    "X-Telegram-Init-Data": "signed",
  });
  await Promise.resolve();
  assert.equal(sentProxy.length, 1);
  const req = sentProxy[0];
  assert.equal(req.type, "http-proxy-request");
  assert.equal(req.method, "POST");
  assert.equal(req.path, "/telegram/auth");

  const body = new TextEncoder().encode(JSON.stringify({ token: "jwt_123" }));
  await transport.proxyChannel.onmessage({
    data: JSON.stringify({
      type: "http-proxy-response",
      id: req.id,
      status: 200,
      headers: { "content-type": "application/json" },
      size: body.length,
    }),
  });
  await transport.proxyChannel.onmessage({ data: body.slice(0, 6).buffer });
  await transport.proxyChannel.onmessage({ data: body.slice(6).buffer });

  const resp = await reqPromise;
  assert.equal(resp.ok, true);
  assert.deepEqual(resp.json(), { token: "jwt_123" });
});

test("MaWebRtcTransport falls back to ma-api channel for proxyFetch when proxyChannel is closed", async () => {
  const transport = new MaWebRtcTransport({ remoteId: "MA-TEST-1234" });

  const sentApi = [];
  transport.apiChannel = {
    readyState: "open",
    send: (raw) => sentApi.push(JSON.parse(raw)),
  };
  transport._bindApiChannel(transport.apiChannel);

  const reqPromise = transport.proxyFetch("GET", "/telegram/health", {});
  assert.equal(sentApi.length, 1);
  const req = sentApi[0];
  assert.equal(req.type, "http-proxy-request");

  const hexBody = Buffer.from('{"status":"ok"}', "utf8").toString("hex");
  transport.apiChannel.onmessage({
    data: JSON.stringify({
      type: "http-proxy-response",
      id: req.id,
      status: 200,
      headers: { "content-type": "application/json" },
      body: hexBody,
    }),
  });

  const resp = await reqPromise;
  assert.equal(resp.status, 200);
  assert.deepEqual(resp.json(), { status: "ok" });
});

test("createStorageAdapter isolates SecureStorage secrets from localStorage and catches errors", async () => {
  const localMap = new Map([["ma_tg_token", "stale_plain"]]);
  const throwingLocal = {
    getItem: () => {
      throw new Error("SecurityError");
    },
    setItem: () => {
      throw new Error("QuotaExceededError");
    },
    removeItem: (k) => localMap.delete(k),
  };
  const secMap = new Map();
  const devMap = new Map();
  const tg = {
    SecureStorage: {
      getItem: (k, cb) => cb(null, secMap.get(k) || ""),
      setItem: (k, v, cb) => {
        secMap.set(k, v);
        if (cb) cb(null);
      },
      removeItem: (k, cb) => {
        secMap.delete(k);
        if (cb) cb(null);
      },
    },
    DeviceStorage: {
      getItem: (k, cb) => cb(null, devMap.get(k) || ""),
      setItem: (k, v, cb) => {
        devMap.set(k, v);
        if (cb) cb(null);
      },
    },
  };

  const storage = createStorageAdapter({ getTg: () => tg, localStorage: throwingLocal });
  storage.setSecret("ma_tg_token", "secure_jwt");
  assert.equal(secMap.get("ma_tg_token"), "secure_jwt");
  assert.equal(localMap.has("ma_tg_token"), false);
  assert.equal(await storage.getSecret("ma_tg_token"), "secure_jwt");

  await storage.removeSecret("ma_tg_token");
  assert.equal(secMap.has("ma_tg_token"), false);

  storage.setDevice("ma_tg_device", "dev_1");
  assert.equal(await storage.getDevice("ma_tg_device"), "dev_1");
});

test("TransportSession deduplicates concurrent connect() calls, closes cleanly on auth failure, and preserves valid token when onReady fails", async () => {
  const sockets = [];
  const store = new Map([["ma_tg_token", "bad_jwt"]]);
  const storage = createStorageAdapter({
    localStorage: {
      getItem: (k) => store.get(k) || null,
      setItem: (k, v) => store.set(k, v),
      removeItem: (k) => store.delete(k),
    },
  });

  const authPrompts = [];
  const toasts = [];
  const FakeWs = createFakeWsClass({
    onInstance: (ws) => {
      sockets.push(ws);
      const origSend = ws.send.bind(ws);
      ws.send = (raw) => {
        origSend(raw);
        const msg = JSON.parse(raw);
        if (msg.command === "auth") {
          queueMicrotask(() => {
            if (msg.args.token === "bad_jwt") {
              ws.onmessage({
                data: JSON.stringify({
                  message_id: msg.message_id,
                  error_code: 401,
                  details: "Token expired",
                }),
              });
            } else {
              ws.onmessage({
                data: JSON.stringify({
                  message_id: msg.message_id,
                  result: { authenticated: true, user: { role: "admin", username: "boss" } },
                }),
              });
            }
          });
        }
      };
    },
  });

  const session = new TransportSession({
    mode: "direct",
    storage,
    WebSocketClass: FakeWs,
    getWsUrl: () => "wss://ma.example.com/ws",
    onAuthRequired: (msg) => authPrompts.push(msg),
    onReady: async () => {
      throw new Error("Temporary state load error");
    },
    onToast: (msg) => toasts.push(msg),
  });

  // Single-flight connect creates only 1 socket despite two concurrent calls
  await Promise.all([session.connect(), session.connect()]);
  assert.equal(sockets.length, 1);
  assert.equal(sockets[0].closed, true, "failed auth must close WS so re-login opens fresh WS");
  assert.equal(authPrompts[0], "Token expired");
  assert.equal(store.has("ma_tg_token"), false);

  // Re-login with valid direct token opens socket 2; onReady failure must preserve valid JWT
  await session.applyDirectToken("good_jwt");
  assert.equal(sockets.length, 2);
  assert.equal(session.authenticated, true);
  assert.equal(store.get("ma_tg_token"), "good_jwt");
  assert.equal(authPrompts.length, 1);
  assert.equal(toasts[0], "Temporary state load error");

  session.disconnect({ silent: true });
});

test("TransportSession keeps guest tokens out of TOKEN_KEY and resets guest state on admin login", async () => {
  const store = new Map();
  const storage = createStorageAdapter({
    localStorage: {
      getItem: (k) => store.get(k) || null,
      setItem: (k, v) => store.set(k, v),
      removeItem: (k) => store.delete(k),
    },
  });

  const FakeWs = createFakeWsClass({
    onInstance: (ws) => {
      const origSend = ws.send.bind(ws);
      ws.send = (raw) => {
        origSend(raw);
        const msg = JSON.parse(raw);
        if (msg.command === "auth") {
          queueMicrotask(() => {
            const isGuestTok = msg.args.token === "guest_jwt";
            ws.onmessage({
              data: JSON.stringify({
                message_id: msg.message_id,
                result: {
                  authenticated: true,
                  user: isGuestTok
                    ? { role: "guest", username: "party_guest" }
                    : { role: "admin", username: "admin" },
                },
              }),
            });
          });
        }
      };
    },
  });

  const fakeFetch = async () => ({
    status: 200,
    ok: true,
    json: async () => ({ token: "guest_jwt", role: "guest" }),
  });

  const session = new TransportSession({
    mode: "direct",
    storage,
    WebSocketClass: FakeWs,
    fetchImpl: fakeFetch,
    getWsUrl: () => "wss://ma.example.com/ws",
    initialJoinCode: "JOIN99",
  });

  await session.connect();
  assert.equal(session.isGuest, true);
  assert.equal(store.has("ma_tg_token"), false, "guest token must not overwrite TOKEN_KEY");

  await session.applyDirectToken("admin_jwt");
  assert.equal(session.isGuest, false);
  assert.equal(session.startedWithJoinCode, false);
  assert.equal(store.get("ma_tg_token"), "admin_jwt");

  session.disconnect({ silent: true });
});

test("DirectWsAdapter and WebRtcAdapter implement uniform adapter surface", () => {
  const wsAdapter = new DirectWsAdapter({ url: "wss://example.com/ws" });
  const rtcAdapter = new WebRtcAdapter({ remoteId: "MA-1111-2222" });
  assert.equal(wsAdapter.mode, "direct");
  assert.equal(rtcAdapter.mode, "webrtc");
  assert.deepEqual(wsAdapter.getSendspinOptions("tok", "wss://example.com/sendspin"), {
    mode: "direct",
    wsUrl: "wss://example.com/sendspin",
    token: "tok",
  });
  assert.equal(typeof exchangeAuthRequest, "function");
});

test("parseHashConfig parses rid, mount, join, and Telegram start_param", () => {
  assert.deepEqual(
    { ...parseHashConfig("#rid=MA-1234-ABCD&mount=/custom/", "", "") },
    {
      rid: "MA-1234-ABCD",
      mount: "/custom",
      joinCode: "",
    }
  );
  assert.deepEqual(
    { ...parseHashConfig("#rid=MA-1234-ABCD&mount=/telegram&join=PARTY9", "", "") },
    {
      rid: "MA-1234-ABCD",
      mount: "/telegram",
      joinCode: "PARTY9",
    }
  );
  assert.deepEqual(
    { ...parseHashConfig("", "?join=CODE42", "") },
    {
      rid: "",
      mount: "",
      joinCode: "CODE42",
    }
  );
  assert.deepEqual(
    { ...parseHashConfig("", "", "party_GUEST7") },
    {
      rid: "",
      mount: "",
      joinCode: "GUEST7",
    }
  );
});

test("Sendspin helpers parse 9-byte binary headers, decode 16-bit PCM, and build payloads", () => {
  assert.equal(parseBinaryHeader(new ArrayBuffer(8)), null);

  const buf = new ArrayBuffer(9 + 8);
  const dv = new DataView(buf);
  dv.setUint8(0, 4);
  dv.setBigInt64(1, 123456789n, false);
  dv.setInt16(9, -32768, true);
  dv.setInt16(11, 32767, true);
  dv.setInt16(13, 0, true);
  dv.setInt16(15, 16384, true);

  const hdr = parseBinaryHeader(buf);
  assert.equal(hdr.messageType, 4);
  assert.equal(hdr.payloadBytes.byteLength, 8);

  const channels = decodePcm16LeToChannels(hdr.payloadBytes, 2);
  assert.equal(channels.length, 2);
  assert.equal(channels[0].length, 2);
  assert.ok(Math.abs(channels[0][0] - -1.0) < 1e-4);
  assert.ok(Math.abs(channels[1][0] - 32767 / 32768) < 1e-4);
  assert.equal(channels[0][1], 0);
  assert.ok(Math.abs(channels[1][1] - 0.5) < 1e-3);

  const hello = JSON.parse(JSON.stringify(buildClientHello("ma-tg-12345678", "Telegram Mini App")));
  assert.equal(hello.type, "client/hello");
  assert.equal(hello.payload.client_id, "ma-tg-12345678");
  assert.deepEqual(hello.payload.supported_roles, ["player@v1"]);
  assert.equal(hello.payload["player@v1_support"].supported_formats[0].codec, "pcm");
  assert.equal(hello.payload["player@v1_support"].supported_formats[0].sample_rate, 48000);

  const st = JSON.parse(JSON.stringify(buildClientState(80, false)));
  assert.equal(st.type, "client/state");
  assert.equal(st.payload.available, true);
  assert.deepEqual(st.payload.player, {
    volume: 80,
    muted: false,
    static_delay_ms: 0,
    required_lead_time_ms: 250,
    min_buffer_ms: 150,
  });

  const unavailableState = JSON.parse(JSON.stringify(buildClientState(80, false, false)));
  assert.equal(unavailableState.payload.available, false);
});

test("MaSendspinPlayer awaits server/hello in start(), sends client/goodbye on stop(), and flushes scheduled AudioBufferSourceNodes", async () => {
  const stoppedSources = [];
  const createdSources = [];
  class FakeAudioContext {
    constructor() {
      this.state = "running";
      this.currentTime = 1.0;
      this.destination = {};
    }
    createGain() {
      return {
        connect: () => {},
        gain: { setValueAtTime: () => {} },
      };
    }
    createBuffer(ch, frames, rate) {
      return {
        duration: frames / rate,
        copyToChannel: () => {},
      };
    }
    createBufferSource() {
      const src = {
        buffer: null,
        onended: null,
        connect: () => {},
        start: () => {},
        stop: () => stoppedSources.push(src),
        disconnect: () => {},
      };
      createdSources.push(src);
      return src;
    }
    async suspend() {
      this.state = "suspended";
    }
    async resume() {
      this.state = "running";
    }
    async close() {
      this.state = "closed";
    }
  }

  let createdWs = null;
  const FakeSendspinWs = createFakeWsClass({
    onInstance: (ws) => {
      createdWs = ws;
      const origSend = ws.send.bind(ws);
      ws.send = (raw) => {
        origSend(raw);
        const msg = JSON.parse(raw);
        if (msg.type === "auth") {
          queueMicrotask(() => {
            ws.onmessage({ data: JSON.stringify({ type: "auth_ok" }) });
          });
        }
      };
    },
  });

  const player = new MaSendspinPlayer({
    clientId: "ma-tg-solo1234",
    WebSocketClass: FakeSendspinWs,
    AudioContextClass: FakeAudioContext,
  });

  let startResolved = false;
  const startPromise = player
    .start({ mode: "direct", wsUrl: "wss://ma.example.com/sendspin", token: "jwt" })
    .then(() => {
      startResolved = true;
    });

  // Allow auth -> auth_ok -> client/hello microtasks to settle; start() must STILL wait for server/hello.
  await new Promise((r) => setTimeout(r, 15));
  assert.equal(startResolved, false);
  assert.ok(createdWs.sent.some((m) => m.type === "client/hello"));

  // Deliver server/hello -> start() resolves and client/state is emitted
  await createdWs.onmessage({
    data: JSON.stringify({ type: "server/hello", payload: { name: "MA" } }),
  });
  await startPromise;
  assert.equal(startResolved, true);
  assert.ok(createdWs.sent.some((m) => m.type === "client/state" && m.payload.available === true));

  // Stream a binary PCM frame and confirm stream/clear stops the scheduled source node
  await createdWs.onmessage({
    data: JSON.stringify({
      type: "stream/start",
      payload: { player: { codec: "pcm", sample_rate: 48000, channels: 2, bit_depth: 16 } },
    }),
  });
  const frameBuf = new ArrayBuffer(9 + 8);
  const frameDv = new DataView(frameBuf);
  frameDv.setUint8(0, 4);
  player._handleBinaryFrame(frameBuf);
  assert.equal(createdSources.length, 1);

  player._handleTextMessage(JSON.stringify({ type: "stream/clear", payload: {} }));
  assert.equal(stoppedSources.length, 1);

  // Backgrounding reports available: false
  player.handleVisibilityChange(false);
  assert.ok(
    createdWs.sent.some((m) => m.type === "client/state" && m.payload.available === false)
  );

  // stop() emits client/goodbye before closing
  player.stop();
  assert.ok(
    createdWs.sent.some(
      (m) => m.type === "client/goodbye" && m.payload && m.payload.reason === "user_request"
    )
  );
});

test("MaWebRtcTransport closeSendspinChannel aborts pending openSendspinChannel cleanly", async () => {
  const transport = new MaWebRtcTransport({ remoteId: "MA-TEST-1234" });
  transport.pc = {
    createDataChannel: () => ({
      readyState: "connecting",
      close: () => {},
    }),
  };
  const pendingOpen = transport.openSendspinChannel({});
  transport.closeSendspinChannel();
  await assert.rejects(pendingOpen, /Sendspin DataChannel closed/);
});

test("MaSendspinPlayer handles server/hello, stream/start, server/command, and stream/end", () => {
  const sent = [];
  const statuses = [];
  const player = new MaSendspinPlayer({
    clientId: "ma-tg-test1234",
    onStatusChange: (st) => statuses.push(st),
  });
  player._sendText = (txt) => sent.push(JSON.parse(txt));

  player._handleTextMessage(JSON.stringify({ type: "server/hello", payload: { name: "MA" } }));
  assert.ok(sent.some((m) => m.type === "client/state" && m.payload.available === true));

  player._handleTextMessage(
    JSON.stringify({
      type: "stream/start",
      payload: { player: { codec: "pcm", sample_rate: 48000, channels: 2, bit_depth: 16 } },
    })
  );
  assert.equal(player.streamFormat.sampleRate, 48000);
  assert.equal(player.streamFormat.channels, 2);

  player._handleTextMessage(
    JSON.stringify({
      type: "server/command",
      payload: { player: { command: "volume", volume: 42 } },
    })
  );
  assert.equal(player.volume, 42);

  player._handleTextMessage(
    JSON.stringify({
      type: "server/command",
      payload: { player: { command: "mute", mute: true } },
    })
  );
  assert.equal(player.muted, true);
  assert.equal(sent[sent.length - 1].payload.player.muted, true);

  player._handleTextMessage(JSON.stringify({ type: "stream/end", payload: {} }));
  assert.equal(player.streamFormat, null);
  assert.ok(statuses.length >= 1);
});

test("Sendspin naming helpers formatPlatformLabel, buildDefaultDeviceName, and resolveDeviceName identify devices", () => {
  assert.equal(formatPlatformLabel("ios"), "iOS");
  assert.equal(formatPlatformLabel("android"), "Android");
  assert.equal(formatPlatformLabel("macos"), "macOS");
  assert.equal(formatPlatformLabel("tdesktop"), "Desktop");
  assert.equal(formatPlatformLabel("weba"), "Web");
  assert.equal(formatPlatformLabel("unknown"), "Browser");

  assert.equal(
    buildDefaultDeviceName({
      user: { first_name: "Mikhail", username: "mikh" },
      isGuest: false,
      platform: "ios",
      clientId: "ma-tg-a1b2c3d4",
    }),
    "Telegram · Mikhail (iOS · #a1b2)"
  );
  assert.equal(
    buildDefaultDeviceName({
      user: { username: "alice" },
      isGuest: false,
      platform: "tdesktop",
      clientId: "ma-tg-9f031122",
    }),
    "Telegram · @alice (Desktop · #9f03)"
  );
  assert.equal(
    buildDefaultDeviceName({
      user: { first_name: "Bob" },
      isGuest: true,
      platform: "android",
      clientId: "ma-tg-9f031122",
    }),
    "Telegram · Guest (Android · #9f03)"
  );
  assert.equal(
    buildDefaultDeviceName({
      user: null,
      isGuest: false,
      platform: "",
      clientId: "ma-tg-deadbeef",
    }),
    "Telegram · Browser (#dead)"
  );

  assert.equal(
    resolveDeviceName({
      customName: "  Living Room iPad  ",
      user: { first_name: "Mikhail" },
      isGuest: false,
      platform: "ios",
      clientId: "ma-tg-a1b2c3d4",
    }),
    "Living Room iPad"
  );
  assert.equal(
    resolveDeviceName({
      customName: "   ",
      user: { first_name: "Mikhail" },
      isGuest: false,
      platform: "ios",
      clientId: "ma-tg-a1b2c3d4",
    }),
    "Telegram · Mikhail (iOS · #a1b2)"
  );

  const player = new MaSendspinPlayer({ clientId: "ma-tg-a1b2c3d4", name: "Initial" });
  player.setDeviceName("Bedroom Phone");
  assert.equal(player.name, "Bedroom Phone");
});

test("getTransferablePlayers, isPlayerAvailable, and sortPlayersForPicker exclude and visually distinguish offline players", () => {
  const players = [
    { player_id: "ma-tg-self", display_name: "Telegram · Phone", available: false, enabled: true },
    { player_id: "p1", display_name: "Living", available: true, enabled: true },
    { player_id: "p2", display_name: "Kitchen", available: true, enabled: true },
    { player_id: "p3", display_name: "Bedroom", available: false, enabled: true },
    { player_id: "p4", display_name: "Disabled", available: true, enabled: false },
  ];
  assert.equal(isPlayerAvailable(players[0]), false);
  assert.equal(isPlayerAvailable(players[1]), true);
  assert.equal(isPlayerAvailable(players[4]), false);
  assert.equal(isPlayerAvailable(null), false);

  const transferable = JSON.parse(JSON.stringify(getTransferablePlayers(players, "p1")));
  assert.deepEqual(
    transferable.map((p) => p.player_id),
    ["p2"]
  );

  const sortedOfflineSelf = sortPlayersForPicker(players, "ma-tg-self");
  assert.deepEqual(
    sortedOfflineSelf.map((p) => p.player_id),
    ["p2", "p1", "ma-tg-self", "p3", "p4"]
  );

  const onlinePlayers = players.map((p) =>
    p.player_id === "ma-tg-self" ? { ...p, available: true } : p
  );
  const sortedOnlineSelf = sortPlayersForPicker(onlinePlayers, "ma-tg-self");
  assert.equal(sortedOnlineSelf[0].player_id, "ma-tg-self");

  const css = readFileSync(resolve(MINIAPP_DIR, "app.css"), "utf8");
  assert.ok(css.includes(".list-row.is-offline"));
  assert.ok(css.includes(".offline-badge"));
  assert.ok(css.includes(".player-pill-state.is-offline"));
});

test("party token bucket tracks usage and timed refill", () => {
  const bucket = createPartyTokenBucket(2, 10, 1000);
  const first = consumePartyToken(bucket, 2000);
  assert.equal(first.allowed, true);
  assert.equal(first.bucket.remaining, 1);

  const second = consumePartyToken(first.bucket, 3000);
  assert.equal(second.allowed, true);
  assert.equal(second.bucket.remaining, 0);

  const blocked = consumePartyToken(second.bucket, 4000);
  assert.equal(blocked.allowed, false);
  assert.equal(blocked.bucket.remaining, 0);

  const refilled = consumePartyToken(blocked.bucket, 1000 + 600000);
  assert.equal(refilled.allowed, true);
  assert.equal(refilled.bucket.remaining, 0);
});

test("MA party UI gates and upgrades stale guest sessions", () => {
  assert.equal(shouldActivateMaPartyUi({ role: "guest", username: "party_guest" }), true);
  assert.equal(shouldActivateMaPartyUi({ role: "guest", username: "telegram_party_guest" }), false);
  assert.equal(shouldActivateMaPartyUi({ role: "admin", username: "party_guest" }), false);
  assert.equal(shouldActivateMaPartyUi(null), false);

  assert.equal(
    shouldUpgradeGuestSessionToTelegramUser({ joinCode: false, isGuest: true, hasInitData: true }),
    true
  );
  assert.equal(
    shouldUpgradeGuestSessionToTelegramUser({ joinCode: true, isGuest: true, hasInitData: true }),
    false
  );
  assert.equal(
    shouldUpgradeGuestSessionToTelegramUser({ joinCode: false, isGuest: false, hasInitData: true }),
    false
  );
  assert.equal(
    shouldUpgradeGuestSessionToTelegramUser({ joinCode: false, isGuest: true, hasInitData: false }),
    false
  );
});

test("Party Mode visual UI covers both guest backends and distinct DOM/CSS rules", () => {
  assert.deepEqual(
    JSON.parse(JSON.stringify(resolvePartyUiMode({ role: "guest", username: "party_guest" }))),
    { partyUi: true, maPartyPlugin: true }
  );
  assert.deepEqual(
    JSON.parse(
      JSON.stringify(resolvePartyUiMode({ role: "guest", username: "telegram_party_guest" }))
    ),
    { partyUi: true, maPartyPlugin: false }
  );
  assert.deepEqual(
    JSON.parse(JSON.stringify(resolvePartyUiMode({ role: "admin", username: "admin" }))),
    { partyUi: false, maPartyPlugin: false }
  );
  assert.deepEqual(JSON.parse(JSON.stringify(resolvePartyUiMode(null))), {
    partyUi: false,
    maPartyPlugin: false,
  });

  const html = readFileSync(resolve(MINIAPP_DIR, "index.html"), "utf8");
  for (const id of [
    "partyGuestActions",
    "btnPartyRequestSong",
    "btnPartyViewQueue",
    "tabLabelPlayer",
    "tabLabelQueue",
    "tabLabelSearch",
  ]) {
    assert.ok(html.includes(id), `Expected #${id} in index.html`);
  }

  const css = readFileSync(resolve(MINIAPP_DIR, "app.css"), "utf8");
  assert.ok(css.includes(".party-mode .transport-row"));
  assert.ok(css.includes(".party-mode .volume-row"));

  const js = readFileSync(resolve(MINIAPP_DIR, "app.js"), "utf8");
  assert.ok(js.includes('"telegram/party/add_to_queue"'));
  assert.ok(js.includes('"telegram/party/boost_queue_item"'));
});

test("parseBoolPref handles persisted boolean preferences safely", () => {
  assert.equal(parseBoolPref("1"), true);
  assert.equal(parseBoolPref("true"), true);
  assert.equal(parseBoolPref("0"), false);
  assert.equal(parseBoolPref("false"), false);
  assert.equal(parseBoolPref("", false), false);
  assert.equal(parseBoolPref("", true), true);
  assert.equal(parseBoolPref(null, true), true);
  assert.equal(parseBoolPref("unexpected", false), false);
});

test("MaSendspinPlayer keeps background audio when pauseInBackground is false and handles OS interruption", async () => {
  const createdSources = [];
  const stoppedSources = [];
  let createdCtx = null;

  class FakeAudioContext {
    constructor() {
      this.state = "running";
      this.currentTime = 0;
      this.destination = {};
      this.onstatechange = null;
      this.suspendCalls = 0;
      this.resumeCalls = 0;
      this.failResume = false;
      createdCtx = this;
    }
    createGain() {
      return {
        connect: () => {},
        gain: { setValueAtTime: () => {} },
      };
    }
    createBuffer(ch, frames, rate) {
      return { duration: frames / rate, copyToChannel: () => {} };
    }
    createBufferSource() {
      const src = {
        buffer: null,
        onended: null,
        connect: () => {},
        start: () => {},
        stop: () => stoppedSources.push(src),
        disconnect: () => {},
      };
      createdSources.push(src);
      return src;
    }
    async suspend() {
      this.suspendCalls += 1;
      this.state = "suspended";
    }
    async resume() {
      this.resumeCalls += 1;
      if (this.failResume) {
        throw new Error("gesture required");
      }
      this.state = "running";
    }
    async close() {
      this.state = "closed";
    }
  }

  let createdWs = null;
  const FakeSendspinWs = createFakeWsClass({
    onInstance: (ws) => {
      createdWs = ws;
      const origSend = ws.send.bind(ws);
      ws.send = (raw) => {
        origSend(raw);
        if (JSON.parse(raw).type === "auth") {
          queueMicrotask(() => ws.onmessage({ data: JSON.stringify({ type: "auth_ok" }) }));
        }
      };
    },
  });

  let resumePromptCount = 0;
  const player = new MaSendspinPlayer({
    clientId: "ma-tg-bg1234",
    pauseInBackground: false,
    WebSocketClass: FakeSendspinWs,
    AudioContextClass: FakeAudioContext,
    onResumeNeeded: () => {
      resumePromptCount += 1;
    },
  });

  const startPromise = player.start({
    mode: "direct",
    wsUrl: "wss://ma.example.com/sendspin",
    token: "jwt",
  });
  await new Promise((r) => setTimeout(r, 15));
  await createdWs.onmessage({ data: JSON.stringify({ type: "server/hello", payload: {} }) });
  await startPromise;
  await createdWs.onmessage({
    data: JSON.stringify({
      type: "stream/start",
      payload: { player: { codec: "pcm", sample_rate: 48000, channels: 2, bit_depth: 16 } },
    }),
  });

  const frameBuf = new ArrayBuffer(9 + 8);
  new DataView(frameBuf).setUint8(0, 4);
  player._handleBinaryFrame(frameBuf);
  assert.equal(createdSources.length, 1);

  const countUnavailable = () =>
    createdWs.sent.filter((m) => m.type === "client/state" && m.payload.available === false).length;

  // With pauseInBackground = false, going to background keeps streaming
  player.handleVisibilityChange(false);
  assert.equal(stoppedSources.length, 0);
  assert.equal(createdCtx.suspendCalls, 0);
  assert.equal(countUnavailable(), 0);
  assert.equal(player.status, "streaming");

  // Seamless return while AudioContext is still running
  player.handleVisibilityChange(true);
  assert.equal(createdCtx.resumeCalls, 0);
  assert.equal(player.status, "streaming");

  // OS-initiated interruption (e.g. iOS lock screen) reports unavailable & pauses
  createdCtx.state = "interrupted";
  createdCtx.onstatechange();
  assert.equal(stoppedSources.length, 1);
  assert.equal(countUnavailable(), 1);
  assert.equal(player.status, "paused");

  // Returning to foreground resumes AudioContext and restores streaming
  player.handleVisibilityChange(true);
  await new Promise((r) => setTimeout(r, 10));
  assert.equal(createdCtx.resumeCalls, 1);
  assert.equal(player.status, "streaming");
  const availTrueCount = createdWs.sent.filter(
    (m) => m.type === "client/state" && m.payload.available === true
  ).length;
  assert.ok(availTrueCount >= 2);

  // If resume() fails, player stays paused/unavailable and notifies onResumeNeeded
  createdCtx.state = "suspended";
  createdCtx.onstatechange();
  createdCtx.failResume = true;
  player.handleVisibilityChange(true);
  await new Promise((r) => setTimeout(r, 10));
  assert.equal(resumePromptCount, 1);
  assert.equal(player.status, "paused");

  // Dynamic toggle back to foreground-only pauses immediately on background
  player.setPauseInBackground(true);
  createdCtx.state = "running";
  player.handleVisibilityChange(false);
  assert.equal(createdCtx.suspendCalls, 1);

  player.stop();
});

test("syncMediaSession and clearMediaSession manage metadata, position, and action handlers", () => {
  class FakeMediaMetadata {
    constructor(init) {
      Object.assign(this, init);
    }
  }
  const registered = new Map();
  let lastPosition = null;
  const mediaSession = {
    metadata: null,
    playbackState: "none",
    setPositionState: (pos) => {
      lastPosition = pos;
    },
    setActionHandler: (action, fn) => {
      if (action === "stop") {
        throw new TypeError("Unsupported action");
      }
      registered.set(action, fn);
    },
  };

  const playFn = () => {};
  const pauseFn = () => {};
  const ok = syncMediaSession(
    mediaSession,
    FakeMediaMetadata,
    {
      title: "Midnight City",
      artist: "M83",
      album: "Hurry Up",
      artworkUrl: "https://ma.example.com/art.jpg",
      playbackState: "playing",
      duration: 243,
      position: 500,
    },
    { play: playFn, pause: pauseFn, nexttrack: () => {}, previoustrack: () => {}, stop: () => {} }
  );

  assert.equal(ok, true);
  assert.equal(mediaSession.playbackState, "playing");
  assert.equal(mediaSession.metadata.title, "Midnight City");
  assert.equal(mediaSession.metadata.artist, "M83");
  assert.deepEqual(mediaSession.metadata.artwork, [{ src: "https://ma.example.com/art.jpg" }]);
  assert.deepEqual(lastPosition, { duration: 243, playbackRate: 1, position: 243 });
  assert.equal(registered.get("play"), playFn);
  assert.equal(registered.get("pause"), pauseFn);

  clearMediaSession(mediaSession);
  assert.equal(mediaSession.playbackState, "none");
  assert.equal(mediaSession.metadata, null);
  assert.equal(registered.get("play"), null);
  assert.equal(registered.get("pause"), null);

  assert.equal(syncMediaSession(null, FakeMediaMetadata, {}, {}), false);
});
