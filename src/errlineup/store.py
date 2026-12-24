"""SQLite storage for AI answers, past runs and human plays."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS answers (
    key TEXT PRIMARY KEY,
    witness TEXT NOT NULL,
    letter TEXT,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    root TEXT NOT NULL,
    created_at REAL NOT NULL,
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS plays (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fingerprint TEXT NOT NULL,
    correct INTEGER NOT NULL,
    created_at REAL NOT NULL
);
"""


class StoreError(Exception):
    """The results database can't be used."""


class Store:
    """Thread-safe, because the dashboard answers requests from several threads."""

    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        if self.path != ":memory:":
            _prepare_folder(Path(self.path).parent)
        self._lock = threading.Lock()
        try:
            self._db = sqlite3.connect(self.path, timeout=30, check_same_thread=False, isolation_level=None)
            version = self._db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                # IMMEDIATE and IF NOT EXISTS, because another errlineup may be doing the same right now.
                self._db.executescript(
                    f"BEGIN IMMEDIATE; {_SCHEMA} PRAGMA user_version = {SCHEMA_VERSION}; COMMIT;")
        except sqlite3.Error as exc:
            raise StoreError(f"can't open the results database {self.path}: {exc}") from exc
        if version > SCHEMA_VERSION:
            self._db.close()
            raise StoreError(
                f"{self.path} was written by a newer errlineup (format {version}, this version reads "
                f"{SCHEMA_VERSION}). Upgrade errlineup or pass a different --db"
            )

    def close(self) -> None:
        self._db.close()

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _run(self, sql: str, args: tuple[object, ...] = ()) -> list[Any]:
        try:
            with self._lock:
                return self._db.execute(sql, args).fetchall()
        except sqlite3.Error as exc:
            raise StoreError(f"the results database {self.path} stopped working: {exc}") from exc

    # AI answers

    def get_answer(self, key: str) -> tuple[bool, str | None]:
        """Return (found, letter). The letter is None when the model gave no usable answer."""
        rows = self._run("SELECT letter FROM answers WHERE key = ?", (key,))
        return (True, rows[0][0]) if rows else (False, None)

    def put_answer(self, key: str, witness: str, letter: str | None) -> None:
        self._run(
            "INSERT OR REPLACE INTO answers (key, witness, letter, created_at) VALUES (?, ?, ?, ?)",
            (key, witness, letter, time.time()),
        )

    # Runs

    def save_run(self, root: str, payload: dict[str, Any]) -> None:
        self._run(
            "INSERT INTO runs (root, created_at, payload) VALUES (?, ?, ?)",
            (root, time.time(), json.dumps(payload)),
        )

    def latest_run(self, root: str) -> dict[str, Any] | None:
        rows = self._run("SELECT payload FROM runs WHERE root = ? ORDER BY id DESC LIMIT 1", (root,))
        return json.loads(rows[0][0]) if rows else None

    # Human plays

    def add_play(self, fingerprint: str, correct: bool) -> None:
        self._run(
            "INSERT INTO plays (fingerprint, correct, created_at) VALUES (?, ?, ?)",
            (fingerprint, int(correct), time.time()),
        )

    def plays(self) -> list[tuple[str, bool]]:
        return [(f, bool(c)) for f, c in self._run("SELECT fingerprint, correct FROM plays ORDER BY id")]


def _prepare_folder(folder: Path) -> None:
    """Create the folder. A folder we create ourselves is kept out of git."""
    if folder.exists():
        return
    try:
        folder.mkdir(parents=True)
        (folder / ".gitignore").write_text("*\n", encoding="utf-8")
    except OSError as exc:
        raise StoreError(f"can't create {folder}: {exc.strerror}") from exc
