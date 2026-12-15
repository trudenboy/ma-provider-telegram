---
title: Локальный Docker
description: Запуск локального сервера Music Assistant 2.11+ с подключённым провайдером Telegram через Docker Compose.
---

Полноценный локальный сервер Music Assistant, в который папка `provider/` пробрасывается напрямую по symlink в `music_assistant/providers/telegram` — пересборка образа не нужна.

## Требования

- [Docker](https://docs.docker.com/get-docker/) и Docker Compose v2

## Быстрый запуск

```bash
docker compose -f docker-compose.dev.yml up
```

Откройте **http://localhost:8095** в браузере.

## Первый вход и добавление провайдера

1. Создайте локального администратора в мастере первого запуска Music Assistant (данные сохраняются в `.ma-data/`).
2. Перейдите в **Настройки → Плагины → Добавить** (или **Настройки → Провайдеры**).
3. Выберите **Telegram** (подхватывается из `./provider/`) и пройдите мастер из 3 шагов.

:::tip
Если при тесте воспроизведения из Docker на реальные колонки в локальной сети звука нет, проверьте `core.streams.values.publish_ip` или запустите диагностику на странице **Telegram Connect** — в bridge-сети Docker может отдавать `172.x.x.x` вместо LAN IP хоста (подробнее в [Решении проблем](/ma-provider-telegram/ru/known-issues/)).
:::

## Основные команды

| Действие | Команда |
| --- | --- |
| Запуск в консоли | `docker compose -f docker-compose.dev.yml up` |
| Запуск в фоне | `docker compose -f docker-compose.dev.yml up -d` |
| Остановка | `docker compose -f docker-compose.dev.yml down` |
| Перезапуск после правок | `docker compose -f docker-compose.dev.yml restart` |
| Просмотр логов | `docker compose -f docker-compose.dev.yml logs -f` |
| Сброс локального состояния | `rm -rf .ma-data/` и повторный запуск |

## Обновление кода и хранение данных

- Каталог `provider/` примонтирован в контейнер — после правок Python-файлов или статики Mini App достаточно выполнить `docker compose -f docker-compose.dev.yml restart`.
- Все настройки, токены и кэш Music Assistant сохраняются между перезапусками в `.ma-data/` (добавлено в `.gitignore`).
