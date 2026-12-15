"""Provider page UI and API handler for ``Telegram Connect`` inside Music Assistant."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import aiohttp
from aiohttp import web
from music_assistant_models.auth import UserRole
from music_assistant_models.errors import MusicAssistantError

from music_assistant.controllers.webserver.helpers.auth_middleware import get_current_user

if TYPE_CHECKING:
    from .provider import TelegramProvider

NO_STORE_HEADERS: dict[str, str] = {"Cache-Control": "no-store"}

CONNECT_PAGE_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Telegram Connect · Music Assistant</title>
<style>
  :root {
    color-scheme: light dark;
    --bg: #0f172a;
    --card: #1e293b;
    --surface: #0b1220;
    --text: #f8fafc;
    --hint: #94a3b8;
    --accent: #229ed9;
    --ok: #10b981;
    --warn: #f59e0b;
    --err: #ef4444;
    --border: rgba(148, 163, 184, 0.22);
  }
  @media (prefers-color-scheme: light) {
    :root {
      --bg: #f1f5f9;
      --card: #ffffff;
      --surface: #f8fafc;
      --text: #0f172a;
      --hint: #475569;
      --border: rgba(15, 23, 42, 0.14);
    }
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    padding: 24px 16px 48px;
    background: var(--bg);
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    line-height: 1.45;
  }
  .wrap { max-width: 780px; margin: 0 auto; display: grid; gap: 16px; }
  .header { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; }
  .header h1 { margin: 0; font-size: 1.4rem; }
  .header p { margin: 4px 0 0; color: var(--hint); font-size: 0.92rem; }
  .card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 18px;
    display: grid;
    gap: 12px;
  }
  .card h2 { margin: 0; font-size: 1.05rem; }
  .kv-grid { display: grid; gap: 8px; }
  .kv-row {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: 8px;
    padding: 8px 10px;
    border-radius: 10px;
    background: var(--surface);
    font-size: 0.9rem;
  }
  .kv-key { color: var(--hint); font-weight: 600; }
  .kv-val { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; word-break: break-all; }
  .btn-row { display: flex; flex-wrap: wrap; gap: 8px; }
  button, a.btn {
    border: 1px solid var(--border);
    border-radius: 10px;
    background: var(--surface);
    color: var(--text);
    padding: 9px 14px;
    font-size: 0.88rem;
    font-weight: 600;
    cursor: pointer;
    text-decoration: none;
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }
  button.primary { background: var(--accent); color: #ffffff; border-color: transparent; }
  button.danger { color: var(--err); }
  button:disabled { opacity: 0.6; cursor: default; }
  .checks { display: grid; gap: 8px; }
  .check-item {
    display: flex;
    align-items: flex-start;
    gap: 10px;
    padding: 10px 12px;
    border-radius: 10px;
    background: var(--surface);
    font-size: 0.9rem;
  }
  .badge {
    font-size: 0.72rem;
    font-weight: 700;
    text-transform: uppercase;
    padding: 2px 7px;
    border-radius: 999px;
    flex-shrink: 0;
    margin-top: 2px;
  }
  .badge.ok { background: rgba(16, 185, 129, 0.18); color: var(--ok); }
  .badge.warn { background: rgba(245, 158, 11, 0.2); color: var(--warn); }
  .badge.error { background: rgba(239, 68, 68, 0.2); color: var(--err); }
  .user-list { display: flex; flex-wrap: wrap; gap: 8px; }
  .user-chip {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    padding: 6px 10px;
    border-radius: 999px;
    background: var(--surface);
    border: 1px solid var(--border);
    font-size: 0.88rem;
  }
  .user-chip button { padding: 2px 7px; border-radius: 999px; font-size: 0.78rem; }
  .invite-box {
    display: grid;
    gap: 8px;
    padding: 12px;
    border-radius: 10px;
    background: var(--surface);
    border: 1px dashed var(--accent);
  }
  .invite-box input {
    width: 100%;
    padding: 8px 10px;
    border-radius: 8px;
    border: 1px solid var(--border);
    background: var(--card);
    color: var(--text);
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 0.85rem;
  }
  .banner {
    padding: 10px 12px;
    border-radius: 10px;
    font-size: 0.88rem;
    background: rgba(34, 158, 217, 0.16);
  }
  .muted { color: var(--hint); font-size: 0.86rem; margin: 0; }
  [hidden] { display: none !important; }
</style>
</head>
<body>
  <div class="wrap">
    <div class="header">
      <div>
        <h1>Telegram Connect</h1>
        <p>Manage connection modes, 1-click user invites, and live self-diagnostics.</p>
      </div>
      <div class="btn-row">
        <button type="button" id="btnRefresh">Refresh</button>
        <button type="button" class="primary" id="btnSyncBot">Sync Bot Menu</button>
      </div>
    </div>

    <div class="banner" id="notice" hidden></div>

    <section class="card">
      <h2>Connection Status</h2>
      <div class="kv-grid" id="statusGrid"></div>
      <div class="btn-row">
        <button type="button" id="btnCopyUrl" hidden>Copy Mini App URL</button>
        <a class="btn" id="btnOpenUrl" href="#" target="_blank" rel="noopener noreferrer" hidden>Open Mini App</a>
      </div>
    </section>

    <section class="card">
      <div class="header">
        <h2>Self-Diagnostics</h2>
        <button type="button" class="primary" id="btnRunDiag">Run Self-Check</button>
      </div>
      <div class="checks" id="diagList">
        <p class="muted">Click Run Self-Check to test Bot API reachability, Mini App TLS, Remote Access, and LAN streamserver IP.</p>
      </div>
    </section>

    <section class="card">
      <div class="header">
        <h2>Authorized Users &amp; 1-Click Invites</h2>
        <button type="button" class="primary" id="btnInvite">Create 10-min Invite Link</button>
      </div>
      <div class="user-list" id="userList"></div>
      <div class="invite-box" id="inviteBox" hidden>
        <strong id="inviteTitle">One-time invite link</strong>
        <input type="text" id="inviteInput" readonly />
        <div class="btn-row">
          <button type="button" id="btnCopyInvite">Copy Link</button>
          <a class="btn" id="btnOpenInvite" href="#" target="_blank" rel="noopener noreferrer">Open in Telegram</a>
        </div>
      </div>
    </section>

    <section class="card">
      <div class="header">
        <h2>Party Mode (Guest Access)</h2>
        <div class="btn-row">
          <button type="button" class="primary" id="btnPartyStart">Start Party Code</button>
          <button type="button" class="danger" id="btnPartyRevoke">Revoke Guests</button>
        </div>
      </div>
      <p class="muted" id="partyStatusText">Checking Party Mode status...</p>
      <div class="invite-box" id="partyBox" hidden>
        <strong id="partyTitle">Active party code</strong>
        <input type="text" id="partyInput" readonly />
        <div class="btn-row">
          <button type="button" id="btnCopyParty">Copy Guest Link</button>
          <a class="btn" id="btnOpenParty" href="#" target="_blank" rel="noopener noreferrer" hidden>Open in Telegram</a>
          <a class="btn" id="btnOpenWebParty" href="#" target="_blank" rel="noopener noreferrer" hidden>Open Web Party</a>
        </div>
      </div>
    </section>
  </div>

<script>
(function () {
  "use strict";
  let currentMiniappUrl = "";

  function el(id) { return document.getElementById(id); }

  function showNotice(msg) {
    const box = el("notice");
    box.textContent = msg;
    box.hidden = false;
  }

  async function api(path, method, payload) {
    const opts = { method: method || "GET", headers: {} };
    if (payload !== undefined) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(payload);
    }
    const resp = await fetch("./" + path, opts);
    const data = await resp.json().catch(function () { return {}; });
    if (!resp.ok) {
      throw new Error(data.error || ("HTTP " + resp.status));
    }
    return data;
  }

  function copyValue(text, inputEl) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () {
        showNotice("Copied to clipboard.");
      }).catch(function () {
        fallbackCopy(inputEl);
      });
      return;
    }
    fallbackCopy(inputEl);
  }

  function fallbackCopy(inputEl) {
    if (!inputEl) return;
    inputEl.focus();
    inputEl.select();
    try {
      document.execCommand("copy");
      showNotice("Copied to clipboard.");
    } catch (_) {
      showNotice("Select and copy the URL manually.");
    }
  }

  function addKvRow(container, key, value) {
    const row = document.createElement("div");
    row.className = "kv-row";
    const k = document.createElement("span");
    k.className = "kv-key";
    k.textContent = key;
    const v = document.createElement("span");
    v.className = "kv-val";
    v.textContent = value;
    row.appendChild(k);
    row.appendChild(v);
    container.appendChild(row);
  }

  function renderUsers(ids) {
    const list = el("userList");
    list.textContent = "";
    if (!Array.isArray(ids) || !ids.length) {
      const p = document.createElement("p");
      p.className = "muted";
      p.textContent = "No Telegram users authorized yet (fail-closed). Generate a 1-click invite below.";
      list.appendChild(p);
      return;
    }
    ids.forEach(function (uid) {
      const chip = document.createElement("span");
      chip.className = "user-chip";
      const txt = document.createElement("span");
      txt.textContent = "ID " + uid;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "danger";
      btn.textContent = "Remove";
      btn.addEventListener("click", async function () {
        btn.disabled = true;
        try {
          const res = await api("api/users/remove", "POST", { user_id: uid });
          renderUsers(res.allowed_user_ids || []);
          showNotice("Removed Telegram user " + uid + ".");
        } catch (err) {
          showNotice("Failed to remove user: " + err.message);
        } finally {
          btn.disabled = false;
        }
      });
      chip.appendChild(txt);
      chip.appendChild(btn);
      list.appendChild(chip);
    });
  }

  function renderStatus(data) {
    const grid = el("statusGrid");
    grid.textContent = "";
    addKvRow(grid, "Bot Username", data.bot_username ? "@" + data.bot_username : "Not connected");
    addKvRow(grid, "Polling", data.polling_active ? "Active" : "Stopped");
    addKvRow(grid, "Connection Mode", data.connection_mode || "auto");
    addKvRow(grid, "Mini App URL", data.miniapp_url || "Not configured (bot-only)");
    addKvRow(
      grid,
      "MA Remote Access",
      data.remote_id
        ? data.remote_id + (data.remote_connected ? " (connected)" : " (disconnected)")
        : "Disabled"
    );
    addKvRow(grid, "Streamserver Publish IP", data.publish_ip || "Auto / unknown");

    currentMiniappUrl = data.miniapp_url || "";
    el("btnCopyUrl").hidden = !currentMiniappUrl;
    el("btnOpenUrl").hidden = !currentMiniappUrl;
    if (currentMiniappUrl) {
      el("btnOpenUrl").href = currentMiniappUrl;
    }
    renderUsers(data.allowed_user_ids || []);
    renderParty(Boolean(data.party_mode_enabled), data.party || {});
  }

  function renderParty(enabled, party) {
    const statusEl = el("partyStatusText");
    const btnStart = el("btnPartyStart");
    const btnRevoke = el("btnPartyRevoke");
    const box = el("partyBox");
    if (!enabled) {
      statusEl.textContent = "Party Mode is disabled. Enable it in Settings -> Plugins -> Telegram.";
      btnStart.disabled = true;
      btnRevoke.disabled = true;
      box.hidden = true;
      return;
    }
    btnStart.disabled = false;
    btnRevoke.disabled = false;
    if (party && party.active && party.code) {
      statusEl.textContent = "Active guest join code: " + party.code;
      const shareUrl = party.telegram_start_url || party.join_url || party.code;
      el("partyTitle").textContent = "Guest join code: " + party.code;
      el("partyInput").value = shareUrl;
      const openBtn = el("btnOpenParty");
      if (party.telegram_start_url) {
        openBtn.href = party.telegram_start_url;
        openBtn.hidden = false;
      } else {
        openBtn.hidden = true;
      }
      const openWebBtn = el("btnOpenWebParty");
      if (party.web_party_url) {
        openWebBtn.href = party.web_party_url;
        openWebBtn.hidden = false;
      } else {
        openWebBtn.hidden = true;
      }
      box.hidden = false;
    } else {
      statusEl.textContent = "Party Mode enabled. Click Start Party Code to create a guest link.";
      box.hidden = true;
    }
  }

  async function loadStatus() {
    try {
      const data = await api("api/status", "GET");
      renderStatus(data);
    } catch (err) {
      showNotice("Failed to load status: " + err.message);
    }
  }

  async function runDiagnostics() {
    const btn = el("btnRunDiag");
    btn.disabled = true;
    const list = el("diagList");
    list.textContent = "Running checks...";
    try {
      const data = await api("api/diagnostics", "POST", {});
      list.textContent = "";
      (data.checks || []).forEach(function (chk) {
        const item = document.createElement("div");
        item.className = "check-item";
        const badge = document.createElement("span");
        badge.className = "badge " + (chk.status || "warn");
        badge.textContent = chk.status || "warn";
        const msg = document.createElement("span");
        msg.textContent = chk.message || "";
        item.appendChild(badge);
        item.appendChild(msg);
        list.appendChild(item);
      });
    } catch (err) {
      list.textContent = "";
      showNotice("Self-check failed: " + err.message);
    } finally {
      btn.disabled = false;
    }
  }

  el("btnRefresh").addEventListener("click", loadStatus);
  el("btnRunDiag").addEventListener("click", runDiagnostics);
  el("btnCopyUrl").addEventListener("click", function () {
    if (currentMiniappUrl) copyValue(currentMiniappUrl, null);
  });
  el("btnSyncBot").addEventListener("click", async function () {
    const btn = el("btnSyncBot");
    btn.disabled = true;
    try {
      const res = await api("api/sync-bot", "POST", {});
      showNotice(res.ok ? "Synced Telegram Menu Button & commands." : "Bot sync failed.");
    } catch (err) {
      showNotice("Sync error: " + err.message);
    } finally {
      btn.disabled = false;
    }
  });
  el("btnInvite").addEventListener("click", async function () {
    const btn = el("btnInvite");
    btn.disabled = true;
    try {
      const res = await api("api/invite", "POST", {});
      el("inviteInput").value = res.invite_url || "";
      el("btnOpenInvite").href = res.invite_url || "#";
      el("inviteTitle").textContent =
        "Single-use invite link (valid " + Math.round((res.expires_in || 600) / 60) + " min)";
      el("inviteBox").hidden = false;
    } catch (err) {
      showNotice("Invite failed: " + err.message);
    } finally {
      btn.disabled = false;
    }
  });
  el("btnCopyInvite").addEventListener("click", function () {
    copyValue(el("inviteInput").value, el("inviteInput"));
  });
  el("btnPartyStart").addEventListener("click", async function () {
    const btn = el("btnPartyStart");
    btn.disabled = true;
    try {
      const res = await api("api/party/start", "POST", {});
      renderParty(true, res);
      showNotice("Party Mode guest code active: " + (res.code || ""));
    } catch (err) {
      showNotice("Party Mode error: " + err.message);
    } finally {
      btn.disabled = false;
    }
  });
  el("btnPartyRevoke").addEventListener("click", async function () {
    const btn = el("btnPartyRevoke");
    btn.disabled = true;
    try {
      const res = await api("api/party/revoke", "POST", {});
      renderParty(true, { active: false });
      showNotice(
        "Revoked " + (res.codes_revoked || 0) + " code(s) and " + (res.tokens_revoked || 0) + " guest session(s)."
      );
    } catch (err) {
      showNotice("Revoke error: " + err.message);
    } finally {
      btn.disabled = false;
    }
  });
  el("btnCopyParty").addEventListener("click", function () {
    copyValue(el("partyInput").value, el("partyInput"));
  });

  loadStatus();
})();
</script>
</body>
</html>
"""


def _method_not_allowed(allowed: str) -> web.Response:
    """Return a 405 Method Not Allowed response with ``Allow`` and ``no-store``."""
    return web.Response(
        status=405,
        text="Method Not Allowed",
        headers={"Allow": allowed, **NO_STORE_HEADERS},
    )


async def _handle_remove_user_request(
    provider: TelegramProvider,
    request: web.Request,
) -> web.Response:
    """Validate JSON body and revoke one Telegram user ID from the allowlist."""
    try:
        body: Any = await request.json()
    except ValueError, aiohttp.ContentTypeError:
        return web.json_response(
            {"error": "Invalid JSON body"}, status=400, headers=NO_STORE_HEADERS
        )
    user_id = body.get("user_id") if isinstance(body, dict) else None
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0:
        return web.json_response(
            {"error": "Positive integer user_id is required"},
            status=400,
            headers=NO_STORE_HEADERS,
        )
    return web.json_response(
        {"allowed_user_ids": provider.remove_allowed_user(user_id)},
        headers=NO_STORE_HEADERS,
    )


async def _handle_connect_post(
    provider: TelegramProvider,
    request: web.Request,
    clean_path: str,
) -> web.StreamResponse:
    """Dispatch POST JSON actions for the ``Telegram Connect`` provider page."""
    if clean_path == "api/diagnostics":
        return web.json_response(await provider.run_diagnostics(), headers=NO_STORE_HEADERS)
    if clean_path == "api/invite":
        try:
            invite_url, expires_in = provider.create_invite_link()
        except ValueError as err:
            return web.json_response({"error": str(err)}, status=400, headers=NO_STORE_HEADERS)
        return web.json_response(
            {"invite_url": invite_url, "expires_in": expires_in},
            headers=NO_STORE_HEADERS,
        )
    if clean_path == "api/users/remove":
        return await _handle_remove_user_request(provider, request)
    if clean_path == "api/party/start":
        try:
            session = await provider.party.create_session()
        except MusicAssistantError as err:
            status = 403 if "disabled" in str(err).lower() else 400
            return web.json_response({"error": str(err)}, status=status, headers=NO_STORE_HEADERS)
        return web.json_response(session, headers=NO_STORE_HEADERS)
    if clean_path == "api/party/revoke":
        try:
            revoked = await provider.party.revoke_session()
        except MusicAssistantError as err:
            return web.json_response({"error": str(err)}, status=400, headers=NO_STORE_HEADERS)
        return web.json_response(revoked, headers=NO_STORE_HEADERS)
    if clean_path == "api/sync-bot":
        ok = await provider.sync_bot_profile()
        return web.json_response({"ok": ok}, headers=NO_STORE_HEADERS)
    return web.Response(status=404, text="Not found", headers=NO_STORE_HEADERS)


async def handle_connect_page_request(
    provider: TelegramProvider,
    request: web.Request,
    path: str,
) -> web.StreamResponse:
    """Serve the ``Telegram Connect`` provider page HTML and JSON API endpoints."""
    current_user = get_current_user()
    if current_user is not None and current_user.role != UserRole.ADMIN:
        return web.json_response(
            {"error": "Admin privileges required"},
            status=403,
            headers=NO_STORE_HEADERS,
        )

    clean_path = path.strip("/")
    if clean_path in ("", "index.html"):
        if request.method not in ("GET", "HEAD"):
            return _method_not_allowed("GET, HEAD")
        return web.Response(
            text=CONNECT_PAGE_HTML,
            content_type="text/html",
            headers=NO_STORE_HEADERS,
        )

    if clean_path == "api/status":
        if request.method != "GET":
            return _method_not_allowed("GET")
        snapshot = provider.get_status_snapshot()
        snapshot["party"] = (
            await provider.party.get_status()
            if provider.is_party_mode_enabled()
            else {"active": False, "code": ""}
        )
        return web.json_response(snapshot, headers=NO_STORE_HEADERS)

    post_routes = {
        "api/diagnostics",
        "api/invite",
        "api/users/remove",
        "api/sync-bot",
        "api/party/start",
        "api/party/revoke",
    }
    if clean_path not in post_routes:
        return web.Response(status=404, text="Not found", headers=NO_STORE_HEADERS)
    if request.method != "POST":
        return _method_not_allowed("POST")
    return await _handle_connect_post(provider, request, clean_path)
