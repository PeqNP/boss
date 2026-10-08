"""The dates of a release, and the epics whose fix version is that release."""

from datetime import date, timedelta
from typing import Any, Dict, List
from urllib.parse import urlencode

from fastapi import HTTPException

from ..model import ReleasedWorkItem
from .board import normalize_release_date
from .jira import extract_people
from .time import local_today_iso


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

def released_work_url(root: str, board_id: str, version: str) -> str:
    """Epics in Done whose fix version is this release."""
    done_jql = (
        "issuetype = Epic "
        "AND status = Done "
        f'AND fixVersion = "{_jql_quote(version)}" '
        "ORDER BY updated DESC"
    )
    board_query = urlencode({
        "fields": "summary,issuetype,status,assignee,fixVersions,updated",
        "jql": done_jql,
    })
    return f"{root}/rest/agile/1.0/board/{board_id}/issue?{board_query}"

def released_work_items(
    issues: List[Dict[str, Any]],
    version: str,
) -> List[ReleasedWorkItem]:
    """Epics in Done that name this release in fix version."""
    items: List[ReleasedWorkItem] = []
    for issue in issues:
        fields = issue.get("fields") if isinstance(issue.get("fields"), dict) else {}
        if not _is_epic(fields):
            continue
        if not _is_done(fields):
            continue
        if version not in _fix_version_names(fields):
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

def _jql_quote(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')

def _is_done(fields: Dict[str, Any]) -> bool:
    status = fields.get("status")
    if isinstance(status, dict):
        name = str(status.get("name") or "")
    else:
        name = str(status or "")
    return name.strip().lower() == "done"

def _fix_version_names(fields: Dict[str, Any]) -> List[str]:
    raw = fields.get("fixVersions")
    if not isinstance(raw, list):
        return []
    names: List[str] = []
    for item in raw:
        if isinstance(item, dict):
            name = str(item.get("name") or "").strip()
        else:
            name = str(item or "").strip()
        if name != "":
            names.append(name)
    return names
