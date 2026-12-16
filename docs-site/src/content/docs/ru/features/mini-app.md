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
| **WebRTC Remote Access** (`webrtc.js`) | В режиме `remote_access` или `auto` при активном MA Remote Access и указанном `remote_miniapp_url` (`#rid=MA-XXXX-XXXX`) | Статический фронтенд открывается с `<remote_miniapp_url>/#rid=...&mount=/telegram`. Сигналинг проходит через `wss://signaling.music-assistant.io/ws`, JSON-RPC команды идут по каналу `ma-api` (с фрагментацией `__chunk__`), а авторизация и обложки — по бинарному DataChannel `http_proxy` (с запасным вариантом через `apiChannel`). |
| **Прямой HTTPS / WSS** | В режиме `direct_https` или `auto` при наличии External URL / своего HTTPS URL | Отдаётся напрямую веб-сервером MA по адресу `<mount_path>/app` и работает через `wss://<host>/ws`, `POST <mount_path>/auth` и `/imageproxy/...`. |

## Авторизация и безопасность

1. Telegram передаёт в Mini App подписанную строку `Telegram.WebApp.initData`.
2. Mini App отправляет её в HTTP-заголовке **`X-Telegram-Init-Data`** на `POST <mount_path>/auth` (передача через заголовок обходит ограничение MA `WebRTCGateway._handle_http_proxy_request`, не передающего тело POST-запросов).
3. Модуль `provider/auth_bridge.py` проверяет подпись HMAC-SHA256 на основе `"WebAppData"` и вашего `bot_token`, проверяет свежесть `auth_date`, сверяет пользователя со списком `allowed_user_ids` (`fail-closed`), использует выделенный не-админский аккаунт `telegram_miniapp` (роль `UserRole.USER`, запрещая вход при повышении до `ADMIN` или отключении аккаунта), отзывает старые токены этого пользователя и выдаёт краткоживущий JWT.
4. **Гостевой вход и интерфейс Party Mode:** гости, переходящие по `#join=<code>`, `?join=<code>` или `start_param=party_<code>` (либо вводящие код вручную), обменивают код через `POST <mount_path>/party/join` (заголовок `X-Telegram-Join-Code`) на ограниченный `GUEST`-токен без добавления в `allowed_user_ids`. Если в Music Assistant активен встроенный плагин `party`, Mini App автоматически включает гостевой интерфейс с заказом треков, бустом, пропуском, бейджами **Guest** / **Boosted**, счётчиком оставшихся токенов и прослушиванием через Sendspin.
5. Mini App кэширует JWT и `Remote ID` в `Telegram.WebApp.SecureStorage` (Bot API 9.0) с fallback на `localStorage`, а `client_id` плеера Sendspin — в `DeviceStorage`. При открытии напрямую в браузере доступен стандартный вход через `/auth/login`.

:::tip[Возможности для владельца сервера]
В разделе **Настройки → Пользователи** (**Settings → Users**) появляется отдельный не-админский пользователь **`Telegram Mini App`** (`telegram_miniapp`, роль `USER`). Администратор может задать для него **`player_filter`** (ограничить список плееров, доступных в Telegram) или отключить вход в Mini App одним кликом.
:::

## Интеграция с платформой и кэширование

- **Полноэкранный режим и Safe Area (Bot API 8.0+):** вызываются `requestFullscreen()`, `disableVerticalSwipes()` и учитываются отступы `safeAreaInset` / `contentSafeAreaInset`, чтобы свайпы и ползунки не сворачивали окно.
- **Синхронизация при сворачивании и возврате:** обработка событий `activated`, `deactivated` и `visibilitychange` обновляет состояние, переподключает транспорт, по умолчанию ставит звук на паузу в фоне и отслеживает системные прерывания `AudioContext` (`onstatechange`) для восстановления воспроизведения при возврате.
- **Интеграция с Media Session:** пока активен встроенный звук **Слушать здесь**, Mini App передаёт в `navigator.mediaSession` название трека, исполнителя, альбом, обложку, прогресс и обработчики `play` / `pause` / `previoustrack` / `nexttrack` / `stop` для мультимедиа-клавиш и экрана блокировки.
- **Сброс кэша (`?v=<hash>`):** и веб-сервер MA (`provider/provider.py`), и сборка GitHub Pages (`docs-site/scripts/copy-miniapp.mjs`) автоматически добавляют к `app.css`, `webrtc.js`, `sendspin.js` и `app.js` параметр `?v=<10-символьный SHA-256>`, чтобы прокси и WebView не отдавали устаревший код.
- **Проксирование `telegram-web-app.js`:** в режиме Прямого HTTPS маршрут `<mount_path>/telegram-web-app.js` кэширует официальный SDK с `https://telegram.org/js/telegram-web-app.js` и при его недоступности отдаёт встроенный shim-фоллбэк.

## Ограничения WebView и воспроизведение звука

- **Управление колонками MA:** работает надёжно независимо от блокировки экрана телефона — звук идёт непосредственно на ваши колонки Music Assistant.
- **Telegram Desktop на Linux:** в некоторых сборках Telegram Desktop под Linux встроенный WebView зависает на индикаторе загрузки при работе с определёнными HTTPS/прокси-конфигурациями. В таком случае открывайте Mini App с телефона/в браузере или используйте [Команды в чате](/ma-provider-telegram/ru/features/bot-commands/).
- **Звук в Mini App и фоновый режим (опционально):** кнопка **Слушать здесь** транслирует PCM-аудио по протоколу Sendspin и по умолчанию ставится на паузу при сворачивании окна. Для отдельного устройства можно включить экспериментальный тумблер **Keep audio in background** (кнопка **`BG: Off / On`** в баннере или переключатель в окне выбора плеера, сохраняется локально в `DeviceStorage`). В этом режиме звук стабильно продолжает играть на Telegram Desktop и в браузере, а также обычно при сворачивании Mini App в шторку внутри Telegram; однако при сворачивании самого клиента Telegram или блокировке экрана iOS `WKWebView` и Android WebView по-прежнему могут принудительно усыпить `AudioContext` средствами ОС. Экспорт скачиваемых файлов через `sendAudio` не реализуется в соответствии с Usage Policy Music Assistant.
