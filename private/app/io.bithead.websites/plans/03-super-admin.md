# 03 — Super admin

Status: confirmed. Stages 1–8 are done.

A super admin sees every website and administers any of them from the Websites list and the Website document. This plan does not amend [01-plan.md](01-plan.md). The built app stays as that plan describes it until this plan ships. [`description.md`](../../../../public/boss/app/io.bithead.websites/description.md) changes when it ships.

Existing owner calls stay live. The two new reads are `GET /website` and `GET /website/{websiteId}`.

## Out of scope

- A separate window for the super admin
- Choosing an owner while creating a site. The caller owns the site they create
- Transferring a site to another account
- An owner column on an owner's list
- A `Role` enum, or a feature on the app's ACL record
- A change to `/s/<short-name>/`
- A license change. Opening the app stays as [02-license.md](02-license.md) describes it

## Who

No `Role` enum. The super admin is BOSS user id 1, the same account `require_admin()` accepts. An owner is any other signed-in account.

| Actor | Told by | Scope | Reaches | Narrowed by |
|---|---|---|---|---|
| Super admin | BOSS user id 1 | any user id named in the path, and the all-sites reads, which name a website id | every website: rename, replace the zip, delete, and visit | a site they create has `user_id` 1. Path user id 2 stays refused |
| Owner | `boss_user.id` on the session, and that id is not 1 or 2, and a license row for this app | their id, named in the path | the websites whose `user_id` is theirs | their own records |
| Unlicensed account | a session that is not the super user, and no license row for this app | none | the OS refusal. The app does not open | — |
| Guest | user id 2, or no session | none | the same OS refusal | — |
| Visitor | no session. The request never reaches Python | the short name in `/s/<short-name>/` | the published files | read only |

`check_user` allows caller 1 to name any path user id except 2. Any other caller must name their own id. A row is still read and written with `WHERE user_id =` the path id. The all-sites reads are the exception: they select by website id, and `@require_admin()` is their guard.

An owner's list is `GET /user/{userId}/website` and returns `Website`. The super admin's list is `GET /website` and returns `WebsiteDetail`. The same Websites window calls one or the other from `os.isSuperUser(os.user)`.

### Who reaches each page

The controllers stay the ones in `01-plan.md`. The same controller opens for both actors.

| Controller | Audience | What opens it |
|---|---|---|
| `Application` | Owner, Super admin, Guest | Launch |
| `Websites` | Owner, Super admin | `applicationDidStart` when the signed-in user is not the guest, and `userDidSignIn` |
| `Website` | Owner, Super admin | Add, Open, double-click, `websites://site/<id>`, `https://<host>/a/websites/site/<id>` |

An owner reaches websites whose `user_id` is theirs. A super admin reaches every website, including one opened from a deep link that names only the website id. A guest is still not offered `Websites`. A deep link still opens `Website`, and the route then answers 401 or 403.

## Deep-link routing

The URLs stay as `01-plan.md` lists them. `Website.configure(id)` still receives the website id.

An owner loads that id with `GET /user/{userId}/website/{websiteId}`. A super admin loads it with `GET /website/{websiteId}`, which carries `ownerUserId` for the later rename, upload, and delete.

## Documents

Unchanged from `01-plan.md`. `Websites` is a list. `Website` is a document with Cancel, Delete, and Save. Upload and Visit stay beside those three, on their own `onclick`. Visit opens the public URL in a new tab. No draft is created on open. A created site belongs to the signed-in account.

## Stage 1 — UI/UX

`bin/validate-app io.bithead.websites` passes before this stage is called done.

An owner session keeps the live routes and the row label from `01-plan.md`: display name, short name in parentheses, then `published` or `not published`.

A super-admin session paints the fixture below and does not call the network for the list, the load, the create, the rename, the upload, or the delete. Visit still opens `location.origin` plus `publicPath` in a new tab. Real sites return at Stage 5.

```javascript
const websites = [
    { id: 1, name: "Arithmafish", shortName: "arithmafish",
      publicPath: "/s/arithmafish/", publishedAt: "2026-12-01T15:00:00Z",
      ownerUserId: 1, ownerName: "ada@bithead.io" },
    { id: 2, name: "Notes", shortName: "notes",
      publicPath: "/s/notes/", publishedAt: null,
      ownerUserId: 4, ownerName: "mina@bithead.io" }
];
```

### `Websites`

Audience: Owner and Super admin. Add and Open stay as they are. The list is 520 wide and the window is 640 wide, so the owner's email fits on the row. The list ellipsizes text that runs past its edge.

A super-admin row adds the account that created the site: `Arithmafish (arithmafish) — published — ada@bithead.io`. `ownerName` is that account's email. An owner's row does not add it.

Add opens `Website` with no id. Open and double-click call `configure(id)`. The fixture supplies the row.

```
GET /api/io.bithead.websites/website -> WebsiteDetail[]
    acl:   none
    who:   Super admin
    scope: require_admin(); every websites row, ordered by name, then id
```

The owner list stays the live call:

```
GET /api/io.bithead.websites/user/{userId}/website -> Website[]
    acl:   none
    who:   Owner. A super admin who calls it receives that path user's rows
    scope: check_user(userId, boss_user); caller 1 may name any user id except 2
```

### `Website`

Audience: Owner and Super admin. The fieldsets, controls, Upload, and Visit stay as they are. The document does not show the owner. The window title stays the display name.

A super admin saves, uploads, and deletes through `/user/${ownerUserId}/website/${id}`. Create still posts `/user/${os.user.id}/website`, so the new row's `ownerUserId` is 1 and its `ownerName` is `os.user.email`. Stage 1 performs those four against the fixture. Save of a new site adds a row to the fixture, `publishedAt` null, and keeps the window open. Save of an existing site updates the fixture name. Upload sets `publishedAt` to `2026-12-01T15:00:00Z`. Delete tells the list and closes.

An owner's document keeps the live routes, with `os.user.id` in the path.

```
GET /api/io.bithead.websites/website/{websiteId} -> WebsiteDetail
    acl:   none
    who:   Super admin
    scope: require_admin(); the row with that id. A missing row is 404

POST /api/io.bithead.websites/user/{userId}/website -> Website
    body:  { name, shortName }
    acl:   none
    who:   Owner, Super admin
    scope: check_user(userId, boss_user). The row's user_id is the path id

PUT /api/io.bithead.websites/user/{userId}/website/{websiteId} -> Website
    body:  { name }
    acl:   none
    who:   Owner of that path id, Super admin
    scope: check_user, then the row with that user_id. Any other row is 404

DELETE /api/io.bithead.websites/user/{userId}/website/{websiteId} -> {}
    acl:   none
    who:   Owner of that path id, Super admin
    scope: the same as PUT

POST /api/io.bithead.websites/user/{userId}/website/{websiteId}/upload -> Website
    body:  multipart field `file`, the zip
    acl:   none
    who:   Owner of that path id, Super admin
    scope: the same as PUT
```

The owner's `GET /user/{userId}/website/{websiteId}` stays live and is unchanged.

## Stage 2 — Data model

No websites schema change. The version stays `1.0.0`. `user_id` is already on `websites`. The owner's email is not stored. The route asks Swift.

### Network models

`Website`, `WebsiteCreate`, and `WebsiteUpdate` stay as `01-plan.md` defines them. The owner routes still return `Website`.

`WebsiteDetail` is the all-sites row and the super-admin load. It adds two fields:

| Field | Type | Source |
|---|---|---|
| `id`, `name`, `shortName`, `publicPath`, `publishedAt` | as on `Website` | the same columns |
| `ownerUserId` | number | `websites.user_id` |
| `ownerName` | string | the email from `lookup_users`. When that account is gone, the decimal user id |

## Stage 3 — TDD

`private/tests/test_websites.py`. The group calls `lib`. `test_ownership` today expects `check_user(5, 1)` to refuse. That case moves to the group below.

### `test_super_admin`

- describe: caller 1 naming another account. it: `check_user(5, 1)` allows it. it: `check_user(2, 1)`, `check_user(1, 2)`, and `check_user(2, 2)` refuse.
- describe: every site. it: `list_every_website` returns both accounts' rows, each with its `user_id`, ordered by name then id. it: `list_websites(1)` still omits the other account.
- describe: the owner label. it: a lookup hit returns the email. it: a missing account returns the user id as text.
- describe: acting with the owner's user id. it: get, rename, upload, and delete of that owner's site still answer the row. it: the same calls with a different user id answer absent.

## Stage 4 — Backend

`db.websites_all` selects every row, ordered by name, then id. `lib.list_every_website` maps those rows and includes `user_id`. `lib.owner_label(user_id, found)` returns the email, or the user id when `found` has no row. `lib.check_user` allows caller 1 to name any user id except 2.

`model.WebsiteDetail` is the new shape. `__init__.py` adds:

- `GET /website` → `WebsiteDetail[]`, `@require_admin()`. One `lookup_users(ids=…)` for the rows, then `owner_label` on each.
- `GET /website/{website_id}` → `WebsiteDetail`, `@require_admin()`. A missing row is 404.

The lookup stays in the route. `lib` does not call BOSS. The existing `/user/{user_id}/website…` routes stay on `@require_user()` and `_call`. Python is restarted with `bin/restart`.

## Stage 5 — Integration

Replace the super-admin stubs. The owner routes are already live.

- `GET /website` as user id 1 lists every site, with `ownerName` the account email.
- `GET /website/{id}` as user id 1 returns a site owned by someone else, including `ownerUserId`.
- Rename, upload, and delete of that site through `/user/{ownerUserId}/website/{id}` as user id 1.
- Create as user id 1 stores `user_id` 1, and the new row appears on `GET /website` with that account's email.
- `GET /website` as any other account is 403.
- `GET /user/{someoneElse}/website` as an owner is 403, and `list_websites` for their own id omits the other rows.
- A deep link as user id 1 opens a site they do not own.
- `/s/<short-name>/` still returns the published file.

## Stage 6 — Grouping

No new module. `check_user`, `list_every_website`, and `owner_label` stay in `website.py`. The route keeps the lookup.

## Stage 7 — Reconcile models

`WebsiteDetail` adds `ownerUserId` and `ownerName` to the five `Website` fields, so the two shapes stay separate. `WebsiteCreate` and `WebsiteUpdate` stay subsets of `Website`.

The Websites list, for a super admin, reads `ownerName` for the row label and `ownerUserId` to know which path a later save will use. The Website document reads `ownerUserId` and the five `Website` fields. An owner's windows read the five.

`bin/validate-app io.bithead.websites` still passes.

## Stage 8 — UI tests

Amend `ui-plan.md`. Add one flow: the super admin sees a site created by another account, the row names that account's email, and they rename it, replace its zip, delete it, and open its public URL. The spec creates the other account with `ensureAccount`, posts the site as that account, then signs back in as the super admin. The other account does not need a license. The spec never opens the app as them.

The existing specs sign in as the super admin and match the row label exactly. Each expected label gains ` — ` and that account's email. The empty-list spec keeps its assertion that `GET /user/1/website` is `[]`, and the window's list comes from `GET /website`.

`description.md` says the super admin sees and administers every website, and that an owner's list names only their own sites. `01-plan.md` records `check_user` allowing user id 1 to name any user id except 2.

## Open decisions

None.
