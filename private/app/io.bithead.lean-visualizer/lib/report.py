"""Lean Visualizer rules."""

import base64
import json
import logging
import random
import re
import sqlite3
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Dict, List
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request as UrlRequest, urlopen

from fastapi import HTTPException
from lib import get_config

from ..model import *
from ..db import *
from .time import *
from .board import *
from .rate import *
from .pillar import *
from .schedule import build_schedule, feature_is_open


HISTORY_START = date(2025, 12, 28)
ORDER_KINDS = ("entered", "sequence", "units")

def read_stored_weeks(conn: sqlite3.Connection, earliest: date) -> List[HistoryWeek]:
    """Weeks actually stored on or after `earliest`, oldest first."""
    ensure_operator_metrics_table(conn)
    rows = operator_weeks_since(conn, earliest.isoformat())
    grouped: Dict[str, HistoryWeek] = {}
    order: List[str] = []
    for row in rows:
        start = str(row["week_start"])
        if start not in grouped:
            grouped[start] = HistoryWeek(
                weekStart=start,
                weekEnd=str(row["week_end"]),
                operators=[],
            )
            order.append(start)
        units = int(row["units_week"] or 0)
        unplanned = int(row["unplanned_work_week"] or 0)
        grouped[start].operators.append(HistoryOperator(
            operatorName=str(row["operator_name"]),
            planned=max(0, units - unplanned),
            unplanned=unplanned,
        ))
    return [grouped[start] for start in order]

def merge_history(window: List[HistoryWeek], stored: List[HistoryWeek]) -> List[HistoryWeek]:
    """The eight-week window, plus any older stored week the report still shows."""
    by_start = {week.weekStart: week for week in stored}
    for week in window:
        by_start.setdefault(week.weekStart, week)
    return [by_start[key] for key in sorted(by_start)]

def build_report(conn: sqlite3.Connection) -> ReportResponse:
    today = local_now().date()
    state = read_board_state(conn)
    window_start, window_end, rates, window_history = operator_rate_window(conn, today)
    for name in get_model_operator_names(conn):
        if name not in rates:
            rates[name] = RateOperator(
                operatorName=name,
                plannedTotal=0,
                unplannedTotal=0,
                plannedPerWeek=0,
                unplannedPerWeek=0,
                weeksCounted=0,
            )
    history = merge_history(window_history, read_stored_weeks(conn, HISTORY_START))
    return ReportResponse(
        asOf=today.isoformat(),
        rates=ReportRates(
            windowStart=window_start,
            windowEnd=window_end,
            operators=sorted(rates.values(), key=lambda item: item.operatorName),
            history=history,
        ),
        pillars=ReportPillars(
            open=pillar_groups(open_features_for_pillars(state, pillars_by_issue(conn))),
            finished=[],
        ),
    )

def capacity_span(
    from_text: str,
    to_text: str,
    today: date | None = None,
) -> tuple[date, date]:
    """The Sundays `from` and `to`, or 400 when the span is not allowed."""
    start = parse_week_start_iso(from_text)
    end = parse_week_start_iso(to_text)
    if start > end:
        raise HTTPException(status_code=400, detail="from is after to")
    if start < HISTORY_START or end < HISTORY_START:
        raise HTTPException(
            status_code=400,
            detail="That week is before 28 December 2025",
        )
    current = today or local_now().date()
    latest = previous_complete_weeks(current, 1)[0]
    if start > latest or end > latest:
        raise HTTPException(
            status_code=400,
            detail="That week is not complete",
        )
    return start, end

def capacity_report(
    conn: sqlite3.Connection,
    start: date,
    end: date,
) -> CapacityReport:
    """Rates, pillars, and log lines for the Sundays `start` through `end`."""
    sundays = _sundays(start, end)
    order, waiting = _span_changes(conn, start, end)
    return CapacityReport(
        from_=start.isoformat(),
        to=end.isoformat(),
        weekCount=len(sundays),
        rates=_period_rates(conn, sundays),
        weeks=_period_weeks(conn, sundays),
        pillars=_completed_pillars(conn, sundays),
        order=order,
        waiting=waiting,
        tracks=_current_work(conn),
    )

def _sundays(start: date, end: date) -> List[date]:
    days: List[date] = []
    cursor = start
    while cursor <= end:
        days.append(cursor)
        cursor += timedelta(days=7)
    return days

def _period_weeks(conn: sqlite3.Connection, sundays: List[date]) -> List[ReportWeek]:
    """Finished units for each Sunday, in rate-table order."""
    ensure_operator_metrics_table(conn)
    by_sunday: Dict[str, Dict[str, int]] = {}
    seen = set()
    for sunday in sundays:
        year, number = week_identifier_for_date(sunday)
        rows = get_operator_metric_rows(conn, year, number)
        stored = {}
        for name, row in rows.items():
            stored[name] = int(row["units_week"] or 0)
            seen.add(name)
        by_sunday[sunday.isoformat()] = stored
    names = set(get_model_operator_names(conn))
    names.update(seen)
    ordered = sorted(names)
    finished: List[ReportWeek] = []
    for day in sundays:
        stored = by_sunday[day.isoformat()]
        finished.append(ReportWeek(
            weekStart=day.isoformat(),
            operators=[
                WeekFinished(operatorName=name, units=stored.get(name, 0))
                for name in ordered
            ],
        ))
    return finished

def _period_rates(conn: sqlite3.Connection, sundays: List[date]) -> List[PeriodRate]:
    ensure_operator_metrics_table(conn)
    totals: Dict[str, Dict[str, int]] = {}
    week_count = len(sundays)
    for sunday in sundays:
        year, number = week_identifier_for_date(sunday)
        rows = get_operator_metric_rows(conn, year, number)
        for name, row in rows.items():
            units = int(row["units_week"] or 0)
            unplanned = int(row["unplanned_work_week"] or 0)
            bucket = totals.setdefault(name, {"planned": 0, "unplanned": 0})
            bucket["planned"] += max(0, units - unplanned)
            bucket["unplanned"] += unplanned
    names = set(get_model_operator_names(conn))
    names.update(totals)
    rates: List[PeriodRate] = []
    for name in sorted(names):
        bucket = totals.get(name, {"planned": 0, "unplanned": 0})
        planned = bucket["planned"]
        unplanned = bucket["unplanned"]
        planned_rate = round(planned / week_count, 2) if week_count else 0
        unplanned_rate = round(unplanned / week_count, 2) if week_count else 0
        rates.append(PeriodRate(
            operatorName=name,
            plannedTotal=planned,
            plannedPerWeek=planned_rate,
            unplannedTotal=unplanned,
            unplannedPerWeek=unplanned_rate,
            totalPerWeek=round(planned_rate + unplanned_rate, 2),
            weeks=week_count,
        ))
    return rates

def _ticket_group(issue_key: str, issue_type: str) -> str:
    """SD Task, SD Bug, SO, or Uncategorized for one finished issue."""
    prefix = issue_key.split("-", 1)[0].upper()
    kind = issue_type.strip().lower()
    if prefix == "SD" and kind == "task":
        return "SD Task"
    if prefix == "SD" and kind == "bug":
        return "SD Bug"
    if prefix == "SO" and kind in ("task", "bug"):
        return "SO"
    return "Uncategorized"

def _completed_pillars(
    conn: sqlite3.Connection,
    sundays: List[date],
) -> List[PillarCompleted]:
    """One ticket per finished issue, on each pillar that issue counted in."""
    ensure_operator_metric_tasks_table(conn)
    issues: Dict[str, Dict[str, object]] = {}
    for sunday in sundays:
        year, number = week_identifier_for_date(sunday)
        grouped = get_operator_metric_task_rows(conn, year, number)
        for operator, tasks in grouped.items():
            for row in tasks:
                key = str(row["issue_key"] or "").strip()
                if key == "":
                    continue
                item = issues.get(key)
                if item is None:
                    item = {
                        "parent": "",
                        "description": "",
                        "issue_type": "",
                        "operators": [],
                    }
                    issues[key] = item
                parent = str(row["parent_task"] or "").strip()
                if item["parent"] == "" and parent != "":
                    item["parent"] = parent
                description = str(row["issue_description"] or "").strip()
                if item["description"] == "" and description != "":
                    item["description"] = description
                kind = str(row["issue_type"] or "").strip()
                if item["issue_type"] == "" and kind != "":
                    item["issue_type"] = kind
                name = str(operator or "").strip()
                operators = item["operators"]
                if name != "" and name not in operators:
                    operators.append(name)
    stored = pillars_by_issue(conn)
    counts: Dict[str, int] = {name: 0 for name in PILLAR_NAMES}
    listed: Dict[str, List[PillarTicket]] = {name: [] for name in PILLAR_NAMES}
    for key, item in issues.items():
        operators = item["operators"]
        ticket = PillarTicket(
            issueKey=key,
            description=str(item["description"]),
            operators=sorted(str(name) for name in operators),
            group=_ticket_group(key, str(item["issue_type"])),
        )
        for name in _pillar_names(str(item["parent"]), stored):
            counts[name] = counts.get(name, 0) + 1
            listed.setdefault(name, []).append(ticket)
    unique = len(issues)
    order = list(PILLAR_NAMES) + sorted(
        name for name in counts if name not in PILLAR_NAMES
    )
    completed: List[PillarCompleted] = []
    for name in order:
        count = counts[name]
        share = 0.0 if unique == 0 else round(count * 100 / unique, 2)
        completed.append(PillarCompleted(
            pillar=name,
            count=count,
            share=share,
            tickets=listed.get(name, []),
        ))
    return completed

def _pillar_names(parent: str, stored: Dict[str, List[str]]) -> List[str]:
    if parent == "":
        return ["Unassigned"]
    names = [str(item) for item in stored.get(parent, []) if str(item).strip() != ""]
    if len(names) == 0:
        return ["Unassigned"]
    return names

def _span_changes(
    conn: sqlite3.Connection,
    start: date,
    end: date,
) -> tuple[List[PeriodChange], List[PeriodChange]]:
    version = get_db_version(conn)
    version = migrate_to_1_0_0(conn, version)
    version = migrate_to_1_1_0(conn, version)
    version = migrate_to_1_2_0(conn, version)
    migrate_to_1_3_0(conn, version)
    last = end + timedelta(days=6)
    order: List[PeriodChange] = []
    waiting: List[PeriodChange] = []
    copies: Dict[tuple, tuple] = {}
    for row in priority_log_rows(conn):
        kind = str(row["kind"] or "")
        if kind == "rate":
            continue
        when = _line_date(row)
        if not _within(when, start, last):
            continue
        change = _period_change(row, when)
        if kind == "sequence":
            key = (
                str(row["feature_id"] or ""),
                str(row["ahead_feature_id"] or ""),
                str(row["began_on"] or ""),
            )
            kept = copies.get(key)
            if kept is None or int(row["snapshot_id"]) >= kept[0]:
                copies[key] = (int(row["snapshot_id"]), change)
            continue
        if kind in ORDER_KINDS:
            order.append(change)
        elif kind == "blockage":
            waiting.append(change)
    order.extend(item[1] for item in copies.values())
    order.sort(key=lambda item: item.date, reverse=True)
    waiting.sort(key=lambda item: item.date, reverse=True)
    return order, waiting

def _line_date(row) -> str:
    kind = str(row["kind"] or "")
    if kind in ("sequence", "blockage"):
        return str(row["began_on"] or "")
    return str(row["saved_at"] or "")[:10]

def _within(day: str, start: date, end: date) -> bool:
    try:
        parsed = date.fromisoformat(day)
    except ValueError:
        return False
    return start <= parsed <= end

def _period_change(row, when: str) -> PeriodChange:
    days = row["days"]
    return PeriodChange(
        date=when,
        featureId=str(row["feature_id"] or ""),
        issueKey=str(row["issue_key"] or ""),
        name=str(row["name"] or ""),
        color=str(row["color"] or ""),
        note=str(row["note"] or ""),
        days=None if days is None else int(days),
        endedOn=str(row["ended_on"] or ""),
    )

def _current_work(conn: sqlite3.Connection) -> List[CurrentWork]:
    state = read_board_state(conn)
    schedule = build_schedule(conn)
    finish_of: Dict[str, str] = {}
    for track in schedule.tracks:
        for bar in track.bars:
            finish_of[bar.featureId] = bar.finishOn
    tracks_by_id: Dict[str, Dict[str, Any]] = {}
    for raw in state.get("tracks") or []:
        if isinstance(raw, dict):
            tracks_by_id[str(raw.get("id") or "")] = raw
    rows: List[CurrentWork] = []
    for raw in state.get("operators") or []:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name") or "").strip()
        if name == "":
            continue
        held = None
        track = tracks_by_id.get(str(raw.get("trackId") or ""))
        if isinstance(track, dict) and feature_is_open(track.get("feature")):
            held = track.get("feature")
        if not isinstance(held, dict):
            rows.append(CurrentWork(
                operatorName=name,
                issueKey="",
                name="",
                finishOn="",
            ))
            continue
        feature_id = str(held.get("id") or "")
        rows.append(CurrentWork(
            operatorName=name,
            issueKey=str(held.get("issueKey") or "").strip(),
            name=str(held.get("name") or ""),
            finishOn=finish_of.get(feature_id, ""),
        ))
    return rows
