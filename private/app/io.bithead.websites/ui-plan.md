# Websites — UI test coverage

`plans/01-plan.md` is the implementation contract. This is the coverage contract: which flows are tested, in what order, and what each one has to prove.

A spec does not name its flow. The order and the status stay here.

## What a flow is for

A UI test proves the wiring: that a screen calls the right endpoint and puts the answer in the right place. The rules are settled by the private suite. See [`process.md` § When to Write Tests](../../../docs/prompt/process.md).

## Order

A later flow uses what an earlier one already proved, and seeds that state through the API.

1. The list comes first. Every other screen is opened from a signed-in account that can load it.
2. Create is next, because a site has to exist before it can be published, renamed, or deleted.
3. The refused short name is the same document, on the way in.
4. Upload, then a refused zip, because the refusal is only meaningful once files are already published.
5. Rename, then delete.

## Flows

| # | Flow | Spec | Must prove | Status |
|---|---|---|---|---|
| 1 | Sign-in and an empty list | `websites-list.spec.js` | Opening the app as the super admin loads `GET /website`. With none stored, the list is empty, Open is disabled, and no error is shown. `GET /user/1/website` is empty too | **Done** |
| 2 | Create a site | `websites-create.spec.js` | Add posts the name and the short name. The document shows that short name read-only, Not published, and the public URL. Visit opens that URL. Upload sits under the zip field. Delete appears. The list row names the site and the creating account's email | **Done** |
| 3 | A refused short name | `websites-short-name.spec.js` | A short name the screen rejects is shown on the document and is not posted. The list stays empty | **Done** |
| 4 | Upload a zip and open `/s/<short-name>/` | `websites-upload.spec.js` | The chosen zip is posted to the site's upload route. The document shows the published time the route returned, and `/s/<short-name>/` serves the rewritten page | **Done** |
| 5 | A refused zip leaves the published files | `websites-refused-zip.spec.js` | A zip the route refuses is shown on the document. The published time and the files at `/s/<short-name>/` stay as they were | **Done** |
| 6 | Rename the display name | `websites-rename.spec.js` | Save puts the new name. The title and the list row show it. The short name is unchanged | **Done** |
| 7 | Delete the site | `websites-delete.spec.js` | Delete asks, then removes the row and `public/s/<short-name>/`. The list no longer shows the site | **Done** |
| 8 | Super admin manages another account's site | `websites-super-admin.spec.js` | A site created by another account appears on the super admin's list, and the row names that account's email. The super admin's own route returns none of it. Rename, upload, Visit, and delete use that account's user id. The public URL serves the zip, then the row and the directory are gone | **Done** |

## Findings

Defects a flow turns up, so a later session can tell a gap in coverage from a gap in the app.

| Flow | Finding | Fixed |
|---|---|---|
| — | — | — |

## What every flow has to do

**Reset this app only.** `GET /api/debug/uitests/reset` with no bundle empties every app. These specs snapshot `io.bithead.websites`, reset that bundle, and restore the snapshot when the test ends.

**Remove the directory a spec publishes.** The reset deletes the database file and leaves `public/s/<short-name>/` in place. A spec that publishes claims that directory first, and removes it afterwards. `public/s/index.html` stays.

**Wait for the list before opening a site.** `openApplication` returns before `applicationDidStart` has opened Websites.

**The document covers the list.** A click meant for the list lands on the document while both are open. Read the list in the DOM, and raise the list before clicking it.

**Open the site from the list.** Add and Open set the delegate that reloads the row. A document opened on its own leaves the row unchanged after a save, an upload, or a delete.

**A missing site is not HTTP 404.** nginx hands `/s/<short-name>/` to Vapor, which answers 200. The directory being gone is what shows the files were removed.

**Save stays on the document.** Prove a save by the fields and the list, not by the window closing.
