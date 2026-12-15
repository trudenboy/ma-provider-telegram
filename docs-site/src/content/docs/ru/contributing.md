---
title: Участие в разработке
description: Как сообщать об ошибках, предлагать улучшения и отправлять Pull Request в Telegram for Music Assistant.
---

Спасибо за интерес к развитию **Telegram for Music Assistant**!

## Правила общения

Будьте уважительны, конструктивны и доброжелательны. Мы придерживаемся стандартных норм открытых проектов.

## Сообщения об ошибках и предложения

Создавайте issue в [trudenboy/ma-provider-telegram/issues](https://github.com/trudenboy/ma-provider-telegram/issues):

- **Ошибки:** опишите шаги воспроизведения, ожидаемое и фактическое поведение, версии Music Assistant и провайдера, а также фрагмент логов (не забывайте удалять `bot_token` и личные ID).
- **Новые функции:** опишите сценарий использования и то, к какой части он относится (бот, Mini App или страница **Telegram Connect**).

## Pull Request

1. Сделайте форк и клонируйте репозиторий.
2. Создайте ветку от **`dev`**: `git checkout -b feature/my-change`
3. Соблюдайте стандарты кода Music Assistant (`ruff`, строгий `mypy`, публичные методы класса выше `_private`, правила `MA001`–`MA006`).
4. Добавьте или обновите тесты в `tests/`.
5. Убедитесь, что все проверки проходят локально (см. [Тестирование и CI](/ma-provider-telegram/ru/testing/)).
6. При изменении поведения или настроек обновите двуязычную документацию в `docs-site/src/content/docs/` (английскую версию и `ru/`).
7. Откройте Pull Request в ветку `dev`.

:::note
**Источник истины:** этот репозиторий — единственный источник кода провайдера, который распространяется через [Music Assistant Community Catalog](https://github.com/music-assistant/community-catalog). Не создавайте issue и PR по этому провайдеру в `music-assistant/server`.
:::

## Лицензия

Проект распространяется под лицензией **MIT** (см. [`LICENSE`](https://github.com/trudenboy/ma-provider-telegram/blob/dev/LICENSE)). Отправляя вклад, вы соглашаетесь лицензировать его на условиях MIT License.

## Полезные разделы

- [Окружение разработки](/ma-provider-telegram/ru/development/)
- [Локальный Docker](/ma-provider-telegram/ru/dev-docker/)
- [Тестирование и CI](/ma-provider-telegram/ru/testing/)
- [Управление инцидентами](/ma-provider-telegram/ru/incident-management/)
