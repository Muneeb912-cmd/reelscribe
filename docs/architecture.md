# Architecture

reelscribe is a pipeline of four plugin types joined by plain data classes (`src/reelscribe/models.py`).

```
Source ──fetch──► MediaFile ──Transcriber──► Transcript ──Outputs──► files
                                                     └── Reviewer(LLM) for review outputs
```

| Stage | Interface | Built-ins | Registry / entry-point group |
|---|---|---|---|
| Source | `reelscribe.sources.base.Source` | `loom`, `gdrive`, `http`, `local` | `registry.sources` / `reelscribe.sources` |
| Transcriber | `reelscribe.transcribers.base.Transcriber` | `openai`, `gemini`, `whisper` | `registry.transcribers` / `reelscribe.transcribers` |
| LLM | `reelscribe.llm.base.LLM` | `anthropic`, `openai`, `gemini` | `registry.llms` / `reelscribe.llms` |
| Output | `reelscribe.outputs.base.Output` | `transcript`, `timestamps`, `srt`, `vtt`, `json`, `review`, `template-review` | `registry.outputs` / `reelscribe.outputs` |

Built-ins are registered by dotted path and imported on first use, so a missing optional SDK only affects the provider that needs it.

## Fetch

`resolve_source()` uses an explicit `name:` prefix if there is one, otherwise the `matches()` of each source in `priority` order (Loom and Drive first, `http` last).

`Pipeline.fetch()`:

1. Returns the cached `MediaFile` if `cache/media/<key>/media.json` exists.
2. For remote sources, unless `media.download: always`, asks `Source.stream_info()` for a direct URL. If the file is larger than `media.stream_threshold_mb`, or its size is unknown, ffmpeg extracts only the audio from the URL (`media.extract_audio_from_url`) and the video is never stored.
3. Otherwise `Source.fetch()` downloads with `http.download()`: 1 MB streaming, resume from `.part` via HTTP Range, a free-space check, and refusal of HTML pages (private files).

## Transcribe

`Transcriber.audio_chunks()` converts the media to 16 kHz mono MP3 at 64 kbit/s and splits it into `chunk_seconds` pieces with real offsets from ffprobe. `map_chunks()` transcribes the chunks in a thread pool with retries and merges the segments in order, shifting timestamps by each chunk's offset.

- **OpenAI**: `audio.transcriptions.create`. `whisper*` models return `verbose_json` segments; others return text, which `distribute_segments()` splits into sentences with times estimated from character counts (`approximate_timestamps=True`).
- **Gemini**: uploads each chunk to the Files API and asks for a JSON array of `{start, end, speaker, text}` with a response schema.
- **Whisper**: faster-whisper locally, with VAD.

Transcripts are cached per media key, provider, model and language.

When `media.keep_downloads` is false, a downloaded video is deleted after transcription once its extracted audio exists, and `media.json` is pointed at the audio. Files outside the cache directory (local sources) are never deleted.

## Review

`Reviewer` (`review.py`) holds one LLM. It builds the material once per transcript:

- the timestamped transcript, if it fits in `review.max_input_chars`;
- otherwise **map-reduce**: the text is split into `chunk_chars` pieces, each is condensed into detailed notes in parallel (`prompts/condense.md`), and the notes become the material.

`general()` uses `prompts/general_review.md`; `templated()` uses `prompts/template_review.md` with the template body and its instructions. `render()` substitutes `{key}` in a single pass, so braces in user templates and transcripts are never touched.

`OutputContext.reviewer()` shares one `Reviewer` per LLM across outputs, so condensed notes are computed once even with several templates. Review jobs (LLM × template) run in parallel.

## Failure handling

- `retry.with_retries()` retries transient errors (rate limits, 5xx, timeouts) with exponential backoff and jitter, and fails fast on authentication, validation and missing-dependency errors.
- Each output runs on its own: a failure is recorded in `RunResult.errors` and `run.json` and the others continue (`--strict` stops instead).
- Errors that the user can fix are `ReelscribeError` subclasses and appear as one-line messages in the CLI.

## Web UI

`reelscribe ui` (`src/reelscribe/ui/`) is a stdlib `ThreadingHTTPServer` that serves a static single-page app (`ui/static/`) and a JSON API over the same `Pipeline`:

| Endpoint | Purpose |
|---|---|
| `GET /api/status` | providers, SDK and key status, ffmpeg, defaults, templates |
| `GET/POST /api/templates[/<name>]` | read templates; save one to `~/.config/reelscribe/templates` |
| `POST /api/upload?filename=` | stream a file to `cache_dir/uploads/` in 1 MB pieces |
| `POST /api/jobs`, `GET /api/jobs[/<id>]` | start a run, list runs, get status and log |
| `POST /api/jobs/<id>/cancel` | cooperative cancel, at the next progress step |
| `GET /api/jobs/<id>/files/<name>` | a result file (only files the job listed, inside its folder) |

`JobManager` (`ui/jobs.py`) runs jobs on a two-worker thread pool. A job's progress callback writes its log and raises `JobCancelled` once cancel is requested.

Security: loopback bind by default; a random token is required on every API call, compared with `hmac.compare_digest`; requests whose Host header is not a loopback name are refused (DNS rebinding); strict CSP with no inline script; `nosniff`; the Markdown renderer escapes all text before formatting, so model output cannot inject HTML.

## Configuration

`Settings.load()` merges the defaults, the config file (with `${ENV}` interpolation), environment variables (API keys) and overrides. `factory.build_llm()` and `build_transcriber()` resolve `name[:model]`, so `providers.<alias>.type` can point any alias at a plugin (for example an OpenAI-compatible endpoint).
