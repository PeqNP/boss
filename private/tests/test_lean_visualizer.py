#!/usr/bin/env python3
#
# Lean Visualizer — the board, the rate, the schedule, the report, and released work
#
# The rules under test are the ones a reader of the report can name. The calls
# are the ones the routes use.

import os
import sys

import asyncio
from datetime import date, datetime, timedelta
from urllib.parse import unquote_plus

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from lib import get_config
from lib.model import User
from libtest import get_app_module

lv = get_app_module("io.bithead.lean-visualizer")


def fresh_database():
    lv.MODEL_DB_NAME = "test-lean-visualizer.sqlite3"
    path = os.path.join(get_config().db_path, lv.MODEL_DB_NAME)
    if os.path.exists(path):
        os.remove(path)


def iso(day):
    return day.isoformat()


def release(release_id, version, day):
    return {"id": release_id, "version": version, "date": iso(day)}


def save_board(releases):
    fresh_database()
    conn = lv.get_model_db_connection()
    lv.ensure_model_table(conn)
    state = lv.default_visualizer_state()
    state["releases"] = releases
    lv.upsert_model_row(conn, state, None)
    conn.close()


def open_board(state):
    fresh_database()
    conn = lv.get_model_db_connection()
    lv.ensure_model_table(conn)
    saved = lv.upsert_model_row(conn, state, None)
    return conn, saved


def week_sunday(day):
    """Sunday that opens the week containing `day`. Weeks are Sunday–Saturday."""
    return day - timedelta(days=(day.weekday() + 1) % 7)


def previous_complete_sunday():
    """The Sunday that opened the last week that has finished."""
    return week_sunday(date.today()) - timedelta(days=7)


def finished_issue(key, parent="", issue_type=None, description=None):
    issue = {
        "issueKey": key,
        "parentTask": parent,
        "planned": parent != "",
    }
    if description is not None:
        issue["description"] = description
    if issue_type is not None:
        issue["issueType"] = issue_type
    return issue


def operator(name, track_id=""):
    return {"id": name.lower(), "name": name, "trackId": track_id}


def feature(feature_id, name, **extra):
    item = {
        "kind": "feature",
        "id": feature_id,
        "issueKey": "",
        "name": name,
        "units": 0,
        "completedUnits": 0,
        "manualEstWeeks": 0,
        "done": False,
        "color": "#336699",
        "pinnedTrackId": None,
        "jiraIssueType": "Epic",
    }
    item.update(extra)
    return item


def track(track_id, name, enabled=True, held=None):
    return {"id": track_id, "name": name, "enabled": enabled, "feature": held}


def rate_of(report, name):
    return next(item for item in report.rates.operators if item.operatorName == name)


def bar_names(schedule):
    return [bar.name for track in schedule.tracks for bar in track.bars]


# --- The exceptions ------------------------------------------------------
#
# A stored week is what the Jira weekly sync writes. These tests record the
# week, and the issues in it, directly so they do not call Jira, and so a
# week can sit in the past.
#
# A copied reorder is what a later snapshot writes. Those tests call
# `take_snapshot` and set the process clock so the copy is a later day.


# --- The Jira list is substituted ---------------------------------------
#
# Released work asks Jira for the epics whose fix version is the release.
# The test hands those issues to `fetch_all_issues`, so the suite does not
# call Jira.


def test_released_work(monkeypatch):
    config = get_config()
    previous_login = config.login_enabled
    config.login_enabled = True
    grants = {"report.r"}

    async def verify(request, bundle_id, feature):
        if feature not in grants:
            raise HTTPException(status_code=403, detail="refused")
        return User(
            id=2,
            system=0,
            fullName="Pat",
            email="pat@example.com",
            verified=True,
            enabled=True,
        )

    monkeypatch.setattr("lib.server.verify_user", verify)
    seen = {}

    def fake(url, headers):
        seen["url"] = url
        return list(seen.get("issues") or [])

    monkeypatch.setattr(lv, "fetch_all_issues", fake)
    today = date.today()
    try:
        # describe: the release date has not arrived
        save_board([release("rel_future", "2.0.0", today + timedelta(days=1))])
        assert status_of(lv.get_released_work, releaseId="rel_future") == 409, "it: 409"

        # describe: the release is not on the board
        save_board([release("rel", "1.0.0", today)])
        assert status_of(lv.get_released_work, releaseId="missing") == 409, "it: 409"

        # describe: the release has no version
        save_board([release("rel_blank", "  ", today)])
        assert status_of(lv.get_released_work, releaseId="rel_blank") == 409, "it: 409"

        # describe: it is the first release
        save_board([release("rel", "1.0.0", today)])
        seen["issues"] = []
        first = asyncio.run(lv.get_released_work(releaseId="rel", request=http_request()))
        assert first.windowStart == iso(today - timedelta(days=13)), "it: the window is the fourteen days ending on its date"
        assert first.windowEnd == iso(today), "it: the window ends on the release date"
        query = unquote_plus(seen["url"])
        assert 'fixVersion = "1.0.0"' in query, "it: the query names that release's fix version"
        assert "issuetype = Epic" in query, "it: the query asks for epics"
        assert "status = Done" in query, "it: the query asks for Done"
        assert "CHANGED TO Done" not in query, "it: the query does not use the date window"

        # describe: a release precedes it
        save_board([
            release("rel_old", "0.9.0", today - timedelta(days=40)),
            release("rel_prev", "1.0.0", today - timedelta(days=20)),
            release("rel_now", "1.1.0", today),
        ])
        seen["issues"] = []
        later = asyncio.run(lv.get_released_work(releaseId="rel_now", request=http_request()))
        assert later.windowStart == iso(today - timedelta(days=19)), "it: the window starts the day after that release"
        assert later.windowEnd == iso(today), "it: the window ends on the selected date"
        assert later.releaseId == "rel_now", "it: the response names the selected release"
        assert later.releaseVersion == "1.1.0", "it: the response names that release's version"
        assert 'fixVersion = "1.1.0"' in unquote_plus(seen["url"]), "it: the query names 1.1.0"
        assert 'fixVersion = "0.9.0"' not in unquote_plus(seen["url"]), "it: the query does not name an earlier release"

        # describe: the epic's fix version is this release
        # describe: the epic's fix version is another release
        # describe: the issue is not an epic
        # describe: the epic is Won't Do
        # describe: the epic is not Done
        seen["issues"] = [
            epic_done("FR-10", today, assignee="Ada", summary="Paint the wall", version="1.1.0"),
            epic_done("FR-12", today, assignee="Ada", summary="Old", version="0.9.0"),
            epic_done("FR-13", today, assignee="Ada", summary="Task", kind="Task", version="1.1.0"),
            epic_done("FR-14", today, assignee="Ada", summary="Dropped", status="Won't Do", version="1.1.0"),
            epic_done("FR-15", today, assignee="Ada", summary="Open", status="In Progress", version="1.1.0"),
        ]
        listed = asyncio.run(lv.get_released_work(releaseId="rel_now", request=http_request()))
        assert [item.issueKey for item in listed.items] == ["FR-10"], "it: one row, the epic whose fix version is this release"
        assert listed.items[0].description == "Paint the wall", "it: the row carries the summary"
        assert listed.items[0].operatorName == "Ada", "it: the row carries the assignee"
        assert "FR-12" not in [item.issueKey for item in listed.items], "it: it is absent"
        assert "FR-13" not in [item.issueKey for item in listed.items], "it: it is absent"
        assert "FR-14" not in [item.issueKey for item in listed.items], "it: Won't Do is absent"
        assert "FR-15" not in [item.issueKey for item in listed.items], "it: it is absent"

        # describe: one of several fix versions is this release
        seen["issues"] = [epic_done("FR-16", today, summary="Both", versions=["0.9.0", "1.1.0"])]
        both = asyncio.run(lv.get_released_work(releaseId="rel_now", request=http_request()))
        assert [item.issueKey for item in both.items] == ["FR-16"], "it: the epic is a row"

        # describe: the epic has no assignee
        seen["issues"] = [epic_done("FR-11", today, summary="Bare", version="1.1.0")]
        bare = asyncio.run(lv.get_released_work(releaseId="rel_now", request=http_request()))
        assert bare.items[0].operatorName == "Unassigned", "it: the operator is Unassigned"

        # describe: the caller is an Employee
        assert status_of(lv.get_released_work, releaseId="rel_now") == 200, "it: GET /released-work is allowed"

        # describe: the caller has no role
        grants.clear()
        assert status_of(lv.get_released_work, releaseId="rel_now") == 403, "it: GET /released-work is refused"
    finally:
        config.login_enabled = previous_login


def test_board():
    state = lv.default_visualizer_state()
    state["operators"] = [operator("Ada")]
    state["weeklyNotes"] = {"2026-09-13": "shipped"}
    state["releases"] = [release("rel", "1.0.0", date.today())]
    state["tracks"] = [track("track_a", "Platform", held=feature(
        "feat", "Billing", issueKey="FR-1", pillars=["Growth / Acquisition"],
        jiraIssueType="Epic"
    ))]
    fresh_database()
    conn = lv.get_model_db_connection()
    try:
        lv.ensure_model_table(conn)
        lv.store_pillars(conn, [{
            "issueKey": "FR-1",
            "pillars": ["Tech Debt / Stability"],
        }])
        saved = lv.upsert_model_row(conn, state, None)
        # describe: the board is saved with a matching revision
        assert saved.revision == 1, "it: the revision advances from an empty board"
        assert set(saved.state) == {
            "operators", "tracks", "backlog", "releases", "weeklyNotes"
        }, "it: the five keys round-trip"
        assert saved.state["weeklyNotes"]["2026-09-13"] == "shipped", "it: keeps the note"

        # describe: the payload carries a pillar on a feature
        held = saved.state["tracks"][0]["feature"]
        assert "pillars" not in held, "it: the saved state does not contain the pillar"
        assert lv.pillars_by_issue(conn)["FR-1"] == ["Tech Debt / Stability"], "it: feature_pillars is unchanged by the save"

        # describe: a feature has jiraIssueType
        again = lv.upsert_model_row(conn, saved.state, saved.revision)
        assert again.revision == 2, "it: a later save advances the revision"
        assert again.state["tracks"][0]["feature"]["jiraIssueType"] == "Epic", "it: a later save still has it"

        # describe: the revision is stale
        with pytest.raises(HTTPException) as stale:
            lv.upsert_model_row(conn, saved.state, saved.revision)
        assert stale.value.status_code == 409, "it: the save is refused"
        kept = lv.upsert_model_row(conn, saved.state, again.revision)
        assert kept.revision == 3, "it: the stored board is unchanged"
        assert kept.state["tracks"][0]["feature"]["name"] == "Billing", "it: the feature is the one that was saved"
    finally:
        conn.close()


def test_rate():
    today = date.today()
    current = week_sunday(today)
    complete = [current - timedelta(days=7 * (offset + 1)) for offset in range(8)]
    state = lv.default_visualizer_state()
    state["operators"] = [
        operator("Ada"),
        operator("Bea"),
        operator("Cal"),
        operator("Dee"),
    ]
    conn, _saved = open_board(state)
    try:
        for sunday in complete:
            lv.record_operator_week(conn, "Ada", sunday, 8, 0)
        lv.record_operator_week(conn, "Ada", current, 80, 0)
        for sunday in complete[:3]:
            lv.record_operator_week(conn, "Bea", sunday, 6, 0)
        lv.record_operator_week(conn, "Dee", complete[0], 4, 4)
        report = lv.build_report(conn)

        # describe: eight complete weeks are stored
        ada = rate_of(report, "Ada")
        assert ada.plannedPerWeek == 8, "it: the rate is their mean planned count"
        assert ada.plannedTotal == 64, "it: the total is the planned tasks in those weeks"
        assert ada.unplannedTotal == 0, "it: the unplanned total is beside it"
        assert ada.weeksCounted == 8, "it: counts each of the eight"

        # describe: the newest row is the current, unfinished week
        assert ada.plannedPerWeek == 8, "it: that row is outside the eight"

        # describe: three weeks are stored
        bea = rate_of(report, "Bea")
        assert bea.plannedPerWeek == 6, "it: the rate is the mean of those three"
        assert bea.weeksCounted == 3, "it: does not treat the missing weeks as zero"

        # describe: no week is stored
        cal = rate_of(report, "Cal")
        assert cal.plannedPerWeek == 0, "it: the rate is zero"
        assert cal.weeksCounted == 0, "it: counts no week"

        # describe: a week is zero planned and some unplanned
        dee = rate_of(report, "Dee")
        assert dee.plannedPerWeek == 0, "it: the zero counts in the mean"
        assert dee.unplannedPerWeek == 4, "it: the unplanned is reported beside it"
        assert dee.weeksCounted == 1, "it: the week still counts"
    finally:
        conn.close()


def test_schedule():
    today = date.today()
    sunday = week_sunday(today) - timedelta(days=7)
    state = lv.default_visualizer_state()
    state["operators"] = [operator("Ada", "track_a")]
    state["tracks"] = [track("track_a", "Platform", held=feature(
        "feat", "Billing", units=14, completedUnits=7, color="#112233",
        issueKey="FR-9"
    ))]
    conn, saved = open_board(state)
    try:
        lv.record_operator_week(conn, "Ada", sunday, 7, 0)
        schedule = lv.build_schedule(conn)
        bar = schedule.tracks[0].bars[0]

        # describe: a feature has remaining units and the track has a rate
        assert bar.finishOn == iso(today + timedelta(days=7)), "it: the duration is remaining divided by the rate"

        # describe: a feature has a color
        assert bar.color == "#112233", "it: the schedule bar uses that color"
        assert bar.issueKey == "FR-9", "it: the bar carries the issue key"

        # describe: manualEstWeeks is set and units are set
        held = feature(
            "feat", "Billing", units=14, completedUnits=7,
            manualEstWeeks=2, color="#112233"
        )
        revised = lv.upsert_model_row(conn, {
            **saved.state,
            "tracks": [track("track_a", "Platform", held=held)],
        }, saved.revision)
        manual = lv.build_schedule(conn).tracks[0].bars[0]
        assert manual.finishOn == iso(today + timedelta(days=14)), "it: the manual estimate is the duration"
    finally:
        conn.close()

    # describe: the track's rate is zero and there is no manual estimate
    state = lv.default_visualizer_state()
    state["operators"] = [operator("Ada", "track_a")]
    state["tracks"] = [track("track_a", "Platform", held=feature(
        "feat", "Billing", units=7
    ))]
    conn, _saved = open_board(state)
    try:
        bar = lv.build_schedule(conn).tracks[0].bars[0]
        assert bar.finishOn == "", "it: the finish date is empty"
    finally:
        conn.close()

    # describe: the backlog has the system divider
    state = lv.default_visualizer_state()
    state["operators"] = [operator("Ada", "track_b")]
    state["tracks"] = [
        track("track_a", "Paused", enabled=False),
        track("track_b", "Platform", enabled=True),
    ]
    state["backlog"] = [
        {
            "kind": "system-divider",
            "id": "system-sync-divider",
            "name": "Below this line",
            "color": "#ffe7c2",
        },
        feature("held", "Held", units=7, color="#abcdef"),
    ]
    conn, _saved = open_board(state)
    try:
        lv.record_operator_week(conn, "Ada", sunday, 7, 0)
        schedule = lv.build_schedule(conn)
        assert "Below this line" not in bar_names(schedule), "it: the divider has no bar"
        assert schedule.tracks[0].bars == [], "it: a disabled track is not where backlog work goes"
        assert schedule.tracks[1].bars[0].name == "Held", "it: a feature below it is scheduled"
        assert schedule.tracks[1].bars[0].color == "#abcdef", "it: the bar keeps the feature color"
    finally:
        conn.close()


def test_schedule_distribution():
    today = date.today()
    sunday = week_sunday(today) - timedelta(days=7)
    state = lv.default_visualizer_state()
    state["operators"] = [
        operator("Ada", "track_a"),
        operator("Bea", "track_b"),
        operator("Cal", "track_d"),
    ]
    state["tracks"] = [
        track("track_a", "Platform"),
        track("track_b", "Mobile"),
        track("track_d", "DevOps", held=feature(
            "soc", "SOC", pinnedTrackId="track_d"
        )),
    ]
    state["backlog"] = [
        feature("one", "One", units=7),
        feature("two", "Two", units=7),
        feature("three", "Three", units=7),
        feature("ops", "Pipeline", units=7, pinnedTrackId="track_d"),
    ]
    conn, _saved = open_board(state)
    try:
        lv.record_operator_week(conn, "Ada", sunday, 7, 0)
        lv.record_operator_week(conn, "Bea", sunday, 7, 0)
        lv.record_operator_week(conn, "Cal", sunday, 7, 0)
        names = {
            item.name: [bar.name for bar in item.bars]
            for item in lv.build_schedule(conn).tracks
        }
        # describe: unpinned backlog items are listed in priority order
        assert names["Platform"] == ["One", "Three"], "it: items are dealt across the enabled tracks in list order"
        assert names["Mobile"] == ["Two"], "it: the next item uses the next enabled track"
        # describe: a feature pins itself to DevOps
        assert names["DevOps"] == ["SOC", "Pipeline"], "it: that track receives only the features pinned to it"
    finally:
        conn.close()


def test_feature_sync_saves_pillars(monkeypatch):
    fresh_database()
    issues = [{
        "key": "FR-1",
        "fields": {
            "summary": "Grow",
            "issuetype": {"name": "Epic"},
            "fixVersions": [],
            "customfield_1": [
                {"value": "Growth / Acquisition"},
                {"value": "Tech Debt / Stability"},
            ],
        },
    }, {
        "key": "FR-2",
        "fields": {
            "summary": "Plain",
            "issuetype": {"name": "Epic"},
            "fixVersions": [],
        },
    }]

    def field_map(config, headers):
        return {"Strategic Pillar": "customfield_1"}

    jira = sys.modules[lv.get_jira_field_map.__module__]
    monkeypatch.setattr(jira, "get_jira_field_map", field_map)
    monkeypatch.setattr(lv, "fetch_all_issues", lambda url, headers: issues)

    async def verify(request, bundle_id, feature):
        return User(
            id=1, system=1, fullName="Ada", email="ada@example.com",
            verified=True, enabled=True,
        )

    monkeypatch.setattr("lib.server.verify_user", verify)

    # describe: a feature sync reads the Strategic Pillar field
    asyncio.run(lv.sync_jira(request=http_request()))
    conn = lv.get_model_db_connection()
    try:
        saved = lv.pillars_by_issue(conn)
    finally:
        conn.close()
    assert saved["FR-1"] == [
        "Growth / Acquisition",
        "Tech Debt / Stability",
    ], "it: both pillars on the issue are stored"
    assert saved["FR-2"] == [], "it: an issue with no pillar is stored as none"


def test_pillar():
    state = lv.default_visualizer_state()
    state["backlog"] = [
        feature(
            "grow", "Grow", issueKey="FR-1", units=10, completedUnits=4,
            pillars=["Growth / Acquisition", "New Features / Retention"]
        ),
        feature("plain", "Plain", issueKey="FR-2", units=3, completedUnits=0),
        feature("loose", "Loose", units=9),
        {
            "kind": "virtual-feature",
            "id": "virtual",
            "name": "Query",
            "issueKey": "FR-9",
            "units": 8,
            "jql": "project = FR",
        },
    ]
    conn, saved = open_board(state)
    try:
        lv.store_pillars(conn, [
            {"issueKey": "FR-1", "pillars": ["Growth / Acquisition", "New Features / Retention"]},
            {"issueKey": "FR-2", "pillars": []},
            {"issueKey": "FR-9", "pillars": []},
        ])
        report = lv.build_report(conn)
        rows = {item.pillar: item for item in report.pillars.open}

        # describe: a sync returns two pillars on one feature and none on another
        assert rows["Growth / Acquisition"].remainingUnits == 6, "it: the first counts in both groups"
        assert rows["Growth / Acquisition"].share == 50, "it: half of the open features are in that pillar"
        assert rows["New Features / Retention"].remainingUnits == 6, "it: the second pillar counts the same units"
        assert rows["Tech Debt / Stability"].share == 0, "it: a pillar with no features is zero percent"
        assert rows["Unassigned"].remainingUnits == 3, "it: the second is Unassigned"
        assert rows["Unassigned"].featureCount == 1, "it: a virtual feature is not in this section"
        assert rows["Tech Debt / Stability"].featureCount == 0, "it: a pillar with no work is still listed"
        assert rows["Process Efficiency / Cost Savings"].remainingUnits == 0, "it: every pillar has a row"

        # describe: a second sync does not mention an older issue key
        lv.store_pillars(conn, [{"issueKey": "FR-2", "pillars": ["Tech Debt / Stability"]}])
        kept = lv.pillars_by_issue(conn)
        assert kept["FR-1"] == ["Growth / Acquisition", "New Features / Retention"], "it: that key keeps its pillars"
        assert kept["FR-2"] == ["Tech Debt / Stability"], "it: the key this sync read is replaced"

        # describe: the board is saved
        lv.upsert_model_row(conn, saved.state, saved.revision)
        assert "FR-1" in lv.pillars_by_issue(conn), "it: pillars stay"
        assert "pillars" not in lv.read_board_state(conn)["backlog"][0], "it: the board JSON does not keep them"
    finally:
        conn.close()


def test_report(monkeypatch):
    # describe: finished epics are handed to the grouping
    rows = {
        item.pillar: item.featureCount
        for item in lv.group_finished([
            {"pillars": ["Growth / Acquisition"]},
            {"pillars": ["Growth / Acquisition", "Tech Debt / Stability"]},
            {},
        ])
    }
    assert rows["Growth / Acquisition"] == 2, "it: they sum by pillar"
    assert rows["Tech Debt / Stability"] == 1, "it: a feature with two pillars counts in each"
    assert rows["Unassigned"] == 1, "it: a missing pillar is Unassigned"

    def named_rate(report, name):
        return next(item for item in report.rates if item.operatorName == name)

    def named_pillar(report, name):
        return next(item for item in report.pillars if item.pillar == name)

    sunday = previous_complete_sunday()

    # describe: from and to are the same week
    state = lv.default_visualizer_state()
    state["operators"] = [operator("Ada")]
    conn, _saved = open_board(state)
    try:
        lv.record_operator_week(conn, "Ada", sunday, 5, 1)
        report = lv.capacity_report(conn, sunday, sunday)
        ada = named_rate(report, "Ada")
        assert report.from_ == iso(sunday), "it: the rate divides by one week"
        assert report.to == iso(sunday), "it: the rate divides by one week"
        assert report.weekCount == 1, "it: the rate divides by one week"
        assert ada.plannedTotal == 4, "it: the rate divides by one week"
        assert ada.plannedPerWeek == 4, "it: the rate divides by one week"
        assert ada.unplannedTotal == 1, "it: the rate divides by one week"
        assert ada.unplannedPerWeek == 1, "it: the rate divides by one week"
        assert ada.totalPerWeek == 5, "it: the rate divides by one week"
        assert ada.weeks == 1, "it: the rate divides by one week"
        ada_units = next(item.units for item in report.weeks[0].operators if item.operatorName == "Ada")
        assert report.weeks[0].weekStart == iso(sunday), "it: one stored week puts that operator's units on that Sunday"
        assert ada_units == 5, "it: one stored week puts that operator's units on that Sunday"
        assert ada_units == ada.plannedTotal + ada.unplannedTotal, "it: the sum of an operator's weekly units equals that operator's planned total plus unplanned total"
    finally:
        conn.close()

    # describe: the span is two weeks and one of them has no stored row
    earlier = sunday - timedelta(days=7)
    state = lv.default_visualizer_state()
    state["operators"] = [operator("Ada"), operator("Bea")]
    conn, _saved = open_board(state)
    try:
        lv.record_operator_week(conn, "Ada", earlier, 4, 0)
        report = lv.capacity_report(conn, earlier, sunday)
        ada = named_rate(report, "Ada")
        bea = named_rate(report, "Bea")
        assert report.weekCount == 2, "it: that week counts as zero and the rate divides by two"
        assert ada.plannedTotal == 4, "it: that week counts as zero and the rate divides by two"
        assert ada.plannedPerWeek == 2, "it: that week counts as zero and the rate divides by two"
        assert ada.weeks == 2, "it: that week counts as zero and the rate divides by two"
        assert bea.plannedTotal == 0, "it: that week counts as zero and the rate divides by two"
        assert bea.weeks == 2, "it: that week counts as zero and the rate divides by two"
        assert [week.weekStart for week in report.weeks] == [iso(earlier), iso(sunday)], "it: the Sundays run oldest first"
        ada_units = [
            next(item.units for item in week.operators if item.operatorName == "Ada")
            for week in report.weeks
        ]
        assert ada_units[1] == 0, "it: a second Sunday with no stored row is present and is 0"
        assert sum(ada_units) == ada.plannedTotal + ada.unplannedTotal, "it: the sum of an operator's weekly units equals that operator's planned total plus unplanned total"
    finally:
        conn.close()

    # describe: the series is one point per Sunday in the span
    state = lv.default_visualizer_state()
    state["operators"] = [operator("Ada")]
    conn, _saved = open_board(state)
    try:
        lv.record_operator_week(conn, "Ada", earlier, 4, 0)
        lv.record_operator_week(conn, "Cal", sunday, 3, 1)
        report = lv.capacity_report(conn, earlier, sunday)

        def series(name):
            return [
                next(item.units for item in week.operators if item.operatorName == name)
                for week in report.weeks
            ]

        assert [week.weekStart for week in report.weeks] == [iso(earlier), iso(sunday)], "it: the Sundays run oldest first"
        assert series("Ada") == [4, 0], "it: a second Sunday with no stored row is present and is 0"
        assert series("Cal") == [0, 3], "it: an operator who is not on the board and has units in the span is in the series"
        cal = named_rate(report, "Cal")
        assert sum(series("Cal")) == cal.plannedTotal + cal.unplannedTotal, "it: the sum of an operator's weekly units equals that operator's planned total plus unplanned total"
        assert [item.operatorName for item in report.weeks[0].operators] == [item.operatorName for item in report.rates], "it: an operator who is not on the board and has units in the span is in the series"
    finally:
        conn.close()

    # describe: an issue credits two operators
    state = lv.default_visualizer_state()
    state["operators"] = [operator("Ada"), operator("Bea")]
    conn, _saved = open_board(state)
    try:
        lv.record_operator_week(conn, "Ada", sunday, 2, 0, issues=[
            finished_issue("BDG-1", "FR-9"),
            finished_issue("BDG-2", "FR-8"),
        ])
        lv.record_operator_week(conn, "Bea", sunday, 1, 0, issues=[
            finished_issue("BDG-1", "FR-9"),
        ])
        lv.store_pillars(conn, [
            {"issueKey": "FR-9", "pillars": ["Growth / Acquisition"]},
            {"issueKey": "FR-8", "pillars": ["Tech Debt / Stability"]},
        ])
        report = lv.capacity_report(conn, sunday, sunday)
        assert named_rate(report, "Ada").plannedTotal == 2, "it: each operator's planned total includes it"
        assert named_rate(report, "Bea").plannedTotal == 1, "it: each operator's planned total includes it"
        assert named_pillar(report, "Growth / Acquisition").count == 1, "it: the pillar count includes it once"
        assert named_pillar(report, "Tech Debt / Stability").count == 1, "it: the pillar count includes it once"
    finally:
        conn.close()

    # describe: the parent feature request has two pillars
    state = lv.default_visualizer_state()
    state["operators"] = [operator("Ada")]
    conn, _saved = open_board(state)
    try:
        lv.record_operator_week(conn, "Ada", earlier, 1, 0, issues=[
            finished_issue("BDG-1", "FR-1"),
        ])
        lv.record_operator_week(conn, "Ada", sunday, 1, 0, issues=[
            finished_issue("BDG-1", "FR-1"),
        ])
        lv.store_pillars(conn, [{"issueKey": "FR-1", "pillars": [
            "Growth / Acquisition",
            "New Features / Retention",
        ]}])
        report = lv.capacity_report(conn, earlier, sunday)
        growth = named_pillar(report, "Growth / Acquisition")
        retained = named_pillar(report, "New Features / Retention")
        assert growth.count == 1, "it: the issue counts in both"
        assert retained.count == 1, "it: the issue counts in both"
        assert growth.share == 100, "it: the percent is the count divided by the distinct issues"
        assert retained.share == 100, "it: the percent is the count divided by the distinct issues"
        assert named_pillar(report, "Unassigned").count == 0, "it: the issue counts in both"
    finally:
        conn.close()

    # describe: the parent has no pillar
    state = lv.default_visualizer_state()
    state["operators"] = [operator("Ada")]
    conn, _saved = open_board(state)
    try:
        lv.record_operator_week(conn, "Ada", sunday, 1, 0, issues=[
            finished_issue("BDG-1", "FR-1"),
        ])
        lv.store_pillars(conn, [{"issueKey": "FR-1", "pillars": []}])
        report = lv.capacity_report(conn, sunday, sunday)
        assert named_pillar(report, "Unassigned").count == 1, "it: the issue is Unassigned"
        assert named_pillar(report, "Unassigned").share == 100, "it: the issue is Unassigned"
        assert named_pillar(report, "Growth / Acquisition").count == 0, "it: the issue is Unassigned"
    finally:
        conn.close()

    # describe: the issue has no parent
    state = lv.default_visualizer_state()
    state["operators"] = [operator("Ada")]
    conn, _saved = open_board(state)
    try:
        lv.record_operator_week(conn, "Ada", sunday, 1, 1, issues=[
            finished_issue("BDG-1"),
        ])
        report = lv.capacity_report(conn, sunday, sunday)
        assert named_pillar(report, "Unassigned").count == 1, "it: the issue is Unassigned"
        assert named_pillar(report, "Growth / Acquisition").count == 0, "it: the issue is Unassigned"
    finally:
        conn.close()

    # describe: a pillar lists the tickets it counted
    state = lv.default_visualizer_state()
    state["operators"] = [operator("Ada")]
    conn, _saved = open_board(state)
    try:
        lv.record_operator_week(conn, "Ada", sunday, 1, 0, issues=[
            finished_issue("BDG-1", "FR-9", issue_type="Task", description="Paint the door"),
        ])
        lv.store_pillars(conn, [{"issueKey": "FR-9", "pillars": ["Growth / Acquisition"]}])
        report = lv.capacity_report(conn, sunday, sunday)
        growth = named_pillar(report, "Growth / Acquisition")
        assert [ticket.issueKey for ticket in growth.tickets] == ["BDG-1"], "it: one finished issue under a pillar is one ticket on that pillar"
        assert growth.tickets[0].description == "Paint the door", "it: one finished issue under a pillar is one ticket on that pillar"
        assert growth.tickets[0].operators == ["Ada"], "it: one finished issue under a pillar is one ticket on that pillar"
        assert named_pillar(report, "Unassigned").tickets == [], "it: one finished issue under a pillar is one ticket on that pillar"
    finally:
        conn.close()

    # describe: the same issue credited to two operators
    state = lv.default_visualizer_state()
    state["operators"] = [operator("Ada"), operator("Bea")]
    conn, _saved = open_board(state)
    try:
        lv.record_operator_week(conn, "Ada", sunday, 1, 0, issues=[
            finished_issue("BDG-1", "FR-9", description="Paint the door"),
        ])
        lv.record_operator_week(conn, "Bea", sunday, 1, 0, issues=[
            finished_issue("BDG-1", "FR-9", description="Paint the door"),
        ])
        lv.store_pillars(conn, [{"issueKey": "FR-9", "pillars": ["Growth / Acquisition"]}])
        report = lv.capacity_report(conn, sunday, sunday)
        growth = named_pillar(report, "Growth / Acquisition")
        assert len(growth.tickets) == 1, "it: the same issue credited to two operators is one ticket, and both names are on it"
        assert growth.tickets[0].operators == ["Ada", "Bea"], "it: the same issue credited to two operators is one ticket, and both names are on it"
    finally:
        conn.close()

    # describe: an issue with two pillars
    state = lv.default_visualizer_state()
    state["operators"] = [operator("Ada")]
    conn, _saved = open_board(state)
    try:
        lv.record_operator_week(conn, "Ada", sunday, 1, 0, issues=[
            finished_issue("BDG-1", "FR-1"),
        ])
        lv.store_pillars(conn, [{"issueKey": "FR-1", "pillars": [
            "Growth / Acquisition",
            "New Features / Retention",
        ]}])
        report = lv.capacity_report(conn, sunday, sunday)
        assert [ticket.issueKey for ticket in named_pillar(report, "Growth / Acquisition").tickets] == ["BDG-1"], "it: an issue with two pillars is listed under each"
        assert [ticket.issueKey for ticket in named_pillar(report, "New Features / Retention").tickets] == ["BDG-1"], "it: an issue with two pillars is listed under each"
    finally:
        conn.close()

    # describe: a pillar's tickets and its count
    state = lv.default_visualizer_state()
    state["operators"] = [operator("Ada")]
    conn, _saved = open_board(state)
    try:
        lv.record_operator_week(conn, "Ada", sunday, 2, 0, issues=[
            finished_issue("BDG-1", "FR-9"),
            finished_issue("BDG-2", "FR-9"),
        ])
        lv.store_pillars(conn, [{"issueKey": "FR-9", "pillars": ["Growth / Acquisition"]}])
        report = lv.capacity_report(conn, sunday, sunday)
        for item in report.pillars:
            assert len(item.tickets) == item.count, "it: the number of tickets equals that pillar's count"
        assert named_pillar(report, "Growth / Acquisition").count == 2, "it: the number of tickets equals that pillar's count"
    finally:
        conn.close()

    # describe: Unassigned is split by project and issue type
    state = lv.default_visualizer_state()
    state["operators"] = [operator("Ada")]
    conn, _saved = open_board(state)
    try:
        lv.record_operator_week(conn, "Ada", sunday, 8, 8, issues=[
            finished_issue("SD-1", issue_type="Task"),
            finished_issue("SD-2", issue_type="bug"),
            finished_issue("SO-1", issue_type="Task"),
            finished_issue("SO-2", issue_type="BUG"),
            finished_issue("SD-3", issue_type="Story"),
            finished_issue("SO-3", issue_type="story"),
            finished_issue("SD-4"),
            finished_issue("BDG-4"),
        ])
        report = lv.capacity_report(conn, sunday, sunday)
        unassigned = named_pillar(report, "Unassigned")

        def keys(group):
            return sorted(ticket.issueKey for ticket in unassigned.tickets if ticket.group == group)

        assert keys("SD Task") == ["SD-1"], "it: an SD Task is group SD Task"
        assert keys("SD Bug") == ["SD-2"], "it: an SD Bug is group SD Bug"
        assert keys("SO") == ["SO-1", "SO-2"], "it: an SO Task and an SO Bug are group SO"
        assert keys("Uncategorized") == ["BDG-4", "SD-3", "SD-4", "SO-3"], "it: an SD Story, an SO Story, and a ticket with no stored issue type are group Uncategorized"
    finally:
        conn.close()

    # describe: a finished issue carries its Jira type
    stored_tasks = {}
    lv.count_metrics_for_issue(
        {
            "key": "SD-9",
            "fields": {
                "summary": "The door sticks",
                "issuetype": {"name": "Bug"},
                "parent": {"key": "FR-1"},
                "developers": [{"displayName": "Ada"}],
            },
        },
        "developers",
        {"Ada": {"units_week": 0, "unplanned_work_week": 0}},
        {"Ada": stored_tasks},
    )
    assert stored_tasks["SD-9"].issueType == "Bug", "it: the stored value is the type name"

    # describe: the weekly query asks for the issue type
    jira = sys.modules[lv.fetch_weekly_done_issues.__module__]
    seen = {}

    def capture(url, headers):
        seen["url"] = url
        return {"issues": []}

    monkeypatch.setattr(jira, "fetch_json", capture)
    lv.fetch_weekly_done_issues("https://jira.example", {}, "project = SD", "customfield_1")
    assert "issuetype" in unquote_plus(seen["url"]), "it: the field requested from Jira includes issuetype"

    # describe: the span has no finished issues
    state = lv.default_visualizer_state()
    state["operators"] = [operator("Ada")]
    conn, _saved = open_board(state)
    try:
        report = lv.capacity_report(conn, sunday, sunday)
        assert [item.pillar for item in report.pillars] == [
            "Growth / Acquisition",
            "New Features / Retention",
            "Tech Debt / Stability",
            "Process Efficiency / Cost Savings",
            "Unassigned",
        ], "it: every pillar is 0 and 0%"
        assert [item.count for item in report.pillars] == [0, 0, 0, 0, 0], "it: every pillar is 0 and 0%"
        assert [item.share for item in report.pillars] == [0, 0, 0, 0, 0], "it: every pillar is 0 and 0%"
    finally:
        conn.close()

    snap = sys.modules[lv.take_snapshot.__module__]

    def at(day):
        def _now():
            return datetime(day.year, day.month, day.day, 9, 0, 0)
        return _now

    # describe: a reorder was written in the span and copied onto a later snapshot
    # The newest snapshot drops that line and records a scope change, so the
    # reorder lives only on an earlier snapshot.
    span = sunday - timedelta(days=7)
    written = span + timedelta(days=1)
    copied = span + timedelta(days=2)
    dropped = span + timedelta(days=3)
    alpha = feature("alpha", "Alpha", issueKey="FR-10", color="#336699")
    beta = feature("beta", "Beta", issueKey="FR-9", color="#336699")
    conn, saved = open_board(board([alpha, beta, divider()]))
    try:
        monkeypatch.setattr(snap, "local_now", at(written))
        lv.take_snapshot(conn, "snapshot")
        saved = lv.upsert_model_row(conn, board([beta, alpha, divider()]), saved.revision)
        lv.take_snapshot(conn, "snapshot")
        monkeypatch.setattr(snap, "local_now", at(copied))
        lv.take_snapshot(conn, "snapshot")
        monkeypatch.setattr(snap, "local_now", at(dropped))
        saved = lv.upsert_model_row(
            conn,
            board([
                feature("alpha", "Alpha", issueKey="FR-10", color="#336699", units=5),
                divider(),
                beta,
            ]),
            saved.revision,
        )
        lv.take_snapshot(conn, "snapshot")
        report = lv.capacity_report(conn, span, span)
        reorder = [
            item for item in report.order
            if item.note == "Reprioritized behind FR-9: Beta."
        ]
        assert len(reorder) == 1, "it: one order line"
        assert reorder[0].date == iso(written), "it: dated the day it was written"
    finally:
        conn.close()

    # describe: a blockage began in the span
    inside = span + timedelta(days=2)
    before = span - timedelta(days=2)
    conn, saved = open_board(board([
        feature("alpha", "Alpha", issueKey="FR-1"),
        feature("beta", "Beta", issueKey="FR-2"),
        divider(),
    ]))
    try:
        monkeypatch.setattr(snap, "local_now", at(inside))
        lv.take_snapshot(conn, "snapshot")
        saved = lv.upsert_model_row(conn, board([
            feature("alpha", "Alpha", issueKey="FR-1", blockages=[{
                "id": "old",
                "beganOn": iso(before),
                "endedOn": "",
                "note": "Waiting on the old vendor.",
            }]),
            feature("beta", "Beta", issueKey="FR-2", blockages=[{
                "id": "new",
                "beganOn": iso(inside),
                "endedOn": "",
                "note": "Waiting on the beta program.",
            }]),
            divider(),
        ]), saved.revision)
        lv.take_snapshot(conn, "snapshot")
        report = lv.capacity_report(conn, span, span)
        assert [item.note for item in report.waiting] == [
            "Waiting on the beta program.",
        ], "it: one waiting line"
        assert report.waiting[0].date == iso(inside), "it: one waiting line"
    finally:
        conn.close()

    # describe: a reorder was written before the span and is still on the latest snapshot
    conn, saved = open_board(board([alpha, beta, divider()]))
    try:
        monkeypatch.setattr(snap, "local_now", at(before))
        lv.take_snapshot(conn, "snapshot")
        saved = lv.upsert_model_row(conn, board([beta, alpha, divider()]), saved.revision)
        lv.take_snapshot(conn, "snapshot")
        monkeypatch.setattr(snap, "local_now", at(inside))
        lv.take_snapshot(conn, "snapshot")
        report = lv.capacity_report(conn, span, span)
        assert report.order == [], "it: it is absent"
    finally:
        conn.close()

    # describe: an operator is on a track
    state = lv.default_visualizer_state()
    state["operators"] = [operator("Ada", "track_a"), operator("Bea")]
    state["tracks"] = [track("track_a", "Platform", held=feature(
        "feat", "Billing", units=14, completedUnits=7, issueKey="FR-9", color="#112233",
    ))]
    conn, _saved = open_board(state)
    try:
        lv.record_operator_week(conn, "Ada", sunday, 7, 0)
        report = lv.capacity_report(conn, sunday, sunday)
        ada = next(item for item in report.tracks if item.operatorName == "Ada")
        assert ada.issueKey == "FR-9", "it: the row names that feature and the schedule's finish date"
        assert ada.name == "Billing", "it: the row names that feature and the schedule's finish date"
        assert ada.finishOn == iso(date.today() + timedelta(days=7)), "it: the row names that feature and the schedule's finish date"

        # describe: an operator has no track
        bea = next(item for item in report.tracks if item.operatorName == "Bea")
        assert bea.issueKey == "", "it: the feature and the date are blank"
        assert bea.name == "", "it: the feature and the date are blank"
        assert bea.finishOn == "", "it: the feature and the date are blank"
    finally:
        conn.close()

    config = get_config()
    previous_login = config.login_enabled
    config.login_enabled = True
    grants = set()

    async def verify(request, bundle_id, feature):
        if feature not in grants:
            raise HTTPException(status_code=403, detail="refused")
        return User(
            id=2,
            system=0,
            fullName="Pat",
            email="pat@example.com",
            verified=True,
            enabled=True,
        )

    monkeypatch.setattr("lib.server.verify_user", verify)
    fresh_database()
    grants.add("report.r")
    try:
        # describe: from is after to
        assert status_of(
            lv.get_report,
            request=http_request("from=2026-01-04&to=2025-12-28"),
        ) == 400, "it: 400"

        # describe: the week is after the previous complete week
        current = week_sunday(date.today())
        assert status_of(
            lv.get_report,
            request=http_request("from=" + iso(current) + "&to=" + iso(current)),
        ) == 400, "it: 400"

        # describe: the week is before 28 December 2025
        assert status_of(
            lv.get_report,
            request=http_request("from=2025-12-21&to=2025-12-21"),
        ) == 400, "it: 400"

        # describe: from and to are missing
        assert status_of(lv.get_report) == 400, "it: 400"

        # describe: the caller is an Employee
        allowed = asyncio.run(lv.get_report(
            request=http_request("from=" + iso(sunday) + "&to=" + iso(sunday)),
        ))
        assert allowed.weekCount == 1, "it: GET /report is allowed"
        forecast = asyncio.run(lv.get_rate(request=http_request()))
        assert forecast.rates.operators is not None, "it: GET /rate returns the eight-week rate"

        # describe: the caller has no role
        grants.clear()
        assert status_of(
            lv.get_report,
            request=http_request("from=" + iso(sunday) + "&to=" + iso(sunday)),
        ) == 403, "it: GET /report is refused"
    finally:
        config.login_enabled = previous_login


def jira_stamp(day):
    offset = datetime.now().astimezone().strftime("%z")
    return day.isoformat() + "T12:00:00.000" + offset


def epic_done(key, day, assignee=None, summary=None, kind="Epic", status="Done", version=None, versions=None):
    names = list(versions or [])
    if version is not None:
        names.insert(0, version)
    fields = {
        "summary": key if summary is None else summary,
        "issuetype": {"name": kind},
        "status": {"name": status},
        "fixVersions": [{"name": name} for name in names],
    }
    if assignee is not None:
        fields["assignee"] = {"displayName": assignee}
    return {
        "key": key,
        "fields": fields,
        "changelog": {
            "histories": [{
                "created": jira_stamp(day),
                "items": [{"field": "status", "toString": status}],
            }],
        },
    }


def http_request(query=""):
    return Request({
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/",
        "raw_path": b"/",
        "query_string": query.encode(),
        "headers": [],
        "client": ("127.0.0.1", 50000),
        "server": ("testserver", 80),
    })


def status_of(handler, request=None, **kwargs):
    try:
        asyncio.run(handler(request=request or http_request(), **kwargs))
    except HTTPException as exc:
        return exc.status_code
    return 200


def test_access(monkeypatch):
    config = get_config()
    previous_login = config.login_enabled
    config.login_enabled = True
    grants = set()

    async def verify(request, bundle_id, feature):
        if feature not in grants:
            raise HTTPException(status_code=403, detail="refused")
        return User(
            id=2,
            system=0,
            fullName="Pat",
            email="pat@example.com",
            verified=True,
            enabled=True,
        )

    monkeypatch.setattr("lib.server.verify_user", verify)
    fresh_database()
    body = lv.SaveModelRequest(state=lv.default_visualizer_state())
    try:
        # describe: caller has no role
        assert status_of(lv.get_me) == 403, "it: GET /me is refused"
        assert status_of(lv.get_model) == 403, "it: GET /model is refused"

        grants.update(["schedule.r", "report.r", "board.r"])
        # describe: caller is an Employee
        assert status_of(lv.put_model, body=body) == 403, "it: PUT /model is refused"
        assert status_of(lv.get_model) == 200, "it: GET /model is allowed"
        assert status_of(lv.get_schedule) == 200, "it: GET /schedule returns the forecast"
        assert status_of(lv.get_rate) == 200, "it: GET /rate returns the eight-week rate"

        grants.update(["board.w", "board.r", "checkpoint.w"])
        # describe: caller is an Admin
        assert status_of(lv.put_model, body=body) == 200, "it: PUT /model is allowed"
    finally:
        config.login_enabled = previous_login


def divider():
    return {
        "kind": "system-divider",
        "id": "system-sync-divider",
        "name": "Any task below this line will not have its work unit counts queried.",
        "color": "#ffe7c2",
    }


def board(backlog, held=None, operators=None):
    state = lv.default_visualizer_state()
    state["tracks"] = [track("track_a", "Platform", held=held)]
    state["backlog"] = backlog
    state["operators"] = operators or []
    state["releases"] = [release("rel", "1.0.0", date.today())]
    return state


def entries(log, feature_id):
    found = [item for item in log.features if item.featureId == feature_id]
    if len(found) == 0:
        return []
    return found[0].entries


def kind(log, feature_id, name):
    return next(item for item in entries(log, feature_id) if item.kind == name)

def _behind(log, feature_id):
    return {item.aheadName for item in entries(log, feature_id) if item.kind == "sequence"}


def test_snapshot(monkeypatch):
    alpha = feature("alpha", "Alpha", issueKey="AL-1", units=10, color="#111111")
    beta = feature("beta", "Beta", issueKey="BE-2", units=10, color="#222222")
    conn, saved = open_board(board([alpha, beta, divider(), feature("parked", "Parked")]))
    try:
        # describe: no snapshot exists
        first = lv.take_snapshot(conn, "snapshot")
        assert first.savedAt != "", "it: the photograph is stored"
        assert first.features == [], "it: the log is empty"
        assert first.finished == [], "it: the finished list is empty"
        assert first.previousSavedAt == "", "it: there is no earlier photograph"

        # describe: a second snapshot finds no difference
        same = lv.take_snapshot(conn, "snapshot")
        assert same.features == [], "it: the log is empty"
        assert same.finished == [], "it: the finished list is empty"

        # describe: a feature stays below the sync line
        parked = feature("parked", "Parked renamed")
        saved = lv.upsert_model_row(conn, board([alpha, beta, divider(), parked]), saved.revision)
        stayed = lv.take_snapshot(conn, "snapshot")
        assert entries(stayed, "parked") == [], "it: it has no log entry"

        # describe: a feature was below the line and is now above it
        saved = lv.upsert_model_row(conn, board([parked, alpha, beta, divider()]), saved.revision)
        entered = lv.take_snapshot(conn, "snapshot")
        assert [item.kind for item in entries(entered, "parked")] == ["entered"], "it: one entered entry, and no sequence entry"
    finally:
        conn.close()

    conn, saved = open_board(board([divider(), beta]))
    try:
        lv.take_snapshot(conn, "snapshot")
        saved = lv.upsert_model_row(conn, board([divider()], held=beta), saved.revision)
        moved = lv.take_snapshot(conn, "snapshot")
        # describe: a feature was below the line and is now on a lane
        assert [item.kind for item in entries(moved, "beta")] == ["entered"], "it: one entered entry"

        # describe: the feature in front changed
        saved = lv.upsert_model_row(conn, board([alpha, beta, divider()]), saved.revision)
        lv.take_snapshot(conn, "snapshot")
        saved = lv.upsert_model_row(conn, board([beta, alpha, divider()]), saved.revision)
        order = lv.take_snapshot(conn, "snapshot")
        sequence = kind(order, "alpha", "sequence")
        assert sequence.aheadName == "Beta", "it: a sequence entry names that feature"
        assert sequence.days is None, "it: a reprioritization with no estimate leaves days blank"

        # describe: remaining units grew
        grown = feature("alpha", "Alpha", units=15, color="#111111")
        saved = lv.upsert_model_row(conn, board([beta, grown, divider()]), saved.revision)
        units = lv.take_snapshot(conn, "snapshot")
        assert kind(units, "alpha", "units").unitsAdded == 5, "it: a units entry carries the growth"

        # describe: remaining units fell
        shrunk = feature("alpha", "Alpha", units=8, color="#111111")
        saved = lv.upsert_model_row(conn, board([beta, shrunk, divider()]), saved.revision)
        fell = lv.take_snapshot(conn, "snapshot")
        assert [item.kind for item in entries(fell, "alpha")].count("units") == 0, "it: no units entry"
        assert kind(fell, "alpha", "sequence").aheadName == "Beta", "it: the deprioritization stays while that feature is still ahead"

        # describe: a blockage span is new
        began = date.today().isoformat()
        blocked = feature("alpha", "Alpha", units=8, color="#111111", blockages=[{
            "id": "block-1",
            "beganOn": began,
            "endedOn": "",
            "note": "Waiting on the vendor beta.",
        }])
        saved = lv.upsert_model_row(conn, board([beta, blocked, divider()]), saved.revision)
        opened = lv.take_snapshot(conn, "snapshot")
        blockage = kind(opened, "alpha", "blockage")
        assert blockage.blockageId == "block-1", "it: one blockage entry"
        assert blockage.endedOn == "", "it: the end is still open"
        again = lv.take_snapshot(conn, "snapshot")
        assert [item.kind for item in entries(again, "alpha")].count("blockage") == 0, "it: the next snapshot does not write a second entry for that span"
        assert kind(again, "alpha", "sequence").aheadName == "Beta", "it: an unchanged snapshot keeps the deprioritization"

        # describe: the span was open and now has an end date
        ended = date.today().isoformat()
        closed = feature("alpha", "Alpha", units=8, color="#111111", blockages=[{
            "id": "block-1",
            "beganOn": began,
            "endedOn": ended,
            "note": "Waiting on the vendor beta.",
        }])
        saved = lv.upsert_model_row(conn, board([beta, closed, divider()]), saved.revision)
        finished_span = lv.take_snapshot(conn, "snapshot")
        updated = kind(finished_span, "alpha", "blockage")
        assert updated.endedOn == ended, "it: the existing entry gains the end date"
        assert updated.days == 0, "it: the days are the length of the span"

        # describe: the finish date moved and the order, the units, and the spans did not
        sunday = week_sunday(date.today()) - timedelta(days=7)
        paced = feature("paced", "Paced", units=14, color="#333333")
        lane = board([divider()], held=paced, operators=[operator("Ada", "track_a")])
        saved = lv.upsert_model_row(conn, lane, saved.revision)
        lv.record_operator_week(conn, "Ada", sunday, 7, 0)
        lv.take_snapshot(conn, "snapshot")
        lv.record_operator_week(conn, "Ada", sunday, 14, 0)
        rated = lv.take_snapshot(conn, "snapshot")
        assert entries(rated, "paced") == [], "it: a lane rate change is not a log line"

        # describe: the finish date moved and the order also changed
        saved = lv.upsert_model_row(
            conn,
            board([paced, feature("other", "Other", units=7)], held=None, operators=[operator("Ada", "track_a")]),
            saved.revision,
        )
        lv.take_snapshot(conn, "snapshot")
        saved = lv.upsert_model_row(
            conn,
            board([feature("other", "Other", units=7), paced], held=None, operators=[operator("Ada", "track_a")]),
            saved.revision,
        )
        both = lv.take_snapshot(conn, "snapshot")
        assert kind(both, "paced", "sequence").days == 4, "it: the days are the estimate of the feature in front"
        assert [item.kind for item in entries(both, "paced")].count("rate") == 0, "it: no rate entry"

        # describe: a tracked feature is gone from the board
        saved = lv.upsert_model_row(conn, board([feature("kept", "Kept")], held=None), saved.revision)
        lv.take_snapshot(conn, "snapshot")
        saved = lv.upsert_model_row(conn, board([], held=None), saved.revision)
        gone = lv.take_snapshot(conn, "snapshot")
        assert [item.featureId for item in gone.finished] == ["kept"], "it: it is in the finished list"
        assert entries(gone, "kept") == [], "it: it is not in the log"

        # describe: a tracked feature moved below the sync line
        saved = lv.upsert_model_row(conn, board([feature("drop", "Drop"), divider()]), saved.revision)
        lv.take_snapshot(conn, "snapshot")
        saved = lv.upsert_model_row(conn, board([divider(), feature("drop", "Drop")]), saved.revision)
        dropped = lv.take_snapshot(conn, "snapshot")
        assert entries(dropped, "drop") == [], "it: it is in neither list"
        assert [item.featureId for item in dropped.finished] == [], "it: it is not finished"
    finally:
        conn.close()

    config = get_config()
    previous_login = config.login_enabled
    config.login_enabled = True
    grants = set()

    async def verify(request, bundle_id, feature):
        if feature not in grants:
            raise HTTPException(status_code=403, detail="refused")
        return User(
            id=2,
            system=0,
            fullName="Pat",
            email="pat@example.com",
            verified=True,
            enabled=True,
        )

    monkeypatch.setattr("lib.server.verify_user", verify)
    try:
        grants.update(["report.r", "board.r", "schedule.r"])
        # describe: a feature from below the line is placed ahead of the queue
        conn2, saved2 = open_board(board([
            feature("alpha", "Alpha"),
            feature("beta", "Beta"),
            divider(),
            feature("delta", "Delta"),
        ]))
        try:
            lv.take_snapshot(conn2, "snapshot")
            saved2 = lv.upsert_model_row(conn2, board([
                feature("delta", "Delta"),
                feature("alpha", "Alpha"),
                feature("beta", "Beta"),
                divider(),
            ]), saved2.revision)
            jumped = lv.take_snapshot(conn2, "snapshot")
            assert [item.kind for item in entries(jumped, "delta")] == ["entered"], "it: the feature that jumped the line entered the queue"
            assert kind(jumped, "alpha", "sequence").aheadName == "Delta", "it: the feature now directly behind it was deprioritized"
            assert kind(jumped, "beta", "sequence").aheadName == "Delta", "it: a feature further back was deprioritized too"
            assert kind(jumped, "beta", "sequence").days is None, "it: that deprioritization has no estimate yet"
        finally:
            conn2.close()

        conn3, saved3 = open_board(board([
            feature("alpha", "Alpha"),
            feature("beta", "Beta"),
            divider(),
            feature("delta", "Delta"),
        ]))
        try:
            lv.take_snapshot(conn3, "snapshot")
            saved3 = lv.upsert_model_row(conn3, board([
                feature("alpha", "Alpha"),
                feature("beta", "Beta"),
                divider(),
            ], held=feature("delta", "Delta")), saved3.revision)
            lane = lv.take_snapshot(conn3, "snapshot")
            assert [item.kind for item in entries(lane, "delta")] == ["entered"], "it: landing on a lane enters the queue"
            assert kind(lane, "alpha", "sequence").aheadName == "Delta", "it: the next feature on that lane was deprioritized"
            assert kind(lane, "beta", "sequence").aheadName == "Delta", "it: the feature after that was deprioritized too"
        finally:
            conn3.close()

        conn4, saved4 = open_board(board([
            feature("alpha", "Alpha"),
            feature("beta", "Beta"),
            feature("gamma", "Gamma"),
            divider(),
        ]))
        try:
            lv.take_snapshot(conn4, "snapshot")
            saved4 = lv.upsert_model_row(conn4, board([
                feature("gamma", "Gamma"),
                feature("alpha", "Alpha"),
                feature("beta", "Beta"),
                divider(),
            ]), saved4.revision)
            raised = lv.take_snapshot(conn4, "snapshot")
            assert entries(raised, "gamma") == [], "it: the feature that moved up has no deprioritization"
            assert kind(raised, "alpha", "sequence").aheadName == "Gamma", "it: a feature it passed was deprioritized"
            assert kind(raised, "beta", "sequence").aheadName == "Gamma", "it: a feature further back was deprioritized by the same move"
        finally:
            conn4.close()

        conn5, saved5 = open_board(board([
            feature("alpha", "Alpha"),
            feature("beta", "Beta"),
            feature("gamma", "Gamma"),
            divider(),
        ]))
        try:
            lv.take_snapshot(conn5, "snapshot")
            saved5 = lv.upsert_model_row(conn5, board([
                feature("alpha", "Alpha"),
                feature("gamma", "Gamma"),
                feature("beta", "Beta"),
                divider(),
            ]), saved5.revision)
            lowered = lv.take_snapshot(conn5, "snapshot")
            behind = {item.aheadName for item in entries(lowered, "beta") if item.kind == "sequence"}
            assert behind == {"Gamma"}, "it: the feature moved down records each feature it fell behind"
            assert entries(lowered, "alpha") == [], "it: a feature that only moved up has no deprioritization"
            assert entries(lowered, "gamma") == [], "it: the feature it fell behind has no deprioritization"

            saved5 = lv.upsert_model_row(conn5, board([
                feature("alpha", "Alpha"),
                feature("beta", "Beta"),
                divider(),
            ], held=feature("delta", "Delta")), saved5.revision)
            lv.take_snapshot(conn5, "snapshot")
            saved5 = lv.upsert_model_row(conn5, board([
                feature("alpha", "Alpha"),
                feature("beta", "Beta"),
                feature("delta", "Delta"),
                divider(),
            ]), saved5.revision)
            returned = lv.take_snapshot(conn5, "snapshot")
            fell = {item.aheadName for item in entries(returned, "delta") if item.kind == "sequence"}
            assert fell == {"Alpha", "Beta"}, "it: leaving a lane records each feature it fell behind"
            assert entries(returned, "alpha") == [], "it: a feature left ahead on the queue has no deprioritization"
        finally:
            conn5.close()

        state = board([
            feature("w", "Auto", issueKey="FR-100"),
            feature("y", "Shown", issueKey="FR-445"),
            feature("x", "Filters", issueKey="FR-200"),
            feature("z", "Later", issueKey="FR-329"),
            divider(),
            feature("n", "Jumped", issueKey="FR-456"),
        ], held=feature("head", "Steady", issueKey="FR-402"))
        state["tracks"].append(track("track_b", "Mobile"))
        conn6, saved6 = open_board(state)
        try:
            lv.take_snapshot(conn6, "snapshot")
            moved = board([
                feature("w", "Auto", issueKey="FR-100"),
                feature("n", "Jumped", issueKey="FR-456"),
                feature("y", "Shown", issueKey="FR-445"),
                feature("x", "Filters", issueKey="FR-200"),
                feature("z", "Later", issueKey="FR-329"),
                divider(),
            ], held=feature("head", "Steady", issueKey="FR-402"))
            moved["tracks"].append(track("track_b", "Mobile"))
            saved6 = lv.upsert_model_row(conn6, moved, saved6.revision)
            logged = lv.take_snapshot(conn6, "snapshot")
            assert _behind(logged, "y") == {"Jumped"}, "it: only the feature placed in front is logged"
            assert kind(logged, "y", "sequence").note == "Reprioritized behind FR-456: Jumped.", "it: the log names the issue key and the title"
            assert _behind(logged, "z") == {"Jumped"}, "it: a feature further back logs only that same feature"
            assert entries(logged, "head") == [], "it: the feature already on the lane is not a new deprioritization"
        finally:
            conn6.close()

        # describe: the caller is an Employee
        assert status_of(lv.post_snapshots) == 403, "it: POST /snapshots is refused"

        # describe: a feature that stepped ahead leaves the board
        # The snapshot date is the process clock. The test sets it so a later
        # snapshot can be told from the day the reorder was first written.
        snap = sys.modules[lv.take_snapshot.__module__]

        def at(day):
            def _now():
                return datetime(day.year, day.month, day.day, 9, 0, 0)
            return _now

        monkeypatch.setattr(snap, "local_now", at(date(2026, 9, 1)))
        conn7, saved7 = open_board(board([
            feature("alpha", "Shown", issueKey="FR-445"),
            feature("beta", "Later", issueKey="FR-329"),
            divider(),
        ]))
        try:
            lv.take_snapshot(conn7, "snapshot")
            saved7 = lv.upsert_model_row(conn7, board([
                feature("jump", "Jumped", issueKey="FR-456", manualEstWeeks=3),
                feature("alpha", "Shown", issueKey="FR-445"),
                feature("beta", "Later", issueKey="FR-329"),
                divider(),
            ]), saved7.revision)
            logged = lv.take_snapshot(conn7, "snapshot")
            line = kind(logged, "alpha", "sequence")
            assert line.note == "Reprioritized behind FR-456: Jumped.", "it: the line names the feature that stepped ahead"
            assert line.days == 21, "it: the days are that feature's estimate"
            assert line.createdOn == "2026-09-01", "it: the date is the day the reorder was snapshotted"
            assert kind(logged, "beta", "sequence").days == 21, "it: a feature further back records the same estimate"

            monkeypatch.setattr(snap, "local_now", at(date(2026, 9, 2)))
            saved7 = lv.upsert_model_row(conn7, board([
                feature("jump", "Jumped", issueKey="FR-456", manualEstWeeks=4),
                feature("alpha", "Shown", issueKey="FR-445"),
                feature("beta", "Later", issueKey="FR-329"),
                divider(),
            ]), saved7.revision)
            refreshed = lv.take_snapshot(conn7, "snapshot")
            held = kind(refreshed, "alpha", "sequence")
            assert held.createdOn == "2026-09-01", "it: a later snapshot keeps the original date"
            assert held.days == 28, "it: the days refresh while that feature is still on the board"

            monkeypatch.setattr(snap, "local_now", at(date(2026, 9, 3)))
            saved7 = lv.upsert_model_row(conn7, board([
                feature("alpha", "Shown", issueKey="FR-445"),
                feature("beta", "Later", issueKey="FR-329"),
                divider(),
            ], held=feature("jump", "Jumped", issueKey="FR-456", manualEstWeeks=4)), saved7.revision)
            on_lane = lv.take_snapshot(conn7, "snapshot")
            assert kind(on_lane, "alpha", "sequence").createdOn == "2026-09-01", "it: the line stays while that feature is on a lane"
            assert kind(on_lane, "alpha", "sequence").days == 28, "it: the days still follow its estimate"

            monkeypatch.setattr(snap, "local_now", at(date(2026, 9, 4)))
            saved7 = lv.upsert_model_row(conn7, board([
                feature("alpha", "Shown", issueKey="FR-445"),
                feature("beta", "Later", issueKey="FR-329"),
                divider(),
            ]), saved7.revision)
            left = lv.take_snapshot(conn7, "snapshot")
            kept_line = kind(left, "alpha", "sequence")
            assert kept_line.note == "Reprioritized behind FR-456: Jumped.", "it: the line stays after that feature leaves the board"
            assert kept_line.createdOn == "2026-09-01", "it: the date stays the day it happened"
            assert kept_line.days == 28, "it: the days stay at the last estimate"
            assert kind(left, "beta", "sequence").note == "Reprioritized behind FR-456: Jumped.", "it: a feature further back keeps the line too"
            assert [item.featureId for item in left.finished] == ["jump"], "it: the feature that left is finished"
            assert entries(left, "jump") == [], "it: a finished feature is not a log row"
        finally:
            conn7.close()

        # describe: the feature that stepped ahead moves below the sync line
        conn8, saved8 = open_board(board([
            feature("alpha", "Shown", issueKey="FR-445"),
            divider(),
            feature("jump", "Jumped", issueKey="FR-456"),
        ]))
        try:
            lv.take_snapshot(conn8, "snapshot")
            saved8 = lv.upsert_model_row(conn8, board([
                feature("jump", "Jumped", issueKey="FR-456"),
                feature("alpha", "Shown", issueKey="FR-445"),
                divider(),
            ]), saved8.revision)
            lv.take_snapshot(conn8, "snapshot")
            saved8 = lv.upsert_model_row(conn8, board([
                feature("alpha", "Shown", issueKey="FR-445"),
                divider(),
                feature("jump", "Jumped", issueKey="FR-456"),
            ]), saved8.revision)
            dropped = lv.take_snapshot(conn8, "snapshot")
            assert [item.kind for item in entries(dropped, "alpha")].count("sequence") == 0, "it: the line drops"
            assert [item.featureId for item in dropped.finished] == [], "it: the feature is still on the board"

            saved8 = lv.upsert_model_row(conn8, board([
                feature("alpha", "Shown", issueKey="FR-445"),
                divider(),
            ]), saved8.revision)
            gone = lv.take_snapshot(conn8, "snapshot")
            assert [item.kind for item in entries(gone, "alpha")].count("sequence") == 0, "it: leaving the board afterwards does not bring the line back"
        finally:
            conn8.close()
    finally:
        config.login_enabled = previous_login


def test_unplanned_board_credit(monkeypatch):
    sunday = "2026-10-18"
    config = {
        "jira_url": "https://jira.example",
        "account_email": "a@example.com",
        "api_key": "token",
        "planned_board_names": ["SD"],
        "unplanned_board_names": ["Bugs"],
        "board_ids": {"Bugs": 42, "SD": 16},
    }
    pages = {
        "issues": {},
        "changelog": {},
        "comments": {},
        "lookups": [],
        "jql": {},
        "comment_keys": [],
        "board_mode": "mapped",
    }

    metrics = sys.modules[lv.sync_task_metrics_response.__module__]
    jira = sys.modules[lv.resolve_board_id.__module__]
    monkeypatch.setattr(metrics, "load_config", lambda: config)
    monkeypatch.setattr(metrics, "get_developers_field_id", lambda _config, _headers: "customfield_1")

    def fetch_json(url, headers):
        pages["lookups"].append(url)
        mode = pages["board_mode"]
        if mode == "one":
            if "name=Bugs" in url:
                return {"values": [{"id": 9, "name": "Bugs"}], "isLast": True, "total": 1}
            if "name=SD" in url:
                return {"values": [{"id": 16, "name": "SD"}], "isLast": True, "total": 1}
        if mode == "many":
            if "name=Bugs" in url:
                return {
                    "values": [{"id": 1, "name": "Bugs"}, {"id": 2, "name": "Bugs"}],
                    "isLast": True,
                    "total": 2,
                }
            if "name=SD" in url:
                return {"values": [{"id": 16, "name": "SD"}], "isLast": True, "total": 1}
        return {"values": [], "isLast": True, "total": 0}

    def fetch_board_done_issues(root, headers, board_id, jql, field_id):
        pages["jql"][board_id] = jql
        return list(pages["issues"].get(board_id, []))

    def fetch_issue_changelog(root, headers, issue_key):
        return list(pages["changelog"].get(issue_key, []))

    def fetch_issue_comments(root, headers, issue_key):
        pages["comment_keys"].append(issue_key)
        return list(pages["comments"].get(issue_key, []))

    monkeypatch.setattr(jira, "fetch_json", fetch_json)
    monkeypatch.setattr(metrics, "fetch_board_done_issues", fetch_board_done_issues)
    monkeypatch.setattr(metrics, "fetch_issue_changelog", fetch_issue_changelog)
    monkeypatch.setattr(metrics, "fetch_issue_comments", fetch_issue_comments)

    def reset():
        pages["issues"].clear()
        pages["changelog"].clear()
        pages["comments"].clear()
        pages["lookups"].clear()
        pages["jql"].clear()
        pages["comment_keys"].clear()

    def save_operators(*names):
        state = lv.default_visualizer_state()
        state["operators"] = [operator(name) for name in names]
        conn, _saved = open_board(state)
        conn.close()

    def run():
        response = lv.sync_task_metrics_response(config, {}, week_start=sunday)
        conn = lv.get_model_db_connection()
        try:
            tasks = lv.metrics_tasks_response(conn, week_start=sunday)
        finally:
            conn.close()
        return response, tasks

    def person(summary, name):
        return next(item for item in summary.operators if item.operatorName == name)

    def stored(payload, name):
        return next(item for item in payload.operators if item.operatorName == name).tasks

    def jira_issue(key, parent="", developers=None):
        fields = {"summary": key, "issuetype": {"name": "Task"}}
        if parent != "":
            fields["parent"] = {"key": parent}
        if developers is not None:
            fields["customfield_1"] = [{"displayName": name} for name in developers]
        return {"key": key, "fields": fields}

    def status_change(name):
        return {
            "author": {"displayName": name},
            "items": [{"field": "status", "toString": "Done"}],
        }

    def other_change(name):
        return {
            "author": {"displayName": name},
            "items": [{"field": "assignee", "toString": name}],
        }

    def comment(name):
        return {"author": {"displayName": name}}

    # describe: an unplanned board credits the people who touched the issue
    save_operators("Ada", "Bea")
    reset()
    pages["issues"][42] = [jira_issue("SO-1", parent="SD-10")]
    pages["comments"]["SO-1"] = [comment("Ada")]
    response, tasks = run()
    ada = person(response.summary, "Ada")
    row = stored(tasks, "Ada")[0]
    assert ada.unitsWeek == 1, "it: an operator who commented is credited once, as unplanned, on that board"
    assert ada.unplannedWorkWeek == 1, "it: an operator who commented is credited once, as unplanned, on that board"
    assert row.planned is False, "it: an operator who commented is credited once, as unplanned, on that board"
    assert row.boardName == "Bugs", "it: an operator who commented is credited once, as unplanned, on that board"
    assert pages["lookups"] == [], "it: a name in board_ids is not looked up"

    reset()
    pages["issues"][42] = [jira_issue("SO-2")]
    pages["changelog"]["SO-2"] = [status_change("Ada"), other_change("Bea")]
    response, tasks = run()
    assert person(response.summary, "Ada").unitsWeek == 1, "it: an operator who changed status is credited once, as unplanned, on that board"
    assert person(response.summary, "Bea").unitsWeek == 0, "it: an operator who changed status is credited once, as unplanned, on that board"
    assert stored(tasks, "Ada")[0].boardName == "Bugs", "it: an operator who changed status is credited once, as unplanned, on that board"

    reset()
    pages["issues"][42] = [jira_issue("SO-3")]
    pages["changelog"]["SO-3"] = [status_change("Ada")]
    pages["comments"]["SO-3"] = [comment("Ada")]
    response, tasks = run()
    assert person(response.summary, "Ada").unitsWeek == 1, "it: an operator who both commented and changed status is credited once"
    assert len(stored(tasks, "Ada")) == 1, "it: an operator who both commented and changed status is credited once"

    reset()
    pages["issues"][42] = [jira_issue("SO-4")]
    pages["comments"]["SO-4"] = [comment("Pat")]
    pages["changelog"]["SO-4"] = [status_change("Ada")]
    response, tasks = run()
    assert person(response.summary, "Ada").unitsWeek == 1, "it: a person who is not an operator is not credited"
    assert response.stats.operatorCredits == 1, "it: a person who is not an operator is not credited"
    assert [item.issueKey for item in stored(tasks, "Ada")] == ["SO-4"], "it: a person who is not an operator is not credited"

    reset()
    pages["issues"][42] = [jira_issue("SO-5", parent="SD-10")]
    pages["comments"]["SO-5"] = [comment("Ada")]
    response, tasks = run()
    assert stored(tasks, "Ada")[0].planned is False, "it: an issue with a parent is still unplanned"
    assert person(response.summary, "Ada").unplannedWorkWeek == 1, "it: an issue with a parent is still unplanned"

    reset()
    pages["issues"][42] = [jira_issue("SO-6")]
    pages["comments"]["SO-6"] = [comment("Pat")]
    response, tasks = run()
    assert response.stats.operatorCredits == 0, "it: an issue with no matching operator credits nobody"
    assert person(response.summary, "Ada").unitsWeek == 0, "it: an issue with no matching operator credits nobody"
    assert stored(tasks, "Ada") == [], "it: an issue with no matching operator credits nobody"

    # describe: a planned board stays on the Developers field
    reset()
    pages["issues"][16] = [
        jira_issue("SD-1", developers=["Ada"]),
        jira_issue("SD-2", parent="FR-1", developers=["Ada"]),
    ]
    pages["comments"]["SD-1"] = [comment("Bea")]
    pages["comments"]["SD-2"] = [comment("Bea")]
    response, tasks = run()
    assert person(response.summary, "Ada").unitsWeek == 2, "it: the Developers field is credited, and a commenter who is absent from that field is not"
    assert person(response.summary, "Bea").unitsWeek == 0, "it: the Developers field is credited, and a commenter who is absent from that field is not"
    assert "SD-1" not in pages["comment_keys"], "it: the Developers field is credited, and a commenter who is absent from that field is not"
    by_key = {item.issueKey: item for item in stored(tasks, "Ada")}
    assert by_key["SD-1"].planned is False, "it: an issue with no parent is unplanned"
    assert by_key["SD-2"].planned is True, "it: an issue with a parent is planned"
    assert by_key["SD-1"].boardName == "SD", "it: the stored board name is the planned board"
    assert by_key["SD-2"].boardName == "SD", "it: the stored board name is the planned board"
    assert "Developers" in pages["jql"][16], "it: the Developers field is credited, and a commenter who is absent from that field is not"
    assert "Developers" not in pages["jql"][42], "it: the Developers field is credited, and a commenter who is absent from that field is not"

    # describe: an issue listed on two boards
    reset()
    pages["issues"][42] = [jira_issue("SO-7", parent="FR-1")]
    pages["comments"]["SO-7"] = [comment("Ada")]
    pages["issues"][16] = [jira_issue("SO-7", parent="FR-1", developers=["Bea"])]
    response, tasks = run()
    assert person(response.summary, "Ada").unitsWeek == 1, "it: the unplanned board is kept, and the planned board does not credit it again"
    assert person(response.summary, "Ada").unplannedWorkWeek == 1, "it: the unplanned board is kept, and the planned board does not credit it again"
    assert person(response.summary, "Bea").unitsWeek == 0, "it: the unplanned board is kept, and the planned board does not credit it again"
    assert stored(tasks, "Ada")[0].boardName == "Bugs", "it: the unplanned board is kept, and the planned board does not credit it again"
    assert stored(tasks, "Ada")[0].planned is False, "it: the unplanned board is kept, and the planned board does not credit it again"

    # describe: the board id
    reset()
    config.pop("board_ids")
    pages["board_mode"] = "one"
    pages["issues"][9] = [jira_issue("SO-8")]
    pages["comments"]["SO-8"] = [comment("Ada")]
    response, tasks = run()
    assert stored(tasks, "Ada")[0].boardName == "Bugs", "it: a name with one match uses that board"
    assert any("name=Bugs" in url for url in pages["lookups"]), "it: a name with one match uses that board"

    reset()
    pages["board_mode"] = "many"
    with pytest.raises(HTTPException):
        run()
    reset()
    pages["board_mode"] = "none"
    with pytest.raises(HTTPException):
        run()
    assert True, "it: a name with no id and zero or several matches fails the sync"
