import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from receipts.models import Receipt

DB_PATH = Path("data/receipts.db")


class Store:
    """Receipts in a local SQLite file. A flagged receipt waits for approval."""

    def __init__(self, path: Path = DB_PATH):
        self._path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self._create_table()

    def _create_table(self) -> None:
        with self._connect() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS receipts ("
                "id TEXT PRIMARY KEY, receipt TEXT NOT NULL, "
                "flags TEXT NOT NULL, approved INTEGER NOT NULL)"
            )

    def save(self, r: Receipt, flags: list[str]) -> None:
        """Add the receipt, or replace the one with the same id and its approval."""
        with self._connect() as db:
            db.execute(
                "INSERT INTO receipts VALUES (?, ?, ?, ?) ON CONFLICT (id) DO UPDATE SET "
                "receipt = excluded.receipt, flags = excluded.flags, "
                "approved = excluded.approved",
                (r.id, r.model_dump_json(), json.dumps(flags), not flags),
            )

    def approve(self, id: str) -> None:
        with self._connect() as db:
            changed = db.execute("UPDATE receipts SET approved = 1 WHERE id = ?", (id,))
            if changed.rowcount == 0:
                raise KeyError(id)

    def delete(self, id: str) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM receipts WHERE id = ?", (id,))

    def all(self) -> list[Receipt]:
        return self.approved() + [receipt for receipt, _ in self.pending()]

    def approved(self) -> list[Receipt]:
        return [receipt for receipt, _ in self._read(approved=True)]

    def pending(self) -> list[tuple[Receipt, list[str]]]:
        return self._read(approved=False)

    def _read(self, approved: bool) -> list[tuple[Receipt, list[str]]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT receipt, flags FROM receipts WHERE approved = ? ORDER BY rowid",
                (approved,),
            ).fetchall()
        return [(Receipt.model_validate_json(r), json.loads(flags)) for r, flags in rows]

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        # A connection per action, because Streamlit runs each screen in another thread.
        with closing(sqlite3.connect(self._path)) as db, db:
            yield db


class SessionStore(Store):
    """Receipts in memory, for one visitor of the demo. Nothing is written to disk."""

    def __init__(self):
        # Streamlit runs each screen in another thread, but only one at a time.
        self._db = sqlite3.connect(":memory:", check_same_thread=False)
        self._create_table()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        with self._db:
            yield self._db
