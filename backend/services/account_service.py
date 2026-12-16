"""
Optional user accounts, camera associations and personal notifications.

This is an additive feature: the application never requires a login.
Accounts and notifications are stored in a small SQLite database (stdlib
``sqlite3``), kept next to the other runtime results.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import queue
import re
import secrets
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterator, List, Optional

from werkzeug.security import check_password_hash, generate_password_hash

if __package__ and __package__.startswith("backend."):
    from ..config import Config
else:
    from config import Config

logger = logging.getLogger(__name__)

_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_E164_RE = re.compile(r"^\+[1-9]\d{7,14}$")
_USER_MIGRATIONS = {
    "full_name": "TEXT",
    "email": "TEXT",
    "mobile_number": "TEXT",
    "whatsapp_number": "TEXT",
    "country_code": "TEXT DEFAULT '+91'",
    "same_whatsapp": "INTEGER NOT NULL DEFAULT 1",
    "email_verified": "INTEGER NOT NULL DEFAULT 0",
    "phone_verified": "INTEGER NOT NULL DEFAULT 0",
    "whatsapp_verified": "INTEGER NOT NULL DEFAULT 0",
    "email_token_hash": "TEXT",
    "email_token_expires": "TEXT",
    "phone_otp_hash": "TEXT",
    "phone_otp_expires": "TEXT",
    "whatsapp_otp_hash": "TEXT",
    "whatsapp_otp_expires": "TEXT",
}
_OTP_LOCK = threading.Lock()
_LAST_OTP_AT: Dict[int, float] = {}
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
                CREATE TABLE IF NOT EXISTS notification_preferences (
                    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                    sms_enabled INTEGER NOT NULL DEFAULT 0,
                    whatsapp_enabled INTEGER NOT NULL DEFAULT 0,
                    email_enabled INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT
                );
                CREATE TABLE IF NOT EXISTS channel_notifications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT NOT NULL,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    channel TEXT NOT NULL,
                    recipient TEXT,
                    event_type TEXT,
                    camera_id TEXT,
                    confidence REAL,
                    status TEXT NOT NULL,
                    provider_message_id TEXT,
                    created_at TEXT NOT NULL,
                    sent_at TEXT,
                    error TEXT,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    UNIQUE(event_id, user_id, channel)
                );
                CREATE INDEX IF NOT EXISTS idx_channel_notifications_user
                    ON channel_notifications(user_id, id DESC);
                """
            )
            # Safe migration for databases created before contact support.
            existing = {row["name"] for row in conn.execute("PRAGMA table_info(users)")}
            for column, definition in _USER_MIGRATIONS.items():
                if column not in existing:
                    conn.execute(f"ALTER TABLE users ADD COLUMN {column} {definition}")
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


def _validate_email(email: Optional[str]) -> Optional[str]:
    value = (email or "").strip()
    if not value:
        return None
    if len(value) > 254 or not _EMAIL_RE.match(value):
        raise ValueError("Enter a valid email address.")
    return value


def normalize_phone(country_code: Optional[str], number: Optional[str]) -> Optional[str]:
    """Normalize a phone number to E.164. National numbers need a country code."""
    raw = (number or "").strip()
    if not raw:
        return None
    digits = re.sub(r"\D", "", raw)
    if raw.startswith("+"):
        candidate = "+" + digits
    else:
        cc = re.sub(r"\D", "", country_code or "")
        if not cc:
            raise ValueError("A country code is required for a national phone number.")
        if digits.startswith("0"):
            digits = digits.lstrip("0")
        candidate = "+" + cc + digits
    if not _E164_RE.match(candidate):
        raise ValueError("Phone numbers must use international E.164 format, e.g. +919876543210.")
    return candidate


def register_user(
    username: str,
    password: str,
    display_name: Optional[str] = None,
    *,
    full_name: Optional[str] = None,
    email: Optional[str] = None,
    mobile_number: Optional[str] = None,
    whatsapp_number: Optional[str] = None,
    country_code: Optional[str] = None,
) -> Dict[str, Any]:
    """Create a user. Raises ValueError on bad input, sqlite3.IntegrityError if taken."""
    init_db()
    name = _validate_credentials(username, password)
    display = (display_name or "").strip() or None
    if display and len(display) > 64:
        raise ValueError("Display name must be at most 64 characters.")
    full = (full_name or "").strip() or None
    if full and len(full) > 128:
        raise ValueError("Full name must be at most 128 characters.")
    mail = _validate_email(email)
    cc = (country_code or "+91").strip() or "+91"
    mobile = normalize_phone(cc, mobile_number)
    whatsapp = normalize_phone(cc, whatsapp_number) if whatsapp_number else mobile
    with _db() as conn:
        cursor = conn.execute(
            "INSERT INTO users (username, display_name, password_hash, created_at, full_name, email, "
            "mobile_number, whatsapp_number, country_code) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (name, display, generate_password_hash(password), _now(), full, mail,
             mobile, whatsapp, cc),
        )
        row = conn.execute("SELECT * FROM users WHERE id = ?", (cursor.lastrowid,)).fetchone()
        conn.execute(
            "INSERT OR IGNORE INTO notification_preferences (user_id, sms_enabled, whatsapp_enabled, email_enabled, updated_at) "
            "VALUES (?, 0, 0, 0, ?)",
            (cursor.lastrowid, _now()),
        )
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


def camera_display_name(user_id: int, camera_id: Optional[str]) -> Optional[str]:
    init_db()
    with _db() as conn:
        row = conn.execute(
            "SELECT camera_name FROM user_cameras WHERE user_id = ? AND lower(camera_id) = lower(?)",
            (int(user_id), str(camera_id or "")),
        ).fetchone()
    if row and row["camera_name"]:
        return row["camera_name"]
    return camera_id


def reset_otp_rate_limit() -> None:
    """Testing helper: clear the OTP resend throttle."""
    with _OTP_LOCK:
        _LAST_OTP_AT.clear()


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


# ---------------------------------------------------------------------
# Contact profile, verification and notification preferences
# ---------------------------------------------------------------------

def _hash_secret(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _preferences_row(conn: sqlite3.Connection, user_id: int) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM notification_preferences WHERE user_id = ?", (int(user_id),)
    ).fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO notification_preferences "
            "(user_id, sms_enabled, whatsapp_enabled, email_enabled, updated_at) VALUES (?, 0, 0, 0, ?)",
            (int(user_id), _now()),
        )
        row = conn.execute(
            "SELECT * FROM notification_preferences WHERE user_id = ?", (int(user_id),)
        ).fetchone()
    return row


def get_profile(user_id: int) -> Optional[Dict[str, Any]]:
    """The signed-in user's own contact, verification and preference state."""
    init_db()
    with _db() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()
        if row is None:
            return None
        prefs = _preferences_row(conn, user_id)
    return {
        "user": _user_dict(row),
        "contact": {
            "fullName": row["full_name"],
            "email": row["email"],
            "mobileNumber": row["mobile_number"],
            "whatsappNumber": row["whatsapp_number"],
            "countryCode": row["country_code"] or "+91",
            "sameWhatsapp": bool(row["same_whatsapp"]),
        },
        "verification": {
            "email": bool(row["email_verified"]),
            "phone": bool(row["phone_verified"]),
            "whatsapp": bool(row["whatsapp_verified"]),
        },
        "preferences": {
            "sms": bool(prefs["sms_enabled"]),
            "whatsapp": bool(prefs["whatsapp_enabled"]),
            "email": bool(prefs["email_enabled"]),
        },
    }


def update_profile(user_id: int, data: Dict[str, Any]) -> Dict[str, Any]:
    """Update contact details, resetting verification for changed values."""
    init_db()
    with _db() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()
        if row is None:
            raise ValueError("Account not found.")

        email = _validate_email(data["email"]) if "email" in data else row["email"]
        country = str(data.get("countryCode", row["country_code"] or "+91")).strip() or "+91"
        mobile = normalize_phone(country, data["mobileNumber"]) if "mobileNumber" in data else row["mobile_number"]
        same = bool(data.get("sameWhatsapp", row["same_whatsapp"]))
        if same:
            whatsapp = mobile
        elif "whatsappNumber" in data:
            whatsapp = normalize_phone(country, data["whatsappNumber"])
        else:
            whatsapp = row["whatsapp_number"]

        full_name = str(data.get("fullName", row["full_name"] or "")).strip() or None
        if full_name and len(full_name) > 128:
            raise ValueError("Full name must be at most 128 characters.")

        email_changed = (email or "") != (row["email"] or "")
        phone_changed = mobile != row["mobile_number"]
        whatsapp_changed = whatsapp != row["whatsapp_number"]

        conn.execute(
            "UPDATE users SET full_name=?, email=?, country_code=?, mobile_number=?, whatsapp_number=?, "
            "same_whatsapp=?, email_verified=?, phone_verified=?, whatsapp_verified=?, "
            "email_token_hash=?, email_token_expires=?, phone_otp_hash=?, phone_otp_expires=?, "
            "whatsapp_otp_hash=?, whatsapp_otp_expires=? WHERE id=?",
            (
                full_name, email, country, mobile, whatsapp, 1 if same else 0,
                0 if email_changed else row["email_verified"],
                0 if phone_changed else row["phone_verified"],
                0 if whatsapp_changed else row["whatsapp_verified"],
                None if email_changed else row["email_token_hash"],
                None if email_changed else row["email_token_expires"],
                None if phone_changed else row["phone_otp_hash"],
                None if phone_changed else row["phone_otp_expires"],
                None if whatsapp_changed else row["whatsapp_otp_hash"],
                None if whatsapp_changed else row["whatsapp_otp_expires"],
                int(user_id),
            ),
        )
    profile = get_profile(user_id)
    assert profile is not None
    return profile


def set_preferences(
    user_id: int,
    *,
    sms: Optional[bool] = None,
    whatsapp: Optional[bool] = None,
    email: Optional[bool] = None,
) -> Dict[str, bool]:
    init_db()
    with _db() as conn:
        prefs = _preferences_row(conn, user_id)
        conn.execute(
            "UPDATE notification_preferences SET sms_enabled=?, whatsapp_enabled=?, email_enabled=?, "
            "updated_at=? WHERE user_id=?",
            (
                int(prefs["sms_enabled"] if sms is None else sms),
                int(prefs["whatsapp_enabled"] if whatsapp is None else whatsapp),
                int(prefs["email_enabled"] if email is None else email),
                _now(), int(user_id),
            ),
        )
    profile = get_profile(user_id)
    assert profile is not None
    return profile["preferences"]


def start_email_verification(user_id: int, verify_base_url: str) -> Dict[str, Any]:
    """Create a secure, expiring verification link and email it."""
    init_db()
    with _db() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()
        if row is None:
            raise ValueError("Account not found.")
        if not row["email"]:
            raise ValueError("Add an email address first.")
        if row["email_verified"]:
            return {"status": "already_verified"}
        token = secrets.token_urlsafe(32)
        expires = (datetime.now(timezone.utc) + timedelta(seconds=Config.EMAIL_VERIFY_TTL_SECONDS)).isoformat()
        conn.execute(
            "UPDATE users SET email_token_hash=?, email_token_expires=? WHERE id=?",
            (_hash_secret(token), expires, int(user_id)),
        )

    if __package__ and __package__.startswith("backend."):
        from .email_service import send_email
        from .notification_templates import build_verification_email
    else:
        from services.email_service import send_email
        from services.notification_templates import build_verification_email

    url = f"{verify_base_url.rstrip('/')}/api/account/verify-email/{token}"
    subject, html, text = build_verification_email(
        row["full_name"] or row["username"], url, max(1, Config.EMAIL_VERIFY_TTL_SECONDS // 3600)
    )
    result = send_email(row["email"], subject, html, text)
    return {"status": result.status, "detail": result.detail, "expiresAt": expires}


def verify_email_token(token: str) -> Optional[Dict[str, Any]]:
    init_db()
    with _db() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE email_token_hash = ? AND email_token_expires > ?",
            (_hash_secret(token or ""), _now()),
        ).fetchone()
        if row is None:
            return None
        conn.execute(
            "UPDATE users SET email_verified=1, email_token_hash=NULL, email_token_expires=NULL WHERE id=?",
            (row["id"],),
        )
    return _user_dict(row)


def start_otp(user_id: int, channel: str) -> Dict[str, Any]:
    """Generate and send a 6-digit OTP for phone or WhatsApp verification."""
    if channel not in ("phone", "whatsapp"):
        raise ValueError("channel must be 'phone' or 'whatsapp'")
    init_db()
    number_key, verified_key, hash_key, expires_key = (
        ("mobile_number", "phone_verified", "phone_otp_hash", "phone_otp_expires")
        if channel == "phone" else
        ("whatsapp_number", "whatsapp_verified", "whatsapp_otp_hash", "whatsapp_otp_expires")
    )
    with _db() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()
        if row is None:
            raise ValueError("Account not found.")
        if row[verified_key]:
            return {"status": "already_verified"}
        number = row[number_key]
        if not number:
            raise ValueError(f"Add a {channel} number first.")

        with _OTP_LOCK:
            elapsed = time.monotonic() - _LAST_OTP_AT.get(int(user_id), 0.0)
            if elapsed < Config.OTP_RESEND_SECONDS:
                raise ValueError(f"Please wait {int(Config.OTP_RESEND_SECONDS - elapsed) + 1}s before requesting another code.")
            _LAST_OTP_AT[int(user_id)] = time.monotonic()

        code = f"{secrets.randbelow(1_000_000):06d}"
        expires = (datetime.now(timezone.utc) + timedelta(seconds=Config.OTP_TTL_SECONDS)).isoformat()
        conn.execute(
            f"UPDATE users SET {hash_key}=?, {expires_key}=? WHERE id=?",
            (_hash_secret(code), expires, int(user_id)),
        )

    if __package__ and __package__.startswith("backend."):
        from .sms_service import send_sms
        from .whatsapp_service import send_whatsapp
    else:
        from services.sms_service import send_sms
        from services.whatsapp_service import send_whatsapp

    message = (
        f"VeoNex verification code: {code}. "
        f"Expires in {max(1, Config.OTP_TTL_SECONDS // 60)} minutes. Do not share it."
    )
    result = send_sms(number, message) if channel == "phone" else send_whatsapp(number, message)
    return {"status": result.status, "detail": result.detail, "expiresAt": expires}


def verify_otp(user_id: int, channel: str, code: str) -> bool:
    if channel not in ("phone", "whatsapp"):
        raise ValueError("channel must be 'phone' or 'whatsapp'")
    init_db()
    hash_key, expires_key, verified_key = (
        ("phone_otp_hash", "phone_otp_expires", "phone_verified")
        if channel == "phone" else
        ("whatsapp_otp_hash", "whatsapp_otp_expires", "whatsapp_verified")
    )
    with _db() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()
        if row is None:
            raise ValueError("Account not found.")
        if row[verified_key]:
            return True
        if not row[hash_key] or not row[expires_key] or row[expires_key] < _now():
            raise ValueError("The verification code expired. Request a new one.")
        if not hmac.compare_digest(row[hash_key], _hash_secret(str(code or "").strip())):
            raise ValueError("Incorrect verification code.")
        conn.execute(
            f"UPDATE users SET {verified_key}=1, {hash_key}=NULL, {expires_key}=NULL WHERE id=?",
            (int(user_id),),
        )
    return True


def notification_targets(camera_id: str) -> List[Dict[str, Any]]:
    """Users associated with a camera, with their verified contacts and preferences."""
    init_db()
    with _db() as conn:
        rows = conn.execute(
            "SELECT DISTINCT u.id AS user_id, u.username, u.full_name, u.email, u.email_verified, "
            "u.mobile_number, u.phone_verified, u.whatsapp_number, u.whatsapp_verified, uc.camera_name, "
            "COALESCE(p.sms_enabled, 0) AS sms_enabled, COALESCE(p.whatsapp_enabled, 0) AS whatsapp_enabled, "
            "COALESCE(p.email_enabled, 0) AS email_enabled "
            "FROM user_cameras uc JOIN users u ON u.id = uc.user_id "
            "LEFT JOIN notification_preferences p ON p.user_id = u.id "
            "WHERE lower(uc.camera_id) = lower(?)",
            (str(camera_id or "").strip(),),
        ).fetchall()
    return [dict(row) for row in rows]


# ---------------------------------------------------------------------
# Channel delivery history
# ---------------------------------------------------------------------

def create_channel_delivery(
    event_id: str,
    user_id: int,
    channel: str,
    recipient: Optional[str],
    event_type: Optional[str],
    camera_id: Optional[str],
    confidence: Optional[float],
) -> Optional[int]:
    """Insert one delivery row; returns None when it already exists (duplicate)."""
    init_db()
    with _db() as conn:
        cursor = conn.execute(
            "INSERT OR IGNORE INTO channel_notifications "
            "(event_id, user_id, channel, recipient, event_type, camera_id, confidence, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'queued', ?)",
            (event_id, int(user_id), channel, recipient, event_type, camera_id, confidence, _now()),
        )
        return int(cursor.lastrowid) if cursor.rowcount else None


def get_channel_delivery(delivery_id: int) -> Optional[Dict[str, Any]]:
    init_db()
    with _db() as conn:
        row = conn.execute(
            "SELECT d.*, u.email, u.mobile_number, u.whatsapp_number, u.full_name, u.username "
            "FROM channel_notifications d JOIN users u ON u.id = d.user_id WHERE d.id = ?",
            (int(delivery_id),),
        ).fetchone()
    return dict(row) if row else None


def finish_channel_delivery(
    delivery_id: int,
    *,
    status: str,
    provider_message_id: Optional[str] = None,
    error: Optional[str] = None,
    attempts: int = 0,
    sent_at: Optional[str] = None,
) -> None:
    with _db() as conn:
        conn.execute(
            "UPDATE channel_notifications SET status=?, "
            "provider_message_id=COALESCE(?, provider_message_id), error=?, attempts=?, sent_at=? WHERE id=?",
            (status, provider_message_id, error, attempts, sent_at, int(delivery_id)),
        )


def list_channel_history(
    user_id: int, limit: int = 100, channel: Optional[str] = None
) -> List[Dict[str, Any]]:
    """The signed-in user's own delivery history with masked recipients."""
    if __package__ and __package__.startswith("backend."):
        from .notification_config import mask_recipient
    else:
        from services.notification_config import mask_recipient

    init_db()
    limit = max(1, min(int(limit or 100), 500))
    query = "SELECT * FROM channel_notifications WHERE user_id = ?"
    params: List[Any] = [int(user_id)]
    if channel in ("sms", "whatsapp", "email"):
        query += " AND channel = ?"
        params.append(channel)
    query += " ORDER BY id DESC LIMIT ?"
    params.append(limit)
    with _db() as conn:
        rows = conn.execute(query, params).fetchall()
    return [
        {
            "id": row["id"],
            "eventId": row["event_id"],
            "eventType": row["event_type"],
            "cameraId": row["camera_id"],
            "channel": row["channel"],
            "recipient": mask_recipient(row["channel"], row["recipient"]),
            "confidence": row["confidence"],
            "status": row["status"],
            "providerMessageId": row["provider_message_id"],
            "createdAt": row["created_at"],
            "sentAt": row["sent_at"],
            "error": row["error"],
            "attempts": row["attempts"],
        }
        for row in rows
    ]
