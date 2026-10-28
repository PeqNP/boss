# 04 — Capacity report for a span of weeks

Status: Stage 5 is built. Stage 6 is next.

This plan changes the capacity report so a reader can look at one week or a run of weeks. [01-plan.md](01-plan.md) stays the contract of the app that is already built. `description.md` changes when this feature ships.

The board keeps forecasting from the eight-week rate. This report shows the rate of the weeks that were selected.

## Out of scope

- A login for leadership. An admin still opens this report with them.
- Changing the eight-week rate the board uses to forecast a finish.
- Remembering who was on a track in a past week.
- Separating Done from Won't Do in weeks already stored. A stored finished issue does not record which of those two statuses it had.
- Removing `MaterialLog.html`.
- A new table or a database version bump.

## Roles & Access

The actors stay the ones in [01-plan.md](01-plan.md). Both read the report. An admin still saves a snapshot.

| Actor | Told by | Scope | Reaches | Narrowed by |
|---|---|---|---|---|
| Admin | token role `Admin` | the one board | the report, and Save Snapshot | — |
| Employee | token role `Employee` | the one board | the report | Save Snapshot stays off this window |

| Page | Who | What opens it |
|---|---|---|
| `Report` | Admin, Employee | The same opener as today. An employee lands here. An admin opens it from the board. |

## Deep link

No scheme. Nothing is passed through `configure` beyond the role the window already receives.

`Report` stays a window. It is a view, not a document. Close is the window's own close box. Save Snapshot stays a plain button. Nothing is drafted on open.

## Stage 1 — UI/UX

### `Report`

Audience: Admin and Employee. Window. Close box. Save Snapshot for an admin.

The window opens on the previous complete week, the same week the board opens on. From and To are two popups. Each choice is a Sunday from 28 December 2025 through that previous complete week, labeled with the Sunday and the Saturday, for example `2026-09-27 – 2026-10-03`. To offers weeks on or after From. From offers weeks on or before To. Choosing the same week on both shows that week. Choosing a later To shows every week from From through To.

The four sections, in order:

1. **Planned and unplanned.** The table stays Operator, Planned, Rate, Unplanned, Rate, Total Rate, Weeks. The numbers are the selected weeks. Planned and Unplanned are the sums. Rate divides that sum by the number of weeks in the span, and a week with nothing stored counts as zero in that division. Weeks is the number of weeks in the span. The legend under the table says: a work unit is one finished Jira issue; planned means that issue had a parent feature request; the rate here is the selected weeks; the board's forecast uses a separate average of planned work over the last eight complete weeks. The bars count each issue once, and this table counts an issue once for each operator credited on it.

2. **Finished work by pillar.** Five horizontal bars, always, in this order: Growth / Acquisition, New Features / Retention, Tech Debt / Stability, Process Efficiency / Cost Savings, Unassigned. The width of a bar is its count divided by the largest count. The count and the percent sit at the end of the bar. The percent is that count divided by the number of distinct finished issues in the span, rounded to two decimals, the same share the table uses today. An issue whose parent lists two pillars counts in both, so the percents can pass 100. A span with no finished issues shows 0 and 0% on every bar.

3. **In progress now.** The heading says the list is today. One row per operator: the operator, the feature on their track, and that feature's estimated finish. An operator with no track, or a track with no feature, has a blank feature and a blank date. This section does not change when From or To changes.

4. **What moved a date.** Two tables, Order and scope, then Waiting. A line appears when its date falls inside the span. Order and scope holds entered the queue, reprioritized behind another feature, and units added. Waiting holds blockages. Columns are Date, Feature, Note, and Days. Waiting also has End: TBD when the blockage is still open, otherwise the end date. Each table shows five rows and scrolls. Newest date first. An empty table says "No order changes in this period." or "No waiting time in this period." The lines are on the report. This window no longer opens the log modal to read them.

Save Snapshot stays above the sections and still posts `POST /snapshots`. After it saves, the two tables reload for the span that is selected.

A change of From or To loads the report again.

```
GET /report?from={sunday}&to={sunday} -> CapacityReport
    acl:   report.r
    who:   Admin, Employee
    scope: the one board
    returns: CapacityReport
           400 when from or to is not a Sunday, when from is after to,
           when either week is before 28 December 2025, or when either
           week is after the previous complete week.
           403 for a caller with no role.
```

Stage 1 returns this stub for that call. The live eight-week report stays available to the private tests until Stage 5.

```json
{
  "from": "2026-09-27",
  "to": "2026-10-03",
  "weekCount": 1,
  "rates": [
    {
      "operatorName": "Ada",
      "plannedTotal": 4,
      "plannedPerWeek": 4,
      "unplannedTotal": 1,
      "unplannedPerWeek": 1,
      "totalPerWeek": 5,
      "weeks": 1
    }
  ],
  "pillars": [
    { "pillar": "Growth / Acquisition", "count": 10, "share": 33.33 },
    { "pillar": "New Features / Retention", "count": 20, "share": 66.67 },
    { "pillar": "Tech Debt / Stability", "count": 0, "share": 0 },
    { "pillar": "Process Efficiency / Cost Savings", "count": 0, "share": 0 },
    { "pillar": "Unassigned", "count": 0, "share": 0 }
  ],
  "order": [
    {
      "date": "2026-09-28",
      "featureId": "feat",
      "issueKey": "FR-10",
      "name": "Paint the wall",
      "color": "#336699",
      "note": "Reprioritized behind FR-9: Other work.",
      "days": 14,
      "endedOn": ""
    }
  ],
  "waiting": [
    {
      "date": "2026-09-29",
      "featureId": "feat",
      "issueKey": "FR-10",
      "name": "Paint the wall",
      "color": "#336699",
      "note": "Waiting on the beta program.",
      "days": 7,
      "endedOn": ""
    }
  ],
  "tracks": [
    {
      "operatorName": "Ada",
      "issueKey": "FR-10",
      "name": "Paint the wall",
      "finishOn": "2026-10-20"
    },
    {
      "operatorName": "Bea",
      "issueKey": "",
      "name": "",
      "finishOn": ""
    }
  ]
}
```

The New Features bar is twice the Growth bar in that stub. Waiting with an empty `endedOn` shows TBD.

## Stage 2 — Data Model

No new table. No migration. `versions` stays `1.1.0`.

Finished issues are already in `visualizer_operator_metric_tasks`. `parent_task` is the feature-request key. The pillar for that key is already in `feature_pillars`.

Log lines are already in `priority_log_entries`. A sequence or a blockage is dated by `began_on`. Entered the queue and units added are dated by the snapshot's `saved_at`. A reorder copied onto a later snapshot keeps its original `began_on`.

`CapacityReport` is `from`, `to`, `weekCount`, `rates`, `pillars`, `order`, `waiting`, and `tracks`.

`PeriodRate` is `operatorName`, `plannedTotal`, `plannedPerWeek`, `unplannedTotal`, `unplannedPerWeek`, `totalPerWeek`, and `weeks`.

`PillarCompleted` is `pillar`, `count`, and `share`. It stays apart from `PillarOpen`.

`PeriodChange` is `date`, `featureId`, `issueKey`, `name`, `color`, `note`, `days`, and `endedOn`.

`CurrentWork` is `operatorName`, `issueKey`, `name`, and `finishOn`. It stays apart from `ScheduleBar`.

## Stage 3 — TDD

`test_report` in `private/tests/test_lean_visualizer.py`. The weekly sync is not called. The test stores weeks and their issues through the lib call the sync uses, and stores pillars through `store_pillars`.

The case "weeks are stored from 28 December 2025" and the case "open features have remaining units" leave this group. The eight-week rate stays covered by `test_rate`. `group_finished` stays covered where it is called.

- describe: from and to are the same week. it: the rate divides by one week.
- describe: the span is two weeks and one of them has no stored row. it: that week counts as zero and the rate divides by two.
- describe: an issue credits two operators. it: each operator's planned total includes it, and the pillar count includes it once.
- describe: the parent feature request has two pillars. it: the issue counts in both, and the percent is the count divided by the distinct issues.
- describe: the parent has no pillar. it: the issue is Unassigned.
- describe: the issue has no parent. it: the issue is Unassigned.
- describe: the span has no finished issues. it: every pillar is 0 and 0%.
- describe: a reorder was written in the span and copied onto a later snapshot. it: one order line, dated the day it was written.
- describe: a blockage began in the span. it: one waiting line.
- describe: a reorder was written before the span and is still on the latest snapshot. it: it is absent.
- describe: an operator is on a track. it: the row names that feature and the schedule's finish date.
- describe: an operator has no track. it: the feature and the date are blank.
- describe: from is after to. it: 400.
- describe: the week is after the previous complete week. it: 400.
- describe: the caller is an Employee. it: `GET /report` is allowed.
- describe: the caller has no role. it: `GET /report` is refused.

## Stage 4 — Backend Implementation

`GET /report` reads `from` and `to`. The previous complete week is not a default on the route: a missing or invalid bound is 400. The window sends both.

The rate totals come from `visualizer_operator_metrics` for the Sundays in the span. The pillar counts come from the distinct issue keys in `visualizer_operator_metric_tasks` for those weeks. The pillar is `feature_pillars` for `parent_task`. An empty parent, an unknown parent, or an empty pillar list is Unassigned.

`record_operator_week` grows so a test can store the issues with the totals. The weekly sync keeps writing those same rows.

Order lines are kinds `entered`, `sequence`, and `units` whose date is inside the span. Waiting lines are kind `blockage` whose `began_on` is inside the span. Kind `rate` is left out. A copied sequence line collapses to one row.

The track rows come from the live board and `build_schedule`. The finish date is the finish of the feature on that operator's track. The eight-week rate inside that schedule is unchanged.

## Stage 5 — Integration

| Endpoint | Controller | Private |
|---|---|---|
| `GET /report?from=&to=` | `Report` | the span's rates, pillar counts, dated log lines, and today's tracks |

Done when `test_report` passes against `test-lean-visualizer.sqlite3` and the window calls the route. The stub is gone.

`01-plan.md`'s route row for `GET /report` changes in this same step, because the standing route's contract changed.

## Stage 6 — Grouping

The span rules live in `lib/report.py`. The statements live in `db.py`. No new module. `lib/rate.py` keeps the eight-week rate. `lib/pillar.py` keeps the pillar names and `store_pillars`. `lib/snapshot.py` keeps writing the log.

## Stage 7

| Models | Fields | Suggested name | Replace |
|---|---|---|---|
| `PillarOpen`, `PillarCompleted` | open work has remaining units; a bar has a count and a share | — | Leave them apart |
| `ScheduleBar`, `CurrentWork` | a bar has a start; a row has the operator and one finish | — | Leave them apart |
| `RateOperator`, `PeriodRate` | the eight-week rate has no total rate of its own; the span does | — | Leave them apart |

## Stage 8

Amend flow 3 in `ui-plan.md`. The report spec proves From and To open on the previous complete week, a second week lengthens the span, the pillar section is bars, the track section names an operator's feature, and the two change tables render. The private suite proves the counts, the percent, and which log line is in the span.

## Open decisions

None. The span is From through To. The bars count finished issues. The table counts operator credits. Today's tracks stay on every span. Order and waiting are the two lists.
