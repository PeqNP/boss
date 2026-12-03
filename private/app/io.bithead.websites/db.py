#
# Websites database.
#
# One row is one site. The files live under public/s/<short-name>/, not in
# this database. published_at stays null until the first zip is accepted.
#

import logging
import os
import sqlite3

from pydantic import BaseModel
from typing import List, Optional

from lib import get_config

DB_NAME = "websites.sqlite3"

# Bump only when a different plan adds the next function in start_database.
CURRENT_VERSION = "1.0.0"


def set_database_name(name: str):
    """Point the app at a different database file.

    Tests call this so a run never touches the real database.
    """
    global DB_NAME
    DB_NAME = name


def get_db_path() -> str:
    """Path of the websites database file."""
    cfg = get_config()
    return os.path.join(cfg.db_path, DB_NAME)


def delete_database():
    """Remove the database file. Tests call this between cases."""
    path = get_db_path()
    if os.path.isfile(path):
        os.unlink(path)


def get_conn() -> sqlite3.Connection:
    """Connection to the websites database.

    The caller closes it, in a finally.
    """
    return sqlite3.connect(get_db_path())


class WebsiteRow(BaseModel):
    """One stored site, spelled as the columns are."""

    id: int
    user_id: int
    name: str
    short_name: str
    published_at: Optional[str]
    created_at: str


def _query(sql: str, params: tuple) -> List[WebsiteRow]:
    conn = get_conn()
    try:
        conn.row_factory = sqlite3.Row
        found = conn.execute(sql, params).fetchall()
        return [WebsiteRow(**dict(row)) for row in found]
    finally:
        conn.close()


def websites_for_user(user_id: int) -> List[WebsiteRow]:
    """Every site one account owns, by display name."""
    return _query(
        "SELECT id, user_id, name, short_name, published_at, created_at"
        " FROM websites WHERE user_id = ? ORDER BY name, id",
        (user_id,)
    )


def websites_all() -> List[WebsiteRow]:
    """Every site, by display name then id."""
    return _query(
        "SELECT id, user_id, name, short_name, published_at, created_at"
        " FROM websites ORDER BY name, id",
        ()
    )


def find_website(user_id: int, website_id: int) -> Optional[WebsiteRow]:
    """One site owned by that account, or None."""
    found = _query(
        "SELECT id, user_id, name, short_name, published_at, created_at"
        " FROM websites WHERE user_id = ? AND id = ?",
        (user_id, website_id)
    )
    if len(found) == 0:
        return None
    return found[0]


def find_website_by_id(website_id: int) -> Optional[WebsiteRow]:
    """One site, whichever account created it, or None."""
    found = _query(
        "SELECT id, user_id, name, short_name, published_at, created_at"
        " FROM websites WHERE id = ?",
        (website_id,)
    )
    if len(found) == 0:
        return None
    return found[0]


def insert_website(
    user_id: int,
    name: str,
    short_name: str,
    created_at: str
) -> Optional[WebsiteRow]:
    """Insert a site. None when the short name is already taken."""
    conn = get_conn()
    try:
        cursor = conn.execute(
            "INSERT INTO websites"
            " (user_id, name, short_name, published_at, created_at)"
            " VALUES (?, ?, ?, NULL, ?)",
            (user_id, name, short_name, created_at)
        )
        conn.commit()
        website_id = cursor.lastrowid
    except sqlite3.IntegrityError:
        conn.rollback()
        return None
    finally:
        conn.close()
    return find_website(user_id, website_id)


def update_website_name(user_id: int, website_id: int, name: str) -> bool:
    """Rename one owned site. False when that account has no such row."""
    conn = get_conn()
    try:
        cursor = conn.execute(
            "UPDATE websites SET name = ? WHERE user_id = ? AND id = ?",
            (name, user_id, website_id)
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def update_published_at(
    user_id: int,
    website_id: int,
    published_at: str
) -> bool:
    """Record an accepted upload. False when the row is not owned."""
    conn = get_conn()
    try:
        cursor = conn.execute(
            "UPDATE websites SET published_at = ?"
            " WHERE user_id = ? AND id = ?",
            (published_at, user_id, website_id)
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def delete_website_row(user_id: int, website_id: int) -> bool:
    """Remove one owned row. False when that account has no such row."""
    conn = get_conn()
    try:
        cursor = conn.execute(
            "DELETE FROM websites WHERE user_id = ? AND id = ?",
            (user_id, website_id)
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def get_db_version(conn) -> Optional[tuple]:
    """Current schema version, or None when the schema is not yet created."""
    try:
        row = conn.execute(
            "SELECT version FROM versions ORDER BY id DESC LIMIT 1"
        ).fetchone()
    except sqlite3.OperationalError:
        return None
    if row is None:
        raise Exception(
            "Could not read the websites database version. This is fatal."
        )
    return tuple(int(part) for part in row[0].split("."))


def create_version_1_0_0(conn, version):
    """Create the websites schema.

    Returns without doing anything when the database is already at this
    version or beyond.
    """
    if version is not None and version >= (1, 0, 0):
        return

    conn.executescript(
        """
        CREATE TABLE versions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            version TEXT NOT NULL,
            create_date TIMESTAMP NOT NULL
        );

        -- One row per site. user_id is a BOSS account, which lives in the
        -- Swift database, so there is no REFERENCES clause. The index is
        -- still required.
        -- published_at is null until the first zip is accepted.
        CREATE TABLE websites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            short_name TEXT NOT NULL,
            published_at TIMESTAMP,
            created_at TIMESTAMP NOT NULL,
            UNIQUE (short_name)
        );

        CREATE INDEX websites_user_id ON websites (user_id);
        """
    )
    conn.execute(
        "INSERT INTO versions (version, create_date)"
        " VALUES (?, datetime('now'))",
        (CURRENT_VERSION,)
    )
    conn.commit()


def create_schema(conn):
    """Bring a connection up to the current schema, whatever version it is at.

    bin/check-db runs this into an empty database to see what the schema
    declares, so this is the one definition of that.
    """
    version = get_db_version(conn)
    create_version_1_0_0(conn, version)


def start_database():
    """Create the database when it is missing, and bring it up to the schema."""
    path = get_db_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = get_conn()
    try:
        logging.info("Websites database version (%s)", get_db_version(conn))
        create_schema(conn)
    finally:
        conn.close()
