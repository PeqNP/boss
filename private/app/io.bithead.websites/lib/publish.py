#
# Websites — the zip that becomes a site.
#
# The tree is built under the sandbox and moved into public/s only after
# every check has passed. A refusal deletes the staging tree and leaves the
# published directory where it was.
#

import io
import os
import re
import shutil
import stat
import uuid
import zipfile

from pathlib import Path

from lib import get_config

from .exception import ValidationError
from .link import rewrite_root_relative


MAX_ZIP_BYTES = 8 * 1024 * 1024
MAX_UNPACKED_BYTES = 256 * 1024 * 1024
MAX_FILES = 10000


def site_directory(short_name: str) -> Path:
    """The published directory for one short name."""
    return Path(get_config().boss_path) / "public" / "s" / short_name


def _accept(short_name: str, zip_bytes: bytes) -> None:
    """Accept a zip, build the tree, and swap it onto the public directory.

    A refusal deletes the staging tree and leaves the live directory alone.
    """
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
            _rewrite_tree(staging, short_name)
            _install(staging, site_directory(short_name))
        except Exception:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)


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
