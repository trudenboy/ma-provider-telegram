---
title: Тестирование и CI
description: Запуск локальных тестов, линтеров, проверки типов, upstream-правил, синтаксиса Mini App и сборки документации.
---

## Локальные проверки

Запускайте полный набор проверок из корня репозитория:

```bash
# Синтаксис и unit-тесты JS в Mini App (также запускаются автоматически внутри pytest)
node --test tests/js/miniapp.test.mjs

# Модульные тесты
.venv/bin/pytest -q

# Линтинг и форматирование
.venv/bin/ruff check provider tests
.venv/bin/ruff format --check provider tests

# Статическая проверка типов (provider/ и tests/)
.venv/bin/mypy provider tests

# Проверка орфографии (без node_modules и package-lock)
.venv/bin/codespell provider tests specs docs-site/src README.md CHANGELOG.md SPEC.md CONTEXT.md

# Upstream-правила Music Assistant и порядок методов
.venv/bin/python scripts/check_upstream_rules.py
.venv/bin/python scripts/check_method_order.py
```

Проверка сборки сайта документации и статического бандла Mini App для Remote Access:

```bash
cd docs-site
npm run build
```

Команда собирает сайт Astro Starlight в `docs-site/dist/` и выполняет `postbuild` (`scripts/copy-miniapp.mjs`), копируя Mini App с SHA-256 кеш-бастингом в `docs-site/dist/app/`.

## Проверки в GitHub Actions

| Workflow | Назначение |
| --- | --- |
| **Pipeline** (`pipeline.yml`) | Выполняет `prepare` → `gate` (pytest, ruff, mypy, upstream-проверки на `music-assistant/server@dev`) → автоматический тег `vX.Y.Z` и GitHub Release при изменении `VERSION`. |
| **Community catalog** (`catalog.yml`) | Запускает официальную валидацию `music-assistant/community-catalog` (`check-provider.yml`) на образе `nightly`. |
| **Deploy Docs to GitHub Pages** (`docs.yml`) | Собирает `docs-site/` и публикует документацию (`/`, `/ru/`) вместе со статическим Mini App (`/app/`) при изменениях в `docs-site/**` или `provider/miniapp/**`. |
| **Check config sync / feature consistency / rewrite-safe tests** | Контролирует синхронизацию конфигов, совместимость импортов и деклараций возможностей с `music-assistant/server`. |
| **Security Audit** | Аудит workflows и зависимостей на уязвимости. |

## Покрытие тестами и сбои CI

Сгенерировать HTML-отчёт о покрытии:

```bash
.venv/bin/pytest tests/ --cov=provider/ --cov-report=html
```

При сбоях `test.yml` или `pipeline.yml` автоматически создаётся issue с меткой `incident:ci` — см. [Управление инцидентами](/ma-provider-telegram/ru/incident-management/).
