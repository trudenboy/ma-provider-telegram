---
title: Окружение разработки
description: Подготовка локального окружения Python, Node.js и Music Assistant для разработки ma-provider-telegram.
---

## Требования

- **Python 3.14+**
- **[uv](https://docs.astral.sh/uv/)** — `curl -LsSf https://astral.sh/uv/install.sh | sh`
- **Node.js 22+** — для JS-тестов Mini App (`node --test tests/js/miniapp.test.mjs`) и сборки документации Starlight (`docs-site/`)
- **Docker** (опционально) — для запуска локального сервера Music Assistant 2.11+ (см. [Локальный Docker](/ma-provider-telegram/ru/dev-docker/))

## Первоначальная настройка

```bash
./scripts/setup.sh
```

Повторяйте `./scripts/setup.sh` после `git pull`, чтобы обновить зависимости моделей `music-assistant`.

Для локальной работы с документацией:

```bash
cd docs-site
npm ci
npm run dev
```

## Структура репозитория

| Путь | Назначение |
| --- | --- |
| `provider/manifest.json` | Манифест плагина, регистрация вкладки `"page"` (`Telegram Connect`), метаданные |
| `provider/provider.py` | Жизненный цикл `TelegramProvider`, long polling, маршруты веб-сервера (`/telegram/app`, `/auth`, `/party/join`, `/health`), диагностика |
| `provider/chat.py` | Обработчик slash-команд и inline `callback_query` (`TelegramChatHandler`) |
| `provider/party.py` | Менеджер гостевого доступа Party Mode (`PartySessionManager`) поверх `music_assistant.helpers.guest_access` |
| `provider/widgets.py` | HTML-виджет Bot API 10.4 «Сейчас играет», обработчик `widget_query` и debounced-подписка на события MA |
| `provider/setup_flow.py` | Пошаговый мастер настройки (`setup_flow`) с привязкой в 1 клик и определением режима подключения |
| `provider/connect_page.py` | Страница **Telegram Connect** (HTML/JS) и API диагностики, приглашений, Party Mode и управления доступом |
| `provider/auth_bridge.py` | Проверка `initData` HMAC-SHA256 и кодов Party Mode (`join_code`), выдача MA JWT-токенов |
| `provider/bot_api.py` | Клиент Telegram Bot API поверх `aiohttp` (`getMe`, `getUpdates`, `sendMessage`, `editMessageText`, `sendWidget`, `editMessageWidgetData`, `answerWidgetQuery`, `answerCallbackQuery`, `setMyCommands`, `setChatMenuButton`) |
| `provider/config.py` | Схема настроек `ConfigEntry` без зашитых строк (ключи и подписи вынесены в `strings.json`) |
| `provider/constants.py` | Константы, хелперы режимов подключения, фильтр HA Ingress, `ensure_provider_strings_loaded()` |
| `provider/strings.json` и `provider/translations/ru_RU.json` | Локализованные подписи, описания, пошаговые подсказки и предупреждения |
| `provider/miniapp/` | Фронтенд Mini App (`index.html`, `app.css`, `app.js`, `transport.js`, `webrtc.js`, `sendspin.js`) |
| `specs/done/` | Завершённые спецификации, включая выбор хостинга Mini App (0007). |
| `docs-site/` | Документация Astro Starlight и скрипт `scripts/copy-miniapp.mjs` для публикации бандла |
| `tests/` | Тесты Python, сценарии Mini App в `tests/js/` и проверки репозитория в `tests/standalone/`. |

## Ветки и Pull Request

- Основная ветка: **`dev`**
- Рабочие ветки: `feature/<описание>`, `fix/<описание>`, `chore/<описание>`, `docs/<описание>`
- Pull Request создаются в ветку `dev` с использованием Conventional Commits (`feat:`, `fix:`, `docs:`, `chore:`, `test:`).

## Процесс релиза

1. Добавьте запись в журнал изменений в PR с исправлением для `dev`. Мейнтейнер обновляет `VERSION` отдельно.
2. После успешных проверок Pipeline публикует тег и релиз.
3. CI провайдера проверяет совместимость с nightly. Для первого включения в каталог требуется [рассмотрение заявки](https://github.com/music-assistant/community-catalog/issues/185).

## Общее мульти-провайдерное окружение

Для одновременной разработки нескольких провайдеров с общим сервером `music-assistant/server`:

```bash
# Из репозитория ma-provider-tools:
python3 scripts/dev-workspace.py init --dir ~/ma-workspace --all
python3 scripts/dev-workspace.py add telegram
./scripts/setup.sh --workspace ~/ma-workspace
python3 scripts/dev-workspace.py run --dir ~/ma-workspace
```

## Как Mini App подключается к MA

При прямом HTTPS сервер отдаёт `/telegram/app` и файлы из установленной версии. Для API используется WebSocket `/ws`, для звука — `/sendspin`.

При Remote Access страница на выбранном хосте читает `#rid` и `mount`, устанавливает соединение WebRTC и открывает каналы `ma-api`, `http_proxy` и `sendspin`. Канал HTTP становится доступен только после загрузки страницы. Скрипт сборки `node docs-site/scripts/copy-miniapp.mjs` заново создаёт `docs-site/dist/app/`, подключает Telegram SDK и добавляет к именам ресурсов хеши для обновления кэша.

Для обычного входа провайдер проверяет подпись и срок действия `initData` на `/telegram/auth`. Гостевой код обрабатывает `/telegram/party/join`. Для запросов через WebRTC эти маршруты поддерживают заголовки `X-Telegram-Init-Data` и `X-Telegram-Join-Code`. Исключайте их значения из журналов и отчётов об ошибках.
