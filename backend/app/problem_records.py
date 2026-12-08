"""Local recurring-problem records and revision approval."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from sqlite3 import Connection
from typing import Iterator

from .kb import connect, title
from .schemas import ProblemRecord, ProblemRecordStatus


@contextmanager
def _connect() -> Iterator[Connection]:
    with connect() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS problem_records (
            id INTEGER PRIMARY KEY, problem_id TEXT NOT NULL UNIQUE,
            status TEXT NOT NULL CHECK(status IN ('draft','approved')),
            title TEXT NOT NULL, content_md TEXT NOT NULL,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL, approved_at TEXT)""")
        yield db


def create(problem_id: str, content: str) -> ProblemRecord:
    """Create a single record per candidate, preserving existing revisions."""
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as db:
        db.execute("""INSERT INTO problem_records
            (problem_id, status, title, content_md, created_at, updated_at)
            VALUES (?, 'draft', ?, ?, ?, ?) ON CONFLICT(problem_id) DO NOTHING""",
                   (problem_id, title(content), content, now, now))
        row = db.execute('SELECT * FROM problem_records WHERE problem_id=?',
                         (problem_id,)).fetchone()
        return ProblemRecord(**dict(row))


def list_records(status: ProblemRecordStatus | None) -> list[ProblemRecord]:
    """List current records, optionally filtered by approval state."""
    with _connect() as db:
        sql = 'SELECT * FROM problem_records'
        where = ' WHERE status=?' if status else ''
        rows = db.execute(sql + where + ' ORDER BY id DESC', (status,) if status else ())
        return [ProblemRecord(**dict(row)) for row in rows]


def update(record_id: int, content: str | None = None) -> ProblemRecord | None:
    """Approve the current revision, or save an edit and return it to draft."""
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as db:
        if content is None:
            db.execute("UPDATE problem_records SET status='approved', approved_at=?, updated_at=? "
                       "WHERE id=? AND status='draft'", (now, now, record_id))
        else:
            db.execute("UPDATE problem_records SET content_md=?, title=?, status='draft', "
                       'approved_at=NULL, updated_at=? WHERE id=?',
                       (content, title(content), now, record_id))
        row = db.execute('SELECT * FROM problem_records WHERE id=?', (record_id,)).fetchone()
        return ProblemRecord(**dict(row)) if row else None
