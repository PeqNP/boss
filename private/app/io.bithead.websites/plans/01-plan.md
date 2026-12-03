# Websites — Implementation Plan

Derived from [`description.md`](/public/boss/app/io.bithead.websites/description.md).

## Identity

- **Bundle ID:** `io.bithead.websites`
- **App name:** Websites
- **Scheme:** `websites`
- **Public app dir:** `public/boss/app/io.bithead.websites/`
- **Private service dir:** `private/app/io.bithead.websites/`
- **Test file:** `private/tests/test_websites.py`
- **Database:** `<db_path>/websites.sqlite3`
- **Backend:** Python (FastAPI, SQLite). One service. No Swift surface. The published files are static and nginx serves them. The visitor never hits this service.
- **Site root:** `<boss_path>/public/s/<short-name>/`. `boss_path` is the checkout, and nginx `root` is already `<boss_path>/public`, so `/s/<short-name>/` is that directory. No new config key. `public/s/index.html` is a blank page, and it is the only tracked file under `public/s/`. `/media` sends `Content-Security-Policy: sandbox`, so a site is not stored there.
- **Reference apps:** `io.bithead.boss` for a route scoped by the signed-in user id. Scheduler for a document window.

`application.json` (Stage 1): `main` is `Application`, `secure` is true, `quitAutomatically` is true, `licensed` is true, `scheme` is `websites`, `icon` is `icon.svg`. Controllers: `Application`, `Websites` (`singleton`), `Website`, `About` (`modal`). `installed.json` gains the same name, icon, and scheme.

## Roles & Access

No `Role` enum. The app registers itself with no feature, and opening it requires a license. The super user opens it without a license row. A published site at `/s/<short-name>/` does not require one. A signed-in account is the owner of the rows it created. `@require_user()` is the guard on an owner's routes. `check_user(userId, boss_user)` refuses the guest. Caller 1 may name any user id except 2. Any other caller must name their own id. User id 2 is refused with 403.

| Actor | Told by | Scope | Reaches | Narrowed by |
|---|---|---|---|---|
| Super admin | BOSS user id 1 | any user id named in the path, and `GET /website` | every website | a site they create has `user_id` 1. Path user id 2 stays refused |
| Owner | `boss_user.id` on the session, and that id is not 1 or 2, and a license row for this app | their id, named in the path | the websites that row's `user_id` is theirs | their own records |
| Unlicensed account | a session that is not the super user, and no license row for this app | none | the OS refusal. The app does not open | — |
| Guest | user id 2, or no session | none | the same OS refusal | — |
| Visitor | no session. The request never reaches Python | the short name in `/s/<short-name>/` | the published files | read only |

A site is not shared. A row whose `user_id` is not the path id is absent (404). The query is scoped to the path id. Caller 1 may name any path user id except 2. Any other caller who names a different id receives 403.

### Who reaches each page

| Controller | Audience | What opens it |
|---|---|---|
| `Application` | Owner, Guest | Launch |
| `Websites` | Owner, Super admin | `applicationDidStart` when `os.isGuestUser(os.user)` is false, and `userDidSignIn` |
| `Website` | Owner, Super admin | Add, Open, double-click, `websites://site/<id>`, `https://<host>/a/websites/site/<id>` |

A guest is not offered `Websites`. A deep link still opens `Website`. The route then answers 401 or 403, and the window shows that answer. Sign-out closes the app because it is `secure`.

### Documents

| Controller | Kind | Document actions | Beyond the three |
|---|---|---|---|
| `Application` | Application controller. No window of its own | — | — |
| `Websites` | List. Selecting a row opens a site | — | Add, Open |
| `Website` | Document. One site | Cancel, Delete, Save | Upload, its own `onclick` |

Delete asks "Permanently delete this website and its files?". Cancel asks the OS default, "Discard your changes?". Save says "Saved". No label departs from Cancel, Delete, or Save.

`Website` does not draft a row on open. The form holds its own fields and saves once, at the end of Create. There is no child record.

| Parent | Children | Drafts on open |
|---|---|---|
| `Website` | none | no |

While creating, `this.document.creating` is true, so Save stays on. Delete and Upload are not in the window yet. The first successful save stores the id, clears `creating`, reveals Delete and Upload, and the next save updates that id. The short name field is an input only while creating. After the save it is a `div.read-only`, because the short name stays fixed.

Upload commits the zip on its own press. It is not a document action. The file input is an `input`, so the OS marks the document dirty when a file is chosen. That choice is not an edit of the name. The input's change handler calls `win.setDirty` with whether the display name differs from the saved name.

## Deep-link routing

`Application.openDeepLink` and `Application.openUniversalLink` both read the first path segment.

| URL | configure() payload | Opens |
|---|---|---|
| `websites://` | — | `Websites`, if this launch did not already open it |
| `websites://site/<id>` | the id, a number | `Website` |
| `https://<host>/a/websites/site/<id>` | the id, a number | `Website` |

`Website.configure(id)` loads that site. Add opens `Website` with no `configure` call. An id that is not a number is ignored.

## Stage 1 — UI/UX

Stub every call. The fixtures below are what the windows paint. Stage 5 replaces the body of each call with the request. `bin/validate-app io.bithead.websites` passes before this stage is called done.

```javascript
const websites = [
    { id: 1, name: "Arithmafish", shortName: "arithmafish",
      publicPath: "/s/arithmafish/", publishedAt: "2026-12-01T15:00:00Z" },
    { id: 2, name: "Notes", shortName: "notes",
      publicPath: "/s/notes/", publishedAt: null }
];
```

### 1.1 Controllers

#### `Application`

Audience: Owner and Guest. File: `controller/Application.html`.

The menu is the application menu: About, Quit Websites. No hand-written File menu. `applicationDidStart` opens `Websites` when the user is signed in. A guest opens nothing here, and is shown the OS sign-in. `userDidSignIn` opens `Websites`.

For this stage the fixture lives on the application controller, so a site saved in the session is the one Open loads. Stage 5 replaces that holder with `GET …/website`.

#### `Websites`

Audience: Owner. Not a document. List-model layout, width 420. The list is on the left, `controls-right separated` on the right.

| Group | Button | When it is on |
|---|---|---|
| Top | Add, `primary` | Always |
| Bottom | Open, `default` | A row is selected |

Open is `setDefaultAction`. A row's label is the display name, the short name in parentheses, and `published` or `not published`. An empty fixture disables Open. Add opens `Website` with no id. Open and double-click open it with `configure(id)`. Delete is not on this window.

```
GET /api/io.bithead.websites/user/{userId}/website -> Website[]
    acl:   none
    who:   Owner
    scope: check_user(userId, boss_user); user id 2 is refused
```

Stage 1 paints `websites` and does not call the network. The list reloads when a `Website` save or delete tells it to.

#### `Website`

Audience: Owner. Document. Width 480. One `div.controls`, the last child of `div.container`.

Details, in a `fieldset`:

- Display name. A text field, required, trimmed, 1 to 80 characters.
- Short name. A text field while creating. A `div.read-only` after the first save.

Address, read-only:

- Public URL. `location.origin` plus `publicPath`, so on this host it reads `https://bithead.io/s/arithmafish/`. Hidden until the first save, when the short name exists.
- Published. The `publishedAt` time, or the text "Not published".

Files, a `fieldset`, hidden until the first save:

- A file input named `zip`, accept `.zip`.
- One line of Geneva text: the zip replaces the whole site.

Controls, in this order:

```html
<div class="controls">
  <button class="primary" doc-action="cancel">Cancel</button>
  <button name="delete-btn" class="primary" doc-action="delete">Delete</button>
  <button name="upload-btn" class="primary" onclick="$(this.controller).upload();">Upload</button>
  <button class="default" doc-action="save">Save</button>
</div>
```

`upload` is `os.ui.mutex(upload)`. With no file chosen, it tells the owner to choose a zip and returns. On success the window shows the new `publishedAt` and "Uploaded". A refusal shows the route's message and leaves the published time as it was.

```
POST /api/io.bithead.websites/user/{userId}/website -> Website
    body:  { name, shortName }
    acl:   none
    who:   Owner
    scope: check_user(userId, boss_user); user id 2 is refused

GET /api/io.bithead.websites/user/{userId}/website/{websiteId} -> Website
    acl:   none
    who:   Owner
    scope: check_user(userId, boss_user), then the row with that user_id. Any other row is 404

PUT /api/io.bithead.websites/user/{userId}/website/{websiteId} -> Website
    body:  { name }
    acl:   none
    who:   Owner
    scope: the same as GET

DELETE /api/io.bithead.websites/user/{userId}/website/{websiteId} -> {}
    acl:   none
    who:   Owner
    scope: the same as GET

POST /api/io.bithead.websites/user/{userId}/website/{websiteId}/upload -> Website
    body:  multipart field `file`, the zip
    acl:   none
    who:   Owner
    scope: the same as GET
```

Stage 1 uses the fixture. Save of a new site returns the fixture's first row with the typed name and short name, `publishedAt` null, and keeps the window open. Save of an existing site returns that row with the typed name. Upload returns it with `publishedAt` set to `2026-12-01T15:00:00Z`. Delete tells the list and closes.

#### `About`

Audience: Owner and Guest. Modal. Not a document. About in the application menu opens it. The title is About Websites. The body is the one-sentence description of the app, and the copyright. Close is the only button.

## Stage 2 — Data Model

Version 1.0.0. `create_schema` and `get_db_path` so `bin/check-db` can see drift. `CURRENT_VERSION` stays 1.0.0 while this plan is the one being built.

```sql
CREATE TABLE versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    version TEXT NOT NULL,
    create_date TIMESTAMP NOT NULL
);

-- One row per site. user_id is a BOSS account, which lives in the Swift
-- database, so there is no REFERENCES clause. The index is still required.
-- published_at is null until the first zip is accepted.
CREATE TABLE websites (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    short_name TEXT NOT NULL,
    published_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL,
    UNIQUE (short_name)
);

CREATE INDEX websites_user_id ON websites (user_id);
```

`short_name` is stored lowercase. The `UNIQUE` constraint is the index for that column.

### Network models

`Website` is the list row and the record. One shape.

| Field | Type | Source |
|---|---|---|
| `id` | number | `websites.id` |
| `name` | string | `websites.name` |
| `shortName` | string | `websites.short_name` |
| `publicPath` | string | computed, `/s/` + short name + `/` |
| `publishedAt` | string or null | `websites.published_at`, ISO-8601 UTC with a `Z`, or null |

`WebsiteCreate` is `{ name, shortName }`. `WebsiteUpdate` is `{ name }`. The upload returns `Website`.

## Stage 3 — TDD

`private/tests/test_websites.py`. Each test calls `lib`. The database is `test-websites.sqlite3`, recreated per group.

### `test_short_name`

- describe: a short name of one letter, and of letters with single hyphens. it: both are stored lowercase.
- describe: a capital letter, a digit, a leading hyphen, a trailing hyphen, a doubled hyphen, an empty name, or 41 characters. it: each is refused, and no row is written.
- describe: a short name an account already has, and the same short name on another account. it: both are refused.

### `test_display_name`

- describe: a blank name, and a name of 81 characters. it: each is refused.
- describe: two sites with the same display name. it: both exist.

### `test_ownership`

- describe: two accounts, each with a site. it: a list for one account omits the other account's site.
- describe: the caller's user id and another account's website id. it: get, rename, upload, and delete answer absent.
- describe: a path user id that is not the caller, including user id 2. it: 403.

### `test_create_and_rename`

- describe: a new site. it: `publishedAt` is null and `public/s/<short-name>/` does not exist.
- describe: a rename. it: the display name changes, the short name and the directory name stay, and `publicPath` stays.

### `test_delete`

- describe: a site that has never been published. it: the row is gone.
- describe: a published site. it: the row and `public/s/<short-name>/` are both gone.
- describe: a published site whose directory is already gone. it: the row is still removed.

### `test_upload_replaces`

- describe: a second zip that lacks a file the first zip published. it: that file is gone, and `publishedAt` moves forward.
- describe: a zip that is refused. it: the previous tree and `publishedAt` are unchanged.

### `test_upload_layout`

- describe: a zip whose only top-level entry is a folder, plus `__MACOSX` and `.DS_Store`. it: that folder's contents are the site root, and those two names are not published.
- describe: a zip with no `index.html` at the site root. it: is refused.
- describe: a path that escapes the site directory, an absolute path, or a symbolic link. it: each is refused and nothing is published.
- describe: a zip over 8 MB, an unpacked tree over 256 MB, or more than 10,000 files. it: each is refused.

### `test_link_rewrite`

Short name `arithmafish`. Prefix a root-relative value and leave everything else as it arrived.

| In the zip | Published |
|---|---|
| `href="/css/app.css"`, and the same for `src`, `action`, `poster` | `/s/arithmafish/css/app.css` |
| `href="/"` | `/s/arithmafish/` |
| `href="/about#top"` | `/s/arithmafish/about#top` |
| `href="/a.css?v=1"` | `/s/arithmafish/a.css?v=1` |
| `srcset="/img/a.png 1x, /img/b.png 2x"` | each URL prefixed, the descriptors kept |
| `style="background: url(/img/a.png)"` | `url(/s/arithmafish/img/a.png)` |
| CSS `url(/img/a.png)`, `url("/img/a.png")`, `url('/img/a.png')` | prefixed inside the `url()` |
| CSS `@import "/css/a.css"` and `@import '/css/a.css'` | prefixed |
| a value that already starts with `/s/` | the same bytes |
| `https://…`, `http://…`, `//…`, `css/app.css`, `./css/app.css` | the same bytes |
| a `.js` file, and the body of a `<script>` element | the same bytes |
| `<script src="/js/app.js">` | the attribute is prefixed |

- describe: an `.html`, `.htm`, or `.css` file that is not UTF-8. it: the upload is refused and the previous tree stays.

## Stage 4 — Backend Implementation

```
private/app/io.bithead.websites/
  __init__.py    routes, prefix /api/io.bithead.websites
  model.py       Website, WebsiteCreate, WebsiteUpdate
  db.py          schema, every SQL statement
  lib.py         the rules, until Stage 6
```

The service joins `get_config().boss_path` with `public/s`. `public/s/index.html` is already in the tree. `.gitignore` ignores every other path under `public/s/`.

nginx already serves that directory: `root` is `<boss_path>/public`, `index` is `index.html`, and `location /` uses `try_files`. A file that is there is served with no sandbox header. A path that is not a file falls through to Vapor, which answers 200 with a not-found error. There is no `/s/` alias and no `websites_path`.

`location /api` keeps `client_max_body_size 8m`. Production's `proxy_read_timeout` on that location is 3m, so Python can unpack an 8 MB zip into at most 256 MB and 10,000 files and rewrite its HTML and CSS before nginx stops waiting. Development already waits 5m.

`lib` rules:

- `list_websites(user_id) -> list[Website]`
- `create_website(user_id, name, short_name) -> Website`
- `get_website(user_id, website_id) -> Website`
- `rename_website(user_id, website_id, name) -> Website`
- `delete_website(user_id, website_id) -> None`
- `publish_website(user_id, website_id, zip_bytes) -> Website`
- `rewrite_root_relative(text, short_name, kind) -> str` where `kind` is `html` or `css`

Short name matches `^[a-z]+(-[a-z]+)*$` and is 1 to 40 characters. The display name is trimmed and is 1 to 80 characters.

`publish_website` builds the tree under `<sandbox_path>/io.bithead.websites/staging/` and only then puts it at `<boss_path>/public/s/<short-name>/`. Staging stays out of `public/s`, so a half-built tree is not on `/s/`. The previous directory keeps serving until the new directory occupies that name. A refusal deletes the staging tree and leaves the live directory and `published_at` alone. `__MACOSX` and `.DS_Store` are skipped. One top-level folder, with nothing else after that skip, is the site root. The site root must contain `index.html`. A path that escapes the tree, an absolute path, or a symlink refuses the zip. HTML and CSS are decoded as UTF-8. The rewrite touches URL attributes (`href`, `src`, `action`, `poster`, `srcset`), a `style` attribute, CSS `url()`, and CSS `@import`. It does not read a `<script>` body or a `.js` file.

`delete_website` removes the directory and then the row. A missing directory still removes the row. A directory that cannot be removed leaves the row.

Routes translate `ValidationError` to 400 and a missing row to 404. `start()` creates the database. `shutdown()` is empty.

## Stage 5 — Integration

Replace each Stage 1 stub with the live call. Done when the Stage 3 tests pass against `websites.sqlite3`.

| Call | Client |
|---|---|
| `GET …/website` | `Websites` load |
| `POST …/website` | `Website.save` while creating |
| `GET …/website/{websiteId}` | `Website.configure` |
| `PUT …/website/{websiteId}` | `Website.save` after the first save |
| `DELETE …/website/{websiteId}` | `Website.delete` |
| `POST …/upload` | `Website.upload`, via `os.network.upload` |

The upload sends the zip as the `file` field. A 413 from nginx is the zip over 8 MB at the proxy, and the window shows it as a refusal.

## Stage 6 — Grouping

`lib.py` holds every rule through Stage 5. Then it becomes a package. A reader looking up a rule opens the file named for that subject.

| Module | Layer | Holds |
|---|---|---|
| `lib/exception.py` | rules | `ValidationError`, `RecordNotFound`, `Forbidden` |
| `lib/link.py` | rules | `rewrite_root_relative` |
| `lib/publish.py` | rules | accept a zip, build the tree, swap the directory |
| `lib/website.py` | rules | list, create, rename, delete, the name rules |

Order: `exception.py`, then `link.py`, then `publish.py`, then `website.py`. `__init__.py` re-exports each with `*`. `db.py` and `model.py` stay where they are. `publish_website` is the call the route makes. It lives in `website.py` and calls `_accept`, so `publish.py` does not import `website.py`.

## Stage 7 — Models

No two models declare the same fields. `Website` is the list row and the record. The windows read `id`, `name`, `shortName`, `publicPath`, and `publishedAt`, which are the fields it declares.

`WebsiteCreate` is `{name, shortName}` and `WebsiteUpdate` is `{name}`. Both are subsets of `Website`, and both stay. A create body carries the name and the short name. A rename carries the name. The id, the public path, and the published time are the service's.

| Models | Fields | Suggested name | Replace |
|---|---|---|---|
| — | — | — | — |

## Stage 8 — UI tests

`ui-plan.md` beside this file, after the app runs against the live service. Flows, in order: sign-in and an empty list, create a site, a refused short name, upload a zip and open `/s/<short-name>/`, a refused zip leaves the published files, rename the display name, delete the site. One spec file each.
