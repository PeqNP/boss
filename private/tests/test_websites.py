#!/usr/bin/env python3
#
# Websites — the rules for a site and the zip that publishes it.
#

import io
import shutil
import stat
import zipfile

import pytest

from libtest import *

get_app_module("io.bithead.websites")
from io.bithead.websites import db, lib
from io.bithead.websites.lib import Forbidden, RecordNotFound, ValidationError
from lib.server import REGISTERED_APPS

# Taken at import.
registered_app = REGISTERED_APPS.get("io.bithead.websites")


def test_registers_the_app():
    """The bundle is registered with no feature and no role."""
    # describe: the module has been imported
    assert registered_app is not None, "it: registers io.bithead.websites"
    assert registered_app.features == [], "it: names no feature"
    assert registered_app.roles == {}, "it: names no role"


def fresh_database():
    db.set_database_name("test-websites.sqlite3")
    db.delete_database()
    db.start_database()


def discard(user_id, website):
    """Remove a site the test created, including a directory a refusal left."""
    if website is None:
        return
    try:
        lib.delete_website(user_id, website.id)
    except RecordNotFound:
        path = lib.site_directory(website.shortName)
        if path.exists():
            shutil.rmtree(path)


def zip_of(files):
    """A zip of name to text or bytes."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for name, data in files.items():
            if isinstance(data, str):
                data = data.encode("utf-8")
            archive.writestr(name, data)
    return buf.getvalue()


def page():
    """The HTML cases from the plan, in one file."""
    return """<!DOCTYPE html>
<html>
<head>
<link href="/css/app.css">
</head>
<body>
<img src="/css/app.css">
<form action="/css/app.css"></form>
<video poster="/css/app.css"></video>
<a href="/">home</a>
<a href="/about#top">top</a>
<a href="/a.css?v=1">v</a>
<img srcset="/img/a.png 1x, /img/b.png 2x">
<div style="background: url(/img/a.png)"></div>
<a href="/s/other/">other</a>
<a href="https://example.com/a">https</a>
<a href="http://example.com/a">http</a>
<a href="//cdn.example/a">protocol</a>
<a href="css/app.css">relative</a>
<a href="./css/app.css">dot</a>
<style>a { background: url(/img/style.png); }</style>
<script>var stay = '<a href="/stay"></a>';</script>
<script src="/js/app.js"></script>
</body>
</html>
"""


def stylesheet():
    return """
@import "/css/a.css";
@import '/css/a.css';
a { background: url(/img/a.png); }
b { background: url("/img/a.png"); }
c { background: url('/img/a.png'); }
"""


def test_short_name():
    """A short name is lowercase letters and single hyphens, and it is unique."""
    fresh_database()
    one = None
    hyphens = None
    try:
        # describe: a short name of one letter, and of letters with single hyphens
        one = lib.create_website(1, "A", "a")
        hyphens = lib.create_website(1, "My Site", "my-site")
        assert one.shortName == "a", "it: both are stored lowercase"
        assert hyphens.shortName == "my-site", "it: both are stored lowercase"

        # describe: a capital letter, a digit, a leading hyphen, a trailing
        # hyphen, a doubled hyphen, an empty name, or 41 characters
        before = len(lib.list_websites(1))
        refused = ["A", "a1", "-a", "a-", "a--b", "", "a" * 41]
        for short_name in refused:
            with pytest.raises(ValidationError):
                lib.create_website(1, "Name", short_name)
        assert len(lib.list_websites(1)) == before, \
            "it: each is refused, and no row is written"

        # describe: a short name an account already has, and the same short
        # name on another account
        with pytest.raises(ValidationError):
            lib.create_website(1, "Again", "a")
        with pytest.raises(ValidationError):
            lib.create_website(2, "Other", "a")
        assert len(lib.list_websites(1)) == before, "it: both are refused"
        assert lib.list_websites(2) == [], "it: both are refused"
    finally:
        discard(1, hyphens)
        discard(1, one)


def test_display_name():
    """The display name is trimmed, required, and may repeat."""
    fresh_database()
    first = None
    second = None
    try:
        # describe: a blank name, and a name of 81 characters
        with pytest.raises(ValidationError):
            lib.create_website(1, "   ", "blank")
        with pytest.raises(ValidationError):
            lib.create_website(1, "a" * 81, "long")
        assert lib.list_websites(1) == [], "it: each is refused"

        # describe: two sites with the same display name
        first = lib.create_website(1, "  Notes  ", "notes")
        second = lib.create_website(1, "Notes", "notes-two")
        names = [site.name for site in lib.list_websites(1)]
        assert names == ["Notes", "Notes"], "it: both exist"
    finally:
        discard(1, second)
        discard(1, first)


def test_ownership():
    """An account sees and changes only its own sites."""
    fresh_database()
    mine = None
    theirs = None
    try:
        mine = lib.create_website(1, "Mine", "mine")
        theirs = lib.create_website(2, "Theirs", "theirs")

        # describe: two accounts, each with a site
        listed = [site.id for site in lib.list_websites(1)]
        assert listed == [mine.id], \
            "it: a list for one account omits the other account's site"

        # describe: the caller's user id and another account's website id
        with pytest.raises(RecordNotFound):
            lib.get_website(1, theirs.id)
        with pytest.raises(RecordNotFound):
            lib.rename_website(1, theirs.id, "Taken")
        with pytest.raises(RecordNotFound):
            lib.publish_website(1, theirs.id, b"nope")
        with pytest.raises(RecordNotFound):
            lib.delete_website(1, theirs.id)
        assert lib.get_website(2, theirs.id).name == "Theirs", \
            "it: get, rename, upload, and delete answer absent"

        # describe: the guest, as the caller or as the path
        for user_id, caller_id in ((2, 2), (1, 2)):
            with pytest.raises(Forbidden):
                lib.check_user(user_id, caller_id)
        assert lib.get_website(1, mine.id).id == mine.id, "it: 403"
    finally:
        discard(2, theirs)
        discard(1, mine)


def test_super_admin():
    """User id 1 reaches every site. Another account reaches only its own."""
    fresh_database()
    notes_a = None
    notes_b = None
    alpha = None
    try:
        notes_a = lib.create_website(5, "Notes", "notes-a")
        notes_b = lib.create_website(4, "Notes", "notes-b")
        alpha = lib.create_website(6, "Alpha", "alpha")

        # describe: caller 1 naming another account
        lib.check_user(5, 1)
        for user_id, caller_id in ((2, 1), (1, 2), (2, 2), (5, 4)):
            with pytest.raises(Forbidden):
                lib.check_user(user_id, caller_id)

        # describe: every site
        listed = [
            (site.ownerUserId, site.name, site.shortName)
            for site in lib.list_every_website()
        ]
        assert listed == [
            (6, "Alpha", "alpha"),
            (5, "Notes", "notes-a"),
            (4, "Notes", "notes-b"),
        ], "it: returns every account, ordered by name then id"
        assert [site.id for site in lib.list_websites(5)] == [notes_a.id], \
            "it: one account's list omits the other"
        found = lib.get_any_website(alpha.id)
        assert found.ownerUserId == 6, "it: a load by id names the owner"
        assert found.ownerName == "6", "it: the label is the user id"
        with pytest.raises(RecordNotFound):
            lib.get_any_website(0)

        # describe: the owner label
        assert lib.owner_label(5, {5: "ada@bithead.io"}) == "ada@bithead.io", \
            "it: a lookup hit returns the email"
        assert lib.owner_label(9, {}) == "9", \
            "it: a missing account returns the user id"
        assert lib.owner_label(9, {9: "  "}) == "9", \
            "it: a blank email returns the user id"

        # describe: acting with the owner's user id
        assert lib.get_website(5, notes_a.id).name == "Notes"
        renamed = lib.rename_website(5, notes_a.id, "Notes Two")
        assert renamed.name == "Notes Two", "it: rename answers the row"
        published = lib.publish_website(
            5,
            notes_a.id,
            zip_of({"index.html": "<html></html>"})
        )
        assert published.publishedAt is not None, "it: upload answers the row"
        with pytest.raises(RecordNotFound):
            lib.get_website(4, notes_a.id)
        with pytest.raises(RecordNotFound):
            lib.rename_website(4, notes_a.id, "Taken")
        with pytest.raises(RecordNotFound):
            lib.publish_website(4, notes_a.id, b"nope")
        with pytest.raises(RecordNotFound):
            lib.delete_website(4, notes_a.id)
        assert lib.get_website(5, notes_a.id).name == "Notes Two", \
            "it: get, rename, upload, and delete with another id answer absent"
        lib.delete_website(5, notes_a.id)
        notes_a = None
    finally:
        discard(6, alpha)
        discard(4, notes_b)
        discard(5, notes_a)


def test_create_and_rename():
    """Creating a site writes a row and no directory. Rename keeps the short name."""
    fresh_database()
    site = None
    try:
        # describe: a new site
        site = lib.create_website(1, "Harbor", "harbor")
        assert site.publishedAt is None, "it: publishedAt is null"
        assert not lib.site_directory("harbor").exists(), \
            "it: public/s/harbor/ does not exist"

        # describe: a rename
        renamed = lib.rename_website(1, site.id, "Harbor Notes")
        assert renamed.name == "Harbor Notes", "it: the display name changes"
        assert renamed.shortName == "harbor", "it: the short name stays"
        assert renamed.publicPath == "/s/harbor/", "it: publicPath stays"
        assert not lib.site_directory("harbor").exists(), \
            "it: the directory name stays"
    finally:
        discard(1, site)


def test_delete():
    """Delete removes the row, and the directory when one was published."""
    fresh_database()

    # describe: a site that has never been published
    site = lib.create_website(1, "Harbor", "harbor")
    lib.delete_website(1, site.id)
    with pytest.raises(RecordNotFound):
        lib.get_website(1, site.id)
    assert lib.list_websites(1) == [], "it: the row is gone"

    # describe: a published site
    published = lib.create_website(1, "Harbor", "harbor")
    lib.publish_website(
        1,
        published.id,
        zip_of({"index.html": "<html></html>"})
    )
    directory = lib.site_directory("harbor")
    assert directory.is_dir()
    lib.delete_website(1, published.id)
    assert not directory.exists(), \
        "it: the row and public/s/harbor/ are both gone"
    with pytest.raises(RecordNotFound):
        lib.get_website(1, published.id)

    # describe: a published site whose directory is already gone
    again = lib.create_website(1, "Harbor", "harbor")
    lib.publish_website(1, again.id, zip_of({"index.html": "<html></html>"}))
    # The directory is removed out from under the row, which no owner can do
    # from the app. Delete still has to drop the row.
    shutil.rmtree(lib.site_directory("harbor"))
    lib.delete_website(1, again.id)
    with pytest.raises(RecordNotFound):
        lib.get_website(1, again.id)
    assert lib.list_websites(1) == [], "it: the row is still removed"


def test_upload_replaces():
    """A later zip replaces the tree. A refused zip leaves it."""
    fresh_database()
    site = lib.create_website(1, "Harbor", "harbor")
    try:
        first = lib.publish_website(
            1,
            site.id,
            zip_of({
                "index.html": "<html></html>",
                "old.txt": "old"
            })
        )

        # describe: a second zip that lacks a file the first zip published
        second = lib.publish_website(
            1,
            site.id,
            zip_of({
                "index.html": "<html>new</html>"
            })
        )
        directory = lib.site_directory("harbor")
        assert not (directory / "old.txt").exists(), "it: that file is gone"
        assert second.publishedAt > first.publishedAt, \
            "it: publishedAt moves forward"

        # describe: a zip that is refused
        kept = second.publishedAt
        with pytest.raises(ValidationError):
            lib.publish_website(1, site.id, zip_of({"readme.txt": "no index"}))
        assert (directory / "index.html").read_text(encoding="utf-8") == \
            "<html>new</html>", "it: the previous tree is unchanged"
        assert lib.get_website(1, site.id).publishedAt == kept, \
            "it: publishedAt is unchanged"
    finally:
        discard(1, site)


def test_upload_layout():
    """The zip's shape: one folder, a real index, and no path that escapes."""
    fresh_database()
    site = lib.create_website(1, "Harbor", "harbor")
    try:
        # describe: a zip whose only top-level entry is a folder, plus the
        # skipped names
        lib.publish_website(
            1,
            site.id,
            zip_of({
                "Site/index.html": "<html></html>",
                "Site/a.txt": "hi",
                "__MACOSX/Site/._index.html": "junk",
                ".DS_Store": "junk",
                "Site/.DS_Store": "junk"
            })
        )
        directory = lib.site_directory("harbor")
        assert (directory / "index.html").is_file(), \
            "it: that folder's contents are the site root"
        assert (directory / "a.txt").read_text(encoding="utf-8") == "hi"
        assert not (directory / "__MACOSX").exists(), \
            "it: those two names are not published"
        assert not (directory / ".DS_Store").exists()
        assert not (directory / "Site").exists()

        # describe: a zip with no index.html at the site root
        with pytest.raises(ValidationError):
            lib.publish_website(1, site.id, zip_of({"readme.txt": "x"}))
        assert (directory / "index.html").is_file(), "it: is refused"

        # describe: a path that escapes, an absolute path, or a symbolic link
        before = (directory / "a.txt").read_text(encoding="utf-8")
        for payload in (_slip(), _absolute(), _symlink()):
            with pytest.raises(ValidationError):
                lib.publish_website(1, site.id, payload)
        assert (directory / "a.txt").read_text(encoding="utf-8") == before, \
            "it: each is refused and nothing is published"
        assert not (directory / "escape.txt").exists()
        assert not (directory / "link").exists()

        # describe: a zip over 8 MB, an unpacked tree over 256 MB, or more
        # than 10,000 files
        with pytest.raises(ValidationError):
            lib.publish_website(1, site.id, _too_big())
        with pytest.raises(ValidationError):
            lib.publish_website(1, site.id, _too_many_files())
        with pytest.raises(ValidationError):
            lib.publish_website(1, site.id, _too_large())
        assert (directory / "a.txt").read_text(encoding="utf-8") == before, \
            "it: each is refused"
    finally:
        discard(1, site)


def test_link_rewrite():
    """Root-relative URLs in HTML and CSS are prefixed. The rest stay."""
    fresh_database()
    site = lib.create_website(1, "Arithmafish", "arithmafish")
    try:
        lib.publish_website(
            1,
            site.id,
            zip_of({
                "index.html": page(),
                "app.css": stylesheet(),
                "app.js": 'var stay = "/stay";\nvar link = \'<a href="/js/stay"></a>\';\n',
                "bad.htm": "<html></html>"
            })
        )
        directory = lib.site_directory("arithmafish")
        html = (directory / "index.html").read_text(encoding="utf-8")
        css = (directory / "app.css").read_text(encoding="utf-8")
        script = (directory / "app.js").read_text(encoding="utf-8")
        prefixed = "/s/arithmafish"

        # describe: the attribute and CSS cases in the plan
        assert f'href="{prefixed}/css/app.css"' in html
        assert f'src="{prefixed}/css/app.css"' in html
        assert f'action="{prefixed}/css/app.css"' in html
        assert f'poster="{prefixed}/css/app.css"' in html
        assert f'href="{prefixed}/"' in html
        assert f'href="{prefixed}/about#top"' in html
        assert f'href="{prefixed}/a.css?v=1"' in html
        assert f'srcset="{prefixed}/img/a.png 1x, {prefixed}/img/b.png 2x"' \
            in html
        assert f"url({prefixed}/img/a.png)" in html
        assert f'href="{prefixed}/s/other/"' not in html
        assert 'href="/s/other/"' in html, \
            "it: a value that already starts with /s/ stays"
        assert 'href="https://example.com/a"' in html
        assert 'href="http://example.com/a"' in html
        assert 'href="//cdn.example/a"' in html
        assert 'href="css/app.css"' in html
        assert 'href="./css/app.css"' in html
        assert "url(/s/arithmafish/img/style.png)" in html, \
            "it: a style element is rewritten"
        assert 'var stay = \'<a href="/stay"></a>\';' in html, \
            "it: the body of a script element stays"
        assert f'src="{prefixed}/js/app.js"' in html, \
            "it: the script src attribute is prefixed"
        assert script == (
            'var stay = "/stay";\n'
            'var link = \'<a href="/js/stay"></a>\';\n'
        ), "it: a .js file stays"
        assert f'@import "{prefixed}/css/a.css"' in css
        assert f"@import '{prefixed}/css/a.css'" in css
        assert f"url({prefixed}/img/a.png)" in css
        assert f'url("{prefixed}/img/a.png")' in css
        assert f"url('{prefixed}/img/a.png')" in css

        # describe: an .html, .htm, or .css file that is not UTF-8
        kept = (directory / "index.html").read_text(encoding="utf-8")
        published_at = lib.get_website(1, site.id).publishedAt
        with pytest.raises(ValidationError):
            lib.publish_website(
                1,
                site.id,
                zip_of({
                    "index.html": "<html></html>",
                    "app.css": b"\xff"
                })
            )
        assert (directory / "index.html").read_text(encoding="utf-8") == kept, \
            "it: the upload is refused and the previous tree stays"
        assert lib.get_website(1, site.id).publishedAt == published_at
        with pytest.raises(ValidationError):
            lib.publish_website(
                1,
                site.id,
                zip_of({
                    "index.html": b"\xff<html>"
                })
            )
        with pytest.raises(ValidationError):
            lib.publish_website(
                1,
                site.id,
                zip_of({
                    "index.html": "<html></html>",
                    "page.htm": b"\xff"
                })
            )
        assert lib.get_website(1, site.id).publishedAt == published_at
    finally:
        discard(1, site)


def _slip():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("index.html", "<html></html>")
        archive.writestr("../escape.txt", "out")
    return buf.getvalue()


def _absolute():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        info = zipfile.ZipInfo("/tmp/escape.txt")
        archive.writestr(info, "out")
        archive.writestr("index.html", "<html></html>")
    return buf.getvalue()


def _symlink():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("index.html", "<html></html>")
        info = zipfile.ZipInfo("link")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        archive.writestr(info, "index.html")
    return buf.getvalue()


def _too_big():
    """A real zip, just over 8 MB, that would publish if the cap were ignored."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as archive:
        archive.writestr("index.html", b"x" * (8 * 1024 * 1024 + 1))
    return buf.getvalue()


def _too_many_files():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("index.html", "<html></html>")
        for number in range(10000):
            archive.writestr(f"f{number}.txt", "x")
    return buf.getvalue()


def _too_large():
    buf = io.BytesIO()
    chunk = b"a" * (1024 * 1024)
    with zipfile.ZipFile(
        buf,
        "w",
        compression=zipfile.ZIP_DEFLATED,
        compresslevel=1
    ) as archive:
        archive.writestr("index.html", chunk * 257)
    return buf.getvalue()
