---
title: Дорожная карта
description: Возможности, реализованные в v0.2.0 и v1.0.0, а также архитектурные ограничения из SPEC.md.
---

На этой странице перечислены возможности, доступные в `v0.2.0` и `v1.0.0`, а также ограничения платформы и политики из [`SPEC.md`](https://github.com/trudenboy/ma-provider-telegram/blob/dev/SPEC.md).

## Реализовано в v1.0.0

- **Интерактивные HTML-виджеты Bot API 10.4 (`enable_widgets`):** команда `/widget` отправляет компактную автономную HTML-карточку (`<= 32 КиБ`), которая обновляется по событиям Music Assistant через `editMessageWidgetData`, обрабатывает нажатия `widget_query` и автоматически переходит на `/now`, если клиент не поддерживает виджеты.
- **Режим вечеринки Party Mode (`enable_party_mode`):** команды `/party` и `/party stop`, гостевые ссылки `t.me/<bot>?start=party_<code>`, маршрут `POST <mount_path>/party/join` (Direct HTTPS и WebRTC) и панель управления в **Telegram Connect** на базе `guest_access` Music Assistant.
- **Встроенное аудио Sendspin (`enable_sendspin`):** кнопка **Слушать здесь** в шапке Mini App (`sendspin.js` через WSS `/sendspin` или WebRTC DataChannel `sendspin`) с разблокировкой `AudioContext` по нажатию, сохранением `client_id` в `DeviceStorage` и восстановлением после `activated` / `deactivated` / `visibilitychange`.

## Реализовано в v0.2.0

- Telegram-бот на long polling (`self.mass.http_session`, защита доступа `fail-closed` через `allowed_user_ids`)
- Пошаговый мастер настройки `setup_flow` с привязкой аккаунта в 1 клик и переводом `ru_RU`
- 4 режима подключения (**Авто**, **Remote Access**, **Прямой HTTPS**, **Только бот**) с фильтрацией ссылок Home Assistant Ingress
- Автоматическая синхронизация `setMyCommands` и `setChatMenuButton` при старте
- Mini App пульт управления (*Сейчас играет*, *Очередь*, *Поиск и недавнее*, *Выбор плеера*, постоянный мини-плеер, `X-Telegram-Init-Data`, `SecureStorage`, сброс кэша по SHA-256 `?v=<hash>`)
- Двойной транспорт: **Прямой HTTPS / WSS** и **Zero-Config WebRTC** (`ma-api` + `http_proxy` через GitHub Pages)
- Встроенная страница **Telegram Connect** внутри Music Assistant с диагностикой (включая проверку Docker `publish_ip`), одноразовыми приглашениями на 10 минут и управлением пользователями
- Полное управление воспроизведением в чате (`/now`, `/players`, `/search`, `/invite`, `/status` и inline-клавиатуры)

## Ограничения платформы и политики

- **Фоновый звук в мобильном WebView:** iOS `WKWebView` и Android WebView останавливают `AudioContext` и каналы WebRTC при сворачивании Telegram или блокировке экрана; встроенный звук Sendspin работает, пока Mini App открыт на переднем плане.
- **Без экспорта треков через `sendAudio`:** в соответствии с Usage Policy Music Assistant провайдер не сохраняет и не отправляет аудиофайлы для скачивания.
