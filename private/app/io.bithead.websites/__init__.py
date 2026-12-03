#
# Websites.
#

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from lib.model import User
from lib.server import lookup_users, register_acl, require_admin, require_user
from starlette.status import (
    HTTP_400_BAD_REQUEST,
    HTTP_403_FORBIDDEN,
    HTTP_404_NOT_FOUND
)
from typing import List

from . import db
from .lib import Forbidden, RecordNotFound, ValidationError
from .model import Website, WebsiteCreate, WebsiteDetail, WebsiteUpdate
from . import lib


# Register the app with no feature and no role.
register_acl(__name__, None)

router = APIRouter(prefix="/api/io.bithead.websites")


def start():
    """Create the websites database."""
    db.start_database()


def shutdown():
    """Nothing to close."""


def _http(call):
    """Turn a rule refusal into HTTP."""
    try:
        return call()
    except ValidationError as refused:
        raise HTTPException(
            status_code=HTTP_400_BAD_REQUEST,
            detail=refused.message
        )
    except Forbidden as refused:
        raise HTTPException(
            status_code=HTTP_403_FORBIDDEN,
            detail=refused.message
        )
    except RecordNotFound as refused:
        raise HTTPException(
            status_code=HTTP_404_NOT_FOUND,
            detail=refused.message
        )


def _call(user_id: int, boss_user: User, call):
    """Run a rule for the path user, and turn a refusal into HTTP."""
    def checked():
        lib.check_user(user_id, boss_user.id)
        return call()

    return _http(checked)


def _named(site: WebsiteDetail, emails: dict) -> WebsiteDetail:
    """The same site, with the account email in place of the user id."""
    return WebsiteDetail(
        id=site.id,
        name=site.name,
        shortName=site.shortName,
        publicPath=site.publicPath,
        publishedAt=site.publishedAt,
        ownerUserId=site.ownerUserId,
        ownerName=lib.owner_label(site.ownerUserId, emails)
    )


async def _owner_emails(user_ids: list) -> dict:
    """User id to email, from the accounts BOSS still has."""
    if len(user_ids) == 0:
        return {}
    found = await lookup_users(ids=sorted(set(user_ids)))
    emails = {}
    for row in found:
        emails[int(row["id"])] = row.get("name") or ""
    return emails


async def _with_owners(sites: list) -> list:
    """Fill `ownerName` from one account lookup."""
    emails = await _owner_emails([site.ownerUserId for site in sites])
    return [_named(site, emails) for site in sites]


@router.get("/user/{user_id}/website", response_model=List[Website])
@require_user()
async def get_websites(user_id: int, boss_user: User, request: Request):
    """The sites one account owns."""
    return _call(user_id, boss_user, lambda: lib.list_websites(user_id))


@router.post("/user/{user_id}/website", response_model=Website)
@require_user()
async def post_website(
    user_id: int,
    body: WebsiteCreate,
    boss_user: User,
    request: Request
):
    """Create a site."""
    return _call(
        user_id,
        boss_user,
        lambda: lib.create_website(user_id, body.name, body.shortName)
    )


@router.get(
    "/user/{user_id}/website/{website_id}",
    response_model=Website
)
@require_user()
async def get_website(
    user_id: int,
    website_id: int,
    boss_user: User,
    request: Request
):
    """One site owned by that account."""
    return _call(
        user_id,
        boss_user,
        lambda: lib.get_website(user_id, website_id)
    )


@router.put(
    "/user/{user_id}/website/{website_id}",
    response_model=Website
)
@require_user()
async def put_website(
    user_id: int,
    website_id: int,
    body: WebsiteUpdate,
    boss_user: User,
    request: Request
):
    """Change the display name."""
    return _call(
        user_id,
        boss_user,
        lambda: lib.rename_website(user_id, website_id, body.name)
    )


@router.delete("/user/{user_id}/website/{website_id}")
@require_user()
async def delete_website(
    user_id: int,
    website_id: int,
    boss_user: User,
    request: Request
):
    """Delete a site and its files."""
    _call(
        user_id,
        boss_user,
        lambda: lib.delete_website(user_id, website_id)
    )
    return {}


@router.post(
    "/user/{user_id}/website/{website_id}/upload",
    response_model=Website
)
@require_user()
async def post_upload(
    user_id: int,
    website_id: int,
    boss_user: User,
    request: Request,
    file: UploadFile = File(...)
):
    """Replace the published tree with a zip."""
    payload = await file.read()
    return _call(
        user_id,
        boss_user,
        lambda: lib.publish_website(user_id, website_id, payload)
    )


@router.get("/website", response_model=List[WebsiteDetail])
@require_admin()
async def get_every_website(request: Request):
    """Every site, with the account that created it."""
    return await _with_owners(_http(lib.list_every_website))


@router.get("/website/{website_id}", response_model=WebsiteDetail)
@require_admin()
async def get_website_detail(website_id: int, request: Request):
    """One site, whichever account created it."""
    site = _http(lambda: lib.get_any_website(website_id))
    labeled = await _with_owners([site])
    return labeled[0]
