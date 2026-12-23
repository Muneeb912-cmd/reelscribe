Follow `.playbook/AGENTS.md` for all engineering, Git, verification, and reporting rules.
If `.playbook/AGENTS.md` is missing or empty, say so before starting work; don't proceed as if you had read it.
Set `REPORTS_ROOT = ~/reports` (keep records out of this public repository; see rule 07).

## Project-Specific Rules
- Read `docs/architecture.md` before changing the pipeline, a plugin interface or the config schema. Plugin interfaces (`Source`, `Transcriber`, `LLM`, `Output`), entry-point group names and config keys are public contracts: changing them is tier M or higher and needs a CHANGELOG entry.
- **The core depends only on PyYAML.** Provider SDKs (anthropic, openai, google-genai, google-auth, faster-whisper) are optional extras, imported inside the plugin that needs them, raising `MissingDependencyError` when missing.
- **Large media is a hard requirement.** Videos can be 10 GB or more and hours long. Never read a whole media file into memory; download with `reelscribe.http.download()` (streamed, resumable, disk-checked) and process with ffmpeg. Remote sources should implement `stream_info()` so big files stream audio only.
- Never delete or modify files outside `cache_dir`; local source files are read in place.
- Never log, print or write secrets (API keys, `LOOM_COOKIE`, OAuth tokens). Anything written next to outputs goes through `Settings.redacted()`.
- Claude requests must not send `temperature`, `top_p` or `top_k` (API version 2026-10-21 rejects them). Temperature is opt-in for other providers.
- Model IDs are defaults in `config.py`, never hard-coded elsewhere. Re-check provider docs before changing them.
- Python 3.9+: `from __future__ import annotations` in every module; no `match`, no runtime `X | Y` types.
- Tests need no network or API keys: use the fakes in `tests/conftest.py` and stand-in clients (`tests/test_providers.py`). ffmpeg tests skip without ffmpeg; CI installs it.
- Stack: Python, hatchling, pytest, ruff. Commands (from the repo root, in `.venv`):
  - `pip install -e ".[all,dev]"`: install with every provider and dev tools
  - `pytest`: run the tests
  - `ruff check .`: lint
  - `python -m build`: build the wheel and sdist (check templates/prompts are inside)
  - `claude plugin validate .`: check the Claude Code plugin and marketplace manifests
  - `python scripts/release_check.py`: versions, CHANGELOG and skill metadata agree (CI runs it); `scripts/bump_version.py X.Y.Z` to bump; releases follow `docs/RELEASING.md`
  - `reelscribe ui --no-browser --port 0`: run the web UI (prints the tokenized URL)
- The web UI (`src/reelscribe/ui/`) can read local paths and spend API credits: keep the token check, loopback Host check and CSP on every route, and render model output only through the escaping Markdown renderer (no `innerHTML` with raw text).
- The version lives only in `src/reelscribe/__init__.py` (pyproject reads it) and must match both `.claude-plugin/*.json` manifests. Release only by tag through `release.yml`; never upload to PyPI by hand.
- Pushes that touch `.github/workflows/` go over SSH (`git push git@github.com:Muneeb912-cmd/reelscribe.git <branch>`); the HTTPS token lacks the `workflow` scope.

## Conflicts with the playbook
- None yet.
