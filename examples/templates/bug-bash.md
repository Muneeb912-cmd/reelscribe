---
name: bug-bash
description: Findings from a recorded bug bash or QA session
instructions: |
  Every bug needs a timestamp. Severity is high if it blocks a user flow,
  medium if there is a workaround, low for cosmetic issues.
---
# Bug bash: {{feature or build}}

## Summary
{{one paragraph: what was tested and the overall state}}

## Bugs
| Severity | Bug | Steps to reproduce | Timestamp |
|---|---|---|---|

## UX papercuts
- {{issue}} ({{timestamp}})

## Things that worked well
- {{item}}

## Verdict
{{ship / fix first / needs another pass}}, with reasons
