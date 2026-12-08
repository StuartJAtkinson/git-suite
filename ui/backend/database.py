import os
from pathlib import Path

import aiosqlite

# All persistent state (this file + plan.json + grouping.json) lives under one
# directory (GIT_SUITE_HOME). Defaults to ~/.git-suite.
_HOME = Path(os.environ.get("GIT_SUITE_HOME", str(Path.home() / ".git-suite")))
DB_PATH = _HOME / "state.db"


async def init_db() -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript("""
            CREATE TABLE IF NOT EXISTS scan_meta (
                scan_id    TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,  -- dead: no sessions any more, '' on insert (NOT NULL on existing DBs)
                repo_count INTEGER,
                started_at TEXT DEFAULT (datetime('now')),
                finished_at TEXT
            );

            -- Latest snapshot of the repos the user owns (replaced by /api/refresh).
            CREATE TABLE IF NOT EXISTS repos (
                scan_id    TEXT NOT NULL,
                name       TEXT NOT NULL,
                full_name  TEXT,
                aim        TEXT,
                url        TEXT,
                visibility TEXT,
                language   TEXT,
                stars      INTEGER,
                is_fork    INTEGER,
                pushed_at  TEXT,
                topics     TEXT,       -- JSON array of strings
                archived   INTEGER,    -- 0/1
                size       INTEGER,    -- KB
                PRIMARY KEY (scan_id, name)
            );

            -- Latest snapshot of the repos the user starred (replaced by /api/refresh).
            CREATE TABLE IF NOT EXISTS starred_repo (
                full_name  TEXT PRIMARY KEY,   -- owner/name
                name       TEXT NOT NULL,
                owner      TEXT NOT NULL,
                description TEXT,
                topics     TEXT,               -- JSON array of strings
                language   TEXT,
                stars      INTEGER,
                pushed_at  TEXT,
                archived   INTEGER,            -- 0/1
                url        TEXT,
                fetched_at TEXT DEFAULT (datetime('now'))
            );
        """)
        await db.commit()


async def get_db():
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        yield db
