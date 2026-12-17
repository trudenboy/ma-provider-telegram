---
title: Провайдер Telegram для Music Assistant
description: Управление Music Assistant из Telegram через бота без вебхуков, HTML-виджеты Bot API 10.4, режим вечеринки и Mini App пульт со встроенным звуком Sendspin.
---

<img src="https://raw.githubusercontent.com/trudenboy/ma-provider-telegram/dev/provider/icon.svg" alt="Telegram" style="width: 72px; float: right; margin: 0 0 1rem 1.5rem;" />

> Управляйте Music Assistant 2.11+ из Telegram: бот на long polling без белого IP, интерактивные команды и живые HTML-виджеты в чате, гостевой режим Party Mode, Mini App пульт со встроенным звуком Sendspin (через WebRTC Remote Access или прямой HTTPS), привязка в 1 клик и страница **Telegram Connect**.

[![CI](https://github.com/trudenboy/ma-provider-telegram/actions/workflows/test.yml/badge.svg)](https://github.com/trudenboy/ma-provider-telegram/actions/workflows/test.yml)
[![Release](https://img.shields.io/github/v/release/trudenboy/ma-provider-telegram?display_name=tag)](https://github.com/trudenboy/ma-provider-telegram/releases/latest)
[![License](https://img.shields.io/github/license/trudenboy/ma-provider-telegram)](https://github.com/trudenboy/ma-provider-telegram/blob/dev/LICENSE)
[![Music Assistant](https://img.shields.io/badge/Music%20Assistant-provider-9070B8?logo=python&logoColor=white)](https://www.music-assistant.io/)
[![Stars](https://img.shields.io/github/stars/trudenboy/ma-provider-telegram?style=flat&logo=github)](https://github.com/trudenboy/ma-provider-telegram/stargazers)

<div class="topic-pills"> <code>music-assistant</code> <code>home-assistant</code> <code>python</code> <code>plugin-provider</code> <code>telegram</code> <code>telegram-bot</code> <code>telegram-mini-app</code> <code>webrtc</code> <code>smart-home</code> <code>remote-control</code></div>

Создан и поддерживается [TrudenBoy](https://github.com/TrudenBoy). Также доступно на [English](/ma-provider-telegram/).

**Связанные провайдеры:** [Web Kiosk](https://github.com/trudenboy/ma-provider-web-kiosk) · [FastMCP Server](https://github.com/trudenboy/ma-provider-mcp)

## Возможности версии v1.0.0

- **Бот на long polling без вебхуков:** работает внутри Music Assistant через `self.mass.http_session` напрямую с `api.telegram.org` — проброс портов, внешний IP и отдельный сервер бота не нужны.
- **Привязка Telegram в 1 клик и пошаговый мастер настройки:** зашифрованное хранение `Bot Token`, привязка по одноразовой ссылке (`t.me/<bot>?start=pair_...`) с запасным сценарием при таймауте, русская и английская локализации, а также автоматическая синхронизация команд и кнопки меню бота (`setMyCommands`, `setChatMenuButton`).
- **Mini App пульт и встроенный звук Sendspin:** экраны *Сейчас играет*, *Очередь*, *Поиск и недавнее*, *Выбор плеера*, постоянная панель мини-плеера, кнопка **Слушать здесь** (потоковое аудио Sendspin на переднем плане), восстановление после `activated`/`deactivated`, кэширование JWT в `SecureStorage` и проверка `X-Telegram-Init-Data` (HMAC-SHA256).
- **Zero-Config Remote Access и Прямой HTTPS:** работает как через встроенный WebRTC-шлюз Music Assistant 2.11 (`#rid=MA-XXXX-XXXX` на GitHub Pages), так и напрямую через ваш HTTPS reverse proxy.
- **Встроенная страница Telegram Connect:** отдельная страница в боковом меню Music Assistant со статусом подключения, самодиагностикой (включая проверку Docker `publish_ip`), генератором одноразовых ссылок-приглашений на 10 минут, управлением Party Mode и списком допущенных пользователей.
- **Команды в чате, HTML-виджеты и Party Mode:** `/start`, `/status`, `/now` (интерактивная клавиатура), `/widget` (живой HTML-виджет Bot API 10.4 с переходом на `/now` при отсутствии поддержки), `/players`, `/search <запрос>`, `/invite` и `/party` (временный доступ гостей с ролью `GUEST`) — доступ закрыт по умолчанию (`fail-closed`).

## Сравнение режимов подключения

| Режим | Для каких сценариев подходит | Транспорт Mini App | Что требуется от сети |
| --- | --- | --- | --- |
| **Авто** (`auto`) | Большинство установок | Прямой HTTPS (если настроен) → иначе WebRTC с выбранным хостом → иначе Только бот | Определяется автоматически |
| **Remote Access (Zero-Config)** (`remote_access`) | Home Assistant OS, Docker, серый IP (CGNAT) без reverse proxy | Свой хостинг или GitHub Pages с согласия пользователя (`#rid=MA-XXXX-XXXX`) поверх WebRTC DataChannels | Включённый MA Remote Access |
| **Прямой HTTPS** (`direct_https`) | Свой Nginx / Caddy / Cloudflare Tunnel / Tailscale Funnel | Открывается с `/telegram/app` (`wss://<host>/ws` и `/imageproxy`) | Внешний HTTPS URL |
| **Только бот** (`bot_only`) | Управление командами в чате или на десктопах без WebView | Отключён (кнопка меню и WebApp-кнопка скрыты) | Только токен бота |

## Установка через Community Catalog

Провайдер рассчитан на Music Assistant 2.11+ и подготовлен для [Music Assistant Community Catalog](https://github.com/music-assistant/community-catalog).

1. Войдите в Music Assistant с правами администратора и откройте **Настройки → Marketplace**.
2. Включите каталог сообщества: нажмите **Enable** на карточке внизу вкладки **Discover** (или **Enable the community catalog** в меню ⋮) и подтвердите предупреждение.
3. Откройте вкладку **Plugins**, найдите **Telegram** (с меткой **Community**) и нажмите **Add** (или перейдите в **Настройки → Плагины → Добавить**).
4. Пройдите пошаговый мастер настройки из 3 шагов.

:::note
При последующих обновлениях Music Assistant провайдеры из Community Catalog автоматически сохраняют все настройки.
:::

## Дальнейшие шаги

- Пройдите пошаговую настройку в разделе [Быстрый старт](/ma-provider-telegram/ru/quick-start/).
- Изучите все параметры и внешние хосты в [Настройка и режимы](/ma-provider-telegram/ru/configuration/).
- Посмотрите подробности о [Mini App пульте](/ma-provider-telegram/ru/features/mini-app/), [Боте и командах в чате](/ma-provider-telegram/ru/features/bot-commands/) и странице [Telegram Connect](/ma-provider-telegram/ru/features/telegram-connect/).
