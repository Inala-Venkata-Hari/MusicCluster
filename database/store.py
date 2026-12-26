"""Small local SQLite catalog for imported liked tracks."""
import os
import sqlite3
import uuid
from pathlib import Path
from typing import Any


def database_path() -> Path:
    configured = os.environ.get("MUSICCLUSTER_DB")
    return Path(configured) if configured else Path(__file__).with_name("musiccluster.sqlite3")


def connect() -> sqlite3.Connection:
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    return connection


def initialize() -> None:
    with connect() as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("""
            CREATE TABLE IF NOT EXISTS tracks (
                video_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                artist TEXT,
                album TEXT,
                duration_seconds INTEGER,
                imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS clusters (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                playlist_id TEXT,
                playlist_provider TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS cluster_tracks (
                cluster_id TEXT NOT NULL REFERENCES clusters(id) ON DELETE CASCADE,
                video_id TEXT NOT NULL REFERENCES tracks(video_id) ON DELETE CASCADE,
                PRIMARY KEY (cluster_id, video_id)
            )
        """)
        columns = {row["name"] for row in db.execute("PRAGMA table_info(clusters)")}
        if "playlist_provider" not in columns:
            db.execute("ALTER TABLE clusters ADD COLUMN playlist_provider TEXT")
        db.execute("""
            CREATE TABLE IF NOT EXISTS published_items (
                cluster_id TEXT NOT NULL REFERENCES clusters(id) ON DELETE CASCADE,
                video_id TEXT NOT NULL REFERENCES tracks(video_id) ON DELETE CASCADE,
                PRIMARY KEY (cluster_id, video_id)
            )
        """)


def import_tracks(tracks: list[dict[str, Any]]) -> int:
    with connect() as db:
        db.executemany("""
            INSERT INTO tracks (video_id, title, artist, album, duration_seconds)
            VALUES (:video_id, :title, :artist, :album, :duration_seconds)
            ON CONFLICT(video_id) DO UPDATE SET
                title=excluded.title,
                artist=excluded.artist,
                album=excluded.album,
                duration_seconds=excluded.duration_seconds,
                imported_at=CURRENT_TIMESTAMP
        """, tracks)
        total = db.execute("SELECT COUNT(*) FROM tracks").fetchone()[0]
    return total


def list_tracks() -> list[dict[str, Any]]:
    with connect() as db:
        rows = db.execute("""
            SELECT video_id, title, artist, album, duration_seconds, imported_at
            FROM tracks ORDER BY title COLLATE NOCASE
        """).fetchall()
    return [dict(row) for row in rows]


def list_unassigned_tracks() -> list[dict[str, Any]]:
    with connect() as db:
        rows = db.execute("""
            SELECT t.video_id, t.title, t.artist, t.album, t.duration_seconds, t.imported_at
            FROM tracks t
            WHERE NOT EXISTS (
                SELECT 1 FROM cluster_tracks ct WHERE ct.video_id=t.video_id
            )
            ORDER BY t.imported_at, t.title COLLATE NOCASE
        """).fetchall()
    return [dict(row) for row in rows]


def save_clusters(groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    with connect() as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("DELETE FROM clusters")
        saved = []
        for group in groups:
            cluster_id = uuid.uuid4().hex
            db.execute("INSERT INTO clusters (id, name) VALUES (?, ?)", (cluster_id, group["name"]))
            db.executemany(
                "INSERT INTO cluster_tracks (cluster_id, video_id) VALUES (?, ?)",
                [(cluster_id, track["video_id"]) for track in group["tracks"]],
            )
            saved.append({"id": cluster_id, "name": group["name"], "playlist_id": None,
                          "playlist_provider": None,
                          "tracks": group["tracks"]})
    return saved


def list_clusters() -> list[dict[str, Any]]:
    with connect() as db:
        clusters = db.execute("""
            SELECT id, name, playlist_id, playlist_provider
            FROM clusters ORDER BY created_at, name
        """).fetchall()
        result = []
        for cluster in clusters:
            tracks = db.execute("""
                SELECT t.video_id, t.title, t.artist, t.album, t.duration_seconds
                FROM cluster_tracks ct JOIN tracks t ON t.video_id=ct.video_id
                WHERE ct.cluster_id=? ORDER BY t.title COLLATE NOCASE
            """, (cluster["id"],)).fetchall()
            result.append({**dict(cluster), "tracks": [dict(track) for track in tracks]})
    return result


def rename_cluster(cluster_id: str, name: str) -> bool:
    with connect() as db:
        result = db.execute("UPDATE clusters SET name=? WHERE id=?", (name, cluster_id))
    return result.rowcount == 1


def assign_track_to_cluster(video_id: str, cluster_id: str) -> bool:
    with connect() as db:
        exists = db.execute("SELECT 1 FROM clusters WHERE id=?", (cluster_id,)).fetchone()
        track = db.execute("SELECT 1 FROM tracks WHERE video_id=?", (video_id,)).fetchone()
        if not exists or not track:
            return False
        db.execute("INSERT OR IGNORE INTO cluster_tracks (cluster_id, video_id) VALUES (?, ?)",
                   (cluster_id, video_id))
    return True


def create_single_track_cluster(video_id: str, name: str) -> dict[str, str] | None:
    cluster_id = uuid.uuid4().hex
    with connect() as db:
        track = db.execute("SELECT 1 FROM tracks WHERE video_id=?", (video_id,)).fetchone()
        if not track:
            return None
        db.execute("INSERT INTO clusters (id, name) VALUES (?, ?)", (cluster_id, name))
        db.execute("INSERT INTO cluster_tracks (cluster_id, video_id) VALUES (?, ?)",
                   (cluster_id, video_id))
    return {"id": cluster_id, "name": name}


def set_cluster_playlist(cluster_id: str, playlist_id: str, provider: str) -> None:
    with connect() as db:
        db.execute("UPDATE clusters SET playlist_id=?, playlist_provider=? WHERE id=?",
                   (playlist_id, provider, cluster_id))


def published_track_ids(cluster_id: str) -> set[str]:
    with connect() as db:
        rows = db.execute("SELECT video_id FROM published_items WHERE cluster_id=?", (cluster_id,)).fetchall()
    return {row["video_id"] for row in rows}


def mark_track_published(cluster_id: str, video_id: str) -> None:
    with connect() as db:
        db.execute("INSERT OR IGNORE INTO published_items (cluster_id, video_id) VALUES (?, ?)",
                   (cluster_id, video_id))
