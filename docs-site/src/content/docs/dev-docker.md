---
title: Local Docker
description: Run Music Assistant 2.11+ with the local Telegram provider mounted via Docker Compose.
---

Run a complete Music Assistant instance locally with `provider/` symlinked directly into `music_assistant/providers/telegram` — no image rebuild required.

## Prerequisites

- [Docker](https://docs.docker.com/get-docker/) and Docker Compose v2

## Quick Start

```bash
docker compose -f docker-compose.dev.yml up
```

Open **http://localhost:8095** in your browser.

## First Run & Adding the Provider

1. Create your local Music Assistant admin user in the onboarding wizard (stored in `.ma-data/`).
2. Go to **Settings → Plugins → Add** (or **Settings → Providers**).
3. Select **Telegram** (pre-loaded from `./provider/`) and follow the 3-step setup flow.

:::tip
If you test playback on physical LAN speakers from Docker and speakers stay silent, inspect `core.streams.values.publish_ip` or run **Diagnostics** on the **Telegram Connect** page. In bridge mode, Docker can advertise `172.x.x.x` instead of your host's LAN IP (see [Troubleshooting](/ma-provider-telegram/known-issues/)).
:::

## Container Commands

| Action | Command |
| --- | --- |
| Start foreground | `docker compose -f docker-compose.dev.yml up` |
| Start background | `docker compose -f docker-compose.dev.yml up -d` |
| Stop | `docker compose -f docker-compose.dev.yml down` |
| Restart after code edits | `docker compose -f docker-compose.dev.yml restart` |
| Follow logs | `docker compose -f docker-compose.dev.yml logs -f` |
| Reset local MA state | `rm -rf .ma-data/` and start again |

## Updating Provider Code & Persistence

- Code under `provider/` is bind-mounted into the container — after editing Python files or Mini App assets, simply run `docker compose -f docker-compose.dev.yml restart`.
- All Music Assistant state, provider credentials, and caches persist across restarts inside `.ma-data/` (gitignored).
