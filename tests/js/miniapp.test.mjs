import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const HERE = dirname(fileURLToPath(import.meta.url));
const MINIAPP_DIR = resolve(HERE, "..", "..", "provider", "miniapp");

function loadScriptIntoSandbox(filename, extraGlobals = {}) {
  const code = readFileSync(resolve(MINIAPP_DIR, filename), "utf8");
  const sandbox = {
    URLSearchParams,
    TextEncoder,
    TextDecoder,
    Blob,
    Uint8Array,
    Map,
    Array,
    JSON,
    Promise,
    Error,
    Number,
    String,
    Boolean,
    Math,
    Date,
    setTimeout: (...args) => {
      const t = setTimeout(...args);
      if (t && typeof t.unref === "function") t.unref();
      return t;
    },
    clearTimeout,
    setInterval: (...args) => {
      const t = setInterval(...args);
      if (t && typeof t.unref === "function") t.unref();
      return t;
    },
    clearInterval,
    atob: (b64) => Buffer.from(b64, "base64").toString("binary"),
    btoa: (bin) => Buffer.from(bin, "binary").toString("base64"),
    console,
    ...extraGlobals,
  };
  sandbox.globalThis = sandbox;
  sandbox.window = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(code, sandbox, { filename });
  return sandbox;
}

test("all miniapp JS files parse cleanly as valid scripts", () => {
  const jsFiles = readdirSync(MINIAPP_DIR).filter((name) => name.endsWith(".js"));
  assert.ok(jsFiles.includes("app.js"));
  assert.ok(jsFiles.includes("webrtc.js"));
  for (const file of jsFiles) {
    const code = readFileSync(resolve(MINIAPP_DIR, file), "utf8");
    assert.doesNotThrow(() => new vm.Script(code, { filename: file }), `Syntax error in ${file}`);
  }
});

test("MaWebRtcHelpers encode/decode base64, hex, and proxy response", async () => {
  const sb = loadScriptIntoSandbox("webrtc.js");
  const { base64ToBytes, bytesToBase64, hexToBytes, buildProxyResponse } = sb.MaWebRtcHelpers;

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

test("MaWebRtcTransport fragments large send() frames and reassembles __chunk__ responses", () => {
  const sb = loadScriptIntoSandbox("webrtc.js");
  const received = [];
  const transport = new sb.MaWebRtcTransport({
    remoteId: "MA-TEST-1234",
    onMessage: (raw) => received.push(raw),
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

  // Feed the outgoing __chunk__ frames back into _bindApiChannel to verify reassembly
  for (const frame of sentFrames) {
    transport.apiChannel.onmessage({ data: frame });
  }
  assert.deepEqual(received, [bigPayload]);
});

test("MaWebRtcTransport binary http_proxy channel reassembles header + ArrayBuffer chunks", async () => {
  const sb = loadScriptIntoSandbox("webrtc.js");
  const transport = new sb.MaWebRtcTransport({ remoteId: "MA-TEST-1234" });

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
  const sb = loadScriptIntoSandbox("webrtc.js");
  const transport = new sb.MaWebRtcTransport({ remoteId: "MA-TEST-1234" });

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

test("MaMiniAppHelpers.parseHashConfig parses rid, mount, join, and Telegram start_param", () => {
  const sb = loadScriptIntoSandbox("app.js");
  const { parseHashConfig } = sb.MaMiniAppHelpers;

  assert.deepEqual({ ...parseHashConfig("#rid=MA-1234-ABCD&mount=/custom/", "", "") }, {
    rid: "MA-1234-ABCD",
    mount: "/custom",
    joinCode: "",
  });
  assert.deepEqual(
    { ...parseHashConfig("#rid=MA-1234-ABCD&mount=/telegram&join=PARTY9", "", "") },
    {
      rid: "MA-1234-ABCD",
      mount: "/telegram",
      joinCode: "PARTY9",
    }
  );
  assert.deepEqual({ ...parseHashConfig("", "?join=CODE42", "") }, {
    rid: "",
    mount: "",
    joinCode: "CODE42",
  });
  assert.deepEqual({ ...parseHashConfig("", "", "party_GUEST7") }, {
    rid: "",
    mount: "",
    joinCode: "GUEST7",
  });
});

test("MaSendspinHelpers parse 9-byte binary headers, decode 16-bit PCM, and compute clock offset", () => {
  const sb = loadScriptIntoSandbox("sendspin.js", {
    DataView,
    Float32Array,
    Int16Array,
    ArrayBuffer,
    BigInt,
  });
  const { parseBinaryHeader, decodePcm16LeToChannels, computeClockOffsetUs, buildClientHello, buildClientState } =
    sb.MaSendspinHelpers;

  assert.equal(parseBinaryHeader(new ArrayBuffer(8)), null);

  // Build 9-byte header: type=4 (AUDIO_CHUNK), timestamp=123456789 us
  const buf = new ArrayBuffer(9 + 8);
  const dv = new DataView(buf);
  dv.setUint8(0, 4);
  dv.setBigInt64(1, 123456789n, false);
  // 2 stereo frames: (-32768, 32767) and (0, 16384)
  dv.setInt16(9, -32768, true);
  dv.setInt16(11, 32767, true);
  dv.setInt16(13, 0, true);
  dv.setInt16(15, 16384, true);

  const hdr = parseBinaryHeader(buf);
  assert.equal(hdr.messageType, 4);
  assert.equal(hdr.timestampUs, 123456789);
  assert.equal(hdr.payloadBytes.byteLength, 8);

  const channels = decodePcm16LeToChannels(hdr.payloadBytes, 2);
  assert.equal(channels.length, 2);
  assert.equal(channels[0].length, 2);
  assert.ok(Math.abs(channels[0][0] - -1.0) < 1e-4);
  assert.ok(Math.abs(channels[1][0] - 32767 / 32768) < 1e-4);
  assert.equal(channels[0][1], 0);
  assert.ok(Math.abs(channels[1][1] - 0.5) < 1e-3);

  assert.equal(computeClockOffsetUs(1000, 1520, 1540, 1040), 510);

  const hello = JSON.parse(JSON.stringify(buildClientHello("ma-tg-12345678", "Telegram Mini App")));
  assert.equal(hello.type, "client/hello");
  assert.equal(hello.payload.client_id, "ma-tg-12345678");
  assert.deepEqual(hello.payload.supported_roles, ["player@v1"]);
  assert.equal(hello.payload["player@v1_support"].supported_formats[0].codec, "pcm");
  assert.equal(hello.payload["player@v1_support"].supported_formats[0].sample_rate, 48000);

  const st = JSON.parse(JSON.stringify(buildClientState(80, false)));
  assert.equal(st.type, "client/state");
  assert.equal(st.payload.available, true);
  assert.deepEqual(st.payload.player, { volume: 80, muted: false, static_delay_ms: 0 });
});

test("MaSendspinPlayer handles server/hello, stream/start, server/command, and stream/end", () => {
  const sb = loadScriptIntoSandbox("sendspin.js", {
    DataView,
    Float32Array,
    Int16Array,
    ArrayBuffer,
    BigInt,
  });
  const sent = [];
  const statuses = [];
  const player = new sb.MaSendspinPlayer({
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
