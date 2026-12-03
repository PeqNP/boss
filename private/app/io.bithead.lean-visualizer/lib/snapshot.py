"""Priority snapshots. A photograph of the tracked queue, and the diff from the one before it."""

import sqlite3
from datetime import date
from typing import Any, Dict, List

from ..model import FinishedFeature, MaterialLog, MaterialLogEntry, MaterialLogFeature
from ..db import *
from .board import (
    SYSTEM_DIVIDER_KIND,
    read_board_state,
)
from .schedule import build_schedule, feature_duration_days, feature_is_open
from .time import local_now

KIND_ORDER = ["entered", "sequence", "units", "blockage", "rate"]
TRACKED = ("track", "backlog")


def take_snapshot(conn: sqlite3.Connection, source: str) -> MaterialLog:
    """Photograph the tracked set and return the diff from the previous snapshot."""
    version = get_db_version(conn)
    version = migrate_to_1_0_0(conn, version)
    version = migrate_to_1_1_0(conn, version)
    version = migrate_to_1_2_0(conn, version)
    migrate_to_1_3_0(conn, version)
    state = read_board_state(conn)
    schedule = build_schedule(conn)
    now = local_now()
    created_on = now.date().isoformat()
    saved_at = now.isoformat(timespec="seconds")
    current = _photograph(state, schedule)
    previous_row = read_latest_priority_snapshot(conn)
    previous: Dict[str, sqlite3.Row] = {}
    previous_saved = ""
    if previous_row is not None:
        previous_saved = str(previous_row["saved_at"])
        for row in read_priority_snapshot_features(conn, int(previous_row["id"])):
            previous[str(row["feature_id"])] = row
    snapshot_id = insert_priority_snapshot(conn, saved_at, source)
    for row in current.values():
        insert_priority_snapshot_feature(conn, snapshot_id, row)
    raw_entries: List[Dict[str, Any]] = []
    finished: List[FinishedFeature] = []
    if previous_row is not None:
        prior_sequences: Dict[str, List[sqlite3.Row]] = {}
        for old in read_priority_log_entries(conn, int(previous_row["id"])):
            if str(old["kind"]) != "sequence":
                continue
            prior_sequences.setdefault(str(old["feature_id"]), []).append(old)
        raw_entries, finished = _diff(
            conn, current, previous, created_on, snapshot_id, prior_sequences,
        )
        for entry in raw_entries:
            if entry.get("update"):
                update_priority_blockage_entry(
                    conn,
                    entry["blockage_id"],
                    entry["ended_on"],
                    int(entry["days"]),
                    snapshot_id,
                )
            else:
                insert_priority_log_entry(conn, snapshot_id, entry)
        for item in finished:
            insert_priority_snapshot_finished(conn, snapshot_id, item.featureId, item.name, item.color)
    conn.commit()
    return _log(conn, snapshot_id, saved_at, previous_saved)


def latest_log(conn: sqlite3.Connection) -> MaterialLog:
    """The diff written by the newest snapshot. Empty before the first one."""
    version = get_db_version(conn)
    version = migrate_to_1_0_0(conn, version)
    version = migrate_to_1_1_0(conn, version)
    version = migrate_to_1_2_0(conn, version)
    migrate_to_1_3_0(conn, version)
    row = read_latest_priority_snapshot(conn)
    if row is None:
        return MaterialLog()
    previous = read_prior_snapshot_saved_at(conn, int(row["id"])) or ""
    return _log(conn, int(row["id"]), str(row["saved_at"]), previous)


def _photograph(state: Dict[str, Any], schedule) -> Dict[str, Dict[str, Any]]:
    above, below = _split_backlog(state.get("backlog") or [])
    bars = {}
    for track in schedule.tracks:
        for bar in track.bars:
            bars[bar.featureId] = (track, bar)
    rows: Dict[str, Dict[str, Any]] = {}
    for raw in state.get("tracks") or []:
        if not isinstance(raw, dict):
            continue
        feature = raw.get("feature") if isinstance(raw.get("feature"), dict) else None
        if not feature_is_open(feature):
            continue
        feature_id = str(feature.get("id") or "")
        scheduled = bars.get(feature_id)
        finish = scheduled[1].finishOn if scheduled is not None else ""
        rate = float(scheduled[0].capacity) if scheduled is not None else 0
        rows[feature_id] = _row(
            feature,
            "track",
            str(raw.get("id") or ""),
            str(raw.get("name") or ""),
            0,
            "",
            "",
            finish,
            rate,
        )
    for position, feature in enumerate(above):
        feature_id = str(feature.get("id") or "")
        if feature_id in rows:
            continue
        scheduled = bars.get(feature_id)
        track_id = ""
        track_name = ""
        finish = ""
        rate = 0
        if scheduled is not None:
            track_id = scheduled[0].id
            track_name = scheduled[0].name
            finish = scheduled[1].finishOn
            rate = float(scheduled[0].capacity)
        ahead = above[position - 1] if position else None
        rows[feature_id] = _row(
            feature,
            "backlog",
            track_id,
            track_name,
            position,
            "" if ahead is None else str(ahead.get("id") or ""),
            "" if ahead is None else str(ahead.get("name") or ""),
            finish,
            rate,
        )
    for position, feature in enumerate(below):
        feature_id = str(feature.get("id") or "")
        ahead = below[position - 1] if position else None
        rows[feature_id] = _row(
            feature,
            "below",
            "",
            "",
            position,
            "" if ahead is None else str(ahead.get("id") or ""),
            "" if ahead is None else str(ahead.get("name") or ""),
            "",
            0,
        )
    return rows


def _diff(
    conn: sqlite3.Connection,
    current: Dict[str, Dict[str, Any]],
    previous: Dict[str, sqlite3.Row],
    created_on: str,
    snapshot_id: int,
    prior_sequences: Dict[str, List[sqlite3.Row]],
) -> tuple[List[Dict[str, Any]], List[FinishedFeature]]:
    entries: List[Dict[str, Any]] = []
    finished: List[FinishedFeature] = []
    for feature_id, row in current.items():
        if row["placement"] not in TRACKED:
            continue
        prior = previous.get(feature_id)
        if prior is None or str(prior["placement"]) not in TRACKED:
            entries.append(_entry(row, "entered", created_on, note="Entered the queue."))
            continue
        _deprioritized(
            current, previous, row, prior_sequences.get(feature_id, []), entries, created_on,
        )
        remaining = int(row["remaining_units"])
        prior_remaining = int(prior["remaining_units"] or 0)
        if remaining > prior_remaining:
            added = remaining - prior_remaining
            rate = float(row["weekly_rate"])
            days = int(round(added / rate * 7)) if rate > 0 else 0
            entries.append(_entry(
                row,
                "units",
                created_on,
                note=f"Added {added} units.",
                units_added=added,
                days=days,
                rate=rate,
            ))
        _blockages(conn, row, created_on, snapshot_id, entries)
    for feature_id, prior in previous.items():
        if str(prior["placement"]) not in TRACKED:
            continue
        row = current.get(feature_id)
        if row is not None and row["placement"] in TRACKED:
            continue
        if row is not None and row["placement"] == "below":
            continue
        finished.append(FinishedFeature(
            featureId=feature_id,
            name=str(prior["name"]),
            color=str(prior["color"]),
        ))
    return entries, finished


def _deprioritized(current, previous, row, prior_sequences, entries, created_on) -> bool:
    """Log each feature this one is now behind, and keep that line.

    A line stays on later snapshots while that feature is still ahead, while
    it sits on a lane, and after it leaves the board. It drops when the
    feature is still on the board and is no longer ahead, including when it
    is moved below the sync line. Days stay with the original line once the
    feature is gone, and refresh from its estimate while it is still here.
    The date stays the day the line was first written.
    """
    feature_id = row["feature_id"]
    if feature_id not in previous or str(previous[feature_id]["placement"]) not in TRACKED:
        return False
    new_ahead = _ahead_ids(current, feature_id)
    old_ahead = _ahead_ids(previous, feature_id)
    head = _new_lane_feature(current, previous, row)
    if head is not None:
        new_ahead = set(new_ahead)
        new_ahead.add(head)
    kept = set()
    wrote = False
    for old in prior_sequences:
        ahead_id = str(old["ahead_feature_id"] or "")
        if ahead_id == "" or not _still_explains(current, ahead_id, new_ahead):
            continue
        source = current.get(ahead_id)
        if source is not None:
            note = f"Reprioritized behind {_label(source)}."
            name = str(source["name"] or "")
            days = _impact_days(source)
        else:
            note = str(old["note"] or "")
            name = str(old["ahead_name"] or "")
            days = None if old["days"] is None else int(old["days"])
        when = str(old["began_on"] or created_on)
        entries.append(_entry(
            row,
            "sequence",
            when,
            note=note,
            ahead_feature_id=ahead_id,
            ahead_name=name,
            days=days,
            began_on=when,
        ))
        kept.add(ahead_id)
        wrote = True
    for other_id in sorted(new_ahead - old_ahead):
        if other_id in kept:
            continue
        other = current.get(other_id)
        if other is None:
            continue
        entries.append(_entry(
            row,
            "sequence",
            created_on,
            note=f"Reprioritized behind {_label(other)}.",
            ahead_feature_id=other_id,
            ahead_name=str(other["name"] or ""),
            days=_impact_days(other),
            began_on=created_on,
        ))
        wrote = True
    return wrote

def _still_explains(current, ahead_id, new_ahead) -> bool:
    """Keep the line while the named feature still accounts for the delay.

    Gone from the board, still earlier in the backlog, or on a lane: keep
    it. Below the sync line, or further back in the backlog: drop it. A
    line the previous snapshot already dropped is not here to restore.
    """
    source = current.get(ahead_id)
    if source is None:
        return True
    if ahead_id in new_ahead:
        return True
    return str(source.get("placement") or "") == "track"

def _impact_days(row) -> int | None:
    """Days from the feature in front. Blank when that feature has no estimate."""
    manual = float(row.get("manual_est_weeks") or 0)
    remaining = int(row.get("remaining_units") or 0)
    rate = float(row.get("weekly_rate") or 0)
    if manual <= 0 and remaining <= 0:
        return None
    span = feature_duration_days(
        {"manualEstWeeks": manual, "units": remaining, "completedUnits": 0},
        rate,
    )
    if span is None:
        return None
    return int(round(span))

def _label(row) -> str:
    key = str(row["issue_key"] or "")
    name = str(row["name"] or "")
    if key == "":
        return name
    return f"{key}: {name}"

def _ahead_ids(index, feature_id) -> set:
    """Earlier items in the backlog the user arranged.

    The feature already sitting on a lane is not included. The scheduler
    deals backlog items onto lanes, and that deal changes when the backlog
    changes. A lane feature counts only when someone places it on the lane.
    """
    row = index[feature_id]
    if str(row["placement"] or "") != "backlog":
        return set()
    position = int(row["position"] or 0)
    ahead = set()
    for other_id, other in index.items():
        if other_id == feature_id:
            continue
        if str(other["placement"] or "") == "backlog" and int(other["position"] or 0) < position:
            ahead.add(other_id)
    return ahead

def _new_lane_feature(current, previous, row) -> str | None:
    """The feature newly placed on this item's lane, if that happened this snapshot."""
    if str(row["placement"] or "") != "backlog":
        return None
    track_id = str(row["track_id"] or "")
    if track_id == "":
        return None
    for other_id, other in current.items():
        if str(other["placement"] or "") != "track" or str(other["track_id"] or "") != track_id:
            continue
        prior = previous.get(other_id)
        if prior is not None and str(prior["placement"] or "") == "track" and str(prior["track_id"] or "") == track_id:
            return None
        return other_id
    return None

def _blockages(
    conn: sqlite3.Connection,
    row: Dict[str, Any],
    created_on: str,
    snapshot_id: int,
    entries: List[Dict[str, Any]],
) -> bool:
    wrote = False
    for span in row["blockages"]:
        blockage_id = str(span.get("id") or "")
        if blockage_id == "":
            continue
        began = str(span.get("beganOn") or "")
        ended = str(span.get("endedOn") or "")
        note = str(span.get("note") or "")
        existing = read_priority_blockage_entry(conn, blockage_id)
        if existing is None:
            entries.append(_entry(
                row,
                "blockage",
                created_on,
                note=note,
                blockage_id=blockage_id,
                began_on=began,
                ended_on=ended,
                days=_span_days(began, ended, created_on),
            ))
            wrote = True
            continue
        if str(existing["ended_on"] or "") == "" and ended != "":
            days = _span_days(str(existing["began_on"] or began), ended, created_on)
            entries.append(_entry(
                row,
                "blockage",
                created_on,
                note=str(existing["note"] or note),
                blockage_id=blockage_id,
                began_on=str(existing["began_on"] or began),
                ended_on=ended,
                days=days,
                update=True,
            ))
            wrote = True
    return wrote


def _span_days(began: str, ended: str, created_on: str) -> int:
    try:
        start = date.fromisoformat(began)
    except ValueError:
        return 0
    end_text = ended or created_on
    try:
        end = date.fromisoformat(end_text)
    except ValueError:
        return 0
    return (end - start).days


def _entry(row: Dict[str, Any], kind: str, created_on: str, **extra: Any) -> Dict[str, Any]:
    entry = {
        "feature_id": row["feature_id"],
        "name": row["name"],
        "color": row["color"],
        "kind": kind,
        "ahead_feature_id": "",
        "ahead_name": "",
        "units_added": 0,
        "blockage_id": "",
        "began_on": "",
        "ended_on": "",
        "note": "",
        "days": 0,
        "previous_rate": 0,
        "rate": float(row["weekly_rate"]),
        "created_on": created_on,
        "issue_key": row["issue_key"],
        "update": False,
    }
    entry.update(extra)
    return entry


def _log(conn: sqlite3.Connection, snapshot_id: int, saved_at: str, previous_saved: str) -> MaterialLog:
    stored = {
        str(row["feature_id"]): row
        for row in read_priority_snapshot_features(conn, snapshot_id)
    }
    grouped: Dict[str, List[MaterialLogEntry]] = {}
    meta: Dict[str, Dict[str, str]] = {}
    for row in read_priority_log_entries(conn, snapshot_id):
        feature_id = str(row["feature_id"])
        issue_key = ""
        if feature_id in stored:
            issue_key = str(stored[feature_id]["issue_key"] or "")
        meta[feature_id] = {
            "name": str(row["name"]),
            "color": str(row["color"]),
            "issueKey": issue_key,
        }
        grouped.setdefault(feature_id, []).append(MaterialLogEntry(
            kind=str(row["kind"]),
            featureId=feature_id,
            name=str(row["name"]),
            color=str(row["color"]),
            issueKey=issue_key,
            aheadFeatureId=str(row["ahead_feature_id"] or ""),
            aheadName=str(row["ahead_name"] or ""),
            unitsAdded=int(row["units_added"] or 0),
            blockageId=str(row["blockage_id"] or ""),
            createdOn=str(row["began_on"] or "") if str(row["kind"]) == "sequence" and str(row["began_on"] or "") else saved_at[:10],
            endedOn=str(row["ended_on"] or ""),
            note=str(row["note"] or ""),
            days=None if row["days"] is None else int(row["days"]),
            previousRate=float(row["previous_rate"] or 0),
            rate=float(row["rate"] or 0),
        ))
    features = []
    for feature_id in sorted(grouped):
        entries = sorted(
            grouped[feature_id],
            key=lambda item: KIND_ORDER.index(item.kind) if item.kind in KIND_ORDER else 99,
        )
        features.append(MaterialLogFeature(
            featureId=feature_id,
            name=meta[feature_id]["name"],
            color=meta[feature_id]["color"],
            issueKey=meta[feature_id]["issueKey"],
            entries=entries,
        ))
    finished = [
        FinishedFeature(featureId=str(row["feature_id"]), name=str(row["name"]), color=str(row["color"]))
        for row in read_priority_snapshot_finished(conn, snapshot_id)
    ]
    return MaterialLog(
        savedAt=saved_at,
        previousSavedAt=previous_saved,
        features=features,
        finished=finished,
    )


def _split_backlog(backlog: Any) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    above: List[Dict[str, Any]] = []
    below: List[Dict[str, Any]] = []
    seen = False
    items = backlog if isinstance(backlog, list) else []
    if not any(isinstance(item, dict) and str(item.get("kind") or "") == SYSTEM_DIVIDER_KIND for item in items):
        seen = False
    for item in items:
        if not isinstance(item, dict):
            continue
        if str(item.get("kind") or "") == SYSTEM_DIVIDER_KIND:
            seen = True
            continue
        if not feature_is_open(item):
            continue
        if seen:
            below.append(item)
        else:
            above.append(item)
    return above, below


def _row(
    feature: Dict[str, Any],
    placement: str,
    track_id: str,
    track_name: str,
    position: int,
    ahead_id: str,
    ahead_name: str,
    finish_on: str,
    weekly_rate: float,
) -> Dict[str, Any]:
    units = int(feature.get("units") or 0)
    completed = int(feature.get("completedUnits") or 0)
    return {
        "feature_id": str(feature.get("id") or ""),
        "issue_key": str(feature.get("issueKey") or ""),
        "name": str(feature.get("name") or ""),
        "color": str(feature.get("color") or ""),
        "placement": placement,
        "track_id": track_id,
        "track_name": track_name,
        "position": position,
        "ahead_feature_id": ahead_id,
        "ahead_name": ahead_name,
        "remaining_units": max(0, units - completed),
        "manual_est_weeks": float(feature.get("manualEstWeeks") or 0),
        "finish_on": finish_on or "",
        "weekly_rate": weekly_rate,
        "blockages": feature.get("blockages") if isinstance(feature.get("blockages"), list) else [],
    }
