# 09 — Credit unplanned boards

Status: done. Stage 8 is built.

Finished issues on an unplanned board are credited to the operators who commented or changed status. Each stored task names the board it came from. [01-plan.md](01-plan.md) stays the contract of the board. `description.md` changes when this feature ships.

## Out of scope

- Changing how a planned board is credited. SD still uses the Developers field.
- Treating a parent link as planned when the issue came from an unplanned board.
- Running File > Sync Task Metrics, or any other replay of stored weeks.
- A new route. The week is still `POST /sync-task-metrics?week_start=`.
- Pillar groups. SD Task, SD Bug, SO, and Uncategorized stay as they are.
- Deleting the database, or recreating it to add the column.

## Roles & Access

The actors stay the ones in [01-plan.md](01-plan.md). Syncing writes metrics, so only Admin runs it. Both roles read the task list.

| Actor | Told by | Scope | Reaches | Narrowed by |
|---|---|---|---|---|
| Admin | token role `Admin` | the one board | the task list, and both task-metric syncs | — |
| Employee | token role `Employee` | the one board | the task list | Both syncs stay off the menus |

| Page | Who | What opens it |
|---|---|---|
| `Board` | Admin, Employee | The same opener as today. |
| `Tasks` | Admin, Employee | View Tasks, as today. A modal, not a document. |

## Deep link

No scheme. `Tasks` still receives `{weekStart}` through `configure`.

## Stage 1 — UI/UX

### `Tasks`

Audience: Admin and Employee. A modal, not a document. Close stays the button.

The table gains a Board column after Kind. The cell is `task.boardName`. A missing name, including a week synced before this column existed, is an em dash. The empty row spans four columns. Key, Description, and Kind stay as they are.

Until Stage 5 the column reads `boardName` and shows an em dash when the live payload has no such field. It does not invent a board.

`GET /metrics-tasks?week_start={sunday}` -> `MetricsTasksResponse`

The existing call. `OperatorMetricTask` gains `boardName`.

```
OperatorMetricTask
  issueKey: string
  description: string | null
  issueType: string | null
  parentTask: string | null
  planned: boolean
  releaseVersion: string
  boardName: string          the configured board name, empty when not stored
```

acl: `report.r`
who: Admin, Employee
scope: the one board

### `Board`

Audience: Admin and Employee. The window stays a window.

The query copied from the board stays `jiraQuery`. It becomes one block per configured board: the board name on its own line, then that board's JQL. The blocks are separated by a blank line. Nothing else on the board changes. The one-week Actions sync and File > Sync Task Metrics stay as they are, and this slice does not run them.

## Stage 2 — Data Model

Migration `1.3.0`, applied from `start` after `1.2.0`. Do not drop a table and do not delete the database.

`visualizer_operator_metric_tasks` gains:

```sql
board_name TEXT
```

Nullable. A row synced before this column exists keeps `NULL`. The create statement for a new database includes the column. The migration adds it when it is missing. The model schema version stays `1`.

`planned` stays the planned-or-unplanned mark. An unplanned board writes `0`. A planned board writes `0` only when the issue has no parent.

### Network models

`OperatorMetricTask` gains `boardName`, as Stage 1 names it. No second model.

### Config

`planned_board_names` and `unplanned_board_names` stay the board names. The live lists are `SD`, and `Projects` and `Bugs`.

`config.json` may also hold `board_ids`, a map of those names to Jira board ids:

```json
"board_ids": { "SD": 1, "Projects": 2, "Bugs": 3 }
```

The example documents the key and ships it empty. A name present in the map uses that id. A name absent from the map is resolved with `GET /rest/agile/1.0/board?name={name}`, and the sync fails unless exactly one board matches. The value stored on the task is the configured name, not the id.

## Stage 3 — TDD

Add these cases to `test_lean_visualizer.py`. Each `it` is the behaviour after the colon. The tests substitute the board list, the issue pages, the changelog, and the comments. They do not call Jira.

`describe: an unplanned board credits the people who touched the issue`

- `it: an operator who commented is credited once, as unplanned, on that board`
- `it: an operator who changed status is credited once, as unplanned, on that board`
- `it: an operator who both commented and changed status is credited once`
- `it: a person who is not an operator is not credited`
- `it: an issue with a parent is still unplanned`
- `it: an issue with no matching operator credits nobody`

`describe: a planned board stays on the Developers field`

- `it: the Developers field is credited, and a commenter who is absent from that field is not`
- `it: an issue with no parent is unplanned`
- `it: an issue with a parent is planned`
- `it: the stored board name is the planned board`

`describe: an issue listed on two boards`

- `it: the unplanned board is kept, and the planned board does not credit it again`

`describe: the board id`

- `it: a name in board_ids is not looked up`
- `it: a name with one match uses that board`
- `it: a name with no id and zero or several matches fails the sync`

## Stage 4 — Backend Implementation

`lib/jira.py` resolves each configured name to a board id and loads that board's issues for the week. The JQL on every board stays `status IN (Done, "Won't Do") AND status CHANGED TO (Done, "Won't Do") DURING (<Sunday>, <Saturday>)`. A planned board also keeps the Developers clause. An unplanned board does not.

For each issue from an unplanned board, read the paged changelog and the paged comments. The credited names are the unique `displayName` values of comment authors and of changelog authors whose history contains a status item. Match those names to the board operators the way the Developers field is matched today. One match is one unit. The credit is unplanned even when the issue has a parent.

A planned board still credits only the Developers field. A parent makes it planned. No parent makes it unplanned.

Walk unplanned boards first. An issue key already credited from an unplanned board is skipped on a planned board.

`lib/metrics.py` writes `board_name` with the task row. `GET /metrics-tasks` returns it as `boardName`, empty when the column is null. `jiraQuery` is the per-board text Stage 1 copies.

No new route. The statements stay in `db.py`.

## Stage 5 — Integration

`Tasks` reads `boardName` from the live payload. A week synced after the migration shows the board. An older week shows an em dash until that week is synced again.

Do not run File > Sync Task Metrics. Do not run the one-week sync against live Jira from a spec.

## Stages that do not apply

- Stage 6 adds no module. Board lookup and history reads stay in `lib/jira.py`. The credit rule stays in `lib/metrics.py`. The statements stay in `db.py`.
- Stage 7 adds no model. `OperatorMetricTask` gains `boardName` and stays the task row.

## Stage 8

Amend flow 5 in `ui-plan.md`. View Tasks shows the Board column. The spec intercepts `GET /metrics-tasks` and fulfills a task whose `boardName` is `Bugs`, so the request never reaches Jira or the live database. The spec does not click either sync.

## Open decisions

None. Unplanned boards are always unplanned. Their credit is the unique operators who commented or changed status, across the whole issue, counted in the week the issue moved to Done or Won't Do. Planned boards stay on the Developers field. The stored mark is the configured board name. `board_ids` is optional and overrides the name lookup. The year sync is not part of this work.
