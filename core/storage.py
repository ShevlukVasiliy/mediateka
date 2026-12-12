"""Thread-safe short-lived tracklist cache and download receipt store."""

import json
import os
import sqlite3
import time
from pathlib import Path

DB_PATH = Path(
    os.environ.get("MEDIATEKA_DB", "~/.cache/mediateka/library.sqlite3")
).expanduser()


class Storage:
    def __init__(self, path=None):
        self.path = Path(path or DB_PATH)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS tracklists (
                    album_id TEXT PRIMARY KEY, updated REAL NOT NULL, data TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS library_index (
                    root TEXT NOT NULL, artist TEXT NOT NULL, path TEXT NOT NULL,
                    album TEXT NOT NULL, title TEXT NOT NULL, disc INTEGER, number INTEGER,
                    PRIMARY KEY(root, artist, path)
                );
                CREATE TABLE IF NOT EXISTS imports (
                    album_id TEXT NOT NULL, disc INTEGER NOT NULL, number INTEGER NOT NULL,
                    title TEXT NOT NULL, destination TEXT NOT NULL, imported_at REAL NOT NULL DEFAULT 0,
                    PRIMARY KEY(album_id, disc, number, title, destination)
                );
                """
            )

    def connect(self):
        return sqlite3.connect(self.path, timeout=30)

    def get_tracklist(self, album_id, max_age=86400):
        with self.connect() as db:
            row = db.execute(
                "SELECT updated, data FROM tracklists WHERE album_id=?",
                (str(album_id),),
            ).fetchone()
        return json.loads(row[1]) if row and time.time() - row[0] < max_age else None

    def put_tracklist(self, album_id, rows):
        with self.connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO tracklists VALUES (?, ?, ?)",
                (str(album_id), time.time(), json.dumps(rows, ensure_ascii=False)),
            )

    def imported(self, album_id, disc, number, title, destination):
        with self.connect() as db:
            return bool(
                db.execute(
                    "SELECT 1 FROM imports WHERE album_id=? AND disc=? AND number=? AND title=? AND destination=? AND imported_at>?",
                    (
                        str(album_id),
                        disc,
                        number,
                        title,
                        str(destination),
                        time.time() - 86400,
                    ),
                ).fetchone()
            )

    def mark_imported(self, album_id, disc, number, title, destination):
        with self.connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO imports (album_id, disc, number, title, destination, imported_at) VALUES (?, ?, ?, ?, ?, ?)",
                (str(album_id), disc, number, title, str(destination), time.time()),
            )

    def replace_index(self, root, library):
        rows = [
            (
                str(root),
                artist,
                row["path"],
                row["album_key"],
                row["title_key"],
                row["disc"],
                row["number"],
            )
            for artist, entry in library.items()
            for row in entry["records"]
        ]
        with self.connect() as db:
            db.execute("DELETE FROM library_index WHERE root=?", (str(root),))
            db.executemany(
                "INSERT INTO library_index VALUES (?, ?, ?, ?, ?, ?, ?)", rows
            )
