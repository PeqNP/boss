# 03 — Released work

Status: specified. Awaiting confirmation. Stage 1 is next.

This plan replaces Save Checkpoint with a window that lists the feature requests finished between two releases. It does not amend [01-plan.md](01-plan.md). `description.md` stays as shipped until this feature ships.

The material-change log stays on Save Snapshot. A checkpoint save also writes a snapshot today. After this plan, only Save Snapshot does that.

## Out of scope

- Storing the completed issues, the forecast, or the rate at save time
- A per-operator tab, or a second count for one operator
- Child issues. A row is an epic, the same issue type Finished Work lists
- A release whose date has not arrived
- Deleting the checkpoint tables or the rows already stored. The write stops. The rows stay
- Editing [01-plan.md](01-plan.md) before this feature ships. `Checkpoint` stays registered until then, because `bin/validate-app` reads the built plan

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

No scheme. No `configure()` payload. The board opens the modal. The release list is the board's own releases whose date is today or earlier, newest first.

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

The new call is stubbed. The release popup uses the releases already on the board.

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
- describe: it is the first release. it: the window is the fourteen days ending on its date.
- describe: a release precedes it. it: the window starts the day after that release and ends on the selected date.
- describe: an epic moved to Done inside the window. it: one row, with its key, summary, and assignee.
- describe: the epic has no assignee. it: the operator is Unassigned.
- describe: an epic moved to Done outside the window. it: it is absent.
- describe: the issue is not an epic. it: it is absent.
- describe: the caller is an Employee. it: `GET /released-work` is allowed.
- describe: the caller has no role. it: `GET /released-work` is refused.

`test_checkpoint_issues` leaves with `PUT /checkpoints/{releaseId}`. The employee refusal of that route leaves with it. `save_checkpoint` no longer calls `take_snapshot`.

## Stage 4 — Backend Implementation

`GET /released-work` uses the Finished Work query, with the release window in place of the year:

```
issuetype = Epic
AND statusCategory = Done
AND status CHANGED TO Done DURING ("{windowStart}", "{windowEnd}")
ORDER BY updated DESC
```

Dates in that clause are `YYYY/MM/DD`. The window is the one `checkpoint_window` already uses. The assignee is the first person on the field, or Unassigned.

`PUT /checkpoints/{releaseId}` is removed. `Checkpoint.html` is removed. `save_checkpoint` and the checkpoint write are removed. `checkpoint.w` stays, because Save Snapshot uses it.

The checkpoint tables and their rows stay.

## Stage 5 — Integration

| Endpoint | Controller | Private |
|---|---|---|
| `GET /released-work` | `ReleasedWork` | the epic query for the release window |

Done when `test_released_work` passes against a real database and the window calls the route. The stub is gone.

## Stage 6 — Grouping

The query lives with the finished-work query. No new module. `lib/checkpoint.py` keeps only what the window rule still needs, or that rule moves beside the query and the rest of the checkpoint write goes with the route.

## Stage 7

| Models | Fields | Suggested name | Replace |
|---|---|---|---|
| `FinishedWorkItem`, `ReleasedWorkItem` | key, description, and one column that differs | — | Leave them apart. One carries `completedWeek`, the other `operatorName` |

## Stage 8

Amend `ui-plan.md`. The board file-menu flow must prove Released work opens under Finished work, waits for a release, and lists a stubbed row with the operator in the third column. An Employee sees that item. Save Checkpoint is absent for both roles. No new flow file.

## Open decisions

None. The window waits for a release. The row is an epic. The operator column is the assignee. Both roles can open it. The stored checkpoint rows stay.
