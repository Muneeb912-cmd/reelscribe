# reelscribe

**Turn any video into a transcript, a template-driven review and a general review, using Claude, GPT or Gemini.**

[![CI](https://github.com/Muneeb912-cmd/reelscribe/actions/workflows/ci.yml/badge.svg)](https://github.com/Muneeb912-cmd/reelscribe/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.9%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

reelscribe fetches a video from **Loom**, **Google Drive**, a **URL** or **local storage**, transcribes it, and writes:

1. **A full transcript**: `transcript.txt`, plus timestamped text, SRT, VTT and JSON.
2. **A template review**: give it any Markdown template (meeting notes, sales call, bug bash, your company's format) and the review follows it heading by heading.
3. **A general review**: TL;DR, key points, decisions, strengths, improvements and an overall score.

It is a **web app**, a CLI, a Python library and an **AI agent skill** (a Claude Code plugin), and every part can be swapped: sources, transcription engines, LLMs, outputs and templates.

![reelscribe web UI: a finished run with the general review](docs/screenshots/run-results.jpg)

```bash
reelscribe run "https://www.loom.com/share/<id>" -t meeting-notes
```

```
reelscribe-output/weekly-sync/
├── transcript.txt              full transcript
├── transcript.timestamps.txt   [MM:SS] per line
├── transcript.srt / .vtt       subtitles
├── transcript.json             segments, speakers, timings
├── review.md                   general review
├── review.meeting-notes.md     follows your template
└── run.json                    models, token usage, errors
```

## Contents

- [Features](#features)
- [Install](#install)
- [Quick start](#quick-start)
- [Web UI](#web-ui) (screenshots)
- [Use it as an AI skill](#use-it-as-an-ai-skill)
- [Sources: Loom, Google Drive, URL, local](#sources)
- [Templates](#templates)
- [Choosing models](#choosing-models)
- [Large and long videos](#large-and-long-videos)
- [Configuration](#configuration)
- [Python API](#python-api)
- [Extending reelscribe](#extending-reelscribe)
- [How it works](#how-it-works)
- [Development and CI/CD](#development)

## Features

- **Three providers, mix and match.** Transcribe with OpenAI (`gpt-transcribe`), Gemini or offline Whisper, and review with Claude, GPT or Gemini. Run several LLMs at once to compare their reviews side by side.
- **Any OpenAI-compatible endpoint**: OpenRouter, Groq, Azure, Ollama, vLLM, LM Studio. Add it as a named alias in the config.
- **Your templates.** Templates are plain Markdown with optional instructions; six come built in.
- **Any size, any length.** 10 GB files and multi-hour recordings are fine: streaming audio extraction, resumable downloads, chunked parallel transcription, map-reduce reviews.
- **Caching.** Re-running with a new template or model skips the download and transcription.
- **Fault tolerant.** Retries with backoff; one failed review never loses the transcript or the other reviews.
- **Pluggable.** Sources, transcribers, LLMs and outputs are registries; third-party packages add plugins through Python entry points.
- **Web UI included.** `reelscribe ui` serves a local app with no extra dependencies.
- **Light.** The core depends only on PyYAML. Provider SDKs are optional extras.

## Install

```bash
pip install "reelscribe[all] @ git+https://github.com/Muneeb912-cmd/reelscribe"
```

Or pick only the providers you need: `reelscribe[anthropic]`, `[openai]`, `[gemini]`, `[gdrive]` (private Drive files), `[whisper]` (offline transcription).

You also need **ffmpeg**: `brew install ffmpeg` (macOS), `sudo apt install ffmpeg` (Debian/Ubuntu) or `winget install ffmpeg` (Windows).

Set the keys for the providers you use:

```bash
export OPENAI_API_KEY=...      # transcription with gpt-transcribe, and/or GPT reviews
export ANTHROPIC_API_KEY=...   # Claude reviews
export GEMINI_API_KEY=...      # Gemini transcription and/or reviews
```

Check everything with `reelscribe providers`.

## Quick start

```bash
# Everything: transcript + general review + template review
reelscribe run ./demo.mp4 -t product-demo

# Transcript only (no LLM)
reelscribe transcribe "https://drive.google.com/file/d/<id>/view"

# Transcribe with Gemini, review with Claude and GPT, compare
reelscribe run "https://www.loom.com/share/<id>" -T gemini -l anthropic -l openai

# Your own template, extra focus, a specific model
reelscribe run call.mp4 -t ./templates/qbr.md -l anthropic:claude-opus-5-5 \
  --instructions "Focus on churn risk"

# Re-review an existing transcript (txt, srt, vtt or reelscribe json)
reelscribe review reelscribe-output/demo/transcript.json -t sales-call -l gemini
```

| Command | Does |
|---|---|
| `ui` | open the web interface |
| `run SOURCE` | fetch, transcribe, write all outputs |
| `transcribe SOURCE` | transcript files only |
| `review FILE` | reviews for an existing transcript |
| `templates list` / `show NAME` | browse templates |
| `providers` | plugins, SDKs, keys, ffmpeg |
| `cache info` / `cache clear` | disk used by cached media, uploads and transcripts |
| `auth gdrive` | authorize private Google Drive access |
| `init` | write an example `reelscribe.yaml` |

Useful flags: `-T/--transcriber`, `-l/--llm` (repeatable), `-t/--template` (repeatable), `--outputs transcript,srt,review`, `--language`, `--review-language`, `--instructions`, `-o/--out`, `--no-review`, `--no-cache`, `--json` (machine-readable summary for scripts and agents).

## Web UI

```bash
reelscribe ui
```

This opens a local web app in your browser.

**Start a run and read the results.** Pick a source, a transcriber, one or more reviewers and templates on the left; progress and every output appear on the right.

![New run form and the general review of a finished run](docs/screenshots/run-results.jpg)

**Template reviews** follow your template heading by heading, tables included:

![A meeting-notes template review with an action-item table](docs/screenshots/template-review.jpg)

**The transcript**, plus SRT and `run.json`, with copy and download buttons:

![The plain-text transcript tab with speaker labels](docs/screenshots/transcript.jpg)

**Write your own templates** in the built-in editor:

![The new-template editor with a bug-bash template](docs/screenshots/template-editor.jpg)

<sub>Screenshots are from a demo run with stand-in providers (shown as `demo`), so no API keys were used. With keys set, Claude, GPT and Gemini appear as reviewers.</sub>

- **Sources:** paste a Loom, Google Drive or video link, drop a file (streamed to disk, so multi-GB uploads work), or point to a file on disk.
- **Options:** pick the transcriber, one or more reviewers (each with an optional model override), templates and transcript formats.
- **Templates:** preview any template, or write your own in the built-in editor. Saved templates go to `~/.config/reelscribe/templates`.
- **Runs:** live progress, cancel, and a viewer with rendered reviews, the transcript, and copy and download buttons.
- **Setup:** the chips in the top bar show whether ffmpeg, the SDKs and the API keys are ready.

The UI uses the same config and cache as the CLI. It listens on `127.0.0.1` only, and every request must carry a random per-session token, which is in the link `reelscribe ui` prints and opens. It refuses requests whose Host header isn't a loopback name. Options: `--port 8765`, `--no-browser`, `--host` (only if you understand that anyone who can reach the port and has the link can read local files and use your keys).

## Use it as an AI skill

The repo is a **Claude Code plugin** that ships the `video-review` skill. Once it is installed, ask in plain language and the agent runs reelscribe for you:

```
/plugin install reelscribe --marketplace Muneeb912-cmd/reelscribe
```

(On Claude Code versions before 2.1.275: `/plugin marketplace add Muneeb912-cmd/reelscribe`, then `/plugin install reelscribe@reelscribe`.)

> "Transcribe this Loom and give me meeting notes: https://www.loom.com/share/..."
>
> "Review the demo in ~/Movies/sprint-12.mov with our bug-bash template, compare Claude and Gemini"

The skill works in two modes:

- **reelscribe writes the reviews** when an LLM key is configured, with map-reduce for long videos.
- **The agent writes the reviews itself** from the transcript when no LLM key is set. Only transcription is needed, and with `-T whisper` that runs offline with no key at all.

The skill is a standard [Agent Skill](skills/video-review/SKILL.md) folder (`SKILL.md` plus references), so it also works in other agents that load skills, and you can upload the folder as a custom skill.

## Sources

| Source | Example | Notes |
|---|---|---|
| **Loom** | `https://www.loom.com/share/<id>` | Link must be viewable by anyone with it. For private videos set `LOOM_COOKIE` to a logged-in browser's `Cookie` header. |
| **Google Drive** | `https://drive.google.com/file/d/<id>/view` | "Anyone with the link" works with no setup. Private files: OAuth, service account or API key (below). |
| **URL** | `https://cdn.example.com/video.mp4` | Any direct media link; HLS `.m3u8` works too. |
| **Local** | `./recording.mov` | Read in place, never copied. |

Force a source with a prefix: `gdrive:<file-id>`, `loom:<id>`, `local:./file`.

**Private Google Drive files**, in order of convenience:

```bash
# 1. Your own Google account (OAuth, read-only). Create an OAuth "Desktop app"
#    client in Google Cloud Console, download its JSON, then once:
reelscribe auth gdrive --client-secrets client_secret.json

# 2. A service account: share the file/folder with its email, then
export GOOGLE_APPLICATION_CREDENTIALS=/path/to/service-account.json

# 3. An API key (public files, avoids Drive's large-file warning page)
export GOOGLE_DRIVE_API_KEY=...
```

> Only process recordings you own or have permission to use. Loom has no official download API; reelscribe uses the same endpoint as Loom's web player.

## Templates

A template is a Markdown file: the body is the structure to follow, and optional front matter adds instructions.

```markdown
---
name: bug-bash
description: Findings from a recorded bug bash
instructions: |
  Every bug needs a timestamp. Severity is high if it blocks a user flow.
---
# Bug bash: {{feature}}

## Bugs
| Severity | Bug | Steps | Timestamp |
|---|---|---|---|

## Verdict
{{ship / fix first}}, with reasons
```

The model keeps every heading, fills `{{placeholders}}` from the transcript, writes "Not discussed" for empty sections, and adds nothing else.

Built in: `meeting-notes`, `sales-call`, `product-demo`, `interview`, `lecture`, `feedback`. Pass a path (`-t ./bug-bash.md`) or a name; names are looked up in `template_dirs`, then `~/.config/reelscribe/templates/`, then the built-ins. A user template with a built-in's name overrides it. Several `-t` flags give several reviews in one run.

## Choosing models

Defaults (all overridable):

| Role | Provider | Default model |
|---|---|---|
| Transcription | `openai` | `gpt-transcribe` |
| Transcription | `gemini` | `gemini-3.8-flash` (timestamps + speaker labels) |
| Transcription | `whisper` | `small` (offline, faster-whisper) |
| Review | `anthropic` | `claude-sonnet-5-6` |
| Review | `openai` | `gpt-6.2-sol` |
| Review | `gemini` | `gemini-3.8-flash` |

Use `provider:model` anywhere: `-l anthropic:claude-opus-5-5`, `-T openai:whisper-1`. With `whisper-1`, OpenAI returns exact segment timestamps; `gpt-transcribe` returns text, and reelscribe estimates sentence timings (marked `approximate_timestamps` in the JSON). Gemini returns timestamps and speaker labels.

**Aliases for any OpenAI-compatible service** (in `reelscribe.yaml`):

```yaml
providers:
  openrouter:
    type: openai
    base_url: https://openrouter.ai/api/v1
    api_key: ${OPENROUTER_API_KEY}
    model: anthropic/claude-sonnet-5-6
  groq:
    type: openai
    base_url: https://api.groq.com/openai/v1
    api_key: ${GROQ_API_KEY}
    transcription_model: whisper-large-v3
  local:
    type: openai
    base_url: http://localhost:11434/v1
    api_key: ollama
    model: llama3.3
```

Then `-T groq -l openrouter -l local`.

## Large and long videos

reelscribe is built for recordings of any length and files of 10 GB and more:

| Concern | What happens |
|---|---|
| Memory | Nothing is loaded into memory whole: downloads go to disk in 1 MB pieces and ffmpeg reads sequentially. |
| Huge remote files | Remote videos above `media.stream_threshold_mb` (500 MB), or of unknown size, are **not downloaded**: ffmpeg reads only the audio track from the link, about 0.5 MB per minute. A 10 GB, 3-hour video becomes about 85 MB of audio. |
| Local files | Used in place, never copied. |
| Interrupted downloads | Resumed from where they stopped (HTTP ranges); ffmpeg streams reconnect on dropped connections. |
| Disk space | Checked before downloading; downloaded videos are deleted once their audio is extracted (`media.keep_downloads: false`). `reelscribe cache clear` frees the rest. |
| Provider upload limits | Audio is split into chunks (`media.chunk_seconds`, 10 minutes by default, well under OpenAI's 25 MB) and transcribed in parallel (`concurrency`). Gemini never receives video files over 2 GB. |
| Long transcripts | Over `review.max_input_chars`, the transcript is condensed part by part in parallel, then reviewed from the notes, so any length fits any model. |
| Quality | Audio is normalized to 16 kHz mono, which is what speech models use, so 4K and 480p sources give the same transcript. |

Set `media.download: always` to keep full downloads, or `never` to always stream audio.

## Configuration

`reelscribe init` writes a commented `reelscribe.yaml`. Settings are resolved in this order, highest first: command-line flags, environment variables, the config file (`--config`, `$REELSCRIBE_CONFIG`, `./reelscribe.yaml`, `~/.config/reelscribe/config.yaml`), then the built-in defaults. Values can reference the environment as `${VAR}` or `${VAR:-default}`.

```yaml
transcriber: gemini
llms: [anthropic, openai]
outputs: [transcript, srt, json, review]
templates: [meeting-notes]
concurrency: 4
review:
  max_output_tokens: 8000
  language: en               # write reviews in English whatever the spoken language
  extra_instructions: "Use British spelling."
media:
  stream_threshold_mb: 500
  chunk_seconds: 600
providers:
  anthropic: { model: claude-opus-5-5 }
```

All keys and their defaults are in [`src/reelscribe/config.py`](src/reelscribe/config.py).

## Python API

```python
from reelscribe import Pipeline, Settings

pipe = Pipeline(Settings.load())
result = pipe.run(
    "https://www.loom.com/share/<id>",
    transcriber="gemini",
    llms=["anthropic", "openai:gpt-6.2-sol"],
    templates=["meeting-notes", "./templates/qbr.md"],
    outputs=["transcript", "srt", "review", "template-review"],
)
print(result.transcript.text)
for review in result.reviews:
    print(review.kind, review.template, review.provider, review.path)
```

Each stage also works on its own: `pipe.fetch(uri)`, `pipe.transcribe(media)`, `pipe.write_outputs(transcript, out_dir, ...)`.

## Extending reelscribe

Every extension point is a registry: `reelscribe.registry.sources`, `transcribers`, `llms` and `outputs`. Register at runtime, or publish a package with an entry point:

```toml
[project.entry-points."reelscribe.llms"]
mistral = "reelscribe_mistral:MistralLLM"
```

```python
from reelscribe.llm.base import LLM
from reelscribe.models import LLMResponse

class MistralLLM(LLM):
    def default_model(self):
        return "mistral-large-latest"

    def _complete(self, system, prompt, *, max_tokens, temperature):
        text = call_mistral(self.config["api_key"], self.model, system, prompt, max_tokens)
        return LLMResponse(text=text, provider=self.name, model=self.model)
```

After `pip install reelscribe-mistral`, `-l mistral` just works. See [docs/extending.md](docs/extending.md) for sources (YouTube, Zoom, S3, Vimeo...), transcribers (Deepgram, AssemblyAI...) and outputs (Notion, Slack, PDF...).

## How it works

```
source ──► fetch ──► audio (ffmpeg, 16 kHz mono) ──► chunks ──► transcriber (parallel)
  Loom       │  stream audio only for big remote files            OpenAI / Gemini / Whisper
  Drive      │  resumable download otherwise                            │
  URL        │  local files in place                                    ▼
  local      ▼                                                     Transcript
           cache  ◄───────────────── cached by source + model ─────────┤
                                                                       ▼
                                       outputs: txt · timestamps · srt · vtt · json
                                                review (per LLM) · template review (per LLM × template)
                                                      └─ map-reduce when the transcript is long
```

More in [docs/architecture.md](docs/architecture.md).

## Development

```bash
git clone --recurse-submodules https://github.com/Muneeb912-cmd/reelscribe && cd reelscribe
python -m venv .venv && . .venv/bin/activate
pip install -e ".[all,dev]"
pytest && ruff check .
```

The tests need no network or API keys; the ffmpeg integration tests run when ffmpeg is installed. See [CONTRIBUTING.md](CONTRIBUTING.md).

### CI/CD

| Workflow | Runs on | What it does |
|---|---|---|
| [`ci.yml`](.github/workflows/ci.yml) | every pull request and push to `main` | `ruff`; version/CHANGELOG/skill consistency; tests on Linux (Python 3.9-3.13, real ffmpeg), macOS and Windows; builds the wheel and sdist, runs `twine check`, checks the wheel ships its prompts, templates and UI, and smoke-tests a clean install |
| [`release.yml`](.github/workflows/release.yml) | a pushed `v*` tag | checks the tag matches the version, reruns the whole CI, builds once, attests build provenance, publishes to PyPI with trusted publishing (no stored token), then creates a GitHub Release with the same files and the CHANGELOG notes |
| [`dependabot.yml`](.github/dependabot.yml) | weekly | grouped updates for GitHub Actions and Python dependencies |

All actions are pinned to commit SHAs, jobs get the least permissions they need, and checkouts don't keep credentials. How to cut a release: [docs/RELEASING.md](docs/RELEASING.md).

AI coding agents working on this repo follow [`AGENTS.md`](AGENTS.md), which builds on the [AI Engineering Playbook](https://github.com/Muneeb912-cmd/ai-engineering-playbook) (the `.playbook` submodule). If you cloned without `--recurse-submodules`, run `git submodule update --init`.

## License

[MIT](LICENSE)
