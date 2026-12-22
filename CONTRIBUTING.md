# Contributing

Thanks for helping. Bug reports, new providers, sources, templates and docs are all welcome.

## Setup

```bash
git clone --recurse-submodules https://github.com/Muneeb912-cmd/reelscribe && cd reelscribe
python -m venv .venv && . .venv/bin/activate
pip install -e ".[all,dev]"
pytest
ruff check .
```

Tests must not need network access or API keys. Use the fakes in `tests/conftest.py` and stand-in clients (see `tests/test_providers.py`). Tests that need ffmpeg skip themselves when it is missing; CI installs it.

## Guidelines

Project rules live in [AGENTS.md](AGENTS.md); it builds on the [AI Engineering Playbook](https://github.com/Muneeb912-cmd/ai-engineering-playbook), included as the `.playbook` submodule (`git submodule update --init` if it is empty). Commits follow [Conventional Commits](https://www.conventionalcommits.org/).

- Python 3.9+ (`from __future__ import annotations` in every module).
- The core depends only on PyYAML. Provider SDKs belong in optional extras and are imported inside the plugin, raising `MissingDependencyError` when absent.
- Never hold a whole media file in memory. Use `reelscribe.http.download()` and ffmpeg.
- Never log or write secrets. `Settings.redacted()` exists for anything written to disk.
- New user-facing behavior needs a test and a line in `CHANGELOG.md` under *Unreleased*.
- New built-in templates go in `src/reelscribe/templates/` with `name`, `description` and, if useful, `instructions` front matter.

Plugins that need heavy or niche dependencies are often better as separate packages using the entry points described in [docs/extending.md](docs/extending.md).

## Pull requests

Keep PRs focused, describe what changed and why, and make sure `pytest` and `ruff check .` pass.
