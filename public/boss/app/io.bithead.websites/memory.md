# Session Memory — Websites

The built app is done. Its contract is [01-plan.md](../../../../private/app/io.bithead.websites/plans/01-plan.md). [02-license.md](../../../../private/app/io.bithead.websites/plans/02-license.md) and [03-super-admin.md](../../../../private/app/io.bithead.websites/plans/03-super-admin.md) are done. No stage remains.

## Watch out for

- A site's files are `<boss_path>/public/s/<short-name>/`. nginx already serves `public/`, so there is no `websites_path` and no `/s/` alias. `/media` sends a sandbox CSP, so a site cannot live there. Everything under `public/s/` except `index.html` is gitignored. A zip is at most 8 MB, which is the `/api` body limit. Production waits 3m for Python to unpack and rewrite it. Development already waits 5m.
- A `<base href>` does not fix a URL that starts with `/`. Publishing prefixes those URLs in HTML and CSS.
- Choosing the zip marks the document dirty, because every `input` does. The file input's change handler is assigned in `viewDidAppear`, after the OS wraps the input, and it puts the flag back to whether the display name changed.
- The list and the document call the routes. `configure` stores the id, and `viewDidLoad` loads the site. A controller change is a page reload. A Python change is live after `bin/restart`.
- A rule lives in the module named for it: `exception.py`, `link.py`, `publish.py`, `website.py`. `lib/__init__.py` re-exports each with `*`. `publish_website` records `published_at` and calls `_accept`.
- `Website` is the owner's response shape. `WebsiteDetail` adds `ownerUserId` and `ownerName` for `GET /website` and `GET /website/{id}`. `WebsiteCreate` is `{name, shortName}` and `WebsiteUpdate` is `{name}`. They stay subsets. A create carries the name and the short name. A rename carries the name.
- Caller 1 may name any path user id except 2. `GET /website` is `@require_admin()`. `ownerName` is the email from `lookup_users`, or the user id when that account is gone. The list appends `ownerName` when the payload has one. A super admin's document stores `ownerUserId` from the load and uses it on rename, upload, and delete. Create still posts `/user/${os.user.id}/website`.
- Delete is in the controls from the start, then hidden until the first save. The File menu is generated once, so Delete's option is hidden by its label. Upload sits under the zip field, outside the controls, and the files fieldset hides it until the first save. Visit sits under the public URL and opens that URL in a new tab. The address fieldset hides it until the first save.
- `UIListBox.hasSelectedOption` reports a selection on a single-select list with no rows. `refresh` enables Open from `rows.length`.
- The list sets the document's delegate when Add or Open shows a site. A document opened without that delegate does not reload the list after a save, an upload, or a delete.
- The UI specs snapshot this database, reset only `io.bithead.websites`, and restore the snapshot. They remove `public/s/<short-name>/` directories they claim. `public/s/index.html` stays.
- `licensed` refuses an open only after this app has an ACL record. Swift answers valid when `aclApp` finds none. Registration is `register_acl` with no feature. The routes stay on `@require_user()`.

## Open

1. None.
