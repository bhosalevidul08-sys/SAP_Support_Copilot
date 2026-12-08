"""Local KB article persistence; edits invalidate approval."""
from __future__ import annotations

import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from .config import get_settings


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    """Open and initialise the local article table lazily."""
    path = get_settings().db_path
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=30)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS kb_articles (
            id INTEGER PRIMARY KEY, incident_id TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('draft','approved')),
            title TEXT NOT NULL, content_md TEXT NOT NULL, prompt_version TEXT NOT NULL,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL, approved_at TEXT)""")
        yield db


def title(content: str) -> str:
    """Extract the article heading."""
    return next((line[2:].strip() for line in content.splitlines()
                 if line.startswith('# ')), 'Untitled draft')


def save(incident_id: str, content: str, prompt_version: str) -> dict[str, Any]:
    """Persist a generated draft."""
    now = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        cursor = db.execute(
            "INSERT INTO kb_articles (incident_id,status,title,content_md,prompt_version,"
            "created_at,updated_at) VALUES (?,'draft',?,?,?,?,?)",
            (incident_id, title(content), content, prompt_version, now, now))
        article_id = int(cursor.lastrowid or 0)
    return get(article_id) or {}


def get(article_id: int) -> dict[str, Any] | None:
    """Read one article."""
    with connect() as db:
        row = db.execute('SELECT * FROM kb_articles WHERE id=?', (article_id,)).fetchone()
    return dict(row) if row else None


#: A draft is superseded once a newer article exists for the same incident -- what a
#: regenerated batch produces. Superseded drafts stay in the table (nothing is deleted
#: and each is still readable by id); the register simply lists the current one.
#: Approved articles are never superseded: a person signed them off.
_CURRENT = ("(status='approved' OR NOT EXISTS (SELECT 1 FROM kb_articles newer "
            "WHERE newer.incident_id=kb_articles.incident_id AND newer.id>kb_articles.id))")


def list_articles(status: str | None = None, *,
                  include_superseded: bool = False) -> list[dict[str, Any]]:
    """List articles, newest first, optionally filtered by status.

    Drafts superseded by a newer article for the same incident are left out unless
    ``include_superseded`` is set.
    """
    clauses = [] if include_superseded else [_CURRENT]
    if status:
        clauses.append('status=?')
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ''
    with connect() as db:
        rows = db.execute(f'SELECT * FROM kb_articles{where} ORDER BY id DESC',
                          (status,) if status else ()).fetchall()
    return [dict(row) for row in rows]


def update(article_id: int, content: str | None = None) -> dict[str, Any] | None:
    """Edit and return to draft, or approve when content is omitted."""
    now = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        if content is None:
            db.execute("UPDATE kb_articles SET status='approved', approved_at=?, updated_at=? "
                       'WHERE id=?', (now, now, article_id))
        else:
            db.execute("UPDATE kb_articles SET content_md=?, title=?, status='draft', "
                       'approved_at=NULL, updated_at=? WHERE id=?',
                       (content, title(content), now, article_id))
    return get(article_id)
