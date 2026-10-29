# 07 — Tickets behind a pillar

Status: Stage 2 is built. Stage 3 is next.

Tapping a finished-work pillar lists the tickets that pillar counted. [04-capacity-report.md](04-capacity-report.md) stays the contract of the on-screen report. [05-export-report.md](05-export-report.md) stays the contract of the file. [06-export-weekly-graph.md](06-export-weekly-graph.md) stays its own plan. `description.md` changes when this feature ships.

A named pillar opens one table. Unassigned opens four. The exported file expands the same lists in place.

## Out of scope

- A chart of weekly units. That is [06-export-weekly-graph.md](06-export-weekly-graph.md).
- A backfill. Sync stores the issue type from here on. Weeks already stored gain it when that week is synced again.
- Calling Jira when the row is tapped. The list is the tickets the report already counted.
- A new route, or a change to the pillar count.
- Editing a ticket from the list.

## Roles & Access

The actors stay the ones in [01-plan.md](01-plan.md). Both read the report, so both open the list.

| Actor | Told by | Scope | Reaches | Narrowed by |
|---|---|---|---|---|
| Admin | token role `Admin` | the one board | the report, the ticket list, Export, and Save Snapshot | — |
| Employee | token role `Employee` | the one board | the report, the ticket list, and Export | Save Snapshot stays off the report |

| Page | Who | What opens it |
|---|---|---|
| `Report` | Admin, Employee | The same opener as today. |
| `PillarTickets` | Admin, Employee | A tap on a finished-work pillar. A modal, the same kind as Tasks. |

## Deep link

No scheme. The modal receives the pillar name, its tickets, and the Jira root through `configure`. It does not fetch.

## Stage 1 — UI/UX

### `Report`

Audience: Admin and Employee. The window stays a window.

Each finished-work row is a control. A tap opens `PillarTickets` with that pillar's tickets. The count and the percent stay as they are.

### `PillarTickets`

Audience: Admin and Employee. A modal, not a document. Close is the button, as on Tasks. The title is the pillar name.

The table uses the Tasks table: `.task-scroll`, a sticky header, Key held on one line, Description ellipsized with the full text on the title. The columns are Key, Description, and Operator. Key is the issue key, a Jira link when the report has a Jira root, and plain text otherwise. Description is the issue summary. Operator lists every person credited on that ticket, in one cell, separated by a comma. The full operator list is that cell's title.

A named pillar shows that one table. The rows are the tickets that counted in the bar, one row per issue key. An empty list says "No tickets in this period."

Unassigned shows four fieldsets, in this order, each with that same table:

1. **SD Task.** Project SD, issue type Task.
2. **SD Bug.** Project SD, issue type Bug.
3. **SO.** Project SO, issue type Task or Bug.
4. **Uncategorized.** Anything else, including a ticket whose issue type is not stored yet.

Each fieldset is present even when its table is empty.

Until `GET /report` returns `tickets`, the modal opens on a stand-in: one ticket on a named pillar, and one ticket in each Unassigned fieldset, with keys `STUB-1` and on. Stage 5 removes that stand-in.

### The exported file

The file keeps the sections in [05-export-report.md](05-export-report.md). The finished-work row is a disclosure. A tap expands the table under that row and a second tap closes it. The file still has no script.

A named pillar expands to the one table, with the same three columns. A long description wraps. Unassigned expands to the four fieldsets, in the same order, including an empty one. Key is a link when the report has a Jira root.

`GET /report?from=&to=` -> `CapacityReport`

The existing call. Each `PillarCompleted` gains `tickets`.

```
PillarCompleted
  pillar: string
  count: number
  share: number
  tickets: PillarTicket[]

PillarTicket
  issueKey: string
  description: string
  operators: string[]       credited people, one entry each
  group: string             SD Task, SD Bug, SO, or Uncategorized
```

acl: `report.r`
who: Admin, Employee
scope: the one board

## Stage 2 — Data Model

Migration `1.2.0`, applied from `start` after `1.1.0`. Do not drop a table and do not delete the database.

`visualizer_operator_metric_tasks` gains:

```sql
issue_type TEXT
```

Nullable. A row synced before this column exists keeps `NULL`. The create statement for a new database includes the column. The migration adds it when it is missing.

The board model schema version stays `1`.

### Network models

`PillarTicket`, as Stage 1 names it. `PillarCompleted` gains `tickets`.

## Stage 3 — TDD

Add these cases to `test_report`. Each `it` is the behaviour after the colon.

`describe: a pillar lists the tickets it counted`

- `it: one finished issue under a pillar is one ticket on that pillar`
- `it: the same issue credited to two operators is one ticket, and both names are on it`
- `it: an issue with two pillars is listed under each`
- `it: the number of tickets equals that pillar's count`

`describe: Unassigned is split by project and issue type`

- `it: an SD Task is group SD Task`
- `it: an SD Bug is group SD Bug`
- `it: an SO Task and an SO Bug are group SO`
- `it: an SD Story, an SO Story, and a ticket with no stored issue type are group Uncategorized`

## Stage 4 — Backend Implementation

Sync stores the Jira issue type on every finished issue it writes, whichever project the issue came from. The field requested from Jira includes `issuetype`. The stored value is the type name, such as `Task` or `Bug`.

`capacity_report` fills `tickets` from the same finished issues the pillar count already walks. One `PillarTicket` per issue key. `operators` are the people credited in the span. `description` is the stored summary. `group` is:

| Project on the key | Issue type | Group |
|---|---|---|
| SD | Task | SD Task |
| SD | Bug | SD Bug |
| SO | Task or Bug | SO |
| anything else, or a missing type | | Uncategorized |

The project is the key prefix. The type match ignores case. A named pillar's list is the keys that counted toward that pillar. Unassigned uses the same tickets, and the client splits them by `group`.

No new route.

## Stage 5 — Integration

- `Report.html` reads `pillar.tickets` and drops the stand-in.
- The modal and the file both use that list.
- A reload replaces the list with the span that loaded.

## Stage 6 — Grouping

The group rule stays in `lib/report.py`, beside the pillar count. Writing the issue type stays in `lib/metrics.py`, beside the task row. No new module.

## Stage 7 — Models

| Models | Fields | Suggested name | Replace |
|---|---|---|---|
| `OperatorMetricTask`, `PillarTicket` | an issue key and a description | keep both | `OperatorMetricTask` is one operator's sync row, with planned, parent, and release. `PillarTicket` is one ticket on a pillar, with every operator it credited and its group. |

## Stage 8

Amend flow 3 in `ui-plan.md`. The report spec taps a pillar and reads a modal titled with that pillar, whose columns are Key, Description, and Operator. It taps Unassigned and reads the four fieldsets. The downloaded file contains those four labels. The spec does not prove a ticket key or a count.

## Open decisions

None. The list is the tickets the bar counted, one row per issue key. Unassigned shows SD Task, SD Bug, SO, and Uncategorized. The issue type arrives the next time that week is synced.
