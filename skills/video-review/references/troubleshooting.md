# Troubleshooting

| Message | Fix |
|---|---|
| `ffmpeg is required` | Install ffmpeg (`brew install ffmpeg` / `sudo apt install ffmpeg` / `winget install ffmpeg`). |
| `The 'openai' package is required` | `pip install 'reelscribe[openai]'` (or `[anthropic]`, `[gemini]`, `[gdrive]`, `[whisper]`, `[all]`). |
| `returned a web page instead of a media file` | The Drive or Loom file is private. Share it as "anyone with the link", or set up auth (`reelscribe auth gdrive`, `LOOM_COOKIE`). |
| `Could not get a download link for Loom video` | The Loom link is private or the ID is wrong. |
| `Not enough disk space` | Free space, point `cache_dir` at a bigger disk, or keep `media.download: auto` so large remote videos stream audio only. |
| `was interrupted ... run again to resume` | Run the same command again; the download resumes. |
| `larger than OpenAI's 25 MB limit` | Lower `media.chunk_seconds` (default 600) or `media.audio_bitrate`. |
| 401 / authentication errors | The API key for that provider is missing or wrong (`reelscribe providers`). |
| A review is missing but the transcript is there | One output failed; see `errors` in `run.json`. Re-run `reelscribe review <folder>/transcript.json -l <provider>` to redo only reviews. |
| Wrong language | Pass `--language <code>` for the spoken language and `--review-language` for reviews. |
