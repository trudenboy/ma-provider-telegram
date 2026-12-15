---
title: Incident Management
description: Issue labels, automatic CI incident reporting, Copilot triage, and project tracking workflow.
---

## Where to Report Incidents

Open user bugs and feature requests directly at [github.com/trudenboy/ma-provider-telegram/issues](https://github.com/trudenboy/ma-provider-telegram/issues). Do not file provider-specific issues in `music-assistant/server` or `ma-provider-tools`.

## Standardized Label Taxonomy

### Incident Labels

| Label | Meaning |
| --- | --- |
| `incident:ci` | CI/CD test, lint, or build failure |
| `incident:release` | Release pipeline failure |
| `incident:sync` | Template/wrapper sync failure |
| `incident:bug` | User-reported bug |
| `incident:security` | Security vulnerability |
| `incident:upstream` | Upstream Music Assistant or Telegram Bot API change |
| `incident:proposal` | Improvement proposal or feature request |

### Priority & Automation Labels

| Label | Meaning |
| --- | --- |
| `priority:critical` | Blocking issue requiring immediate fix |
| `priority:high` | Important issue to address soon |
| `priority:medium` | Normal queue |
| `priority:low` | Nice to have |
| `copilot` | Routes issue to GitHub Copilot automated triage (`copilot-triage.yml`) |

## Automatic Incident Pipeline

When `test.yml`, `pipeline.yml`, or `security.yml` detects a failure, `reusable-report-incident.yml` creates or updates an open incident issue automatically (deduplicating repeated failures by comment) and tracks it via `issue-project.yml` on the **MA Ecosystem** project board.

Every release created by `reusable-release.yml` is also logged automatically on the project board.

See [Contributing](/ma-provider-telegram/contributing/) and [Testing & CI](/ma-provider-telegram/testing/) for contributor workflows.
