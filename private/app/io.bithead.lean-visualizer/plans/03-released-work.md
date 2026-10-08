# 03 — Released work

Status: done. Stages 1–8 landed together.

This plan replaces Save Checkpoint with a window that lists the Done epics whose fix version is the selected release. [01-plan.md](01-plan.md) keeps a note that this plan removes Save Checkpoint and `PUT /checkpoints/{release_id}`. `description.md` describes Released work.

The material-change log stays on Save Snapshot. Only Save Snapshot writes a priority snapshot.

## Out of scope

- Storing the completed issues, the forecast, or the rate at save time
- A per-operator tab, or a second count for one operator
- Child issues. A row is an epic, the same issue type Finished Work lists
- A release whose date has not arrived
- Deleting the checkpoint tables or the rows already stored. The write stops. The rows stay

## Roles & Access

The actors stay the ones in [01-plan.md](01-plan.md). Both reach this window. It is read only.

| Actor | Told by | Scope | Reaches | Narrowed by |
|---|---|---|---|---|
| Admin | token role `Admin` | the one board | Released work, and the rest of the board | — |
| Employee | token role `Employee` | the one board | Released work, and the read-only board | the board stays read only |

| Page | Who | What opens it |
|---|---|---|
| `ReleasedWork` | Admin, Employee | Board File, immediately under Finished work |

An Employee who opens the board already keeps Finished work. Released work stays on that menu. Save Checkpoint is taken off the Admin File menu and off the report. The route still refuses a caller with no role.

## Deep link

No scheme. The board opens the modal and passes its releases through `configure`. The release list is those dated today or earlier, newest first. Nothing is fetched until a release is chosen.

`ReleasedWork` is a modal. It is a list, not a document. Close is the only control. Nothing is drafted on open.

## Stage 1 — UI/UX

### `ReleasedWork`

Audience: Admin and Employee. Modal. Close.

The window matches Finished Work. Width 560. A release popup, then Total completed, then the table. No operator tabs. No second count.

The popup's first option is the placeholder Release. Nothing is selected when the window opens, and nothing is fetched. Total completed is blank. The table body is empty.

Choosing a release fetches the list. Choosing the placeholder again clears the total and the table. Total completed is the number of rows. The table shows five rows and scrolls. Columns are Key, Description, and Operator. Key is the Jira link, the same way Finished Work writes it. Description is the summary. Operator is the Jira assignee, or Unassigned when the epic has none. The third column uses the same width as Finished Work's Week column.

An empty result says "No released work for this release."

File, Admin: Sync Feature Requests, Finished work, Released work, Releases, Save Snapshot, Schedule. Save Checkpoint is gone.

File, Employee: Finished work, Released work, Schedule.

The report's Save Checkpoint button is gone. Save Snapshot stays.

The window calls `GET /released-work`. The release popup uses the releases the board passed in.

```
GET /released-work?releaseId={id} -> ReleasedWork
    acl:   report.r
    who:   Admin, Employee
    scope: the one board
    returns: ReleasedWorkResponse
           403 for a caller with no role.
```

Stub shape:

```json
{
  "jiraRootUrl": "https://example.atlassian.net",
  "releaseId": "rel",
  "releaseVersion": "1.2.0",
  "windowStart": "2026-09-27",
  "windowEnd": "2026-10-10",
  "items": [
    { "issueKey": "FR-100", "description": "Paint the wall", "operatorName": "Ada" }
  ]
}
```

## Stage 2 — Data Model

No new table. No migration. `versions` stays `1.1.0`.

`ReleasedWorkItem` is `issueKey`, `description`, `operatorName`.

`ReleasedWorkResponse` is `jiraRootUrl`, `releaseId`, `releaseVersion`, `windowStart`, `windowEnd`, and `items`.

`FinishedWorkItem` keeps `completedWeek`. The two rows do not share a model. One has a week, the other has the operator in that place on screen.

## Stage 3 — TDD

`test_released_work` in `private/tests/test_lean_visualizer.py`. The Jira fetch is substituted. The test does not call Jira.

- describe: the release date has not arrived. it: 409.
- describe: the release is not on the board. it: 409.
- describe: the release has no version. it: 409.
- describe: it is the first release. it: the window is the fourteen days ending on its date. it: the query names that release's fix version.
- describe: a release precedes it. it: the window starts the day after that release and ends on the selected date. it: the query names that release's version.
- describe: the epic's fix version is this release. it: one row, with its key, summary, and assignee.
- describe: the epic's fix version is another release. it: it is absent.
- describe: the issue is not an epic. it: it is absent.
- describe: the epic is Won't Do. it: Won't Do is absent.
- describe: the epic is not Done. it: it is absent.
- describe: one of several fix versions is this release. it: the epic is a row.
- describe: the epic has no assignee. it: the operator is Unassigned.
- describe: the caller is an Employee. it: `GET /released-work` is allowed.
- describe: the caller has no role. it: `GET /released-work` is refused.

`test_checkpoint_issues` leaves with `PUT /checkpoints/{releaseId}`. The employee refusal of that route leaves with it. `save_checkpoint` no longer calls `take_snapshot`.

## Stage 4 — Backend Implementation

`GET /released-work` asks Jira for the Done epics whose fix version is the selected release:

```
issuetype = Epic
AND status = Done
AND fixVersion = "{version}"
ORDER BY updated DESC
```

`checkpoint_window` still refuses a future date and a release that is not on the board, and still fills `windowStart` and `windowEnd`. A blank version is 409. The local filter keeps an epic whose status name is Done and whose fix version names include that version. An epic that names this version among others is a row. The assignee is the first person on the field, or Unassigned.

`PUT /checkpoints/{releaseId}` is removed. `Checkpoint.html` is removed. `save_checkpoint` and the checkpoint write are removed. `checkpoint.w` stays, because Save Snapshot uses it.

The checkpoint tables and their rows stay.

## Stage 5 — Integration

| Endpoint | Controller | Private |
|---|---|---|
| `GET /released-work` | `ReleasedWork` | the Done epics whose fix version is the release |

Done when `test_released_work` passes against a real database and the window calls the route. The stub is gone.

## Stage 6 — Grouping

The query lives in `lib/checkpoint.py` with `checkpoint_window`. No new module.

## Stage 7

| Models | Fields | Suggested name | Replace |
|---|---|---|---|
| `FinishedWorkItem`, `ReleasedWorkItem` | key, description, and one column that differs | — | Leave them apart. One carries `completedWeek`, the other `operatorName` |

## Stage 8

Amend `ui-plan.md`. The board file-menu flow proves Released work opens under Finished work, waits for a release, shows the Operator column, and shows the empty line from the Jira stand-in. The private suite proves which epic is a row. An Employee sees the item. Save Checkpoint is absent for both roles. No new flow file.

## Open decisions

None. The window waits for a release. The row is a Done epic whose fix version is that release. The operator column is the assignee. Both roles can open it. The stored checkpoint rows stay.
