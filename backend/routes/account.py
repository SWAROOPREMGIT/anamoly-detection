"""
Optional user account and personal-notification routes.

These endpoints are additive. Anonymous visitors keep full access to the
rest of the application; nothing here redirects or blocks them.
"""

from __future__ import annotations

import logging
import queue
import sqlite3
from functools import wraps
from typing import Any, Dict, Optional

from flask import Blueprint, Response, jsonify, request, session

if __package__ and __package__.startswith("backend."):
    from ..services import account_service
else:
    from services import account_service

logger = logging.getLogger(__name__)

account_bp = Blueprint("account", __name__, url_prefix="/api/account")


def current_user() -> Optional[Dict[str, Any]]:
    user_id = session.get("user_id")
    if user_id is None:
        return None
    user = account_service.get_user(int(user_id))
    if user is None:
        session.clear()
    return user


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = current_user()
        if user is None:
            return jsonify({"error": "Authentication required.", "authenticated": False}), 401
        return view(user, *args, **kwargs)

    return wrapped


@account_bp.route("/register", methods=["POST"])
def register():
    data: Dict[str, Any] = request.get_json(silent=True) or {}
    try:
        user = account_service.register_user(
            data.get("username", ""),
            data.get("password", ""),
            data.get("displayName"),
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except sqlite3.IntegrityError:
        return jsonify({"error": "That username is already taken."}), 409

    session.clear()
    session["user_id"] = user["id"]
    return jsonify({"message": "Account created.", "authenticated": True, "user": user}), 201


@account_bp.route("/login", methods=["POST"])
def login():
    data: Dict[str, Any] = request.get_json(silent=True) or {}
    user = account_service.authenticate(data.get("username", ""), data.get("password", ""))
    if user is None:
        return jsonify({"error": "Invalid username or password."}), 401
    session.clear()
    session["user_id"] = user["id"]
    return jsonify({"message": "Signed in.", "authenticated": True, "user": user}), 200


@account_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"message": "Signed out.", "authenticated": False}), 200


@account_bp.route("/me", methods=["GET"])
def me():
    user = current_user()
    return jsonify({"authenticated": user is not None, "user": user}), 200


@account_bp.route("/cameras", methods=["GET"])
@login_required
def list_cameras(user):
    return jsonify({"cameras": account_service.list_user_cameras(user["id"])}), 200


@account_bp.route("/cameras", methods=["POST"])
@login_required
def add_camera(user):
    data: Dict[str, Any] = request.get_json(silent=True) or {}
    try:
        camera = account_service.add_user_camera(user["id"], data.get("cameraId", ""), data.get("cameraName"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"message": "Camera associated.", "camera": camera}), 201


@account_bp.route("/cameras/<path:camera_id>", methods=["DELETE"])
@login_required
def remove_camera(user, camera_id: str):
    if not account_service.remove_user_camera(user["id"], camera_id):
        return jsonify({"error": "Camera association not found."}), 404
    return jsonify({"message": "Camera association removed."}), 200


@account_bp.route("/notifications", methods=["GET"])
@login_required
def notifications(user):
    limit = request.args.get("limit", "100")
    try:
        limit_value = int(limit)
    except (TypeError, ValueError):
        limit_value = 100
    unread_only = request.args.get("unread", "").lower() in ("1", "true", "yes")
    items = account_service.list_notifications(user["id"], limit=limit_value, unread_only=unread_only)
    return jsonify({"notifications": items, "unread": account_service.unread_count(user["id"])}), 200


@account_bp.route("/notifications/unread-count", methods=["GET"])
@login_required
def notification_count(user):
    return jsonify({"unread": account_service.unread_count(user["id"])}), 200


@account_bp.route("/notifications/<int:notification_id>/read", methods=["POST"])
@login_required
def read_notification(user, notification_id: int):
    item = account_service.mark_notification_read(user["id"], notification_id)
    if item is None:
        return jsonify({"error": "Notification not found."}), 404
    return jsonify({"message": "Notification marked as read.", "notification": item,
                    "unread": account_service.unread_count(user["id"])}), 200


@account_bp.route("/notifications/read-all", methods=["POST"])
@login_required
def read_all_notifications(user):
    updated = account_service.mark_all_notifications_read(user["id"])
    return jsonify({"message": "All notifications marked as read.", "updated": updated, "unread": 0}), 200


@account_bp.route("/notifications/stream", methods=["GET"])
@login_required
def notification_stream(user):
    """Server-sent events carrying new personal notifications in real time."""
    user_id = user["id"]
    subscriber = account_service.subscribe(user_id)

    def stream():
        try:
            yield "retry: 3000\n\n"
            while True:
                try:
                    payload = subscriber.get(timeout=15)
                except queue.Empty:
                    yield ": keep-alive\n\n"
                    continue
                yield account_service.encode_sse(payload)
        finally:
            account_service.unsubscribe(user_id, subscriber)

    return Response(
        stream(),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )
