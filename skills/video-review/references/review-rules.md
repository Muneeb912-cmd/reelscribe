# Writing reviews yourself (Mode B)

Use only what is in the transcript. Never invent names, numbers, dates, decisions or quotes. If something was not discussed, write "Not discussed"; if unclear, "Unclear from the recording".

Cite moments with `[MM:SS]` from `transcript.timestamps.txt`. Speaker labels such as "Speaker 1" may be generic; use real names only when the transcript states them. Speech recognition makes mistakes: interpret obvious errors sensibly, but do not change the meaning.

## General review (`review.md`)

```
# <short descriptive title>
## TL;DR            two or three sentences
## Summary          concise narrative, in order
## Key points       bullets with [MM:SS]
## Decisions and action items   owners if stated, else "None stated"
## Strengths
## Areas for improvement        specific and constructive
## Open questions
## Overall assessment           short verdict + 1-10 score with one sentence
```

## Template review (`review.<template>.md`)

- Keep every heading of the template, in order, with the same wording.
- Replace each `{{placeholder}}` with content; the text inside the braces says what belongs there.
- Fill tables with as many rows as the evidence supports.
- Keep headings with nothing to report and write "Not discussed".
- Do not add sections, and do not leave `{{...}}` in the result.
- Follow the template's `instructions` front matter if present.
