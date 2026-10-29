# 06 — Weekly units on the exported report

Status: specified. Awaiting confirmation. Stage 1 is next.

The exported capacity report draws the Task Metrics chart for the weeks selected in From and To. [05-export-report.md](05-export-report.md) stays the contract of the file that is already built. [04-capacity-report.md](04-capacity-report.md) stays the contract of the on-screen report. `description.md` changes when this feature ships.

The file gains two charts. One is finished work units by operator. The other is the total of those units. Each chart has a dot for every Sunday from From through To.

## Out of scope

- A chart on the capacity-report window, the board, or the Task Metrics window.
- Changing the five-week pager, the Operators and Totals tabs, or the dashed segment into the current week.
- Planned and unplanned as two lines. The rate table already splits them. The charts plot finished units, the same `units_week` Task Metrics plots.
- A new route, a new table, or a database version bump.
- A PDF, an email, or a copy stored on the server.

## Roles & Access

The actors stay the ones in [01-plan.md](01-plan.md). Both read the report, so both receive the charts in the file they already export.

| Actor | Told by | Scope | Reaches | Narrowed by |
|---|---|---|---|---|
| Admin | token role `Admin` | the one board | the report, Export, and Save Snapshot | — |
| Employee | token role `Employee` | the one board | the report, and Export | Save Snapshot stays off this window |

| Page | Who | What opens it |
|---|---|---|
| `Report` | Admin, Employee | The same opener as today. The charts are in the file Export already downloads. |

## Deep link

No scheme. The charts are not a window. Nothing new is passed through `configure`.

## Stage 1 — UI/UX

### `Report`

Audience: Admin and Employee. The window stays a window. The on-screen report does not gain a chart.

The file keeps the sections in [05-export-report.md](05-export-report.md). After the Planned vs Unplanned sentences, and before Finished work by pillar, the file adds two charts:

1. **Work units by operator.** One line per operator in the rate table, in that table's order. The line is the Task Metrics operators chart: a stroke, a filled dot on every week, a legend swatch, and the operator's name. Colors follow the Task Metrics palette, in order, and repeat after the last color.

2. **Work units in total.** One line. Each dot is the sum of that week's finished units. The legend says Total. The color is the first color of that palette.

A week in the span is a Sunday. The weeks run from From through To, oldest at the left. A week with nothing stored is a dot at 0. One week is a column of dots and has no line between dots.

The drawing matches the Task Metrics chart: a left axis of four ticks, integer labels, a baseline, and the short date `M/D` under a dot. The chart fits the page. Every week keeps its dot. The first week and the last week keep a date label, and as many dates between them as fit on the axis. Each dot carries a title, `Week N: MM/DD/YYYY`, the operator or Total, and the units. The week number is the same Sunday number the menus use.

The charts are SVG in the file. Their CSS is in the file. The file still has no script. Text in a title or a legend is escaped.

Until `GET /report` returns `weeks`, the file draws the two charts from a stand-in series of the selected Sundays, each operator at 0. Stage 5 removes that stand-in.

`GET /report?from=&to=` -> `CapacityReport`

The existing call. `weeks` is the new field.

```
weeks: ReportWeek[]
```

```
ReportWeek
  weekStart: string          Sunday, YYYY-MM-DD
  operators: WeekFinished[]

WeekFinished
  operatorName: string
  units: number              finished work units that week
```

acl: `report.r`
who: Admin, Employee
scope: the one board

## Stage 2 — Data Model

No new table. The weekly rows are the operator metrics the rate table already sums.

### Network models

`ReportWeek` and `WeekFinished`, as Stage 1 names them. `CapacityReport` gains `weeks`.

`HistoryWeek` stays the forecast history. `OperatorMetricsSummary` stays the sync row. Neither is the chart's point: the chart's point is finished units for one operator on one Sunday of the span.

## Stage 3 — TDD

Add these cases to `test_report`. Each `it` is the behaviour after the colon.

`describe: the series is one point per Sunday in the span`

- `it: one stored week puts that operator's units on that Sunday`
- `it: a second Sunday with no stored row is present and is 0`
- `it: the Sundays run oldest first`
- `it: an operator who is not on the board and has units in the span is in the series`
- `it: the sum of an operator's weekly units equals that operator's planned total plus unplanned total`

## Stage 4 — Backend Implementation

`capacity_report` fills `weeks` from the same stored rows `_period_rates` reads. One `ReportWeek` per Sunday from `start` through `end`. The names are the rate table's names, in that order. A missing row is `units` 0. `units` is `units_week`.

No new route.

## Stage 5 — Integration

- `Report.html` reads `report.weeks` and drops the stand-in series.
- A reload replaces the series with the weeks that loaded.

## Stage 6 — Grouping

The series stays in `lib/report.py`, beside `_period_rates`. No new module.

## Stage 7 — Models

| Models | Fields | Suggested name | Replace |
|---|---|---|---|
| `HistoryOperator`, `WeekFinished` | a name and a count of finished work | keep both | `HistoryOperator` is planned and unplanned on the forecast. `WeekFinished` is finished units on one Sunday of the span. |
| `HistoryWeek`, `ReportWeek` | a Sunday and its operators | keep both | `HistoryWeek` is the forecast window. `ReportWeek` is one Sunday the export charts. |

## Stage 8

Amend flow 3 in `ui-plan.md`. The report spec reads the downloaded file and finds the operator chart and the totals chart. Each chart has a dot. The spec does not prove a unit count.

## Open decisions

None. The charts are in the exported file. Both roles receive them. A dot is one Sunday of the selected span, and its height is that week's finished units.
