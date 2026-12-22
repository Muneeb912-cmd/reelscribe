# Extending reelscribe

Every stage is a plugin. Register one at runtime:

```python
from reelscribe import registry
registry.llms.register("mistral", MistralLLM)
```

or ship it as a package with an entry point, and it is picked up automatically:

```toml
[project.entry-points."reelscribe.llms"]          # or .sources / .transcribers / .outputs
mistral = "reelscribe_mistral:MistralLLM"
```

Provider settings come from `providers.<name>` in `reelscribe.yaml`; source settings from `sources.<name>`.

## LLM provider

```python
from reelscribe.llm.base import LLM
from reelscribe.models import LLMResponse

class MistralLLM(LLM):
    def default_model(self) -> str:
        return "mistral-large-latest"

    def _complete(self, system, prompt, *, max_tokens, temperature):
        from mistralai import Mistral
        client = Mistral(api_key=self.config.get("api_key"))
        resp = client.chat.complete(
            model=self.model, max_tokens=max_tokens,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        )
        return LLMResponse(text=resp.choices[0].message.content, provider=self.name, model=self.model)
```

`complete()` (from the base class) adds retries. Raise on failure; never return empty text. `temperature` is `None` unless the user set one; send it only when it is not `None`.

## Transcriber

```python
from reelscribe.transcribers.base import Transcriber
from reelscribe.models import Segment, Transcript

class DeepgramTranscriber(Transcriber):
    name = "deepgram"

    def default_model(self):
        return self.config.get("model", "nova-3")

    def transcribe(self, media, workdir, language=None):
        # audio_chunks() gives ffmpeg-extracted mono MP3 chunks with offsets;
        # map_chunks() runs them in parallel with retries and merges in order.
        chunks = self.audio_chunks(media, workdir, chunk_seconds=3600)
        segments = self.map_chunks(chunks, lambda path, offset: self._one(path, offset, language))
        return Transcript(segments=segments, provider=self.name, model=self.model,
                          source=media.source, title=media.title, language=language)

    def _one(self, path, offset, language):
        words = call_deepgram(path, self.config["api_key"], self.model, language)
        return [Segment(offset + w.start, offset + w.end, w.text, w.speaker) for w in words]
```

## Source

```python
import re
from reelscribe.sources.base import Source, StreamInfo
from reelscribe.http import download
from reelscribe.models import MediaFile

class VimeoSource(Source):
    name = "vimeo"
    priority = 10                       # lower is tried first; http is 1000

    @classmethod
    def matches(cls, uri):
        return bool(re.match(r"https?://(www\.)?vimeo\.com/\d+", uri))

    def cache_key(self, uri):           # stable id, so caching survives URL variations
        return "vimeo:" + uri.rstrip("/").rsplit("/", 1)[-1]

    def fetch(self, uri, dest_dir):
        url, title = resolve_vimeo(uri, self.config.get("token"))
        path, ctype = download(url, dest_dir, filename=f"{title}.mp4", progress=self.progress)
        return MediaFile(path=path, source=uri, title=title, mime_type=ctype)

    def stream_info(self, uri):         # optional: enables audio-only streaming for big files
        url, title = resolve_vimeo(uri, self.config.get("token"))
        return StreamInfo(url=url, title=title, size=None, metadata={"source": uri})
```

Use `reelscribe.http.download()` for large files: it streams to disk, resumes, checks free space and reports progress.

## Output

```python
from reelscribe.outputs.base import Output

class SlackOutput(Output):
    name = "slack"
    needs_llm = True                    # skipped with a note when no LLM is configured

    def write(self, ctx):
        llm = ctx.llms[0]
        summary = ctx.reviewer(llm).general(ctx.transcript)   # shares the cached material
        post_to_slack(ctx.settings.get("slack.webhook"), summary.text)
        path = ctx.out_dir / "slack.txt"
        path.write_text(summary.text, encoding="utf-8")
        return [path]
```

Then `--outputs transcript,review,slack`.

## Prompts

The prompts are Markdown files in `src/reelscribe/prompts/`. To change review behavior without code, prefer `review.extra_instructions` or a template's `instructions:` front matter.
