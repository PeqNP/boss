import importlib.util
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
spec = importlib.util.spec_from_file_location(
    "release_notes",
    os.path.join(ROOT, "bin", "release_notes.py")
)
release_notes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release_notes)

SITE = "https://jira.example"
VERSION = "2.12.0"


def ticket(**kwargs):
    values = dict(
        key="SD-1",
        summary="Summary",
        project="SD",
        issue_type="Task",
        fix_versions=(VERSION,),
        flags=("Internal release notes",),
        pillars=(),
        parent_key=None,
        done=True,
        description_html="",
        notes_text="Did the thing.",
        notes_blocks=(("bullet", "Did the thing."),)
    )
    values.update(kwargs)
    return release_notes.Issue(**values)


def feature(key, pillar=None, versions=(VERSION,), **kwargs):
    pillars = () if pillar is None else pillar
    if isinstance(pillar, str):
        pillars = (pillar,)
    values = dict(
        key=key,
        summary=kwargs.pop("summary", key),
        project="FR",
        issue_type="Epic",
        fix_versions=versions,
        flags=(),
        pillars=pillars,
        done=False,
        description_html=kwargs.pop("description_html", "<p>Feature text.</p>"),
        notes_text="",
        notes_blocks=()
    )
    values.update(kwargs)
    return release_notes.Issue(**values)


def internal(issues, stage_date="", release_date="", summarize=None):
    model = release_notes.assemble(issues, VERSION)
    return release_notes.internal_document(
        model,
        VERSION,
        SITE,
        stage_date,
        release_date,
        summarize
    )


def public(issues, release_date="", summarize=None):
    model = release_notes.assemble(issues, VERSION)
    return release_notes.public_document(
        model,
        VERSION,
        release_date,
        summarize
    )


def test_feature_requests_follow_the_pillar_order():
    # describe: three pillars, one feature request in two of them
    html = internal([
        feature("FR-20", "New Features / Retention"),
        feature("FR-10", "Growth / Acquisition"),
        feature("FR-30"),
        feature("FR-40", ("Growth / Acquisition", "New Features / Retention"))
    ])

    growth = html.index("Growth / Acquisition")
    features = html.index("New Features / Retention")
    other = html.index("Uncategorized")
    assert growth < features < other, "it: uses the pillar order"
    assert html.count("<hr>") == 2, "it: rules off each pillar"
    assert html.count('href="https://jira.example/browse/FR-40"') == 2, "it: repeats a feature request that has two pillars"
    assert ">Release Version</th><td>2.12.0</td>" in html, "it: names the version"
    assert ">Stage Date</th><td></td>" in html, "it: leaves the stage date empty"
    assert ">Release Date</th><td>November 19, 2026</td>" in internal(
        [feature("FR-10", "Growth / Acquisition")],
        release_date="November 19, 2026"
    ), "it: writes a release date that was given"


def test_an_open_feature_request_is_work_in_progress():
    # describe: finished work whose feature request is still open
    html = internal([
        feature("FR-5", "Tech Debt / Stability", versions=()),
        feature("FR-6", "Tech Debt / Stability"),
        ticket(
            key="SD-1",
            parent_key="FR-5",
            notes_text="Closed the bucket.",
            notes_blocks=(("bullet", "Closed the bucket."),)
        )
    ])

    assert html.count("<strong>WIP:</strong>") == 1, "it: marks only the open feature request"
    assert html.index("<strong>WIP:</strong>") < html.index("/browse/FR-5"), "it: marks that feature request"
    assert "Closed the bucket." in html, "it: includes the finished work"


def test_the_child_table_keeps_work_the_bullets_omit():
    # describe: one flagged task and one task with no documentation flag
    html = internal([
        feature("FR-1", "Process Efficiency / Cost Savings"),
        ticket(
            key="SD-2",
            parent_key="FR-1",
            notes_text="Shipped the dialog.",
            notes_blocks=(("bullet", "Shipped the dialog."),)
        ),
        ticket(
            key="SD-1",
            issue_type="Bug",
            parent_key="FR-1",
            flags=(),
            notes_text="Secret internal note.",
            notes_blocks=(("bullet", "Secret internal note."),)
        )
    ])

    table = html.split("Completed child issues", 1)[1]
    assert table.index("/browse/SD-1") < table.index("/browse/SD-2"), "it: orders the table by key"
    assert "Shipped the dialog." in html, "it: uses the flagged release notes"
    assert "Secret internal note." not in html, "it: leaves an unflagged note out of the bullets"


def test_not_applicable_keeps_a_screenshot_and_drops_the_words():
    # describe: release notes that say N/A and carry a screenshot
    shot = '<p><a href="https://jira.example/secure/attachment/9/shot.png">Screenshot: shot.png (shot.png)</a></p>'
    html = internal([
        feature("FR-1", "Growth / Acquisition"),
        ticket(
            key="SD-1",
            parent_key="FR-1",
            notes_text="N/A",
            notes_blocks=(("bullet", "N/A"), ("media", shot))
        ),
        ticket(
            key="SD-2",
            parent_key="FR-1",
            notes_text="Customers can leave N/A blank.",
            notes_blocks=(("bullet", "Customers can leave N/A blank."),)
        )
    ])

    assert "Customers can leave N/A blank." in html, "it: keeps a sentence that mentions N/A"
    assert ">N/A</" not in html, "it: drops a release note that is only N/A"
    assert "/secure/attachment/9/shot.png" in html, "it: keeps the screenshot"


def test_appendix_is_flagged_work_without_a_feature_request():
    # describe: bugs and a task with no feature request, plus one that has one
    html = internal([
        feature("FR-1", "Growth / Acquisition"),
        ticket(
            key="SD-5",
            parent_key="FR-1",
            notes_text="Belongs above.",
            notes_blocks=(("bullet", "Belongs above."),)
        ),
        ticket(
            key="SD-20",
            issue_type="Bug",
            notes_text="Later bug.",
            notes_blocks=(("bullet", "Later bug."),)
        ),
        ticket(
            key="SD-9",
            notes_text="Task fix.",
            notes_blocks=(("bullet", "Task fix."),)
        ),
        ticket(
            key="SD-8",
            issue_type="Bug",
            notes_text="Earlier bug.",
            notes_blocks=(("bullet", "Earlier bug."),)
        ),
        ticket(
            key="SD-3",
            flags=(),
            notes_text="No flag.",
            notes_blocks=(("bullet", "No flag."),)
        ),
        ticket(
            key="SD-11",
            done=False,
            notes_text="Unfinished.",
            notes_blocks=(("bullet", "Unfinished."),)
        )
    ])

    before, appendix = html.split(
        "Bug Fixes",
        1
    )
    assert appendix.index("/browse/SD-8") < appendix.index("/browse/SD-20"), "it: orders bugs by key"
    assert appendix.index("/browse/SD-20") < appendix.index("/browse/SD-9"), "it: lists bugs before tasks"
    assert "Belongs above." in before, "it: leaves feature-request work out of the appendix"
    assert "No flag." not in html, "it: skips a ticket with no documentation flag"
    assert "Unfinished." not in html, "it: skips work that is not done"


def test_public_notes_include_only_the_public_flag():
    # describe: a feature request with one public task and one internal task
    html = public(
        [
        feature(
            "FR-7",
            "Growth / Acquisition",
            versions=(),
            summary="Reader groups"
        ),
        ticket(
            key="SD-1",
            parent_key="FR-7",
            flags=("Public release notes", "Internal release notes"),
            notes_text="Groups are client wide.",
            notes_blocks=(("bullet", "Groups are client wide."),)
        ),
        ticket(
            key="SD-2",
            parent_key="FR-7",
            notes_text="Internal groundwork.",
            notes_blocks=(("bullet", "Internal groundwork."),)
        ),
        feature(
            "FR-8",
            summary="Print jobs",
            flags=("Public release notes",),
            description_html="<p>Print jobs show their stage.</p>"
        ),
        feature("FR-9", "Tech Debt / Stability", summary="Hidden feature"),
        ticket(
            key="SD-12",
            parent_key="FR-9",
            notes_text="Internal only feature.",
            notes_blocks=(("bullet", "Internal only feature."),)
        ),
        ticket(
            key="SD-4",
            issue_type="Bug",
            flags=("Public release notes",),
            notes_text="Fixed scaling.",
            notes_blocks=(("bullet", "Fixed scaling."),)
        ),
        ticket(
            key="SD-6",
            notes_text="Fixed the 414.",
            notes_blocks=(("bullet", "Fixed the 414."),)
        )
        ],
        release_date="November 19, 2026"
    )

    assert "Reader groups" in html, "it: titles the feature request"
    assert "Groups are client wide." in html, "it: uses the public release notes"
    assert "Print jobs show their stage." in html, "it: uses a public feature request's description"
    stability = html.split(
        "Stability",
        1
    )[1]
    assert "Fixed scaling." in stability, "it: lists a public bug on its own"
    assert "Internal groundwork." not in html, "it: leaves internal release notes out"
    assert "Fixed the 414." not in html, "it: leaves an internal bug out"
    assert "Hidden feature" not in html, "it: leaves a feature request with no public work out"
    assert "WIP" not in html, "it: does not mark work in progress"
    assert "Badge v2.12.0 will be released on November 19, 2026." in html, "it: names the release date"
    assert "New &amp; Improved" in html, "it: groups feature requests together"


def test_child_notes_keep_the_opening_paragraph():
    # describe: a long feature request with finished release notes
    epic = feature(
        "FR-1",
        "Growth / Acquisition",
        description_html="<p>Problem</p>\n<p>Readers keep their configuration.</p>\n<p>Second.</p>",
        description_blocks=(
            ("paragraph", "<p>Problem</p>"),
            ("paragraph", "<p>Readers keep their configuration.</p>"),
            ("media", "<p>Screenshot: plan.png (plan.png)</p>"),
            ("paragraph", "<p>Second.</p>")
        )
    )
    html = internal([
        epic,
        ticket(
            key="SD-1",
            parent_key="FR-1",
            notes_text="Shipped.",
            notes_blocks=(("bullet", "Shipped."),)
        )
    ])

    assert "Readers keep their configuration." in html, "it: keeps the opening paragraph"
    assert "Problem" not in html, "it: skips a short label in front of that paragraph"
    assert "plan.png" in html, "it: keeps a screenshot from later in the description"
    assert "Shipped." in html, "it: keeps the child release notes"
    assert "Second." not in html, "it: leaves the rest of the specification out"
    assert "Second." not in internal([epic]), "it: stays within one paragraph"


def test_a_long_description_is_one_paragraph():
    # describe: Rovo replaces every paragraph but the screenshots stay
    seen = {}

    def summarize(key, text):
        seen["key"] = key
        seen["text"] = text
        return "Readers keep their configuration."

    epic = feature(
        "FR-1",
        "Growth / Acquisition",
        description_blocks=(
            ("paragraph", "<p>Problem</p>"),
            ("paragraph", "<p>Readers keep their configuration.</p>"),
            ("media", "<p>plan.png</p>"),
            ("paragraph", "<p>Second.</p>")
        )
    )
    html = internal([epic], summarize=summarize)

    assert seen["key"] == "FR-1", "it: names the feature request"
    assert "Second." in seen["text"], "it: sends the rest of the description"
    assert "Problem" not in seen["text"], "it: does not send a short label"
    assert "<p>Readers keep their configuration.</p>" in html, "it: uses the summary"
    assert "Second." not in html, "it: does not print the longer description"
    assert "plan.png" in html, "it: keeps the screenshot"


def test_a_screenshot_links_to_the_attachment_id():
    # describe: release notes whose image name uses a narrow space
    filename = "Screenshot 2026-11-05 at 8.22.11\u202fAM.png"
    raw = {
        "key": "SD-1",
        "fields": {
            "summary": "Groups",
            "issuetype": {"name": "Task"},
            "project": {"key": "SD"},
            "status": {"statusCategory": {"key": "done"}},
            "fixVersions": [{"name": VERSION}],
            "parent": {"key": "FR-1"},
            release_notes.FLAGS_FIELD: [{"value": "Public release notes"}],
            release_notes.NOTES_FIELD: {
                "type": "doc",
                "content": [
                    {
                        "type": "paragraph",
                        "content": [{"type": "text", "text": "Groups are client wide.", "marks": [{"type": "strong"}]}]
                    },
                    {
                        "type": "mediaSingle",
                        "content": [{
                            "type": "media",
                            "attrs": {
                                "id": "dd55430f-92ff-4511-a015-8d4d649e49f9",
                                "alt": filename
                            }
                        }]
                    }
                ]
            },
            "attachment": [{"id": "36551", "filename": filename}]
        }
    }
    issue = release_notes.parse_issue(raw, SITE)
    html = internal([
        feature("FR-1", "Growth / Acquisition", description_html=""),
        issue
    ])

    assert "<strong>Groups are client wide.</strong>" in html, "it: keeps the release notes markup"
    assert 'data-attachment-id="36551"' in html, "it: marks the image by attachment id"
    assert "/secure/attachment/" not in html, "it: does not link the image"
    assert "dd55430f-92ff-4511-a015-8d4d649e49f9" not in html, "it: does not use the editor media id"
    assert "data:image/" not in html, "it: does not embed the bytes in the html"

    document = release_notes.html_to_adf(html)
    media = [
        node for node in document["content"]
        if node["type"] == "mediaSingle"
    ]

    assert len(media) == 1, "it: keeps the screenshot"
    attrs = media[0]["content"][0]["attrs"]
    assert attrs["attachmentId"] == "36551", "it: keeps the attachment id"
    assert attrs["filename"].endswith("AM.png"), "it: keeps the file name"

    ready = release_notes.render_media(
        document,
        {"36551": ("file-1", "contentId-55")}
    )
    shown = [
        node for node in ready["content"]
        if node["type"] == "mediaSingle"
    ][0]["content"][0]["attrs"]

    assert shown["id"] == "file-1", "it: points at the uploaded file"
    assert shown["collection"] == "contentId-55", "it: names the page collection"
    assert "attachmentId" not in shown, "it: drops the jira attachment id"
    assert "data:image/" not in release_notes.json.dumps(ready), "it: does not send the bytes"

    missing = release_notes.render_media(document, {})
    texts = [
        node["content"][0]["text"]
        for node in missing["content"]
        if node["type"] == "paragraph" and node.get("content")
    ]

    assert any(text.startswith("Screenshot:") for text in texts), "it: names a screenshot that was not uploaded"
    assert not any(node["type"] == "mediaSingle" for node in missing["content"]), "it: leaves the picture out when the upload is missing"


def test_notes_become_a_confluence_document():
    # describe: the tags the notes emit
    html = (
        "<html><head><style>h1 { color: red }</style>"
        "<title>Ignored</title></head><body>\n"
        "<h1>Overview</h1>\n"
        "<p>Badge <strong>v2</strong> is <em>ready</em>.</p>\n"
        "<hr>\n"
        "<ul>\n<li>One <a href=\"https://example.test/a\">link</a></li>\n</ul>\n"
        "<table>\n<tr><th>Release Version</th><td></td></tr>\n</table>\n"
        "</body></html>"
    )
    document = release_notes.html_to_adf(html)
    kinds = [node["type"] for node in document["content"]]

    assert kinds == [
        "heading", "paragraph", "rule", "bulletList", "table"
    ], "it: keeps the page structure"
    assert document["content"][0]["content"][0]["text"] == "Overview", "it: keeps the heading"
    assert "Ignored" not in release_notes.json.dumps(document), "it: leaves the document head out"
    paragraph = document["content"][1]["content"]
    assert paragraph[0]["text"] == "Badge ", "it: keeps the words"
    assert paragraph[1]["marks"][0]["type"] == "strong", "it: keeps bold"
    assert paragraph[3]["marks"][0]["type"] == "em", "it: keeps italics"
    link = document["content"][3]["content"][0]["content"][0]["content"]
    assert link[-1]["type"] == "inlineCard", "it: makes the link a smart link"
    assert link[-1]["attrs"]["url"] == "https://example.test/a", "it: keeps the address"
    cell = document["content"][4]["content"][0]["content"][1]
    assert cell["type"] == "tableCell", "it: keeps an empty cell"
    assert cell["content"][0]["type"] == "paragraph", "it: gives an empty cell a paragraph"


def _calls(existing=False):
    seen = []

    def transport(method, url, headers, payload):
        seen.append((method, url, headers, payload))
        if method == "GET" and "/api/v2/spaces" in url:
            return 200, {"results": [{"id": "1966369"}]}
        if method == "GET" and "type+%3D+folder" in url:
            if "2031" in url:
                return 200, {"results": []}
            return 200, {
                "results": [{"id": "1106051073", "title": "2026 Notes"}]
            }
        if method == "GET" and "/api/v2/folders/" in url:
            return 200, {
                "id": "1106051073",
                "parentId": "3113087",
                "title": "2026 Notes"
            }
        if method == "POST" and url.endswith("/api/v2/folders"):
            return 200, {"id": "77", "parentId": "3113087"}
        if method == "GET" and "type+%3D+page" in url:
            if existing:
                return 200, {
                    "results": [{
                        "id": "88",
                        "title": "v2.12.0 Internal Release Notes",
                        "status": "current"
                    }]
                }
            return 200, {"results": []}
        if method == "POST" and url.endswith("/api/v2/pages"):
            return 200, {
                "id": "55",
                "subtype": "live",
                "version": {"number": 1}
            }
        if method == "PUT" and "/child/attachment" in url:
            if payload is not None and b"fail" in payload:
                return 500, b"no"
            return 200, {
                "results": [{
                    "title": "36551-groups.png",
                    "extensions": {
                        "fileId": "abc",
                        "collectionName": "contentId-55"
                    }
                }]
            }
        if method == "GET" and url.endswith("/api/v2/pages/55"):
            return 200, {
                "id": "55",
                "version": {"number": 2},
                "parentId": "1106051073",
                "spaceId": "1966369",
                "subtype": "live"
            }
        if method == "GET" and url.endswith("/api/v2/pages/88"):
            return 200, {
                "id": "88",
                "version": {"number": 3},
                "parentId": "999",
                "spaceId": "1966369",
                "subtype": "live"
            }
        if method == "PUT" and "/api/v2/pages/" in url:
            page_id = url.rstrip("/").rsplit("/", 1)[-1]
            return 200, {
                "id": page_id,
                "_links": {"webui": "/spaces/SD/pages/" + page_id}
            }
        raise AssertionError(method + " " + url)

    return seen, transport


def test_a_live_page_is_created_with_the_uploaded_file():
    # describe: a new internal page and one screenshot
    seen, transport = _calls()
    confluence = release_notes.Confluence(
        "https://jira.example",
        "person@example.com",
        "secret",
        transport
    )
    html = (
        "<h1>Notes</h1>\n"
        + release_notes.image_marker("Groups", "36551", "groups.png")
    )
    png = b"\x89PNG\r\n\x1a\nrest-of-the-image"
    page, count = release_notes.publish(
        confluence,
        "2.12.0",
        "internal",
        html,
        {"36551": ("image/png", png)},
        "November 19, 2026"
    )
    created = [
        json.loads(payload.decode("utf-8"))
        for method, url, _headers, payload in seen
        if method == "POST" and url.endswith("/api/v2/pages")
    ][0]
    updated = [
        json.loads(payload.decode("utf-8"))
        for method, url, _headers, payload in seen
        if method == "PUT" and "/api/v2/pages/" in url
    ][0]
    uploaded = [
        (headers, payload)
        for method, url, headers, payload in seen
        if method == "PUT" and "/child/attachment" in url
    ][0]
    body = json.loads(updated["body"]["value"])
    media = body["content"][1]["content"][0]["attrs"]

    assert created["subtype"] == "live", "it: creates a live doc"
    assert created["parentId"] == "1106051073", "it: puts the page in the year folder"
    assert created["title"] == "v2.12.0 Internal Release Notes", "it: names the internal page"
    assert "Release notes" in created["body"]["value"], "it: creates the page before the file exists"
    assert "mediaSingle" not in created["body"]["value"], "it: leaves the picture off the first body"
    assert uploaded[0]["X-Atlassian-Token"] == "no-check", "it: allows the attachment upload"
    assert b"filename*=UTF-8''36551-groups.png" in uploaded[1], "it: names the file by attachment id"
    assert png in uploaded[1], "it: uploads the image bytes"
    assert updated["version"]["number"] == 3, "it: writes the body after the upload"
    assert media["id"] == "abc", "it: points the picture at the uploaded file"
    assert media["collection"] == "contentId-55", "it: names the page collection"
    assert count == 1, "it: counts the screenshot"
    assert page["_links"]["webui"] == "/spaces/SD/pages/55", "it: returns the page"


def test_an_existing_page_is_updated():
    # describe: the title is already in the space
    seen, transport = _calls(existing=True)
    confluence = release_notes.Confluence(
        "https://jira.example",
        "person@example.com",
        "secret",
        transport
    )

    release_notes.publish(
        confluence,
        "2.12.0",
        "internal",
        "<h1>Existing</h1>",
        {},
        "November 19, 2026"
    )
    updated = [
        json.loads(payload.decode("utf-8"))
        for method, url, _headers, payload in seen
        if method == "PUT" and "/api/v2/pages/" in url
    ][0]
    created = [
        url for method, url, _headers, _payload in seen
        if method == "POST" and url.endswith("/api/v2/pages")
    ]

    assert created == [], "it: does not create a second page"
    assert updated["id"] == "88", "it: updates the page that has the title"
    assert updated["parentId"] == "999", "it: leaves the page where it is"
    assert updated["version"]["number"] == 4, "it: sends the next version"


def test_a_missing_year_folder_is_created():
    # describe: the release date is in a year that has no notes folder
    seen, transport = _calls()
    confluence = release_notes.Confluence(
        "https://jira.example",
        "person@example.com",
        "secret",
        transport
    )

    release_notes.publish(
        confluence,
        "9.0.0",
        "public",
        "<h1>Later</h1>",
        {},
        "January 2, 2031"
    )
    created = [
        json.loads(payload.decode("utf-8"))
        for method, url, _headers, payload in seen
        if method == "POST" and url.endswith("/api/v2/folders")
    ][0]
    page = [
        json.loads(payload.decode("utf-8"))
        for method, url, _headers, payload in seen
        if method == "POST" and url.endswith("/api/v2/pages")
    ][0]

    assert created["title"] == "2031 Notes", "it: names the year folder"
    assert created["parentId"] == "3113087", "it: puts the folder under Badge Release Notes"
    assert page["parentId"] == "77", "it: puts the page in the new folder"
    assert page["title"] == "v9.0.0 Public Release Notes", "it: names the public page"


def test_a_failed_upload_leaves_a_screenshot_line():
    # describe: Confluence refuses the attachment
    seen, transport = _calls()
    confluence = release_notes.Confluence(
        "https://jira.example",
        "person@example.com",
        "secret",
        transport
    )
    html = release_notes.image_marker("Groups", "36551", "groups.png")

    _page, count = release_notes.publish(
        confluence,
        "2.12.0",
        "internal",
        html,
        {"36551": ("image/png", b"fail-png")},
        "November 19, 2026"
    )
    updated = [
        json.loads(payload.decode("utf-8"))
        for method, url, _headers, payload in seen
        if method == "PUT" and "/api/v2/pages/" in url
    ][0]
    body = json.loads(updated["body"]["value"])

    assert count == 0, "it: does not count a picture that failed"
    assert body["content"][0]["content"][0]["text"] == "Screenshot: Groups", "it: leaves the spot in the page"
    assert "mediaSingle" not in updated["body"]["value"], "it: does not point at a missing file"


def test_the_year_follows_the_release_date():
    # describe: a written release date, and a run with no date
    assert release_notes.notes_year("November 19, 2026") == "2026", "it: uses the year in the date"
    assert release_notes.notes_year(
        "",
        today=release_notes.date(2026, 11, 6)
    ) == "2026", "it: uses today when the date was not passed"


def _nodes(document, kind):
    found = []

    def walk(nodes):
        for node in nodes:
            if node.get("type") == kind:
                found.append(node)
            content = node.get("content")
            if content:
                walk(content)

    walk(document.get("content") or [])
    return found


def test_an_issue_link_is_a_smart_link():
    # describe: an issue link in a heading and in a table, beside links that cannot be cards
    html = (
        "<h2><strong>WIP:</strong> "
        + release_notes.issue_link("FR-1", SITE)
        + "</h2>\n<table>\n<tr><td>"
        + release_notes.issue_link("SD-1", SITE)
        + "</td></tr>\n</table>\n"
        '<p>Mail <a href="mailto:ops@example.test">ops</a>.</p>\n'
        "<p><code>"
        '<a href="https://example.test/in-code">in code</a>'
        "</code></p>"
    )
    document = release_notes.html_to_adf(html)
    cards = [
        node["attrs"]["url"]
        for node in _nodes(document, "inlineCard")
    ]
    marks = []
    for node in _nodes(document, "text"):
        kinds = [mark.get("type") for mark in node.get("marks") or []]
        href = ""
        for mark in node.get("marks") or []:
            if mark.get("type") == "link":
                href = (mark.get("attrs") or {}).get("href") or ""
        if href:
            marks.append((href, kinds))

    assert cards == [
        "https://jira.example/browse/FR-1",
        "https://jira.example/browse/SD-1"
    ], "it: shows each issue as a smart link"
    assert ("mailto:ops@example.test", ["link"]) in marks, "it: leaves a mail address as a link"
    assert (
        "https://example.test/in-code",
        ["code", "link"]
    ) in marks, "it: leaves a link inside code as a link"


def test_the_download_bar_fills_with_the_count():
    # describe: a download that is empty, half done, and finished
    assert release_notes.progress_line(0, 4, width=4) == (
        "Downloading [----] 0/4"
    ), "it: starts empty"
    assert release_notes.progress_line(1, 4, width=4) == (
        "Downloading [#---] 1/4"
    ), "it: fills one part"
    assert release_notes.progress_line(4, 4, width=4) == (
        "Downloading [####] 4/4"
    ), "it: fills the bar when the last image arrives"


def test_the_summary_bar_counts_descriptions_that_need_rovo():
    # describe: long descriptions for this audience, each unique text once
    assert release_notes.progress_line(0, 4, "Summarizing", width=4) == (
        "Summarizing [----] 0/4"
    ), "it: names the summary bar"

    def blocks(first, second):
        return (
            ("paragraph", f"<p>{first}</p>"),
            ("paragraph", f"<p>{second}</p>")
        )

    short = feature(
        "FR-1",
        description_blocks=(("paragraph", "<p>Already short.</p>"),)
    )
    long = feature(
        "FR-2",
        description_blocks=blocks("First sentence.", "Second sentence.")
    )
    shared = feature(
        "FR-3",
        ("Growth / Acquisition", "New Features / Retention"),
        description_blocks=blocks("Shared one.", "Shared two.")
    )
    public_epic = feature(
        "FR-4",
        flags=("Public release notes",),
        description_blocks=blocks("Public one.", "Public two.")
    )
    copy = feature(
        "FR-8",
        description_blocks=blocks("First sentence.", "Second sentence.")
    )
    wip = feature(
        "FR-9",
        versions=("9.9.9",),
        flags=("Public release notes",),
        description_blocks=blocks("Old one.", "Old two.")
    )
    child = ticket(key="SD-9", parent_key="FR-9")
    model = release_notes.assemble(
        [short, long, shared, public_epic, copy, wip, child],
        VERSION
    )

    def keys(audience, cache=None):
        jobs = release_notes.summary_jobs(
            model,
            VERSION,
            audience,
            cache
        )
        return [key for key, _source in jobs]

    assert release_notes.summary_text(
        release_notes.description_prose(short)
    ) == "", "it: leaves a short paragraph alone"
    assert keys("internal") == [
        "FR-2",
        "FR-3",
        "FR-4",
        "FR-9"
    ], "it: counts each long description once"
    assert keys("public") == ["FR-4"], "it: counts a public description"
    assert keys("both") == [
        "FR-2",
        "FR-3",
        "FR-4",
        "FR-9"
    ], "it: counts a description once for both pages"
    source = release_notes.summary_text(
        release_notes.description_prose(long)
    )
    digest = release_notes.summary_digest(source)
    assert keys("internal", {digest: "Already written."}) == [
        "FR-3",
        "FR-4",
        "FR-9"
    ], "it: skips a description that was summarized before"
