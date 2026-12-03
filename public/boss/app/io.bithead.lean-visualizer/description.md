# Lean Visualizer

A signed-in engineering board that forecasts feature delivery from Jira issues and operator performance, and a capacity report an admin opens with leadership.

## Who

| Actor | What they do |
|---|---|
| Admin | Edit the board, sync Jira, save a priority snapshot, read the report, and open released work. The first admin is the person who runs the board today. |
| Employee | Read the schedule, the capacity report, and released work. |

An admin or an employee is a BOSS account granted that role, the way Scheduler grants a role. Leadership, product, and anyone without one of those roles do not sign in. An admin opens the report with leadership.

## What happens

Someone signs in and the app opens on the role. An admin lands on the board: operators, tracks, a backlog of feature requests, and a schedule with release dates drawn on it. The week on the board is that week's number and its Sunday, as `Week 42: 10/18/2026`. Releases fall about every two weeks. Sync pulls open feature requests from Jira. Each feature keeps the color of its dot. The new app uses the BOSS desktop.

A work unit is one Jira issue, meant to be one or two days. A finished issue on a planned board is credited to each person in its Developers field. One with a parent is planned, and one without is unplanned. A finished issue on an unplanned board is always unplanned, even when it is tied to a planned issue. It is credited once to each operator who commented on it or changed its status. The task list names the board. An operator's rate is the average of their planned issues per week over the last eight complete weeks. Unplanned issues in that same window sit beside the rate and stay out of it. A feature with a manual estimate in weeks uses that estimate. Otherwise its duration is its remaining issues divided by the rate of the track it is on. A track's capacity is the sum of the rates of the operators on it. An operator with no synced week has a rate of zero. An operator with fewer than eight weeks is averaged across the weeks they have.

The weekly sync stays. It is what feeds that eight-week rate. The history already stored runs from the week of 28 December 2025. An admin syncs every week of a year from File. The years run from 2025 through the current year. A past year includes every Sunday in that year, starting with the first Sunday of January. The current year stops on the Sunday of the week that contains today, and that week is included. Each week is the same sync as the week on the board. A week that fails stops the run, and the weeks already stored stay stored.

The capacity report is a window in the same app. An employee opens on the report. An admin opens it from Dashboards. From and To are each a Sunday–Saturday week, and both open on the previous complete week. The same week on both is that one week. A span includes every Sunday from From through To. The choices run from the week of 28 December 2025 through that previous complete week, newest first. Each choice is that week's number and its Sunday, as `Week 42: 10/18/2026`. A week that has not finished is left off the list. Export downloads that report as one HTML file of the selected weeks and every section. The file opens on its own. It charts finished work units for each selected week, by operator and in total, with a dot on every Sunday.

It shows:

- Planned vs Unplanned, per operator, for the selected weeks. Planned and Unplanned are the sums. Each rate divides its sum by the number of weeks in the span, and a week with nothing stored counts as zero. Weeks is that number of weeks. The legend under the table keeps the board's forecast as a separate average of planned work over the last eight complete weeks.
- Finished work in those weeks, by strategic pillar, drawn as a bar. The pillars are Growth / Acquisition, New Features / Retention, Tech Debt / Stability, and Process Efficiency / Cost Savings, read from the Strategic Pillar field on the feature request. A feature with no pillar is Unassigned and stays on the report. A feature with more than one pillar counts in each, so the percents can pass 100. The pillar name is 20% of the row, the bar is 60%, and the count and the percent are 10% each. The filled part of a bar is its count against the largest count. The percent is that count divided by the number of distinct finished issues in the span. The count and the percent sit in separate columns. Tapping a pillar lists the tickets that counted in that bar, one row per issue, with the key, the description, and every operator credited. Unassigned splits that list into SD Task, SD Bug, SO, and Uncategorized. The exported file expands the same lists. Process Efficiency / Cost Savings is the work that saves time or reduces operational effort. New Features / Retention and Growth / Acquisition are the work that improves the client experience. Tech Debt / Stability is capacity spent keeping the product working.
- The feature on each operator's track today, with that feature's estimated finish. The heading says the list is today's board, and the list stays that board on every span.
- What moved a date inside the selected weeks. Order and scope names a feature that entered the queue, was reprioritized behind another feature, or gained units. Waiting names a blockage, with the end still open shown as TBD. A feature name or a note that runs past its column ends in an ellipsis. The note column is a quarter smaller than an equal share of the width left after the date columns, and the feature takes the rest. An admin saves a snapshot when the order is settled. A reorder line stays on the features it set back after the feature that stepped ahead leaves the board, and it drops when that feature moves below the sync line. A finished feature request is not itself a row.

The stored weekly throughput and the feature requests finished in the selected weeks are what those bars and rates read. The priority log starts with the second snapshot.

When a release date is today or earlier, an admin or an employee can open Released work for it. The list is the Done epics whose fix version is that release, with the assignee beside each one. An epic that names the release among other fix versions is included. Nothing about that list is stored. A release dated after today is not offered. A release with a blank version is refused.

The pillars and the rates are stored with the board. Every route requires a signed-in Admin or Employee. The old single page is not a client of this app.

Feature-request review asks how a feature will be validated in the full customer workflow.

## Out of scope

- A login for leadership or product
- Recording the validation question, or the other customer questions, on a feature
- Choosing a strategic pillar inside this app
- A stored photograph of the issues finished in a release
- Released work for a release date that has not arrived
- Keeping the old single page working. `index.html` is not a client
- Sprint commitments, and calling a release a sprint
- Removing the weekly sync
