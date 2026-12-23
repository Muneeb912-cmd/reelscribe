# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-12-22

### Added
- Sources: Loom, Google Drive (public, API key, service account, OAuth), direct URLs (including HLS) and local files.
- Transcribers: OpenAI (`gpt-transcribe`, `whisper-1`, compatible endpoints), Gemini (timestamps and speaker labels) and offline faster-whisper.
- Reviews with Claude, GPT and Gemini: a general review and template-driven reviews, with several LLMs side by side.
- Six built-in templates and a Markdown template format with front-matter instructions.
- Outputs: plain-text, timestamped text, SRT, VTT and JSON transcripts, review Markdown and a `run.json` manifest.
- Large-file handling: audio-only streaming for big remote videos, resumable downloads, disk-space checks, deletion of downloads after transcription, parallel chunked transcription and map-reduce reviews.
- Caching of media and transcripts; `reelscribe cache` command.
- Plugin registries with entry points for sources, transcribers, LLMs and outputs; aliases for OpenAI-compatible providers.
- CLI (`run`, `transcribe`, `review`, `templates`, `providers`, `cache`, `auth`, `init`) and Python API.
- `video-review` agent skill, packaged as a Claude Code plugin and marketplace.
- Web UI: `reelscribe ui` serves a local single-page app (stdlib server, no new dependencies) for links, streamed uploads and local files. It covers provider, model, template and output selection, a template editor, live progress, cancelling, and a results viewer with rendered Markdown, copy and download. It is protected by a per-session token, loopback-only Host checks and a strict CSP.
- `reelscribe cache` also counts and clears UI uploads.
- AI Engineering Playbook v1.3.1 as the `.playbook` submodule, with `AGENTS.md` project rules and `CLAUDE.md`.
- CI on Linux, macOS and Windows (Python 3.9-3.13, real ffmpeg integration tests, package checks) and a tag-triggered release pipeline: tests, one build, PyPI trusted publishing, build provenance, GitHub Release.
