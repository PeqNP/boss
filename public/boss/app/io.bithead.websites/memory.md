# Session Memory — Websites

Stage 1 (the windows) is done. Stage 2 (the schema) is next. Seven stages remain.

## Watch out for

- A site's files are `<boss_path>/public/s/<short-name>/`. nginx already serves `public/`, so there is no `websites_path` and no `/s/` alias. `/media` sends a sandbox CSP, so a site cannot live there. Everything under `public/s/` except `index.html` is gitignored. The zip upload still has its own nginx location, because `/api` is 8m and production reads for 10s.
- A `<base href>` does not fix a URL that starts with `/`. Publishing prefixes those URLs in HTML and CSS.
- Choosing the zip marks the document dirty, because every `input` does. The file input's change handler is assigned in `viewDidAppear`, after the OS wraps the input, and it puts the flag back to whether the display name changed.
- The Stage 1 list lives on the application controller. A window reads it through `os.application("$(app.bundleId)").proxy`. Stage 5 replaces that holder with the route.
- Delete and Upload are in the markup from the start, then hidden until the first save. The File menu is generated once, so the option is hidden by matching the upload button's `onclick`.
- `UIListBox.hasSelectedOption` reports a selection on a single-select list with no rows. `refresh` enables Open from `rows.length`.

## Open

1. None. Stage 2 has not started.
