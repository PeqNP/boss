#!/usr/bin/env python3
"""Internal and public release notes for one Jira fixVersion.

The notes are the text already written on the tickets. A bug, task, story,
or enhancement contributes its Release notes field, unchanged. A feature
request contributes one paragraph about what it is. A description that is
already one short paragraph is kept. A longer one is summarized by Rovo.

Screenshots are downloaded from Jira and uploaded onto the Confluence
page. The script creates the Live doc under Badge Release Notes, in
that year's notes folder.

    bin/release-notes 2.12.0
    bin/release-notes 2.12.0 --release-date "November 19, 2026"
"""

import argparse
import base64
import hashlib
import json
import re
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date
from html import escape, unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, urlencode

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = (
    ROOT
    / "private"
    / "app"
    / "io.bithead.lean-visualizer"
    / "config.json"
)
FR_PROJECT = "FR"
SD_PROJECT = "SD"
PILLAR_FIELD = "customfield_10316"
NOTES_FIELD = "customfield_10283"
FLAGS_FIELD = "customfield_10141"
FIELD_IDS = (PILLAR_FIELD, NOTES_FIELD, FLAGS_FIELD)
INTERNAL_FLAG = "Internal release notes"
PUBLIC_FLAG = "Public release notes"
PILLARS = (
    "Growth / Acquisition",
    "New Features / Retention",
    "Tech Debt / Stability",
    "Process Efficiency / Cost Savings"
)
UNCATEGORIZED = "Uncategorized"
ISSUE_TYPE_ORDER = ("Bug", "Task", "Story", "Enhancement")
SEARCH_FIELDS = (
    "summary",
    "description",
    "status",
    "issuetype",
    "parent",
    "project",
    "fixVersions",
    "attachment",
    PILLAR_FIELD,
    NOTES_FIELD,
    FLAGS_FIELD
)
NA_TEXT = ("", "na", "not applicable")
PARAGRAPH_LIMIT = 600
SUMMARY_CACHE = DEFAULT_CONFIG.with_name("release-note-summaries.json")
ROVO_AGENT_NAME = "ai_mate_agent"
SUMMARY_PROMPT = (
    "Summarize the feature request below in one paragraph. "
    "Say what it is about. Use at most four sentences. "
    "Do not add a heading, a list, or a title. "
    "Do not mention ticket keys. "
    "Do not add information that is not in the text.\n\n"
    "Feature request:\n"
)
SPACE_KEY = "SD"
BADGE_NOTES_PAGE = "3113087"
PROGRESS_WIDTH = 28
BLOCK_TAGS = {
    "p", "h1", "h2", "h3", "h4", "h5", "h6",
    "ul", "ol", "li", "table", "tr", "th", "td",
    "hr", "blockquote", "pre", "img", "div"
}
INLINE_TAGS = ("strong", "em", "code", "s", "u", "a", "span")
VOID_TAGS = ("img", "br", "hr", "meta", "link")


@dataclass(frozen=True)
class Issue:
    key: str
    summary: str
    project: str
    issue_type: str
    fix_versions: tuple = ()
    flags: tuple = ()
    pillars: tuple = ()
    parent_key: str | None = None
    done: bool = False
    description_html: str = ""
    description_blocks: tuple = ()
    notes_text: str = ""
    notes_blocks: tuple = ()


@dataclass(frozen=True)
class Notes:
    features: tuple
    children: dict
    appendix: tuple


def jql_quote(value):
    return value.replace("\\", "\\\\").replace('"', '\\"')


def norm_name(name):
    cleaned = (name or "").replace("\u202f", " ").replace("\u00a0", " ")
    return " ".join(cleaned.split())


def notes_omitted(text):
    folded = "".join(
        character
        for character in (text or "").lower()
        if character.isalnum() or character.isspace()
    )
    return " ".join(folded.split()) in NA_TEXT


def option_values(raw):
    if isinstance(raw, list):
        values = raw
    elif isinstance(raw, dict):
        values = [raw]
    else:
        return ()
    names = []
    for item in values:
        if isinstance(item, dict):
            text = str(item.get("value") or "").strip()
        else:
            text = str(item or "").strip()
        if text:
            names.append(text)
    return tuple(names)


def index_attachments(raw):
    items = []
    for attachment in raw or []:
        if not isinstance(attachment, dict):
            continue
        filename = attachment.get("filename") or ""
        attachment_id = str(attachment.get("id") or "")
        if filename and attachment_id:
            items.append({"id": attachment_id, "filename": filename})
    return tuple(items)


def find_attachment(alt, media_id, attachments):
    if media_id:
        for attachment in attachments:
            if attachment["id"] == str(media_id):
                return attachment
    wanted = norm_name(alt)
    for attachment in attachments:
        if norm_name(attachment["filename"]) == wanted and wanted != "":
            return attachment
    return None


def each_media(node):
    if not isinstance(node, dict):
        return
    if node.get("type") == "media":
        yield node
        return
    for child in node.get("content") or []:
        yield from each_media(child)


def plain_text(node):
    if not isinstance(node, dict):
        return ""
    if node.get("type") == "text":
        return node.get("text") or ""
    if node.get("type") == "hardBreak":
        return "\n"
    return "".join(
        plain_text(child) for child in node.get("content") or []
    )


def apply_mark(html, mark):
    kind = mark.get("type")
    if kind == "strong":
        return f"<strong>{html}</strong>"
    if kind == "em":
        return f"<em>{html}</em>"
    if kind == "code":
        return f"<code>{html}</code>"
    if kind == "strike":
        return f"<s>{html}</s>"
    if kind == "underline":
        return f"<u>{html}</u>"
    if kind == "link":
        href = (mark.get("attrs") or {}).get("href") or ""
        return f'<a href="{escape(href)}">{html}</a>'
    return html


def image_marker(alt, attachment_id, filename):
    return (
        '<img alt="'
        + escape(alt)
        + '" data-attachment-id="'
        + escape(str(attachment_id))
        + '" data-filename="'
        + escape(filename)
        + '">'
    )


def media_html(node, site, attachments):
    del site
    parts = []
    for media in each_media(node):
        attrs = media.get("attrs") or {}
        alt = attrs.get("alt") or "Screenshot"
        match = find_attachment(alt, attrs.get("id"), attachments)
        if match is None:
            parts.append("<p>" + escape(f"Screenshot: {alt}") + "</p>")
            continue
        parts.append(
            image_marker(alt, match["id"], match["filename"])
        )
    return "\n".join(parts)


def attachment_ids(html):
    return re.findall(r'data-attachment-id="([^"]+)"', html)


def inline_piece(node, site, attachments):
    kind = node.get("type")
    if kind == "text":
        html = escape(node.get("text") or "")
        for mark in node.get("marks") or []:
            html = apply_mark(html, mark)
        return html
    if kind == "hardBreak":
        return "<br>"
    if kind == "mention":
        return escape((node.get("attrs") or {}).get("text") or "")
    if kind == "emoji":
        attrs = node.get("attrs") or {}
        return escape(attrs.get("text") or attrs.get("shortName") or "")
    if kind == "inlineCard":
        url = (node.get("attrs") or {}).get("url") or ""
        if url == "":
            return ""
        return f'<a href="{escape(url)}">{escape(url)}</a>'
    if kind in ("media", "mediaSingle", "mediaGroup"):
        return media_html(node, site, attachments)
    return escape(plain_text(node))


def inline_html(node, site, attachments):
    parts = []
    for child in node.get("content") or []:
        if isinstance(child, dict):
            parts.append(inline_piece(child, site, attachments))
    return "".join(parts)


def adf_html(node, site, attachments):
    if not isinstance(node, dict):
        return ""
    parts = []
    for child in node.get("content") or []:
        if not isinstance(child, dict):
            continue
        rendered = block_html(child, site, attachments)
        if rendered:
            parts.append(rendered)
    return "\n".join(parts)


def block_html(node, site, attachments):
    kind = node.get("type")
    if kind == "paragraph":
        inner = inline_html(node, site, attachments)
        if inner == "":
            return ""
        return f"<p>{inner}</p>"
    if kind == "heading":
        level = int((node.get("attrs") or {}).get("level") or 1)
        tag = "h" + str(min(level + 2, 6))
        return (
            f"<{tag}>{inline_html(node, site, attachments)}</{tag}>"
        )
    if kind in ("bulletList", "orderedList"):
        return list_html(node, site, attachments)
    if kind in ("mediaSingle", "mediaGroup", "media"):
        return media_html(node, site, attachments)
    if kind == "codeBlock":
        return "<pre>" + escape(plain_text(node)) + "</pre>"
    if kind in ("blockquote", "panel"):
        inner = adf_html(node, site, attachments)
        if inner == "":
            return ""
        return f"<blockquote>{inner}</blockquote>"
    if kind == "rule":
        return "<hr>"
    if kind == "table":
        return table_html(node, site, attachments)
    return adf_html(node, site, attachments)


def list_html(node, site, attachments):
    tag = "ul" if node.get("type") == "bulletList" else "ol"
    items = []
    for item in node.get("content") or []:
        if not isinstance(item, dict):
            continue
        inner = adf_html(item, site, attachments)
        if inner == "":
            inner = inline_html(item, site, attachments)
        if inner:
            items.append(f"<li>{inner}</li>")
    if len(items) == 0:
        return ""
    return "<" + tag + ">\n" + "\n".join(items) + "\n</" + tag + ">"


def table_html(node, site, attachments):
    rows = []
    for row in node.get("content") or []:
        if not isinstance(row, dict):
            continue
        cells = []
        for cell in row.get("content") or []:
            if not isinstance(cell, dict):
                continue
            tag = "th" if cell.get("type") == "tableHeader" else "td"
            inner = adf_html(cell, site, attachments)
            cells.append(f"<{tag}>{inner}</{tag}>")
        if cells:
            rows.append("<tr>" + "".join(cells) + "</tr>")
    if len(rows) == 0:
        return ""
    return "<table>\n" + "\n".join(rows) + "\n</table>"


def notes_plain(node):
    if isinstance(node, str):
        return node.strip()
    if not isinstance(node, dict):
        return ""
    parts = []
    for child in node.get("content") or []:
        text = plain_text(child).strip()
        if text:
            parts.append(text)
    return "\n".join(parts)


def notes_blocks(node, site, attachments):
    if isinstance(node, str):
        text = node.strip()
        if text == "":
            return ()
        return (("bullet", escape(text)),)
    if not isinstance(node, dict):
        return ()
    blocks = []
    for child in node.get("content") or []:
        if not isinstance(child, dict):
            continue
        kind = child.get("type")
        if kind == "paragraph":
            inner = inline_html(child, site, attachments)
            if inner:
                blocks.append(("bullet", inner))
        elif kind == "bulletList":
            for item in child.get("content") or []:
                if not isinstance(item, dict):
                    continue
                inner = adf_html(item, site, attachments)
                if inner:
                    blocks.append(("bullet", inner))
        elif kind in ("mediaSingle", "mediaGroup", "media"):
            html = media_html(child, site, attachments)
            if html:
                blocks.append(("media", html))
        else:
            html = block_html(child, site, attachments)
            if html:
                blocks.append(("block", html))
    return tuple(blocks)


def description_blocks(value, site, attachments):
    if isinstance(value, str):
        text = value.strip()
        if text == "":
            return ()
        return (("paragraph", "<p>" + escape(text) + "</p>"),)
    if not isinstance(value, dict):
        return ()
    blocks = []
    for child in value.get("content") or []:
        if not isinstance(child, dict):
            continue
        kind = child.get("type")
        if kind == "paragraph":
            inner = inline_html(child, site, attachments)
            if inner:
                blocks.append(("paragraph", f"<p>{inner}</p>"))
        elif kind in ("mediaSingle", "mediaGroup", "media"):
            html = media_html(child, site, attachments)
            if html:
                blocks.append(("media", html))
        else:
            html = block_html(child, site, attachments)
            if html:
                blocks.append(("block", html))
    return tuple(blocks)


def is_label(html):
    text = re.sub(r"<[^>]+>", "", html).strip()
    if text == "" or len(text) > 80:
        return False
    return text[-1] not in ".!?"


def rich_html(value, site, attachments):
    if isinstance(value, dict):
        return adf_html(value, site, attachments)
    if isinstance(value, str) and value.strip() != "":
        return "<p>" + escape(value.strip()) + "</p>"
    return ""


def rich_notes(value, site, attachments):
    return notes_plain(value), notes_blocks(value, site, attachments)


def parse_issue(raw, site):
    fields = raw.get("fields") or {}
    key = raw.get("key") or ""
    project = (fields.get("project") or {}).get("key") or ""
    if project == "" and "-" in key:
        project = key.split("-", 1)[0]
    parent = fields.get("parent") or {}
    status = fields.get("status") or {}
    category = (status.get("statusCategory") or {}).get("key") or ""
    versions = []
    for item in fields.get("fixVersions") or []:
        if isinstance(item, dict) and item.get("name"):
            versions.append(item["name"])
    attachments = index_attachments(fields.get("attachment"))
    description = fields.get("description")
    notes_text, blocks = rich_notes(
        fields.get(NOTES_FIELD),
        site,
        attachments
    )
    return Issue(
        key=key,
        summary=str(fields.get("summary") or "").strip(),
        project=project,
        issue_type=(fields.get("issuetype") or {}).get("name") or "",
        fix_versions=tuple(versions),
        flags=option_values(fields.get(FLAGS_FIELD)),
        pillars=option_values(fields.get(PILLAR_FIELD)),
        parent_key=parent.get("key") or None,
        done=category == "done",
        description_html=rich_html(description, site, attachments),
        description_blocks=description_blocks(
            description,
            site,
            attachments
        ),
        notes_text=notes_text,
        notes_blocks=blocks
    )


def issue_order(issue):
    project, _, number = issue.key.partition("-")
    try:
        value = int(number)
    except ValueError:
        value = 0
    return (project, value, issue.key)


def type_rank(name):
    try:
        return ISSUE_TYPE_ORDER.index(name)
    except ValueError:
        return len(ISSUE_TYPE_ORDER)


def is_done_sd(issue):
    return issue.done and issue.project == SD_PROJECT


def is_feature(issue):
    return issue.project == FR_PROJECT and issue.issue_type == "Epic"


def has_note_flag(flags):
    return INTERNAL_FLAG in flags or PUBLIC_FLAG in flags


def assemble(issues, version):
    by_key = {}
    for issue in issues:
        by_key[issue.key] = issue
    features = {}
    for issue in by_key.values():
        if is_feature(issue) and version in issue.fix_versions:
            features[issue.key] = issue
    for issue in by_key.values():
        if not is_done_sd(issue):
            continue
        parent = by_key.get(issue.parent_key or "")
        if parent is not None and is_feature(parent):
            features[parent.key] = parent
    children = {key: [] for key in features}
    appendix = []
    for issue in by_key.values():
        if not is_done_sd(issue):
            continue
        parent = by_key.get(issue.parent_key or "")
        if parent is not None and parent.key in features:
            children[parent.key].append(issue)
            continue
        if issue.issue_type not in ISSUE_TYPE_ORDER:
            continue
        if not has_note_flag(issue.flags):
            continue
        appendix.append(issue)
    for key in children:
        children[key] = tuple(sorted(children[key], key=issue_order))
    appendix.sort(key=lambda issue: (type_rank(issue.issue_type),) + issue_order(issue))
    ordered = tuple(sorted(features.values(), key=issue_order))
    return Notes(ordered, children, tuple(appendix))


def visible_blocks(issue):
    if notes_omitted(issue.notes_text):
        return tuple(
            block for block in issue.notes_blocks if block[0] == "media"
        )
    return issue.notes_blocks


def pillar_headings(features):
    extra = set()
    for feature in features:
        for name in feature.pillars:
            if name and name not in PILLARS:
                extra.add(name)
    return PILLARS + tuple(sorted(extra)) + (UNCATEGORIZED,)


def feature_pillars(feature, sequence):
    named = [
        name for name in sequence
        if name != UNCATEGORIZED and name in feature.pillars
    ]
    if named:
        return named
    return [UNCATEGORIZED]


def reading_order(features):
    sequence = pillar_headings(features)
    buckets = {name: [] for name in sequence}
    for feature in features:
        for name in feature_pillars(feature, sequence):
            buckets[name].append(feature)
    for name in sequence:
        buckets[name].sort(key=issue_order)
    return sequence, buckets


def heading(level, inner):
    return f"<h{level}>{inner}</h{level}>"


def issue_link(key, site):
    url = site.rstrip("/") + "/browse/" + quote(key, safe="")
    return f'<a href="{escape(url)}">{escape(url)}</a>'


def listed(blocks):
    parts = []
    items = []

    def flush():
        if len(items) == 0:
            return
        body = "\n".join(f"<li>{item}</li>" for item in items)
        parts.append("<ul>\n" + body + "\n</ul>")
        items.clear()

    for kind, html in blocks:
        if kind == "bullet":
            items.append(html)
            continue
        flush()
        parts.append(html)
    flush()
    return "\n".join(parts)


def render_blocks(blocks, as_list):
    if as_list:
        return listed(blocks)
    parts = []
    for kind, html in blocks:
        if kind == "bullet":
            parts.append(f"<p>{html}</p>")
        else:
            parts.append(html)
    return "\n".join(parts)


def version_table(version, stage_date, release_date):
    rows = (
        ("Release Version", version),
        ("Stage Date", stage_date),
        ("Release Date", release_date)
    )
    body = []
    for label, value in rows:
        body.append(
            "<tr><th>"
            + escape(label)
            + "</th><td>"
            + escape(value)
            + "</td></tr>"
        )
    return "<table>\n" + "\n".join(body) + "\n</table>"


def child_table(children, site):
    if len(children) == 0:
        return ""
    rows = ["<tr><th>Completed child issues</th></tr>"]
    for child in children:
        rows.append(
            "<tr><td>" + issue_link(child.key, site) + "</td></tr>"
        )
    return "<table>\n" + "\n".join(rows) + "\n</table>"


def paragraph_text(html):
    text = re.sub(r"(?is)<(script|style)\b[^>]*>.*?</\1>", " ", html)
    text = re.sub(r"<[^>]+>", " ", text)
    return " ".join(unescape(text).split())


def description_parts(blocks):
    paragraphs = []
    other = []
    media = []
    for kind, html in blocks:
        if kind == "media":
            media.append(html)
        elif kind == "paragraph":
            paragraphs.append(html)
        else:
            other.append(html)
    return paragraphs, other, media


def description_prose(feature):
    """Real paragraphs from a description, skipping short labels."""
    if not feature.description_blocks:
        return []
    paragraphs, other, _media = description_parts(feature.description_blocks)
    prose = []
    for html in paragraphs:
        if is_label(html):
            continue
        text = paragraph_text(html)
        if text:
            prose.append((html, text))
    for html in other:
        text = paragraph_text(html)
        if text:
            prose.append((html, text))
    return prose


def summary_text(prose):
    """Text Rovo should replace, or empty when one short paragraph is enough."""
    if not prose:
        return ""
    source = "\n\n".join(item[1] for item in prose)
    if len(prose) > 1 or len(source) > PARAGRAPH_LIMIT:
        return source
    return ""


def feature_blurb(feature, summarize):
    """One paragraph about the feature request, then its screenshots."""
    if not feature.description_blocks:
        return feature.description_html
    prose = description_prose(feature)
    _paragraphs, _other, media = description_parts(feature.description_blocks)
    if not prose:
        return "\n".join(media)
    body = prose[0][0]
    source = summary_text(prose)
    if source and summarize is not None:
        summary = summarize(feature.key, source)
        if summary:
            body = "<p>" + escape(summary) + "</p>"
    parts = [body]
    parts.extend(media)
    return "\n".join(parts)


def feature_section(feature, children, version, site, summarize):
    prefix = ""
    if version not in feature.fix_versions:
        prefix = "<strong>WIP:</strong> "
    parts = [heading(2, prefix + issue_link(feature.key, site))]
    summary = feature_blurb(feature, summarize).strip()
    if summary != "":
        parts.append(summary)
    for child in children:
        if child.issue_type not in ISSUE_TYPE_ORDER:
            continue
        if not has_note_flag(child.flags):
            continue
        rendered = render_blocks(visible_blocks(child), True)
        if rendered:
            parts.append(rendered)
    table = child_table(children, site)
    if table:
        parts.append(table)
    return "\n".join(parts)


def appendix_section(issues, site):
    if len(issues) == 0:
        return ""
    parts = [heading(1, escape("Bug Fixes & Enhancements"))]
    for issue in issues:
        parts.append(heading(2, issue_link(issue.key, site)))
        rendered = render_blocks(visible_blocks(issue), False)
        if rendered:
            parts.append(rendered)
    return "\n".join(parts)


def page(title, body):
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        "<title>" + escape(title) + "</title>\n"
        "</head>\n"
        "<body>\n" + body + "\n</body>\n</html>\n"
    )


def internal_document(
    model,
    version,
    site,
    stage_date,
    release_date,
    summarize=None
):
    title = f"v{version} Internal Release Notes"
    parts = [
        heading(1, escape(title)),
        version_table(version, stage_date, release_date)
    ]
    sequence, buckets = reading_order(model.features)
    shown = [name for name in sequence if buckets[name]]
    for index, name in enumerate(shown):
        if index:
            parts.append("<hr>")
        parts.append(heading(1, escape(name)))
        for feature in buckets[name]:
            children = model.children.get(feature.key, ())
            parts.append(
                feature_section(
                    feature,
                    children,
                    version,
                    site,
                    summarize
                )
            )
    appendix = appendix_section(model.appendix, site)
    if appendix:
        parts.append(appendix)
    return page(title, "\n".join(parts))


def public_children(model, feature):
    found = []
    for child in model.children.get(feature.key, ()):
        if PUBLIC_FLAG not in child.flags:
            continue
        if child.issue_type not in ISSUE_TYPE_ORDER:
            continue
        if visible_blocks(child):
            found.append(child)
    return found


def public_features(model, version, summarize):
    sequence, buckets = reading_order(model.features)
    seen = set()
    chosen = []
    for name in sequence:
        for feature in buckets[name]:
            if feature.key in seen:
                continue
            seen.add(feature.key)
            children = public_children(model, feature)
            summary = ""
            if (
                PUBLIC_FLAG in feature.flags
                and version in feature.fix_versions
            ):
                summary = feature_blurb(feature, summarize)
            include_description = summary.strip() != ""
            if not children and not include_description:
                continue
            chosen.append((feature, children, summary))
    return chosen


def public_feature_section(feature, children, summary):
    title = feature.summary or feature.key
    parts = [heading(2, escape(title))]
    if summary.strip() != "":
        parts.append(summary)
    for child in children:
        rendered = render_blocks(visible_blocks(child), True)
        if rendered:
            parts.append(rendered)
    return "\n".join(parts)


def stability_section(issues):
    items = []
    for issue in issues:
        if PUBLIC_FLAG not in issue.flags:
            continue
        blocks = visible_blocks(issue)
        if len(blocks) == 0:
            continue
        text = [html for kind, html in blocks if kind == "bullet"]
        rest = [html for kind, html in blocks if kind != "bullet"]
        items.append(
            "<li>" + " ".join(text) + "".join(rest) + "</li>"
        )
    if len(items) == 0:
        return ""
    return (
        heading(1, escape("Stability & Reliability"))
        + "\n<ul>\n"
        + "\n".join(items)
        + "\n</ul>"
    )


def overview(version, release_date):
    sentence = (
        f"Badge v{version} will be released on {release_date.strip()}. "
        "Clients will automatically receive this update"
        " \u2013 no action is required."
    )
    return heading(1, "Overview") + "\n<p>" + escape(sentence) + "</p>"


def public_document(model, version, release_date, summarize=None):
    title = f"v{version} Public Release Notes"
    parts = [overview(version, release_date)]
    chosen = public_features(model, version, summarize)
    if chosen:
        parts.append(heading(1, escape("New & Improved")))
        for feature, children, summary in chosen:
            parts.append(
                public_feature_section(feature, children, summary)
            )
    stability = stability_section(model.appendix)
    if stability:
        parts.append(stability)
    return page(title, "\n".join(parts))


def clean_summary(text):
    """One paragraph, with a heading or a list marker taken off."""
    lines = []
    for line in text.replace("**", "").replace("__", "").splitlines():
        piece = line.strip()
        if piece.startswith("#"):
            piece = piece.lstrip("#").strip()
        if piece.startswith(("- ", "* ")):
            piece = piece[2:].strip()
        if piece:
            lines.append(piece)
    if len(lines) > 1 and lines[0].endswith(":"):
        lines = lines[1:]
    return " ".join(lines).strip()


def rovo_answer(raw):
    answer = ""
    for line in raw.splitlines():
        piece = line.strip()
        if piece.startswith("data:"):
            piece = piece[5:].strip()
        if piece == "":
            continue
        try:
            event = json.loads(piece)
        except json.JSONDecodeError:
            continue
        if event.get("type") != "FINAL_RESPONSE":
            continue
        message = (event.get("message") or {}).get("message") or {}
        content = message.get("content")
        if isinstance(content, str):
            answer = content
    return answer


def model_attachment_ids(model):
    found = []
    seen = set()
    issues = list(model.features) + list(model.appendix)
    for children in model.children.values():
        issues.extend(children)
    for issue in issues:
        parts = [issue.description_html]
        parts.extend(html for _, html in issue.description_blocks)
        parts.extend(html for _, html in issue.notes_blocks)
        for html in parts:
            for attachment_id in attachment_ids(html):
                if attachment_id in seen:
                    continue
                seen.add(attachment_id)
                found.append(attachment_id)
    return found


def progress_line(done, total, label="Downloading", width=PROGRESS_WIDTH):
    total = max(total, 1)
    done = min(max(done, 0), total)
    filled = width * done // total
    bar = "#" * filled + "-" * (width - filled)
    return f"{label} [{bar}] {done}/{total}"


progress_open = False


def end_progress_line():
    """Start a new line when a bar is sitting on the current one."""
    global progress_open
    if not progress_open:
        return
    print(file=sys.stderr)
    progress_open = False


def show_progress(done, total, label="Downloading"):
    global progress_open
    line = progress_line(done, total, label)
    if sys.stderr.isatty():
        print("\r" + line, end="", file=sys.stderr, flush=True)
        if done == total:
            print(file=sys.stderr, flush=True)
            progress_open = False
        else:
            progress_open = True
        return
    print(line, file=sys.stderr, flush=True)


def fetch_images(jira, ids):
    images = {}
    total = len(ids)
    if total == 0:
        return images
    show_progress(0, total)
    for index, attachment_id in enumerate(ids, start=1):
        found = jira.fetch_image(attachment_id)
        if found is None:
            end_progress_line()
            print(
                f"Could not download attachment {attachment_id}",
                file=sys.stderr
            )
        else:
            images[attachment_id] = found
        show_progress(index, total)
    return images


def summary_digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_summary_cache(path):
    """Saved summaries, ignoring anything that is not a paragraph."""
    if not path.is_file():
        return {}
    try:
        loaded = json.loads(path.read_text())
    except json.JSONDecodeError:
        return {}
    if not isinstance(loaded, dict):
        return {}
    return {
        key: value
        for key, value in loaded.items()
        if isinstance(value, str) and value.strip()
    }


def summary_jobs(model, version, audience, cache=None):
    """Descriptions this run will send to Rovo, one per unique text."""
    known = {} if cache is None else cache
    jobs = []
    seen = set()

    def consider(feature, public_only):
        if public_only and PUBLIC_FLAG not in feature.flags:
            return
        if public_only and version not in feature.fix_versions:
            return
        source = summary_text(description_prose(feature))
        if source == "":
            return
        digest = summary_digest(source)
        if digest in seen or digest in known:
            return
        seen.add(digest)
        jobs.append((feature.key, source))

    if audience in ("internal", "both"):
        for feature in model.features:
            consider(feature, False)
    if audience in ("public", "both"):
        for feature in model.features:
            consider(feature, True)
    return jobs


def make_summarizer(jira, cache_path, needed=True):
    """Rovo, reused when the same description was summarized before."""
    cache = load_summary_cache(cache_path)
    agent_id = ""
    if needed:
        try:
            agent_id = jira.rovo_agent()
        except OSError as exc:
            end_progress_line()
            print(f"Rovo is unavailable: {exc}", file=sys.stderr)
            agent_id = ""

    def summarize(key, text):
        digest = summary_digest(text)
        found = cache.get(digest)
        if found:
            return found
        if agent_id == "":
            return ""
        try:
            summary = jira.summarize(text, agent_id)
        except (OSError, json.JSONDecodeError, UnicodeError) as exc:
            end_progress_line()
            print(f"Could not summarize {key}: {exc}", file=sys.stderr)
            return ""
        if summary == "":
            end_progress_line()
            print(f"Rovo returned nothing for {key}", file=sys.stderr)
            return ""
        cache[digest] = summary
        cache_path.write_text(
            json.dumps(cache, indent=2) + "\n",
            encoding="utf-8"
        )
        return summary

    summarize.ready = agent_id != ""
    return summarize


def create_summaries(jira, cache_path, jobs):
    """Summarize each new description, then return the shared lookup."""
    if len(jobs) == 0:
        return make_summarizer(jira, cache_path, needed=False)
    total = len(jobs)
    show_progress(0, total, "Summarizing")
    summarize = make_summarizer(jira, cache_path, needed=True)
    if not summarize.ready:
        return summarize
    for index, (key, source) in enumerate(jobs, start=1):
        summarize(key, source)
        show_progress(index, total, "Summarizing")
    return summarize


class Jira:
    def __init__(self, site, email, api_key):
        self.site = str(site).rstrip("/")
        token = base64.b64encode(
            f"{email}:{api_key}".encode("utf-8")
        ).decode("ascii")
        self.headers = {
            "Authorization": "Basic " + token,
            "Accept": "application/json",
            "Content-Type": "application/json"
        }

    def request(self, method, path, body=None):
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            self.site + path,
            data=data,
            headers=self.headers,
            method=method
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            message = detail.strip().replace("\n", " ")[:300]
            raise SystemExit(
                f"Jira returned {exc.code} for {path}: {message}"
            ) from exc

    def check_fields(self):
        found = set()
        for field in self.request("GET", "/rest/api/3/field"):
            if isinstance(field, dict) and field.get("id"):
                found.add(field["id"])
        missing = [field_id for field_id in FIELD_IDS if field_id not in found]
        if missing:
            raise SystemExit("Jira is missing " + ", ".join(missing))

    def search(self, jql):
        issues = []
        token = None
        seen = set()
        while True:
            body = {
                "jql": jql,
                "maxResults": 100,
                "fields": list(SEARCH_FIELDS)
            }
            if token:
                body["nextPageToken"] = token
            payload = self.request(
                "POST",
                "/rest/api/3/search/jql",
                body
            )
            page = payload.get("issues") or []
            if not isinstance(page, list):
                page = []
            issues.extend(page)
            token = payload.get("nextPageToken")
            if payload.get("isLast") or not token or token in seen:
                break
            seen.add(token)
        return issues

    def gateway(self, method, path, body=None):
        headers = {
            "Authorization": self.headers["Authorization"],
            "Accept": "*/*",
            "X-Product": "jira",
            "X-Experience-Id": "ai-mate"
        }
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(
            self.site + path,
            data=data,
            headers=headers,
            method=method
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            raise OSError(f"Rovo returned {exc.code}") from exc

    def fetch_image(self, attachment_id):
        path = (
            "/rest/api/3/attachment/content/"
            + quote(str(attachment_id), safe="")
        )
        req = urllib.request.Request(
            self.site + path,
            headers={
                "Authorization": self.headers["Authorization"],
                "Accept": "*/*"
            }
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as response:
                mime = response.headers.get_content_type()
                data = response.read()
        except urllib.error.HTTPError:
            return None
        except urllib.error.URLError:
            return None
        if not mime.startswith("image/") or data == b"":
            return None
        return mime, data

    def rovo_agent(self):
        payload = json.loads(
            self.gateway(
                "GET",
                "/gateway/api/assist/rovo/v1/agents"
            ).decode("utf-8")
        )
        for item in payload.get("items") or []:
            if item.get("named_id") == ROVO_AGENT_NAME and item.get("id"):
                return item["id"]
        raise OSError("Rovo has no general agent")

    def summarize(self, text, agent_id):
        created = json.loads(
            self.gateway(
                "POST",
                "/gateway/api/assist/rovo/v1/chat/conversation",
                {}
            ).decode("utf-8")
        )
        conversation = created.get("id") or ""
        if conversation == "":
            raise OSError("Rovo did not open a conversation")
        try:
            raw = self.gateway(
                "POST",
                "/gateway/api/assist/rovo/v1/chat/conversation/"
                + quote(conversation, safe="")
                + "/message/stream",
                {
                    "content": SUMMARY_PROMPT + text,
                    "mimeType": "text/plain",
                    "agentId": agent_id
                }
            )
        finally:
            try:
                self.gateway(
                    "DELETE",
                    "/gateway/api/assist/rovo/v1/chat/conversation/"
                    + quote(conversation, safe="")
                )
            except OSError:
                pass
        return clean_summary(rovo_answer(raw.decode("utf-8", "replace")))


def chunks(items, size):
    batch = []
    for item in items:
        batch.append(item)
        if len(batch) == size:
            yield batch
            batch = []
    if batch:
        yield batch


def parent_keys(done, have):
    wanted = []
    seen = set(have)
    for raw in done:
        parent = (raw.get("fields") or {}).get("parent") or {}
        key = parent.get("key") or ""
        if not key.startswith(FR_PROJECT + "-") or key in seen:
            continue
        seen.add(key)
        wanted.append(key)
    return wanted


def fetch_parents(jira, keys):
    found = []
    for batch in chunks(keys, 40):
        joined = ", ".join(batch)
        found.extend(jira.search("key in (" + joined + ") ORDER BY key ASC"))
    got = {item.get("key") for item in found}
    missing = [key for key in keys if key not in got]
    if missing:
        raise SystemExit("Jira did not return " + ", ".join(missing))
    return found


def collect(jira, version):
    quoted = jql_quote(version)
    epics = jira.search(
        f'project = {FR_PROJECT} AND issuetype = Epic'
        f' AND fixVersion = "{quoted}" ORDER BY key ASC'
    )
    done = jira.search(
        f'project = {SD_PROJECT} AND fixVersion = "{quoted}"'
        f' AND statusCategory = Done ORDER BY key ASC'
    )
    keys = parent_keys(done, {item.get("key") for item in epics})
    parents = fetch_parents(jira, keys) if keys else []
    print(
        f"Feature requests in {version}: {len(epics)}",
        file=sys.stderr
    )
    print(f"Done work in {version}: {len(done)}", file=sys.stderr)
    print(
        f"Parent feature requests loaded: {len(parents)}",
        file=sys.stderr
    )
    return [
        parse_issue(item, jira.site)
        for item in epics + done + parents
        if isinstance(item, dict)
    ]


def load_config(path):
    if not path.is_file():
        raise SystemExit(f"Missing Jira config at {path}")
    try:
        config = json.loads(path.read_text())
    except json.JSONDecodeError as exc:
        raise SystemExit(f"Invalid Jira config at {path}: {exc}") from exc
    for key in ("jira_url", "account_email", "api_key"):
        if not config.get(key):
            raise SystemExit(f"Jira config at {path} is missing {key}")
    return config


class _HtmlTree(HTMLParser):
    """The tags the notes emit, kept in document order."""

    def __init__(self):
        super().__init__()
        self.root = {"tag": "root", "attrs": {}, "children": []}
        self.stack = [self.root]
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if self.skip:
            if tag in ("head", "script", "style"):
                self.skip += 1
            return
        if tag in ("head", "script", "style"):
            self.skip += 1
            return
        if tag in ("html", "body"):
            return
        node = {
            "tag": tag,
            "attrs": {
                key.lower(): value or ""
                for key, value in attrs
            },
            "children": []
        }
        self.stack[-1]["children"].append(node)
        if tag not in VOID_TAGS:
            self.stack.append(node)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in ("head", "script", "style"):
            self.skip = max(0, self.skip - 1)
            return
        if self.skip or tag in ("html", "body") or tag in VOID_TAGS:
            return
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index]["tag"] == tag:
                del self.stack[index:]
                return

    def handle_data(self, data):
        if self.skip or data == "":
            return
        self.stack[-1]["children"].append(data)


def with_marks(text, marks):
    node = {"type": "text", "text": text}
    if not marks:
        return node
    copied = []
    for mark in marks:
        item = {"type": mark["type"]}
        if mark.get("attrs"):
            item["attrs"] = dict(mark["attrs"])
        copied.append(item)
    node["marks"] = copied
    return node


def added_mark(tag, attrs, marks):
    kinds = {
        "strong": "strong",
        "em": "em",
        "code": "code",
        "s": "strike",
        "u": "underline"
    }
    if tag in kinds:
        return list(marks) + [{"type": kinds[tag]}]
    if tag == "a" and attrs.get("href"):
        return list(marks) + [{
            "type": "link",
            "attrs": {"href": attrs["href"]}
        }]
    return list(marks)


def smart_url(href):
    """An absolute web address Confluence can show as a smart link."""
    text = (href or "").strip()
    lowered = text.lower()
    if lowered.startswith("https://") or lowered.startswith("http://"):
        return text
    return ""


def link_holds_a_block(node):
    for child in node.get("children") or []:
        if isinstance(child, str):
            continue
        if child["tag"] in BLOCK_TAGS or child["tag"] == "img":
            return True
        if link_holds_a_block(child):
            return True
    return False


def smart_link(node, marks):
    """A card, when the link is not inside code and does not hold a picture."""
    if any(mark.get("type") == "code" for mark in marks):
        return ""
    if link_holds_a_block(node):
        return ""
    return smart_url((node.get("attrs") or {}).get("href"))


def mark_key(marks):
    key = []
    for mark in marks or []:
        href = (mark.get("attrs") or {}).get("href") or ""
        key.append((mark.get("type"), href))
    return tuple(key)


def merge_text(nodes):
    merged = []
    for node in nodes:
        if node.get("type") != "text" or node.get("text") == "":
            if node.get("type") != "text":
                merged.append(node)
            continue
        previous = merged[-1] if merged else None
        if (
            previous
            and previous.get("type") == "text"
            and mark_key(previous.get("marks")) == mark_key(node.get("marks"))
        ):
            combined = with_marks(
                previous["text"] + node["text"],
                node.get("marks")
            )
            merged[-1] = combined
            continue
        merged.append(node)
    return merged


def inline_nodes(children, marks):
    nodes = []
    for child in children:
        if isinstance(child, str):
            if child == "":
                continue
            nodes.append(with_marks(child, marks))
            continue
        tag = child["tag"]
        if tag == "br":
            nodes.append({"type": "hardBreak"})
            continue
        if tag == "a":
            url = smart_link(child, marks)
            if url:
                nodes.append({
                    "type": "inlineCard",
                    "attrs": {"url": url}
                })
                continue
        if tag in INLINE_TAGS:
            nodes.extend(
                inline_nodes(
                    child["children"],
                    added_mark(tag, child["attrs"], marks)
                )
            )
            continue
        nodes.extend(inline_nodes(child["children"], marks))
    return nodes


def clean_inline(nodes):
    merged = merge_text(nodes)
    visible = [
        node
        for node in merged
        if node.get("type") != "text" or node.get("text", "").strip() != ""
    ]
    if not visible:
        return []
    return merged


def text_paragraph(text):
    return {
        "type": "paragraph",
        "content": [{"type": "text", "text": text}]
    }


def empty_paragraph():
    return {
        "type": "paragraph",
        "content": [{"type": "text", "text": " "}]
    }


def node_text(node):
    parts = []
    for child in node.get("children") or []:
        if isinstance(child, str):
            parts.append(child)
        else:
            parts.append(node_text(child))
    return "".join(parts)


def convert_image(node):
    attrs = node["attrs"]
    alt = attrs.get("alt") or "Screenshot"
    attachment_id = attrs.get("data-attachment-id") or ""
    filename = attrs.get("data-filename") or alt
    if attachment_id == "":
        return [text_paragraph("Screenshot: " + alt)]
    return [{
        "type": "mediaSingle",
        "attrs": {"layout": "center"},
        "content": [{
            "type": "media",
            "attrs": {
                "type": "file",
                "id": attachment_id,
                "alt": alt,
                "attachmentId": attachment_id,
                "filename": filename
            }
        }]
    }]


def convert_list(node):
    kind = "bulletList" if node["tag"] == "ul" else "orderedList"
    items = []
    for child in node["children"]:
        if isinstance(child, str) or child["tag"] != "li":
            continue
        content = block_children(child["children"])
        if not content:
            content = [empty_paragraph()]
        items.append({"type": "listItem", "content": content})
    if not items:
        return []
    result = {"type": kind, "content": items}
    if kind == "orderedList":
        result["attrs"] = {"order": 1}
    return [result]


def convert_table(node):
    rows = []
    for child in node["children"]:
        if isinstance(child, str) or child["tag"] != "tr":
            continue
        cells = []
        for cell in child["children"]:
            if isinstance(cell, str) or cell["tag"] not in ("th", "td"):
                continue
            content = block_children(cell["children"])
            if not content:
                content = [empty_paragraph()]
            cell_type = (
                "tableHeader" if cell["tag"] == "th" else "tableCell"
            )
            cells.append({"type": cell_type, "content": content})
        if cells:
            rows.append({"type": "tableRow", "content": cells})
    if not rows:
        return []
    return [{
        "type": "table",
        "attrs": {
            "isNumberColumnEnabled": False,
            "layout": "default"
        },
        "content": rows
    }]


def convert_block(node):
    tag = node["tag"]
    if tag in ("div", "li", "tr", "th", "td"):
        return block_children(node["children"])
    if tag == "p":
        if any(
            not isinstance(child, str) and child["tag"] in BLOCK_TAGS
            for child in node["children"]
        ):
            return block_children(node["children"])
        content = clean_inline(inline_nodes(node["children"], ()))
        if not content:
            return []
        return [{"type": "paragraph", "content": content}]
    if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
        content = clean_inline(inline_nodes(node["children"], ()))
        if not content:
            return []
        return [{
            "type": "heading",
            "attrs": {"level": int(tag[1])},
            "content": content
        }]
    if tag in ("ul", "ol"):
        return convert_list(node)
    if tag == "table":
        return convert_table(node)
    if tag == "hr":
        return [{"type": "rule"}]
    if tag == "img":
        return convert_image(node)
    if tag == "pre":
        text = node_text(node)
        if text == "":
            return []
        return [{
            "type": "codeBlock",
            "content": [{"type": "text", "text": text}]
        }]
    if tag == "blockquote":
        content = block_children(node["children"])
        if not content:
            return []
        return [{"type": "blockquote", "content": content}]
    return block_children(node["children"])


def block_children(children):
    blocks = []
    pending = []

    def flush():
        if not pending:
            return
        content = clean_inline(inline_nodes(pending, ()))
        pending.clear()
        if content:
            blocks.append({"type": "paragraph", "content": content})

    for child in children:
        if isinstance(child, str):
            if child.strip() == "":
                continue
            pending.append(child)
            continue
        if child["tag"] in BLOCK_TAGS:
            flush()
            blocks.extend(convert_block(child))
            continue
        pending.append(child)
    flush()
    return blocks


def html_to_adf(html):
    """Atlas document for the notes HTML. Images keep their attachment id."""
    parser = _HtmlTree()
    parser.feed(html)
    parser.close()
    content = block_children(parser.root["children"])
    if not content:
        content = [text_paragraph("Release notes")]
    return {"type": "doc", "version": 1, "content": content}


def render_one_media(node, uploaded):
    media = (node.get("content") or [{}])[0]
    attrs = media.get("attrs") or {}
    attachment_id = str(attrs.get("attachmentId") or "")
    alt = attrs.get("alt") or "Screenshot"
    found = uploaded.get(attachment_id)
    if not found:
        return text_paragraph("Screenshot: " + alt)
    file_id, collection = found
    return {
        "type": "mediaSingle",
        "attrs": {"layout": "center"},
        "content": [{
            "type": "media",
            "attrs": {
                "type": "file",
                "id": file_id,
                "collection": collection,
                "alt": alt
            }
        }]
    }


def render_nodes(nodes, uploaded):
    rendered = []
    for node in nodes:
        if node.get("type") == "mediaSingle":
            rendered.append(render_one_media(node, uploaded))
            continue
        content = node.get("content")
        if content:
            copy = dict(node)
            copy["content"] = render_nodes(content, uploaded)
            rendered.append(copy)
            continue
        rendered.append(node)
    return rendered


def render_media(document, uploaded):
    """Swap attachment ids for the Confluence file that was just uploaded."""
    return {
        "type": "doc",
        "version": 1,
        "content": render_nodes(document.get("content") or [], uploaded)
    }


def media_attachments(document):
    found = []
    seen = set()

    def walk(nodes):
        for node in nodes:
            if node.get("type") == "mediaSingle":
                media = (node.get("content") or [{}])[0]
                attrs = media.get("attrs") or {}
                attachment_id = str(attrs.get("attachmentId") or "")
                if attachment_id == "" or attachment_id in seen:
                    continue
                seen.add(attachment_id)
                found.append((
                    attachment_id,
                    attrs.get("filename") or "screenshot"
                ))
                continue
            content = node.get("content")
            if content:
                walk(content)

    walk(document.get("content") or [])
    return found


def count_nodes(document, kind):
    total = 0

    def walk(nodes):
        nonlocal total
        for node in nodes:
            if node.get("type") == kind:
                total += 1
            content = node.get("content")
            if content and node.get("type") != "mediaSingle":
                walk(content)

    walk(document.get("content") or [])
    return total


def upload_name(attachment_id, filename):
    cleaned = norm_name(filename)
    cleaned = cleaned.replace("/", "-").replace("\\", "-")
    cleaned = cleaned.replace('"', "").replace(":", "-")
    if cleaned == "":
        cleaned = "screenshot"
    name = str(attachment_id) + "-" + cleaned
    if len(name) <= 240:
        return name
    return str(attachment_id) + "-" + cleaned[:200]


def multipart_body(filename, mime, data):
    boundary = "release-notes-" + hashlib.sha256(data).hexdigest()[:16]
    ascii_name = "".join(
        character
        if 32 <= ord(character) < 127 and character not in '"\\'
        else "_"
        for character in filename
    ) or "screenshot"
    encoded = quote(filename, safe="")
    parts = [
        f"--{boundary}\r\n".encode("ascii"),
        (
            'Content-Disposition: form-data; name="file"; '
            f'filename="{ascii_name}"; '
            f"filename*=UTF-8''{encoded}\r\n"
        ).encode("ascii"),
        f"Content-Type: {mime}\r\n\r\n".encode("ascii"),
        data,
        f"\r\n--{boundary}\r\n".encode("ascii"),
        (
            'Content-Disposition: form-data; name="minorEdit"\r\n\r\n'
            "true\r\n"
        ).encode("ascii"),
        f"--{boundary}--\r\n".encode("ascii")
    ]
    return boundary, b"".join(parts)


def file_ref(item, page_id):
    if not isinstance(item, dict):
        return None
    extensions = item.get("extensions") or {}
    file_id = str(extensions.get("fileId") or item.get("fileId") or "")
    collection = str(
        extensions.get("collectionName")
        or item.get("collection")
        or ""
    )
    if file_id == "":
        return None
    if collection == "":
        collection = "contentId-" + str(page_id)
    return file_id, collection


def attachment_ref(payload, page_id, filename=""):
    if not isinstance(payload, dict):
        return None
    if isinstance(payload.get("results"), list):
        items = payload["results"]
    else:
        items = [payload]
    if filename:
        matched = [
            item for item in items
            if isinstance(item, dict) and item.get("title") == filename
        ]
        if matched:
            items = matched
    for item in items:
        found = file_ref(item, page_id)
        if found:
            return found
    return None


def blank_document():
    return {
        "type": "doc",
        "version": 1,
        "content": [text_paragraph("Release notes")]
    }


def adf_body(document):
    return {
        "representation": "atlas_doc_format",
        "value": json.dumps(document, ensure_ascii=False)
    }


def page_version(page):
    version = page.get("version") or {}
    if isinstance(version, dict):
        return int(version.get("number") or 0)
    return int(version)


def page_title(version, audience):
    label = "Internal" if audience == "internal" else "Public"
    return f"v{version} {label} Release Notes"


def notes_year(release_date, today=None):
    match = re.search(r"\b(?:19|20)\d{2}\b", release_date or "")
    if match:
        return match.group(0)
    when = today or date.today()
    return str(when.year)


def page_url(site, page):
    links = page.get("_links") or {}
    webui = links.get("webui") or ""
    base = str(site).rstrip("/")
    if webui.startswith("http://") or webui.startswith("https://"):
        return webui
    if webui.startswith("/wiki/"):
        return base + webui
    if webui.startswith("/"):
        return base + "/wiki" + webui
    return (
        base
        + "/wiki/spaces/"
        + SPACE_KEY
        + "/pages/"
        + str(page.get("id") or "")
    )


class Confluence:
    def __init__(self, site, email, api_key, transport=None):
        self.site = str(site).rstrip("/")
        self.wiki = self.site + "/wiki"
        token = base64.b64encode(
            f"{email}:{api_key}".encode("utf-8")
        ).decode("ascii")
        self.authorization = "Basic " + token
        self.transport = transport

    def request(
        self,
        method,
        path,
        body=None,
        query=None,
        data=None,
        headers=None,
        fatal=True
    ):
        url = self.wiki + path
        if query:
            url += "?" + urlencode(query)
        payload = data
        req_headers = {
            "Authorization": self.authorization,
            "Accept": "application/json"
        }
        if body is not None:
            payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
            req_headers["Content-Type"] = "application/json"
        if headers:
            req_headers.update(headers)
        if self.transport is not None:
            status, raw = self.transport(method, url, req_headers, payload)
            return self._decoded(path, status, raw, fatal)
        req = urllib.request.Request(
            url,
            data=payload,
            headers=req_headers,
            method=method
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as response:
                raw = response.read()
                return self._decoded(path, response.status, raw, fatal)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")
            return self._fail(path, exc.code, detail, fatal, exc)
        except urllib.error.URLError as exc:
            return self._fail(path, 0, str(exc.reason), fatal, exc)

    def _decoded(self, path, status, raw, fatal):
        if status >= 400:
            if isinstance(raw, bytes):
                detail = raw.decode("utf-8", "replace")
            elif isinstance(raw, dict):
                detail = json.dumps(raw)
            else:
                detail = str(raw or "")
            return self._fail(path, status, detail, fatal, None)
        if raw in (b"", "", None):
            return {}
        if isinstance(raw, dict):
            return raw
        if isinstance(raw, bytes):
            text = raw.decode("utf-8")
        else:
            text = str(raw)
        if text.strip() == "":
            return {}
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            return self._fail(path, status, "response was not JSON", fatal, exc)

    def _fail(self, path, status, detail, fatal, cause):
        message = (
            f"Confluence returned {status} for {path}: "
            + " ".join(str(detail).split())[:300]
        )
        if fatal:
            raise SystemExit(message) from cause
        raise OSError(message) from cause

    def space_id(self):
        payload = self.request(
            "GET",
            "/api/v2/spaces",
            query={"keys": SPACE_KEY, "limit": "1"}
        )
        results = payload.get("results") or []
        if not results:
            raise SystemExit("Confluence has no " + SPACE_KEY + " space")
        return str(results[0]["id"])

    def find_folder(self, parent_id, title):
        cql = (
            f'space = "{SPACE_KEY}" AND type = folder '
            f'AND title = "{jql_quote(title)}"'
        )
        payload = self.request(
            "GET",
            "/rest/api/content/search",
            query={"cql": cql, "limit": "25"}
        )
        for item in payload.get("results") or []:
            if (item or {}).get("title") != title:
                continue
            folder = self.request(
                "GET",
                "/api/v2/folders/" + quote(str(item["id"]), safe="")
            )
            if str(folder.get("parentId") or "") == str(parent_id):
                return folder
        return None

    def notes_folder(self, space_id, year):
        title = f"{year} Notes"
        found = self.find_folder(BADGE_NOTES_PAGE, title)
        if found is not None:
            return str(found["id"])
        created = self.request(
            "POST",
            "/api/v2/folders",
            {
                "spaceId": str(space_id),
                "parentId": BADGE_NOTES_PAGE,
                "title": title
            }
        )
        return str(created["id"])

    def find_page(self, title):
        cql = (
            f'space = "{SPACE_KEY}" AND type = page '
            f'AND title = "{jql_quote(title)}"'
        )
        payload = self.request(
            "GET",
            "/rest/api/content/search",
            query={"cql": cql, "limit": "10"}
        )
        for item in payload.get("results") or []:
            if (item or {}).get("title") != title:
                continue
            if (item or {}).get("status") not in (None, "current"):
                continue
            return self.get_page(str(item["id"]))
        return None

    def get_page(self, page_id):
        return self.request(
            "GET",
            "/api/v2/pages/" + quote(str(page_id), safe="")
        )

    def create_page(self, space_id, parent_id, title):
        return self.request(
            "POST",
            "/api/v2/pages",
            {
                "spaceId": str(space_id),
                "parentId": str(parent_id),
                "status": "current",
                "title": title,
                "subtype": "live",
                "body": adf_body(blank_document())
            }
        )

    def update_page(
        self,
        page_id,
        space_id,
        parent_id,
        title,
        version,
        document
    ):
        return self.request(
            "PUT",
            "/api/v2/pages/" + quote(str(page_id), safe=""),
            {
                "id": str(page_id),
                "status": "current",
                "title": title,
                "spaceId": str(space_id),
                "parentId": str(parent_id),
                "body": adf_body(document),
                "version": {"number": version, "minorEdit": True}
            }
        )

    def upload_attachment(self, page_id, filename, mime, data):
        boundary, payload = multipart_body(filename, mime, data)
        path = (
            "/rest/api/content/"
            + quote(str(page_id), safe="")
            + "/child/attachment"
        )
        headers = {
            "X-Atlassian-Token": "no-check",
            "Content-Type": "multipart/form-data; boundary=" + boundary
        }
        result = self.request(
            "PUT",
            path,
            data=payload,
            query={"status": "current"},
            headers=headers,
            fatal=False
        )
        found = attachment_ref(result, page_id, filename)
        if found:
            return found
        listed = self.request(
            "GET",
            "/api/v2/pages/"
            + quote(str(page_id), safe="")
            + "/attachments",
            query={"limit": "250"},
            fatal=False
        )
        found = attachment_ref(listed, page_id, filename)
        if found:
            return found
        raise OSError("Confluence did not return a file id")


def publish(confluence, version, audience, html, images, release_date):
    """Create or update the Live doc and upload its screenshots."""
    title = page_title(version, audience)
    space_id = confluence.space_id()
    parent_id = confluence.notes_folder(
        space_id,
        notes_year(release_date)
    )
    document = html_to_adf(html)
    existing = confluence.find_page(title)
    if existing is None:
        created = confluence.create_page(space_id, parent_id, title)
        page_id = str(created["id"])
    else:
        page_id = str(existing["id"])
    uploaded = {}
    for attachment_id, filename in media_attachments(document):
        found = images.get(attachment_id)
        if found is None:
            print(
                f"Could not upload attachment {attachment_id}",
                file=sys.stderr
            )
            continue
        mime, data = found
        try:
            uploaded[attachment_id] = confluence.upload_attachment(
                page_id,
                upload_name(attachment_id, filename),
                mime,
                data
            )
        except OSError as exc:
            print(
                f"Could not upload attachment {attachment_id}: {exc}",
                file=sys.stderr
            )
    # Read the version after the upload. The body write sends the next one.
    current = confluence.get_page(page_id)
    final = render_media(document, uploaded)
    updated = confluence.update_page(
        page_id,
        str(current.get("spaceId") or space_id),
        str(current.get("parentId") or parent_id),
        title,
        page_version(current) + 1,
        final
    )
    if not (updated.get("_links") or {}).get("webui"):
        updated = confluence.get_page(page_id)
    return updated, count_nodes(final, "mediaSingle")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=(
            "Publish internal and public release notes for one "
            "fixVersion to Confluence."
        )
    )
    parser.add_argument(
        "version",
        help="fixVersion, for example 2.12.0"
    )
    parser.add_argument(
        "--release-date",
        default="",
        help="Release date, written as given. The public overview uses it."
    )
    parser.add_argument(
        "--stage-date",
        default="",
        help="Stage date, written as given. The internal table uses it."
    )
    parser.add_argument(
        "--audience",
        choices=("internal", "public", "both"),
        default="both"
    )
    parser.add_argument(
        "--config",
        default=str(DEFAULT_CONFIG),
        help="Path to the Jira config.json."
    )
    args = parser.parse_args(argv)
    version = args.version.strip()
    if version == "" or any(character in version for character in "\n\r\""):
        raise SystemExit("Pass a fixVersion, for example 2.12.0")
    config = load_config(Path(args.config))
    jira = Jira(
        config["jira_url"],
        config["account_email"],
        config["api_key"]
    )
    jira.check_fields()
    model = assemble(collect(jira, version), version)
    wip = sum(
        1
        for feature in model.features
        if version not in feature.fix_versions
    )
    print(
        f"{len(model.features)} feature requests, "
        f"{wip} in progress, "
        f"{len(model.appendix)} appendix issues",
        file=sys.stderr
    )
    stage_date = args.stage_date.strip()
    release_date = args.release_date.strip()
    images = fetch_images(jira, model_attachment_ids(model))
    jobs = summary_jobs(
        model,
        version,
        args.audience,
        load_summary_cache(SUMMARY_CACHE)
    )
    summarize = create_summaries(jira, SUMMARY_CACHE, jobs)
    confluence = Confluence(
        config["jira_url"],
        config["account_email"],
        config["api_key"]
    )
    documents = []
    if args.audience in ("internal", "both"):
        documents.append((
            "internal",
            internal_document(
                model,
                version,
                jira.site,
                stage_date,
                release_date,
                summarize
            )
        ))
    if args.audience in ("public", "both"):
        documents.append((
            "public",
            public_document(
                model,
                version,
                release_date,
                summarize
            )
        ))
    for audience, html in documents:
        page, screenshots = publish(
            confluence,
            version,
            audience,
            html,
            images,
            release_date
        )
        print(
            page_title(version, audience)
            + ": "
            + page_url(jira.site, page)
            + f" ({screenshots} screenshots)",
            file=sys.stderr
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
