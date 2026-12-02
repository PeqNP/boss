# Session Memory — Websites

Plan confirmed. Stage 1 (the windows) is next. Seven stages remain after it.

## Watch out for

- `websites_path` in `~/.boss/config` is the site root, and the nginx `/s/` alias has to be that same directory. `/media` sends a sandbox CSP, so a site cannot live there.
- A `<base href>` does not fix a URL that starts with `/`. Publishing prefixes those URLs in HTML and CSS.
- Choosing the zip marks the document dirty, because every `input` does. The file input's change handler puts the flag back to whether the display name changed.

## Open

1. None. Stage 1 has not started.
