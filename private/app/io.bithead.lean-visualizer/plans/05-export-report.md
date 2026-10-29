# 05 — Export the capacity report

Status: done. Stage 8 is built.

Export, on the capacity report, downloads one HTML file of the report on screen. [01-plan.md](01-plan.md) stays the contract of the app that is already built. [04-capacity-report.md](04-capacity-report.md) stays the contract of the on-screen report. `description.md` describes the downloaded file.

The file is the weeks selected in From and To, and every section on the window. It carries its own styling and its own numbers. Opening it does not require BOSS.

## Out of scope

- A PDF, an email, or a copy stored on the server.
- A new route, a new table, or a database version bump.
- A login for leadership. An admin still opens the report with them.
- Changing the on-screen report, the eight-week forecast, or Save Snapshot.
- Exporting the board or the schedule.

## Roles & Access

The actors stay the ones in [01-plan.md](01-plan.md). Both read the report, so both export it. An admin still saves a snapshot.

| Actor | Told by | Scope | Reaches | Narrowed by |
|---|---|---|---|---|
| Admin | token role `Admin` | the one board | the report, Export, and Save Snapshot | — |
| Employee | token role `Employee` | the one board | the report, and Export | Save Snapshot stays off this window |

| Page | Who | What opens it |
|---|---|---|
| `Report` | Admin, Employee | The same opener as today. Export is a button on this window. |

## Deep link

No scheme. Export is not a window. Nothing new is passed through `configure`.

## Stage 1 — UI/UX

### `Report`

Audience: Admin and Employee. The window stays a window.

`Export` is a `primary` button, `name="export"`, in `.report-toolbar`, after Save Snapshot. Admin and Employee both see it. Save Snapshot stays admin-only.

A click writes the report currently shown. The weeks are the From and To that loaded it. A click before that load has arrived downloads nothing.

The browser saves one file. The name is `capacity-report-{from}-{to}.html`, with `{from}` and `{to}` the Sunday dates of the span, as in `capacity-report-2026-10-18-2026-10-18.html`. The controller builds the file from the loaded report and starts the download. There is no new request.

The page is a complete HTML document. Its CSS is in the file. It uses no BOSS stylesheet and no script. Text is escaped. A feature name cannot break the markup.

The page is a short brief on a white page, about 800px wide, with a serif title and a sans-serif body. Numbers use tabular figures and sit to the right. The bars use one blue. A print of the page keeps the same sections.

The header says Lean Visualizer, then Capacity report. Under that, one week is `Week 42: 10/18/2026`. A longer span is `Week 41: 10/11/2026 through Week 42: 10/18/2026`. The week number is the same Sunday number the menus use.

The sections follow the window, in this order:

1. **Planned vs Unplanned.** The same columns: Operator, Planned, Rate, Unplanned, Rate, Total Rate, Weeks. Rates stay two decimals. Under the table, the same four sentences the window shows about a work unit, planned and unplanned work, the rate, and the expected 2.5.

2. **Finished work by pillar.** The same five names, in the same order. The name is 20% of the row, the bar is 60%, and the count and the percent are 10% each. The filled length is that count against the largest count. The count and the percent are separate. A span with nothing finished shows 0 and 0%.

3. **In progress now.** One line says this list is today's board. Then the operator, the feature on their track, and the estimated finish. A blank feature stays blank.

4. **Material changes.** Reprioritization, then Waiting (Blocked). Columns match the window: Date, Feature, Note, Days, and End on a blockage. End is TBD when the blockage is still open. Newest date first. Every line is in the file. An empty list says "No order changes in this period." or "No waiting time in this period." A long feature or note wraps. The issue key is a link when the report has a Jira root, and plain text otherwise.

## Stages that do not apply

The file is built in the controller from the report already loaded.

- Stage 2 stores nothing.
- Stage 3 has no private rule. Counts, percents, and which line is in the span stay in `test_report`.
- Stage 4 adds no route.
- Stage 5 has no stub to replace.
- Stage 6 adds no module.
- Stage 7 adds no model.

## Stage 8

Amend flow 3 in `ui-plan.md`. The report spec clicks Export and reads the downloaded file. The file is HTML, its title is Capacity report, and it names the selected week. The spec does not prove a count or a percent.

## Open decisions

None. The file is a download of the report on screen. Both roles export it. Nothing is stored.
