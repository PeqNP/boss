#
# Websites rules.
#
# A site is one row plus, once a zip is accepted, a directory under public/s.
# The directory is built in the sandbox and moved into place only after the
# zip has been accepted, so a refusal leaves the published tree where it was.
#

import io
import os
import re
import shutil
import stat
import uuid
import zipfile

from datetime import datetime, timezone
from pathlib import Path

from lib import get_config

from . import db
from .model import Website

GUEST_USER_ID = 2
MAX_NAME_LENGTH = 80
MAX_SHORT_LENGTH = 40
MAX_ZIP_BYTES = 8 * 1024 * 1024
MAX_UNPACKED_BYTES = 256 * 1024 * 1024
MAX_FILES = 10000

# One or more letters, then any number of (hyphen plus letters).
SHORT_NAME = re.compile(r"^[a-z]+(-[a-z]+)*$")

_SCRIPT = re.compile(
    r"(?P<open><script\b[^>]*>)(?P<body>.*?)(?P<close></script>)",
    re.IGNORECASE | re.DOTALL
)
_STYLE = re.compile(
    r"(?P<open><style\b[^>]*>)(?P<body>.*?)(?P<close></style>)",
    re.IGNORECASE | re.DOTALL
)
_ATTR = re.compile(
    r"(?P<name>href|srcset|src|action|poster)"
    r"(?P<eq>\s*=\s*)"
    r"(?P<q>['\"])"
    r"(?P<val>.*?)"
    r"(?P=q)",
    re.IGNORECASE | re.DOTALL
)
_STYLE_ATTR = re.compile(
    r"(?P<name>style)"
    r"(?P<eq>\s*=\s*)"
    r"(?P<q>['\"])"
    r"(?P<val>.*?)"
    r"(?P=q)",
    re.IGNORECASE | re.DOTALL
)
_IMPORT = re.compile(
    r"(@import\s+)(?P<q>['\"])(?P<val>.*?)(?P=q)",
    re.IGNORECASE | re.DOTALL
)
_CSS_URL = re.compile(
    r"(url\(\s*)(?P<q>['\"]?)(?P<val>[^)'\"]*)(?P=q)(\s*\))",
    re.IGNORECASE
)


class ValidationError(Exception):
    """Input that cannot be accepted, with a message meant for the owner."""

    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


class RecordNotFound(Exception):
    """The account has no site with that id."""

    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


class Forbidden(Exception):
    """The caller may not act for the user id in the path.

    The route answers 403.
    """

    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


def check_user(user_id: int, caller_id: int) -> None:
    """Refuse a path user id that is not the caller, and refuse the guest.

    User id 1 is not exempt. User id 2 is refused even when the path matches.
    """
    if caller_id == GUEST_USER_ID or user_id == GUEST_USER_ID:
        raise Forbidden("Sign in to manage websites.")
    if user_id != caller_id:
        raise Forbidden("Can not access another user's resource")


def list_websites(user_id: int) -> list:
    """The sites one account owns."""
    return [_website(row) for row in db.websites_for_user(user_id)]


def create_website(user_id: int, name: str, short_name: str) -> Website:
    """Create a site. The public directory is not created until a zip is accepted."""
    stored_name = _display_name(name)
    stored_short = _short_name(short_name)
    row = db.insert_website(user_id, stored_name, stored_short, _now())
    if row is None:
        raise ValidationError("That short name is already in use.")
    return _website(row)


def get_website(user_id: int, website_id: int) -> Website:
    """One site owned by that account."""
    return _website(_owned(user_id, website_id))


def rename_website(user_id: int, website_id: int, name: str) -> Website:
    """Change the display name. The short name and the directory stay."""
    _owned(user_id, website_id)
    stored = _display_name(name)
    if not db.update_website_name(user_id, website_id, stored):
        raise RecordNotFound("That website was not found.")
    return get_website(user_id, website_id)


def delete_website(user_id: int, website_id: int) -> None:
    """Remove the directory, then the row.

    A missing directory still removes the row. A directory that cannot be
    removed leaves the row.
    """
    row = _owned(user_id, website_id)
    path = site_directory(row.short_name)
    if path.exists():
        shutil.rmtree(path)
    if not db.delete_website_row(user_id, website_id):
        raise RecordNotFound("That website was not found.")


def publish_website(
    user_id: int,
    website_id: int,
    zip_bytes: bytes
) -> Website:
    """Replace the published tree with the zip.

    The new tree is built under the sandbox. It is moved into public/s only
    after every check has passed. A refusal deletes the staging tree and
    leaves the live directory and published_at alone.
    """
    row = _owned(user_id, website_id)
    if len(zip_bytes) > MAX_ZIP_BYTES:
        raise ValidationError("The zip is larger than 8 MB.")
    try:
        archive = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile:
        raise ValidationError("The file is not a zip.")
    with archive:
        members = _members(archive)
        names = [_normalized(info) for info in members]
        prefix = _root_prefix(names)
        relative = [_strip(name, prefix) for name in names]
        if "index.html" not in relative:
            raise ValidationError("The site needs an index.html.")
        staging = _staging_directory()
        try:
            _extract(archive, members, prefix, staging)
            _rewrite_tree(staging, row.short_name)
            _install(staging, site_directory(row.short_name))
        except Exception:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
    published_at = _now()
    if not db.update_published_at(user_id, website_id, published_at):
        raise RecordNotFound("That website was not found.")
    return get_website(user_id, website_id)


def rewrite_root_relative(text: str, short_name: str, kind: str) -> str:
    """Prefix a root-relative URL with /s/<short-name>.

    kind is html or css. A value that already starts with /s/ is left as
    written, as is a scheme, a protocol-relative URL, and a relative URL.
    """
    if kind == "css":
        return _rewrite_css(text, short_name)
    if kind == "html":
        return _rewrite_html(text, short_name)
    raise ValidationError("The file could not be rewritten.")


def site_directory(short_name: str) -> Path:
    """The published directory for one short name."""
    return Path(get_config().boss_path) / "public" / "s" / short_name


def _display_name(name: str) -> str:
    stored = name.strip()
    if stored == "" or len(stored) > MAX_NAME_LENGTH:
        raise ValidationError("Enter a name up to 80 characters.")
    return stored


def _short_name(short_name: str) -> str:
    if (
        len(short_name) > MAX_SHORT_LENGTH
        or SHORT_NAME.match(short_name) is None
    ):
        raise ValidationError(
            "Use lowercase letters and single hyphens, up to 40 characters."
        )
    return short_name


def _owned(user_id: int, website_id: int) -> db.WebsiteRow:
    row = db.find_website(user_id, website_id)
    if row is None:
        raise RecordNotFound("That website was not found.")
    return row


def _website(row: db.WebsiteRow) -> Website:
    return Website(
        id=row.id,
        name=row.name,
        shortName=row.short_name,
        publicPath=f"/s/{row.short_name}/",
        publishedAt=row.published_at
    )


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _members(archive: zipfile.ZipFile) -> list:
    """Files the zip may publish, after the skipped names are dropped.

    Raises when a member is a symlink, leaves the tree, or pushes the zip
    past the file or unpacked-size cap.
    """
    chosen = []
    total = 0
    for info in archive.infolist():
        name = _normalized(info)
        if name.endswith("/"):
            continue
        if _skipped(name):
            continue
        if _symlink(info):
            raise ValidationError("The zip has a symbolic link.")
        if _escapes(name):
            raise ValidationError("The zip has a path that leaves the site.")
        chosen.append(info)
        total += info.file_size
        if len(chosen) > MAX_FILES:
            raise ValidationError("The site has more than 10,000 files.")
        if total > MAX_UNPACKED_BYTES:
            raise ValidationError("The site is larger than 256 MB.")
    return chosen


def _normalized(info: zipfile.ZipInfo) -> str:
    return info.filename.replace("\\", "/")


def _skipped(name: str) -> bool:
    parts = [part for part in name.split("/") if part != ""]
    if "__MACOSX" in parts:
        return True
    if len(parts) > 0 and parts[-1] == ".DS_Store":
        return True
    return False


def _symlink(info: zipfile.ZipInfo) -> bool:
    mode = info.external_attr >> 16
    return stat.S_ISLNK(mode)


def _escapes(name: str) -> bool:
    if name.startswith("/") or re.match(r"^[A-Za-z]:", name) is not None:
        return True
    parts = [part for part in name.split("/") if part not in ("", ".")]
    return ".." in parts


def _root_prefix(names: list) -> str:
    """A single top-level folder, when the zip has nothing else beside it."""
    if len(names) == 0:
        return ""
    tops = set()
    for name in names:
        tops.add(name.split("/")[0])
    if len(tops) != 1:
        return ""
    top = tops.pop()
    if all("/" in name for name in names):
        return top + "/"
    return ""


def _strip(name: str, prefix: str) -> str:
    if prefix != "" and name.startswith(prefix):
        return name[len(prefix):]
    return name


def _staging_directory() -> Path:
    root = (
        Path(get_config().sandbox_path)
        / "io.bithead.websites"
        / "staging"
    )
    root.mkdir(parents=True, exist_ok=True)
    path = root / uuid.uuid4().hex
    path.mkdir()
    return path


def _extract(
    archive: zipfile.ZipFile,
    members: list,
    prefix: str,
    staging: Path
) -> None:
    total = 0
    for info in members:
        relative = _strip(_normalized(info), prefix)
        dest = staging.joinpath(*relative.split("/"))
        if not _inside(staging, dest):
            raise ValidationError("The zip has a path that leaves the site.")
        dest.parent.mkdir(parents=True, exist_ok=True)
        with archive.open(info, "r") as source:
            data = source.read()
        total += len(data)
        if total > MAX_UNPACKED_BYTES:
            raise ValidationError("The site is larger than 256 MB.")
        dest.write_bytes(data)


def _inside(root: Path, path: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return True


def _rewrite_tree(staging: Path, short_name: str) -> None:
    for path in staging.rglob("*"):
        if not path.is_file():
            continue
        suffix = path.suffix.lower()
        if suffix not in (".html", ".htm", ".css"):
            continue
        try:
            text = path.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            raise ValidationError("The site has a file that is not UTF-8.")
        kind = "css" if suffix == ".css" else "html"
        path.write_text(
            rewrite_root_relative(text, short_name, kind),
            encoding="utf-8"
        )


def _install(staging: Path, dest: Path) -> None:
    """Move a finished tree onto the public directory.

    The previous tree is moved aside first and removed only after the new
    tree occupies the name. A failure puts the previous tree back.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    backup = staging.parent / f"{dest.name}.previous"
    if backup.exists():
        shutil.rmtree(backup)
    moved = False
    if dest.exists():
        _relocate(dest, backup)
        moved = True
    try:
        _relocate(staging, dest)
    except Exception:
        if moved and backup.exists() and not dest.exists():
            _relocate(backup, dest)
        raise
    if backup.exists():
        shutil.rmtree(backup, ignore_errors=True)


def _relocate(src: Path, dest: Path) -> None:
    try:
        os.rename(src, dest)
    except OSError:
        shutil.copytree(src, dest)
        shutil.rmtree(src)


def _rewrite_html(text: str, short_name: str) -> str:
    text, scripts = _hold(_SCRIPT, text, "S", _rewrite_script, short_name)
    text, styles = _hold(_STYLE, text, "C", _rewrite_style, short_name)
    text = _rewrite_markup(text, short_name)
    text = _restore(text, "C", styles)
    return _restore(text, "S", scripts)


def _rewrite_script(match, short_name: str) -> str:
    return (
        _rewrite_markup(match.group("open"), short_name)
        + match.group("body")
        + match.group("close")
    )


def _rewrite_style(match, short_name: str) -> str:
    return (
        _rewrite_markup(match.group("open"), short_name)
        + _rewrite_css(match.group("body"), short_name)
        + match.group("close")
    )


def _hold(pattern, text, token, rewrite, short_name: str):
    held = []

    def replace(match):
        held.append(rewrite(match, short_name))
        return f"\u0000{token}{len(held) - 1}\u0000"

    return pattern.sub(replace, text), held


def _restore(text: str, token: str, held: list) -> str:
    for index, block in enumerate(held):
        text = text.replace(f"\u0000{token}{index}\u0000", block)
    return text


def _rewrite_markup(text: str, short_name: str) -> str:
    def style_attr(match):
        value = _rewrite_css(match.group("val"), short_name)
        return _quoted(match, value)

    def attr(match):
        name = match.group("name").lower()
        value = match.group("val")
        if name == "srcset":
            value = _rewrite_srcset(value, short_name)
        else:
            value = _prefix(value, short_name)
        return _quoted(match, value)

    text = _STYLE_ATTR.sub(style_attr, text)
    return _ATTR.sub(attr, text)


def _quoted(match, value: str) -> str:
    return (
        match.group("name")
        + match.group("eq")
        + match.group("q")
        + value
        + match.group("q")
    )


def _rewrite_srcset(value: str, short_name: str) -> str:
    parts = []
    for piece in value.split(","):
        item = piece.strip()
        if item == "":
            continue
        bits = item.split()
        bits[0] = _prefix(bits[0], short_name)
        parts.append(" ".join(bits))
    return ", ".join(parts)


def _rewrite_css(text: str, short_name: str) -> str:
    def imported(match):
        value = _prefix(match.group("val"), short_name)
        return match.group(1) + match.group("q") + value + match.group("q")

    def url(match):
        value = _prefix(match.group("val").strip(), short_name)
        quote = match.group("q")
        return match.group(1) + quote + value + quote + match.group(4)

    text = _IMPORT.sub(imported, text)
    return _CSS_URL.sub(url, text)


def _prefix(value: str, short_name: str) -> str:
    if value.startswith("/s/"):
        return value
    if value.startswith("/") and not value.startswith("//"):
        return f"/s/{short_name}{value}"
    return value
