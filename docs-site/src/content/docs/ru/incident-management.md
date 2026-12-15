---
title: Управление инцидентами
description: Метки задач, автоматическое создание инцидентов из CI, триаж Copilot и трекинг релизов.
---

## Куда сообщать об инцидентах

Создавайте задачи об ошибках и предложения на странице [github.com/trudenboy/ma-provider-telegram/issues](https://github.com/trudenboy/ma-provider-telegram/issues). Не открывайте задачи по этому провайдеру в `music-assistant/server` или `ma-provider-tools`.

## Стандартизованные метки

### Метки инцидентов

| Метка | Значение |
| --- | --- |
| `incident:ci` | Сбой тестов, линтеров или сборки в CI |
| `incident:release` | Сбой релизного пайплайна |
| `incident:sync` | Сбой синхронизации шаблонов/обёрток |
| `incident:bug` | Ошибка, о которой сообщил пользователь |
| `incident:security` | Проблема безопасности |
| `incident:upstream` | Изменения в upstream Music Assistant или Telegram Bot API |
| `incident:proposal` | Предложение по улучшению или новая функция |

### Приоритет и автоматизация

| Метка | Значение |
| --- | --- |
| `priority:critical` | Блокирующий сбой, требует немедленного исправления |
| `priority:high` | Важная задача, решить в ближайшее время |
| `priority:medium` | Обычная очередь |
| `priority:low` | Желательное улучшение |
| `copilot` | Передаёт задачу на автоматический анализ GitHub Copilot (`copilot-triage.yml`) |

## Автоматический пайплайн инцидентов

При падении `test.yml`, `pipeline.yml` или `security.yml` шаг `reusable-report-incident.yml` автоматически создаёт или обновляет открытый issue (без дублирования одинаковых инцидентов) и привязывает его через `issue-project.yml` к доске **MA Ecosystem**.

Каждый релиз из `reusable-release.yml` также автоматически фиксируется на проектной доске.

См. также [Участие в разработке](/ma-provider-telegram/ru/contributing/) и [Тестирование и CI](/ma-provider-telegram/ru/testing/).
