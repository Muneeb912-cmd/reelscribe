# Template format

A template is a Markdown file. The body is the structure the review must follow. Optional YAML front matter adds a name, a description and instructions for the model.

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

## UX papercuts
- {{issue}} ({{timestamp}})

## Verdict
{{ship / fix first}}, with reasons
```

- `{{placeholders}}` describe what goes there; the model replaces them.
- Templates are found by path (`-t ./bug-bash.md`) or by name in `template_dirs` (config), `~/.config/reelscribe/templates/`, then the built-ins.
- A file in `~/.config/reelscribe/templates/` with a built-in's name overrides the built-in.
- `reelscribe templates list` shows them all; `reelscribe templates show <name>` prints one.
