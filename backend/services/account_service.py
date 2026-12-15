"""
Optional user accounts, camera associations and personal notifications.

This is an additive feature: the application never requires a login.
Accounts and notifications are stored in a small SQLite database (stdlib
``sqlite3``), kept next to the other runtime results.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import re
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Dict, Iterator, List, Optional

from werkzeug.security import check_password_hash, generate_password_hash

if __package__ and __package__.startswith("backend."):
    from ..config import Config
else:
    from config import Config

logger = logging.getLogger(__name__)

_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
_DB_LOCK = threading.Lock()
_INITIALIZED: set = set()
_SUBSCRIBERS_LOCK = threading.Lock()
_SUBSCRIBERS: Dict[int, List[queue.Queue]] = {}


def db_path() -> str:
    """Resolve the account database path, honouring an explicit override."""
    override = os.environ.get("ACCOUNT_DB_PATH", "").strip()
    if override:
        return override
    return os.path.join(Config.RESULTS_FOLDER, "accounts.db")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect() -> sqlite3.Connection:
    path = db_path()
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def _db() -> Iterator[sqlite3.Connection]:
    conn = _connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    """Create the account tables once per database file."""
    path = db_path()
    with _DB_LOCK:
        if path in _INITIALIZED:
            return
        with _db() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    display_name TEXT,
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS user_cameras (
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    camera_id TEXT NOT NULL,
                    camera_name TEXT,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (user_id, camera_id)
                );
                CREATE TABLE IF NOT EXISTS notifications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    alert_id TEXT,
                    alert_type TEXT NOT NULL,
                    camera_id TEXT,
                    camera_name TEXT,
                    confidence REAL,
                    message TEXT,
                    created_at TEXT NOT NULL,
                    read_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_notifications_user
                    ON notifications(user_id, id DESC);
                """
            )
        _INITIALIZED.add(path)


def _user_dict(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": int(row["id"]),
        "username": row["username"],
        "displayName": row["display_name"],
        "createdAt": row["created_at"],
    }


def _notification_dict(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": int(row["id"]),
        "alertId": row["alert_id"],
        "alertType": row["alert_type"],
        "cameraId": row["camera_id"],
        "cameraName": row["camera_name"] or row["camera_id"],
        "confidence": row["confidence"],
        "message": row["message"],
        "createdAt": row["created_at"],
        "readAt": row["read_at"],
        "read": row["read_at"] is not None,
    }


def _validate_credentials(username: str, password: str) -> str:
    name = (username or "").strip()
    if not _USERNAME_RE.match(name):
        raise ValueError("Username must be 3-32 characters: letters, numbers, dot, dash or underscore.")
    if not isinstance(password, str) or not 6 <= len(password) <= 128:
        raise ValueError("Password must be 6-128 characters.")
    return name


def register_user(username: str, password: str, display_name: Optional[str] = None) -> Dict[str, Any]:
    """Create a user. Raises ValueError on bad input, sqlite3.IntegrityError if taken."""
    init_db()
    name = _validate_credentials(username, password)
    display = (display_name or "").strip() or None
    if display and len(display) > 64:
        raise ValueError("Display name must be at most 64 characters.")
    with _db() as conn:
        cursor = conn.execute(
            "INSERT INTO users (username, display_name, password_hash, created_at) VALUES (?, ?, ?, ?)",
            (name, display, generate_password_hash(password), _now()),
        )
        row = conn.execute("SELECT * FROM users WHERE id = ?", (cursor.lastrowid,)).fetchone()
    logger.info("Account registered: %s", name)
    return _user_dict(row)


def authenticate(username: str, password: str) -> Optional[Dict[str, Any]]:
    init_db()
    with _db() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE username = ?", ((username or "").strip(),)
        ).fetchone()
    if row is None or not check_password_hash(row["password_hash"], password or ""):
        return None
    return _user_dict(row)


def get_user(user_id: int) -> Optional[Dict[str, Any]]:
    init_db()
    with _db() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()
    return _user_dict(row) if row else None


def list_user_cameras(user_id: int) -> List[Dict[str, Any]]:
    init_db()
    with _db() as conn:
        rows = conn.execute(
            "SELECT camera_id, camera_name, created_at FROM user_cameras "
            "WHERE user_id = ? ORDER BY camera_id",
            (int(user_id),),
        ).fetchall()
    return [
        {"cameraId": r["camera_id"], "cameraName": r["camera_name"] or r["camera_id"], "createdAt": r["created_at"]}
        for r in rows
    ]


def add_user_camera(user_id: int, camera_id: str, camera_name: Optional[str] = None) -> Dict[str, Any]:
    init_db()
    camera = (camera_id or "").strip()
    if not camera or len(camera) > 200:
        raise ValueError("A camera id is required.")
    name = (camera_name or "").strip() or camera
    if len(name) > 200:
        raise ValueError("Camera name is too long.")
    with _db() as conn:
        conn.execute(
            "INSERT INTO user_cameras (user_id, camera_id, camera_name, created_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(user_id, camera_id) DO UPDATE SET camera_name = excluded.camera_name",
            (int(user_id), camera, name, _now()),
        )
        row = conn.execute(
            "SELECT camera_id, camera_name, created_at FROM user_cameras WHERE user_id = ? AND camera_id = ?",
            (int(user_id), camera),
        ).fetchone()
    return {"cameraId": row["camera_id"], "cameraName": row["camera_name"] or row["camera_id"], "createdAt": row["created_at"]}


def remove_user_camera(user_id: int, camera_id: str) -> bool:
    init_db()
    with _db() as conn:
        cursor = conn.execute(
            "DELETE FROM user_cameras WHERE user_id = ? AND camera_id = ?",
            (int(user_id), (camera_id or "").strip()),
        )
    return cursor.rowcount > 0


# ---------------------------------------------------------------------
# Notifications
# ---------------------------------------------------------------------

def _publish(user_id: int, payload: Dict[str, Any]) -> None:
    with _SUBSCRIBERS_LOCK:
        queues = list(_SUBSCRIBERS.get(int(user_id), ()))
    for item in queues:
        try:
            item.put_nowait(payload)
        except queue.Full:
            logger.warning("Notification queue full for user %s; dropping oldest item.", user_id)
            try:
                item.get_nowait()
                item.put_nowait(payload)
            except queue.Empty:
                pass


def notify_camera_alert(alert: Dict[str, Any]) -> int:
    """
    Persist a personal notification for every user associated with the
    alert's camera. Returns the number of notifications created.

    Never raises for missing associations; storage errors are the caller's
    responsibility to guard so live monitoring is unaffected.
    """
    init_db()
    camera_id = str(alert.get("camera_id") or alert.get("source") or "").strip()
    if not camera_id:
        return 0
    alert_type = str(alert.get("anomaly_type") or alert.get("type") or "Alert")
    confidence = alert.get("confidence")
    confidence = float(confidence) if confidence is not None else None
    alert_id = str(alert.get("id") or alert.get("event_id") or uuid.uuid4())
    created = alert.get("timestamp") or _now()

    with _db() as conn:
        associations = conn.execute(
            "SELECT user_id, camera_name FROM user_cameras WHERE lower(camera_id) = lower(?)",
            (camera_id,),
        ).fetchall()
        if not associations:
            return 0
        created_count = 0
        for assoc in associations:
            camera_name = assoc["camera_name"] or camera_id
            message = (
                f"{alert_type} detected on {camera_name}"
                + (f" with {confidence:.1%} confidence" if confidence is not None else "")
            )
            cursor = conn.execute(
                "INSERT INTO notifications "
                "(user_id, alert_id, alert_type, camera_id, camera_name, confidence, message, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (int(assoc["user_id"]), alert_id, alert_type, camera_id, camera_name,
                 confidence, message, created),
            )
            row = conn.execute("SELECT * FROM notifications WHERE id = ?", (cursor.lastrowid,)).fetchone()
            _publish(int(assoc["user_id"]), _notification_dict(row))
            created_count += 1
    logger.info("Created %d personal notification(s) for camera %s.", created_count, camera_id)
    return created_count


def list_notifications(user_id: int, limit: int = 100, unread_only: bool = False) -> List[Dict[str, Any]]:
    init_db()
    limit = max(1, min(int(limit or 100), 500))
    query = "SELECT * FROM notifications WHERE user_id = ?"
    params: List[Any] = [int(user_id)]
    if unread_only:
        query += " AND read_at IS NULL"
    query += " ORDER BY id DESC LIMIT ?"
    params.append(limit)
    with _db() as conn:
        rows = conn.execute(query, params).fetchall()
    return [_notification_dict(r) for r in rows]


def unread_count(user_id: int) -> int:
    init_db()
    with _db() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS total FROM notifications WHERE user_id = ? AND read_at IS NULL",
            (int(user_id),),
        ).fetchone()
    return int(row["total"])


def mark_notification_read(user_id: int, notification_id: int) -> Optional[Dict[str, Any]]:
    init_db()
    with _db() as conn:
        conn.execute(
            "UPDATE notifications SET read_at = ? WHERE id = ? AND user_id = ? AND read_at IS NULL",
            (_now(), int(notification_id), int(user_id)),
        )
        row = conn.execute(
            "SELECT * FROM notifications WHERE id = ? AND user_id = ?",
            (int(notification_id), int(user_id)),
        ).fetchone()
    return _notification_dict(row) if row else None


def mark_all_notifications_read(user_id: int) -> int:
    init_db()
    with _db() as conn:
        cursor = conn.execute(
            "UPDATE notifications SET read_at = ? WHERE user_id = ? AND read_at IS NULL",
            (_now(), int(user_id)),
        )
    return int(cursor.rowcount)


def subscribe(user_id: int) -> queue.Queue:
    """Register an in-process subscriber for real-time delivery."""
    item: queue.Queue = queue.Queue(maxsize=100)
    with _SUBSCRIBERS_LOCK:
        _SUBSCRIBERS.setdefault(int(user_id), []).append(item)
    return item


def unsubscribe(user_id: int, item: queue.Queue) -> None:
    with _SUBSCRIBERS_LOCK:
        items = _SUBSCRIBERS.get(int(user_id), [])
        if item in items:
            items.remove(item)
        if not items:
            _SUBSCRIBERS.pop(int(user_id), None)


def encode_sse(payload: Dict[str, Any], event: str = "notification") -> str:
    return f"event: {event}\ndata: {json.dumps(payload)}\n\n"
