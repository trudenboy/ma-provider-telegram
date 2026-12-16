---
title: Настройка и режимы
description: Режимы подключения Mini App, поведение с Home Assistant Ingress, полный справочник настроек и список внешних хостов.
---

## Режимы подключения

Параметр **Режим подключения** (`connection_mode`, по умолчанию `auto`) определяет, как Telegram открывает Mini App:

1. **Авто (`auto`)** — проверяет доступные варианты по приоритету:
   1. Задан корректный **Прямой HTTPS-адрес Mini App** (`miniapp_url`) или **External URL** в Music Assistant (`https://...`, кроме Home Assistant Ingress) → выбирается **Прямой HTTPS**.
   2. Иначе, если в MA 2.11 включён **Remote Access** (`MA-XXXX-XXXX`) **и** пользователь подтвердил **HTTPS-хост Mini App для Remote Access** (`remote_miniapp_url`) → выбирается **Remote Access (Zero-Config)**.
   3. Иначе → провайдер запускается в режиме **Только бот** без обращения к внешним хостам.
2. **Remote Access (`remote_access`)** — настраивает кнопку меню и `/start` на `<remote_miniapp_url>/#rid=<Remote ID>&mount=<mount_path>` (при первоначальной настройке явно подставляется `https://trudenboy.github.io/ma-provider-telegram/app/` с пояснением, его можно заменить на свой хостинг или очистить). Подходит для работы за NAT, в Docker и Home Assistant OS без внешнего HTTPS-домена.
3. **Прямой HTTPS (`direct_https`)** — использует указанный **HTTPS URL Mini App** или `<External URL><mount_path>/app`. Подходит при наличии Nginx, Caddy, Traefik, Cloudflare Tunnel или Tailscale Funnel.
4. **Только бот (`bot_only`)** — отключает кнопку Mini App и оставляет управление только через команды и inline-клавиатуры в чате.

:::caution
**Home Assistant OS / HA Ingress:** встроенный WebView в Telegram не может открывать адреса Home Assistant Ingress (`/api/hassio_ingress/...`), так как для них требуются cookie авторизации Home Assistant. Функция `is_direct_https_url()` автоматически отфильтровывает такие ссылки — оставьте режим **Авто** или выберите **Remote Access**, либо настройте отдельный прямой HTTPS-адрес для Music Assistant.
:::

## Справочник параметров

Таблица соответствует схеме `provider/config.py` и пошаговой настройке `provider/setup_flow.py`:

| Параметр (`key`) | Категория | По умолчанию | Описание |
| --- | --- | --- | --- |
| **Bot Token** (`bot_token`) | Данные мастера | — | Секретный токен от [@BotFather](https://t.me/BotFather), хранится в зашифрованном `setup_data`. |
| **Разрешённые ID пользователей** (`allowed_user_ids`) | Бот | `""` | Числовые Telegram ID через запятую или пробел. **Fail-closed:** при пустом списке бот игнорирует всех. |
| **Таймаут long polling (с)** (`poll_timeout`) | Бот (доп.) | `30` | Таймаут в секундах (`5`–`50`) для запросов `getUpdates`. |
| **Режим подключения** (`connection_mode`) | Mini App | `auto` | `auto`, `remote_access`, `direct_https` или `bot_only`. |
| **Прямой HTTPS-адрес Mini App (опционально)** (`miniapp_url`) | Mini App | `""` | Собственный `https://...` адрес для `/telegram/app` (не должен вести на HA Ingress). Предзаполняется мастером, если External URL настроен на HTTPS. |
| **HTTPS-хост Mini App для Remote Access (опционально)** (`remote_miniapp_url`) | Mini App | `""` | Явно подтверждаемый `https://...` хост статики для **Remote Access** (и **Авто** без прямого HTTPS). Мастер подставляет `https://trudenboy.github.io/ma-provider-telegram/app/` для подтверждения; можно заменить на свой хостинг или очистить. |
| **Префикс веб-сервера** (`mount_path`) | Mini App (доп.) | `/telegram` | Префикс маршрутов на веб-сервере MA (`/telegram/app`, `/telegram/auth`, `/telegram/health` и др.). |
| **HTML-виджеты «Сейчас играет» (экспериментально)** (`enable_widgets`) | Расширенные (`advanced`) | `false` | Экспериментальная функция: включает команду `/widget` (при ограничении `sendWidget` на стороне Telegram отправляет автообновляемую карточку). |
| **Режим вечеринки (Party Mode)** (`enable_party_mode`) | Функции | `false` | Включает команду `/party`, гостевые коды и ссылки `t.me/<bot>?start=party_<code>` с ограниченной ролью `GUEST`. |
| **Встроенный звук Sendspin в Mini App** (`enable_sendspin`) | Функции | `true` | Включает кнопку **Слушать здесь** внутри Mini App для потокового аудио Sendspin, пока окно открыто на переднем плане. |

:::tip[Управление правами Mini App]
В **Настройки → Пользователи** (**Settings → Users**) появляется отдельный не-админский пользователь **`Telegram Mini App`** (`telegram_miniapp`, роль `USER`). Администратор сервера может задать ему **`player_filter`** (ограничить доступные в Telegram плееры) или полностью отключить доступ Mini App одним кликом без изменения настроек бота.
:::

## Автосинхронизация меню и команд

При запуске провайдера (и по кнопке **Синхронизировать меню и команды** на странице [Telegram Connect](/ma-provider-telegram/ru/features/telegram-connect/)) автоматически выполняются:

- `setMyCommands` — регистрация `/start`, `/now`, `/players`, `/transfer`, `/search`, `/invite`, `/party`, `/status` (и `/widget`, если включён в расширенных настройках).
- `setChatMenuButton` — установка кнопки `web_app` (если разрешён HTTPS/Remote Access адрес) или сброс в `default` для режима **Только бот**.

## Сеть и внешние сервисы

Провайдер не передаёт данные пользователя посторонним серверам аналитики. Взаимодействие происходит только со следующими адресами:

- **`https://api.telegram.org`** — Telegram Bot API (long polling `getUpdates`, отправка сообщений, inline-кнопки, настройка команд и кнопки меню).
- **`https://telegram.org/js/telegram-web-app.js`** — официальный клиентский SDK Telegram Mini Apps; может кэшироваться в памяти на `/telegram/telegram-web-app.js` и отдаваться только браузеру Mini App (на сервере не выполняется).
- **`https://trudenboy.github.io/ma-provider-telegram/app/`** — опциональный статический фронтенд Mini App для режима **Remote Access**; hash-фрагмент `#rid=<Remote ID>` остаётся в браузере на стороне клиента и не отправляется на сервер GitHub Pages.
- **`wss://signaling.music-assistant.io/ws`** — официальный сигнальный сервер Music Assistant Remote Access для установки WebRTC-соединения из браузера Mini App.
