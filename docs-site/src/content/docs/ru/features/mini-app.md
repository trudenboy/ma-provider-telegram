---
title: Mini App пульт
description: Двухтранспортный интерфейс Telegram Mini App, WebRTC Remote Access и Прямой HTTPS, авторизация initData и особенности WebView.
---

Telegram Mini App — мобильный пульт управления Music Assistant прямо внутри Telegram (`provider/miniapp/{index.html,app.css,app.js,webrtc.js,sendspin.js}`).

## Возможности интерфейса

- **Выбор плеера и перенос очереди (`Player Picker`):** переключение между любыми колонками и группами синхронизации Music Assistant, понятное определение вашего телефона с закреплённым бейджем **This device** и сохраняемым переименованием (`Telegram · <Имя> (<Платформа> · #<id>)`), а также перенос текущей очереди (`⇄`) на другой доступный плеер.
- **Слушать здесь (встроенный Sendspin):** кнопка в шапке для потокового воспроизведения музыки прямо внутри открытого окна Mini App (`sendspin.js`, настройка `enable_sendspin`), включая режим прослушивания `listen-in` в Party Mode.
- **Сейчас играет (`Now Playing`):** обложка альбома, название трека и исполнитель, пауза/пуск, переключение треков, перемотка по прогресс-бару, громкость и тактильный/визуальный отклик при нажатии.
- **Очередь (`Queue`):** просмотр следующих треков, отображение бейджей **Guest** и **Boosted** в Party Mode, повышение треков в очереди и кнопка **Transfer** для переноса очереди на другой плеер.
- **Поиск и недавнее:** поиск по библиотеке Music Assistant и быстрый запуск треков (либо заказ и буст треков в режиме гостя с учётом лимита токенов).
- **Постоянный мини-плеер:** панель быстрого управления внизу экрана на всех вкладках.

## Двойной транспорт

| Транспорт | Когда используется | Как передаются команды и обложки |
| --- | --- | --- |
| **WebRTC Remote Access** (`webrtc.js`) | В режиме `remote_access` или `auto` при активном MA Remote Access (`#rid=MA-XXXX-XXXX`) | Статический фронтенд открывается с `https://trudenboy.github.io/ma-provider-telegram/app/#rid=...&mount=/telegram`. Сигналинг проходит через `wss://signaling.music-assistant.io/ws`, JSON-RPC команды идут по каналу `ma-api` (с фрагментацией `__chunk__`), а авторизация и обложки — по бинарному DataChannel `http_proxy` (с запасным вариантом через `apiChannel`). |
| **Прямой HTTPS / WSS** | В режиме `direct_https` или `auto` при наличии External URL / своего HTTPS URL | Отдаётся напрямую веб-сервером MA по адресу `<mount_path>/app` и работает через `wss://<host>/ws`, `POST <mount_path>/auth` и `/imageproxy/...`. |

## Авторизация и безопасность

1. Telegram передаёт в Mini App подписанную строку `Telegram.WebApp.initData`.
2. Mini App отправляет её в HTTP-заголовке **`X-Telegram-Init-Data`** на `POST <mount_path>/auth` (передача через заголовок обходит ограничение MA `WebRTCGateway._handle_http_proxy_request`, не передающего тело POST-запросов).
3. Модуль `provider/auth_bridge.py` проверяет подпись HMAC-SHA256 на основе `"WebAppData"` и вашего `bot_token`, проверяет свежесть `auth_date`, сверяет пользователя со списком `allowed_user_ids` (`fail-closed`), отзывает старые токены этого пользователя и выдаёт краткоживущий JWT (`ma-tg-<user_id>`).
4. **Гостевой вход и интерфейс Party Mode:** гости, переходящие по `#join=<code>`, `?join=<code>` или `start_param=party_<code>` (либо вводящие код вручную), обменивают код через `POST <mount_path>/party/join` (заголовок `X-Telegram-Join-Code`) на ограниченный `GUEST`-токен без добавления в `allowed_user_ids`. Если в Music Assistant активен встроенный плагин `party`, Mini App автоматически включает гостевой интерфейс с заказом треков, бустом, пропуском, бейджами **Guest** / **Boosted**, счётчиком оставшихся токенов и прослушиванием через Sendspin.
5. Mini App кэширует JWT и `Remote ID` в `Telegram.WebApp.SecureStorage` (Bot API 9.0) с fallback на `localStorage`, а `client_id` плеера Sendspin — в `DeviceStorage`. При открытии напрямую в браузере доступен стандартный вход через `/auth/login`.

## Интеграция с платформой и кэширование

- **Полноэкранный режим и Safe Area (Bot API 8.0+):** вызываются `requestFullscreen()`, `disableVerticalSwipes()` и учитываются отступы `safeAreaInset` / `contentSafeAreaInset`, чтобы свайпы и ползунки не сворачивали окно.
- **Синхронизация при сворачивании и возврате:** обработка событий `activated`, `deactivated` и `visibilitychange` корректно приостанавливает таймеры и `AudioContext` в фоне, а при возврате переподключает транспорт, обновляет состояние плеера и восстанавливает звук.
- **Сброс кэша (`?v=<hash>`):** и веб-сервер MA (`provider/provider.py`), и сборка GitHub Pages (`docs-site/scripts/copy-miniapp.mjs`) автоматически добавляют к `app.css`, `webrtc.js`, `sendspin.js` и `app.js` параметр `?v=<10-символьный SHA-256>`, чтобы прокси и WebView не отдавали устаревший код.
- **Проксирование `telegram-web-app.js`:** в режиме Прямого HTTPS маршрут `<mount_path>/telegram-web-app.js` кэширует официальный SDK с `https://telegram.org/js/telegram-web-app.js` и при его недоступности отдаёт встроенный shim-фоллбэк.

## Ограничения WebView и воспроизведение звука

- **Управление колонками MA:** работает надёжно независимо от блокировки экрана телефона — звук идёт непосредственно на ваши колонки Music Assistant.
- **Telegram Desktop на Linux:** в некоторых сборках Telegram Desktop под Linux встроенный WebView зависает на индикаторе загрузки при работе с определёнными HTTPS/прокси-конфигурациями. В таком случае открывайте Mini App с телефона/в браузере или используйте [Команды в чате](/ma-provider-telegram/ru/features/bot-commands/).
- **Звук внутри мобильного WebView (только на переднем плане):** кнопка **Слушать здесь** транслирует PCM-аудио по протоколу Sendspin, пока окно Mini App открыто на экране. iOS `WKWebView` и Android WebView усыпляют фоновые WebRTC-каналы и `AudioContext` при сворачивании Telegram или блокировке экрана; экспорт скачиваемых файлов через `sendAudio` не реализуется в соответствии с Usage Policy Music Assistant.
