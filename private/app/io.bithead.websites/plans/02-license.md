# 02 — License

Status: confirmed. Stage 8 is done. No UI spec. The open check is `licensed` plus the app's ACL record.

Opening Websites requires a license. A published site at `/s/<short-name>/` stays public. This plan does not amend [01-plan.md](01-plan.md). The built app stays as that plan describes it until this plan ships.

The check is the one BOSS already runs. [`docs/plans/open-app-license.md`](../../../../docs/plans/open-app-license.md) is the contract of that check. Lean Visualizer is the app that already sets `licensed`.

## Out of scope

- Refusing a websites route because a license is missing. The routes stay on `@require_user()`.
- Granting or revoking a license from this app. Settings issues one.
- Closing an app whose license is revoked while it is already open.
- Checking again when a loaded app is brought forward.
- A `Role` enum, or a feature on the app's ACL record.
- A license for the visitor of `/s/<short-name>/`.

## Who

| Actor | Told by | Scope | Reaches | Narrowed by |
|---|---|---|---|---|
| Owner | A session that is not user id 2, and a license row for this app. The super user holds no row and still opens the app | their id, named in the path | the websites whose `user_id` is theirs | their own records |
| Unlicensed account | A session that is not the super user, and no license row for this app | none | the OS refusal. The app does not open | — |
| Guest | User id 2, or no session | none | the same OS refusal | — |
| Visitor | No session. The request never reaches Python | the short name in `/s/<short-name>/` | the published files | read only |

The super user is exempt from the open check only. `check_user` still refuses a path id that is not theirs, including user id 1.

A license is an `app_licenses` row on this app's ACL record. Swift returns `valid: true` when that record does not exist, so the app registers itself. The registration names no feature and no role.

### Who reaches each page

The controllers stay the ones in `01-plan.md`. The OS runs the check before any of them load.

| Controller | Audience | What opens it |
|---|---|---|
| `Application` | Owner | Launch, after the license check passes |
| `Websites` | Owner | `applicationDidStart` when the signed-in user is not the guest, and `userDidSignIn` |
| `Website` | Owner | Add, Open, double-click, `websites://site/<id>`, `https://<host>/a/websites/site/<id>` |

An unlicensed account and a guest see "You do not have a license to use Websites." The progress bar does not appear, and the app is not loaded. A deep link goes through the same open.

## Stage 1 — UI/UX

No new window and no new control. `application.json` sets `licensed` to `true`. The refusal is the OS sentence above, from `openApplication`. The Websites controllers stay as they are, and their calls stay live.

`bin/validate-app io.bithead.websites` passes. The refusal is not visible in this stage. Swift still answers `valid: true` until Stage 4 registers the app.

## Stage 2 — Data model

No websites schema change. The version stays `1.0.0`. A license stays in BOSS `app_licenses`.

## Stage 3 — TDD

One test, `test_registers_the_app`, in `private/tests/test_websites.py`.

- `describe:` the app registers itself
- `it:` `io.bithead.websites` is in `REGISTERED_APPS` with no features and no roles

The license answer stays in the Swift tests that already cover `POST /account/app-license`.

## Stage 4 — Backend

`__init__.py` calls `register_acl(__name__, None)` at import. `start()` still only creates the database. The route guards stay `@require_user()`.

Python is restarted with `bin/restart`. Swift stays up. After that restart the ACL tree lists `io.bithead.websites`, and `POST /account/app-license` can answer `valid: false`.

## Stage 5 — Integration

No stubbed call to replace.

- The ACL tree lists `io.bithead.websites`.
- A signed-in account that is not the super user, with no license, gets `valid: false`.
- The super user gets `valid: true`.
- A published `/s/<short-name>/` still returns its file.

## Stage 6 — Grouping

No new module. The registration stays the import call in `__init__.py`.

## Stage 7 — Reconcile models

No model change. `bin/validate-app io.bithead.websites` still passes.

## Stage 8 — UI tests

No spec. Opening the app is the OS check, and a UI test would only repeat it. The existing flows stay on the super user, who opens the app without a license row.

`description.md` says that opening the app requires a license. `01-plan.md` records the registration in place of the sentence that this app has no ACL.

## Open decisions

None.
