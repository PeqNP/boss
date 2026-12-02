#
# Websites.
#
# The routes arrive with the backend. This module creates the database and
# exposes it so bin/check-db can see the schema.
#

from fastapi import APIRouter

from . import db

router = APIRouter(prefix="/api/io.bithead.websites")


def start():
    """Create the websites database."""
    db.start_database()
