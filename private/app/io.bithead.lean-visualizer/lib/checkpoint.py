"""The dates of a release, and the epics finished inside them."""

from datetime import date, timedelta
from typing import Any, Dict, List
from urllib.parse import urlencode

from fastapi import HTTPException

from ..model import ReleasedWorkItem
from .board import normalize_release_date
from .jira import extract_people
from .time import is_local_date_in_range, local_today_iso, parse_jira_datetime


def checkpoint_window(state: Dict[str, Any], release_id: str) -> tuple[Dict[str, Any], str, str]:
    """The release and the inclusive dates Finished Work would use for a year."""
    release = next((
        item for item in state.get("releases") or []
        if isinstance(item, dict) and str(item.get("id")) == release_id
    ), None)
    if release is None:
        raise HTTPException(status_code=409, detail="That release is not on the board.")
    release_date = normalize_release_date(release.get("date"))
    if release_date is None:
        raise HTTPException(status_code=409, detail="That release has no date.")
    if release_date > local_today_iso():
        raise HTTPException(status_code=409, detail="This release date has not arrived.")
    earlier = [
        normalize_release_date(item.get("date"))
        for item in state.get("releases") or []
        if isinstance(item, dict)
    ]
    previous = [item for item in earlier if item is not None and item < release_date]
    if previous:
        window_start = (date.fromisoformat(max(previous)) + timedelta(days=1)).isoformat()
    else:
        window_start = (date.fromisoformat(release_date) - timedelta(days=13)).isoformat()
    return release, window_start, release_date

def released_work_url(root: str, board_id: str, window_start: str, window_end: str) -> str:
    """The Finished Work query, bounded by this release instead of a year."""
    start_jira = date.fromisoformat(window_start).strftime("%Y/%m/%d")
    end_jira = date.fromisoformat(window_end).strftime("%Y/%m/%d")
    done_jql = (
        "issuetype = Epic "
        "AND statusCategory = Done "
        f'AND status CHANGED TO Done DURING ("{start_jira}", "{end_jira}") '
        "ORDER BY updated DESC"
    )
    board_query = urlencode({
        "fields": "summary,issuetype,status,assignee,updated",
        "jql": done_jql,
        "expand": "changelog",
    })
    return f"{root}/rest/agile/1.0/board/{board_id}/issue?{board_query}"

def released_work_items(
    issues: List[Dict[str, Any]],
    window_start: str,
    window_end: str,
) -> List[ReleasedWorkItem]:
    """Epics whose status changed to Done inside the window."""
    start = date.fromisoformat(window_start)
    end = date.fromisoformat(window_end)
    items: List[ReleasedWorkItem] = []
    for issue in issues:
        fields = issue.get("fields") if isinstance(issue.get("fields"), dict) else {}
        if not _is_epic(fields):
            continue
        if not _moved_to_done(issue, start, end):
            continue
        key = str(issue.get("key") or "").strip()
        if key == "":
            continue
        summary = str(fields.get("summary") or "").strip() or key
        people = extract_people(fields.get("assignee"))
        items.append(ReleasedWorkItem(
            issueKey=key,
            description=summary,
            operatorName=people[0] if len(people) > 0 else "Unassigned",
        ))
    return items

def _is_epic(fields: Dict[str, Any]) -> bool:
    kind = fields.get("issuetype")
    if isinstance(kind, dict):
        name = str(kind.get("name") or "")
    else:
        name = str(kind or "")
    return name.strip().lower() == "epic"

def _moved_to_done(issue: Dict[str, Any], start: date, end: date) -> bool:
    changelog = issue.get("changelog") if isinstance(issue.get("changelog"), dict) else {}
    histories = changelog.get("histories") if isinstance(changelog, dict) else []
    if not isinstance(histories, list):
        return False
    for history in histories:
        if not isinstance(history, dict):
            continue
        created = parse_jira_datetime(history.get("created"))
        if not is_local_date_in_range(created, start, end):
            continue
        changes = history.get("items")
        if not isinstance(changes, list):
            continue
        for change in changes:
            if not isinstance(change, dict):
                continue
            if str(change.get("field") or "").strip().lower() != "status":
                continue
            if str(change.get("toString") or "").strip().lower() == "done":
                return True
    return False
