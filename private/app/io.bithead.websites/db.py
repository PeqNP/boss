#
# Websites database.
#
# One row is one site. The files live under public/s/<short-name>/, not in
# this database. published_at stays null until the first zip is accepted.
#

import logging
import os
import sqlite3

from typing import Optional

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
