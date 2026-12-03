#
# Websites — a site's name, its owner, and the row.
#
# The creating account owns the site. The display name can change. The short
# name is chosen once. Deleting removes the directory and then the row.
#

import re
import shutil

from datetime import datetime, timezone

from lib.server import ADMIN_USER_ID

from .. import db
from ..model import Website, WebsiteDetail
from .exception import *
from .publish import _accept, site_directory


GUEST_USER_ID = 2
MAX_NAME_LENGTH = 80
MAX_SHORT_LENGTH = 40

# One or more letters, then any number of (hyphen plus letters).
SHORT_NAME = re.compile(r"^[a-z]+(-[a-z]+)*$")


def check_user(user_id: int, caller_id: int) -> None:
    """Refuse the guest, and refuse a path user id another account named.

    Caller 1 may name any user id except 2. User id 2 is refused even when
    the path matches.
    """
    if caller_id == GUEST_USER_ID or user_id == GUEST_USER_ID:
        raise Forbidden("Sign in to manage websites.")
    if caller_id == ADMIN_USER_ID:
        return
    if user_id != caller_id:
        raise Forbidden("Can not access another user's resource")


def list_websites(user_id: int) -> list:
    """The sites one account owns."""
    return [_website(row) for row in db.websites_for_user(user_id)]


def list_every_website() -> list:
    """Every site, with the account that created it.

    `ownerName` is the user id. The route replaces it with the email from
    the account lookup.
    """
    return [_detail(row) for row in db.websites_all()]


def get_any_website(website_id: int) -> WebsiteDetail:
    """One site, whichever account created it."""
    row = db.find_website_by_id(website_id)
    if row is None:
        raise RecordNotFound("That website was not found.")
    return _detail(row)


def owner_label(user_id: int, found: dict) -> str:
    """The account email, or the user id when the lookup has no row."""
    email = found.get(user_id)
    if email is None or str(email).strip() == "":
        return str(user_id)
    return str(email)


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
    _accept(row.short_name, zip_bytes)
    published_at = _now()
    if not db.update_published_at(user_id, website_id, published_at):
        raise RecordNotFound("That website was not found.")
    return get_website(user_id, website_id)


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


def _detail(row: db.WebsiteRow) -> WebsiteDetail:
    return WebsiteDetail(
        id=row.id,
        name=row.name,
        shortName=row.short_name,
        publicPath=f"/s/{row.short_name}/",
        publishedAt=row.published_at,
        ownerUserId=row.user_id,
        ownerName=owner_label(row.user_id, {})
    )


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
