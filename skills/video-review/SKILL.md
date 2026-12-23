---
name: video-review
description: Transcribe a video from Loom, Google Drive, a URL or a local file and turn it into a full transcript, a review that follows a template, and a general review, using Claude, GPT or Gemini. Use when the user shares a Loom or Google Drive video link or a video/audio file and asks for a transcript, summary, meeting notes, review, recap, action items, subtitles, or a write-up that follows their template.
---

# Video review with reelscribe

`reelscribe` is a CLI that fetches a video, transcribes it, and writes reviews. This skill drives it.

Outputs (all in one folder per video):

| File | What it is |
|---|---|
| `transcript.txt` | Full plain-text transcript, one paragraph per speaker turn |
| `transcript.timestamps.txt` | One line per utterance with `[MM:SS]` |
| `transcript.srt` / `.vtt` / `.json` | Subtitles and structured data |
| `review.md` | General review (TL;DR, key points, decisions, strengths, improvements, score) |
| `review.<template>.md` | Review that follows a template exactly |
| `run.json` | What ran: models, files, token usage, errors |

## 1. Check the setup

```bash
reelscribe --version || pip install 'reelscribe[all]'
reelscribe providers          # ffmpeg, installed SDKs, which API keys are set
```

- ffmpeg is needed for most inputs (`brew install ffmpeg`, `sudo apt install ffmpeg`, `winget install ffmpeg`).
- Keys come from `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY` or a `reelscribe.yaml`. Never print, echo or log key values. If a key is missing, ask the user to set it in their shell; do not ask them to paste it into the chat.

## 2. Pick the mode

**Mode A: reelscribe writes everything** (a transcription provider and an LLM key are configured):

```bash
reelscribe run "<video>" -t meeting-notes --json
```

**Mode B: you write the reviews** (no LLM key, or the user wants you to review). Only transcription runs through reelscribe; `whisper` needs no key at all:

```bash
reelscribe transcribe "<video>" --json            # or: -T whisper (offline, no key)
reelscribe templates show meeting-notes           # if a template is wanted
```

Then read `transcript.timestamps.txt` and write `review.md` and/or `review.<template>.md` into the same folder yourself. Follow the rules in [references/review-rules.md](references/review-rules.md).

Prefer Mode A when keys exist, because it handles transcripts too long for your context (map-reduce). In Mode B with a very long transcript, read it in parts and take notes per part before writing.

## 3. Choose options from the request

| User says | Flag |
|---|---|
| "use Claude / GPT / Gemini", "compare models" | `-l anthropic`, `-l openai`, `-l gemini`; repeat `-l` to compare (one file per model) |
| a specific model | `-l anthropic:claude-opus-5-5`, `-T openai:gpt-transcribe` |
| "transcribe with Gemini", "offline" | `-T gemini`, `-T whisper` |
| a template by name | `-t meeting-notes` (see `reelscribe templates list`) |
| their own template (file or pasted text) | save pasted text to `./templates/<name>.md`, then `-t ./templates/<name>.md` |
| "just the transcript" | `reelscribe transcribe` or `run --no-review` |
| subtitles | `--outputs transcript,srt,vtt` |
| language | `--language es` (spoken), `--review-language en` (reviews) |
| extra focus ("focus on risks") | `--instructions "Focus on risks and blockers"` |
| output location | `-o ./notes/<name>` |

Built-in templates: `meeting-notes`, `sales-call`, `product-demo`, `interview`, `lecture`, `feedback`. Template format: [references/templates.md](references/templates.md).

## 4. Sources

- **Loom**: `https://www.loom.com/share/<id>`. The link must be viewable by anyone with it; for private videos the user sets `LOOM_COOKIE`. Only process recordings the user owns or may use.
- **Google Drive**: `https://drive.google.com/file/d/<id>/view`. "Anyone with the link" files work with no setup. For private files: `reelscribe auth gdrive --client-secrets client.json` once (OAuth), or a service account (`GOOGLE_APPLICATION_CREDENTIALS`).
- **Local file / URL**: a path or a direct `https://` media link.

## 5. Large or long videos

Videos of any length and size (10 GB+) are fine:
- Local files are read in place, never copied.
- Remote videos above 500 MB (`media.stream_threshold_mb`) are not downloaded: ffmpeg reads only the audio track from the link.
- Downloads resume after interruption, and the downloaded video is deleted once its audio is extracted.
- Audio is split into chunks and transcribed in parallel; long transcripts are condensed in parts before review.

Tell the user that long videos take a while; run the command in the background if your environment supports it. `reelscribe cache info` / `reelscribe cache clear` manage disk use.

## 6. Prefer a UI?

If the user would rather click than type, `reelscribe ui` opens a local web app with the same options, a template editor and a results viewer. Tell them to run it in their own terminal: it keeps running until stopped.

## 7. Report back

Use the `--json` summary. Give the output folder, list the files, and paste the TL;DR from `review.md` (or a short summary). Mention anything listed under `errors`. If `approximate_timestamps` is true in `run.json`, say the timestamps are estimates.

Troubleshooting: [references/troubleshooting.md](references/troubleshooting.md).
