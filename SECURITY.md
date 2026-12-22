# Security policy

Please report vulnerabilities privately through GitHub's **Report a vulnerability** button (Security tab) rather than in a public issue. You will get a reply within a week.

Notes for users:
- API keys are read from environment variables or your config file and are never written to outputs (`run.json` contains no secrets).
- The Google Drive OAuth token is stored at `~/.config/reelscribe/gdrive-token.json` with read-only scope and `0600` permissions.
- `LOOM_COOKIE` is a browser session cookie: treat it like a password.
- Transcripts and reviews of private recordings are written to your output and cache folders; delete them with `reelscribe cache clear` when no longer needed.
