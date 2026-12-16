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
from html import escape
from typing import Any, Dict, Optional

from flask import Blueprint, Response, jsonify, request, session

if __package__ and __package__.startswith("backend."):
    from ..services import account_service, emergency_notification_service
else:
    from services import account_service, emergency_notification_service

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
            full_name=data.get("fullName"),
            email=data.get("email"),
            mobile_number=data.get("mobileNumber"),
            whatsapp_number=data.get("whatsappNumber"),
            country_code=data.get("countryCode"),
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except sqlite3.IntegrityError:
        return jsonify({"error": "That username is already taken."}), 409

    session.clear()
    session["user_id"] = user["id"]

    verification = None
    if data.get("email"):
        try:
            verification = account_service.start_email_verification(user["id"], request.url_root)
        except ValueError as exc:
            verification = {"status": "failed", "detail": str(exc)}

    return jsonify({"message": "Account created.", "authenticated": True,
                    "user": user, "emailVerification": verification}), 201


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


@account_bp.route("/profile", methods=["GET"])
@login_required
def get_profile_route(user):
    return jsonify({"profile": account_service.get_profile(user["id"])}), 200


@account_bp.route("/profile", methods=["PUT"])
@login_required
def update_profile_route(user):
    data: Dict[str, Any] = request.get_json(silent=True) or {}
    try:
        profile = account_service.update_profile(user["id"], data)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"message": "Profile updated.", "profile": profile}), 200


@account_bp.route("/notifications/preferences", methods=["GET"])
@login_required
def get_preferences(user):
    profile = account_service.get_profile(user["id"])
    return jsonify({"preferences": profile["preferences"],
                    "verification": profile["verification"]}), 200


@account_bp.route("/notifications/preferences", methods=["PUT"])
@login_required
def update_preferences(user):
    data: Dict[str, Any] = request.get_json(silent=True) or {}
    try:
        preferences = account_service.set_preferences(
            user["id"],
            sms=data.get("sms"),
            whatsapp=data.get("whatsapp"),
            email=data.get("email"),
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"message": "Notification preferences updated.", "preferences": preferences}), 200


@account_bp.route("/send-otp", methods=["POST"])
@login_required
def send_otp(user):
    data: Dict[str, Any] = request.get_json(silent=True) or {}
    channel = str(data.get("channel", "phone")).strip().lower()
    try:
        if channel == "email":
            result = account_service.start_email_verification(user["id"], request.url_root)
        else:
            result = account_service.start_otp(user["id"], channel)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"message": "Verification requested.", "result": result}), 200


@account_bp.route("/verify-phone", methods=["POST"])
@login_required
def verify_phone(user):
    data: Dict[str, Any] = request.get_json(silent=True) or {}
    try:
        account_service.verify_otp(user["id"], "phone", str(data.get("code", "")))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"message": "Mobile number verified.",
                    "verification": account_service.get_profile(user["id"])["verification"]}), 200


@account_bp.route("/verify-whatsapp", methods=["POST"])
@login_required
def verify_whatsapp(user):
    data: Dict[str, Any] = request.get_json(silent=True) or {}
    try:
        account_service.verify_otp(user["id"], "whatsapp", str(data.get("code", "")))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"message": "WhatsApp number verified.",
                    "verification": account_service.get_profile(user["id"])["verification"]}), 200


def _verification_page(ok: bool, message: str) -> Response:
    tone = "#166534" if ok else "#991b1b"
    title = "Email verified" if ok else "Verification failed"
    body = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(title)}</title></head>
<body style="margin:0;min-height:100vh;display:grid;place-items:center;background:#0b0b0b;color:#f5f5f5;font-family:Arial,Helvetica,sans-serif;">
<div style="max-width:460px;padding:32px;border:1px solid #292929;border-radius:12px;background:#111;text-align:center;">
<div style="font-size:18px;font-weight:700;">VeoNex</div>
<h1 style="margin:18px 0 8px;font-size:22px;color:{tone};">{escape(title)}</h1>
<p style="margin:0 0 20px;color:#a3a3a3;font-size:14px;line-height:1.6;">{escape(message)}</p>
<a href="{escape(request.url_root.rstrip('/'))}" style="display:inline-block;padding:10px 16px;border-radius:8px;background:#f1f0ed;color:#141414;font-size:14px;font-weight:600;text-decoration:none;">Return to VeoNex</a>
</div></body></html>"""
    return Response(body, status=200 if ok else 400, mimetype="text/html")


@account_bp.route("/verify-email/<token>", methods=["GET"])
def verify_email_link(token: str):
    user = account_service.verify_email_token(token)
    if user is None:
        return _verification_page(False, "This verification link is invalid or has expired.")
    return _verification_page(True, f"Email verified for {user['username']}. Emergency email alerts can now be delivered.")


@account_bp.route("/verify-email", methods=["POST"])
@login_required
def verify_email_api(user):
    data: Dict[str, Any] = request.get_json(silent=True) or {}
    verified = account_service.verify_email_token(str(data.get("token", "")))
    if verified is None:
        return jsonify({"error": "This verification link is invalid or has expired."}), 400
    return jsonify({"message": "Email verified.",
                    "verification": account_service.get_profile(user["id"])["verification"]}), 200


@account_bp.route("/notifications/history", methods=["GET"])
@login_required
def notification_history(user):
    channel = request.args.get("channel")
    try:
        limit = int(request.args.get("limit", "100"))
    except (TypeError, ValueError):
        limit = 100
    history = account_service.list_channel_history(user["id"], limit=limit, channel=channel)
    return jsonify({"history": history, "total": len(history)}), 200


@account_bp.route("/notifications/test", methods=["POST"])
@login_required
def test_notification(user):
    data: Dict[str, Any] = request.get_json(silent=True) or {}
    channel = str(data.get("channel", "")).strip().lower()
    try:
        result = emergency_notification_service.send_test_notification(user["id"], channel)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"message": "Test notification processed.", "result": result}), 200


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
