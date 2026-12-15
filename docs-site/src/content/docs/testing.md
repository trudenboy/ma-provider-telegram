---
title: Testing & CI
description: Running local unit tests, linters, type checks, upstream rules, Mini App syntax checks, and docs builds.
---

## Local Verification Commands

Run the full quality suite from the repository root:

```bash
# Mini App JS syntax and unit tests (also executed automatically inside pytest)
node --test tests/js/miniapp.test.mjs

# Unit tests
.venv/bin/pytest -q

# Linting and formatting
.venv/bin/ruff check provider tests
.venv/bin/ruff format --check provider tests

# Static type checking (both provider/ and tests/)
.venv/bin/mypy provider tests

# Spellcheck (excluding generated node_modules / package-lock)
.venv/bin/codespell provider tests specs docs-site/src README.md CHANGELOG.md SPEC.md CONTEXT.md

# Music Assistant upstream rules & method ordering
.venv/bin/python scripts/check_upstream_rules.py
.venv/bin/python scripts/check_method_order.py
```

And to verify the documentation site + static Remote Access Mini App bundle build cleanly:

```bash
cd docs-site
npm run build
```

This builds Astro Starlight into `docs-site/dist/` and runs `postbuild` (`scripts/copy-miniapp.mjs`) to populate `docs-site/dist/app/` with SHA-256 cache-busted Mini App assets.

## GitHub Actions Workflows

| Workflow | Purpose |
| --- | --- |
| **Pipeline** (`pipeline.yml`) | Runs `prepare` → `gate` (pytest, ruff, mypy, upstream checks against `music-assistant/server@dev`) → automatic `release` tag + GitHub Release when `VERSION` changes. |
| **Community catalog** (`catalog.yml`) | Runs `music-assistant/community-catalog` validation (`check-provider.yml`) against the `nightly` server image. |
| **Deploy Docs to GitHub Pages** (`docs.yml`) | Builds `docs-site/` and deploys both documentation (`/`, `/ru/`) and static Mini App (`/app/`) to GitHub Pages whenever `docs-site/**` or `provider/miniapp/**` changes. |
| **Check config sync / feature consistency / rewrite-safe tests** | Verifies tool configs, feature declarations, and import paths stay compatible with MA upstream patterns. |
| **Security Audit** | Audits workflows and dependencies for security regressions. |

## Coverage & CI Failures

To generate a local HTML coverage report:

```bash
.venv/bin/pytest tests/ --cov=provider/ --cov-report=html
```

When CI fails in `test.yml` or `pipeline.yml`, an automated issue with label `incident:ci` is opened — see [Incident Management](/ma-provider-telegram/incident-management/).
