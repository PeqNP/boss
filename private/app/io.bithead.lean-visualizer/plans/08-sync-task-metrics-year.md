# 08 — Sync task metrics for a year

Status: done. Stage 8 is built.

File > Sync Task Metrics syncs every week of a chosen year. [01-plan.md](01-plan.md) stays the contract of the board. `description.md` changes when this feature ships.

The one-week sync stays on the operators Actions menu. It still posts the week on screen. This feature does not move it.

## Out of scope

- A new route. Each week is the existing `POST /sync-task-metrics?week_start=`.
- Syncing more than one week in a single call, or calling weeks at the same time.
- A year before 2025, or a year after the calendar year of today.
- The days of January that fall before that year's first Sunday. They belong to the previous year's last week.
- A schema change, a database version bump, or deleting the database.
- Calling Jira from a test.

## Roles & Access

The actors stay the ones in [01-plan.md](01-plan.md). Syncing writes metrics, so only Admin reaches it.

| Actor | Told by | Scope | Reaches | Narrowed by |
|---|---|---|---|---|
| Admin | token role `Admin` | the one board | File > Sync Task Metrics, and the one-week Actions sync | — |
| Employee | token role `Employee` | the one board | the board, read-only | Both syncs stay off the menus |

| Page | Who | What opens it |
|---|---|---|
| `Board` | Admin, Employee | The same opener as today. |
| `SyncTaskYear` | Admin | File > Sync Task Metrics. A modal, the same kind as Tasks. |

An Employee's File menu does not list the item. `applyReadOnly` removes `sync-task-year`, the same way it removes `sync-features`. The modal still opens if something else asks for it. The existing route then answers 403.

## Deep link

No scheme. The modal does not take a `configure` payload. It reads the clock for the year list.

## Stage 1 — UI/UX

### `Board`

Audience: Admin and Employee. The window stays a window.

File gains one item, directly under Sync Feature Requests:

`Sync Task Metrics`, value `sync-task-year`, opens `SyncTaskYear`.

The Actions menu is unchanged. Its Sync Task Metrics still syncs the week on screen, through the live `POST`, under the indeterminate progress modal it uses today.

### `SyncTaskYear`

Audience: Admin. A modal, not a document. It does not edit one record, so it has no Cancel, Delete, or Save. Close is the button, as on Tasks. Sync is a plain `primary` button. The title is Sync Task Metrics.

The year control is a popup, the same kind as Finished Work. `select.onchange` reports the choice. The choices run from 2025 through the calendar year of today, newest first. The current year is selected when the modal opens. A later year is not listed.

Under the popup, a determinate `.ui-progress-bar`. The controller sets it with `setProgress`. It is not `os.ui.showProgressBar`. The one-week sync keeps that indeterminate modal. Before Sync, the bar is empty.

Sync walks the Sundays below, oldest first. The bar's title names the week in flight, `Week N: MM/DD/YYYY`, the same label the board uses. `setProgress` sets the width to the weeks already finished, over the weeks in the run. After the last week, the width is full and the title is that last week.

Changing the year while the modal is idle clears the bar. During a run the year popup and Sync are disabled. Close stops the run before the next week. When the run stops, for any reason, the year popup and Sync are enabled again.

A year with no Sunday yet (today falls before that year's first Sunday) does not start a run. The modal says there is no week to sync yet.

Until Stage 5, Sync does not call the network. Each week is a short pause, long enough to see the bar move, and then the bar advances. Nothing is written, and the board is not reloaded.

`POST /sync-task-metrics?week_start={sunday}` -> `MetricsSyncResponse`

The existing call. `{sunday}` is `YYYY-MM-DD`. The client does not send `metric_year` or `metric_week_number`. One call, then the next, after the previous call returns.

```
MetricsSyncResponse
  summary: MetricsSummaryResponse
  stats: MetricsSyncStats
```

acl: `board.w`
who: Admin
scope: the one board

### Which Sundays

A week is the Sunday the board already uses. Week 1 is the first Sunday of the year. January 1 is that Sunday only when it falls on Sunday. `weekNumber` in `Board.html` is the same number as Python `%U` for a Sunday.

The run includes every Sunday from week 1 through the last Sunday named here:

- A past year ends on the last Sunday whose date is still in that year.
- The current calendar year ends on the Sunday that opens the week containing today, including that week when it is not finished.
- A Sunday after today is not included.

2025 is Sunday 2025-01-05 through Sunday 2025-12-28. That is 52 weeks. January 1–4 of 2025 belong to the week of Sunday 2024-12-29 and are not in this run. The week of 2025-12-28 runs through Saturday 2026-01-03, and it is the last 2025 week. Week 1 of 2026 is Sunday 2026-01-04.

2026, while today is in 2026, is Sunday 2026-01-04 through the Sunday of the week that contains today. On 2026-10-28 that Sunday is 2026-10-25, week 43.

### When a week fails

The loop stops. Weeks already written stay written. The bar stays on the last week that finished, and the modal names the week that failed. The error is the one a failed one-week sync already surfaces. Sync can be pressed again.

### After a week is written

Stage 5 only. If at least one week was written, the modal tells the board through `delegate.didSyncTaskYear`. The board reloads the week on screen with `loadWeek` and `render`, the same way the one-week sync does. A run that writes nothing does not reload.

A run that finishes every week also shows `Synced {year}.`

## Stages that do not apply

- Stage 2 stores nothing.
- Stage 3 has no private rule. The Sundays are chosen in the modal, and the existing sync route is already covered.
- Stage 4 adds no route.
- Stage 6 adds no module.
- Stage 7 adds no model.

## Stage 5 — Integration

Replace the pause in `SyncTaskYear` with `POST /sync-task-metrics?week_start=` for each Sunday, in order. Wire `didSyncTaskYear` on the board. The Actions sync stays as it is.

## Stage 8

Amend flow 1 in `ui-plan.md`. Admin File lists Sync Task Metrics under Sync Feature Requests. Employee File does not.

Amend flow 5. The modal lists every year from 2025 through the current year, with the current year selected. The spec intercepts `POST /sync-task-metrics` and fulfills it, so the request never reaches the server, Jira, or the live database. Sync for 2025 posts `week_start=2025-01-05` first and `week_start=2025-12-28` last, one call per Sunday. The bar then names that last week. The spec does not click the Actions sync, and it does not assert a count.

## Open decisions

None. The year item is on File, under Sync Feature Requests. The Actions item still syncs the week on screen. A past year is every Sunday in that year, and the current year stops at the Sunday of the week that contains today. A failed week stops the run and keeps the weeks already written.
