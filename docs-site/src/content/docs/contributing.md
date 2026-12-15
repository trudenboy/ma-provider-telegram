---
title: Contributing
description: How to report bugs, propose features, and open pull requests for Telegram for Music Assistant.
---

Thank you for helping improve **Telegram for Music Assistant**!

## Code of Conduct

Be respectful, constructive, and inclusive. We follow standard open-source community norms.

## Reporting Bugs & Suggesting Features

Open an issue in [trudenboy/ma-provider-telegram/issues](https://github.com/trudenboy/ma-provider-telegram/issues):

- **Bugs:** include clear reproduction steps, expected vs. actual behavior, Music Assistant version, provider version, and relevant MA logs (remember to redact your `bot_token` and user IDs if private).
- **Features:** describe the use case, proposed UX/API approach, and whether it targets the bot, Mini App, or **Telegram Connect**.

## Pull Requests

1. Fork and clone the repository.
2. Create a branch from **`dev`**: `git checkout -b feature/my-change`
3. Follow Music Assistant's async/OOP conventions (`ruff`, strict `mypy`, public methods before `_private` methods in classes, `MA001`–`MA006` rules).
4. Add or update unit tests under `tests/`.
5. Run all local checks (see [Testing & CI](/ma-provider-telegram/testing/)).
6. Update bilingual documentation in `docs-site/src/content/docs/` (both English root and `ru/`) when user-facing behavior or settings change.
7. Open a Pull Request targeting `dev`.

:::note
**Source of Truth:** This repository is the sole source of truth for the provider and is distributed through the [Music Assistant Community Catalog](https://github.com/music-assistant/community-catalog). Do not open provider issues or PRs against `music-assistant/server`.
:::

## License

This project is licensed under the **MIT License** (see [`LICENSE`](https://github.com/trudenboy/ma-provider-telegram/blob/dev/LICENSE)). By contributing, you agree that your contributions will be licensed under the same MIT License.

## Further Reading

- [Dev Environment](/ma-provider-telegram/development/)
- [Local Docker](/ma-provider-telegram/dev-docker/)
- [Testing & CI](/ma-provider-telegram/testing/)
- [Incident Management](/ma-provider-telegram/incident-management/)
