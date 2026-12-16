"""Message templates for emergency SMS, WhatsApp and email notifications."""

from __future__ import annotations

from datetime import datetime
from html import escape
from typing import Any, Dict, Optional, Tuple

if __package__ and __package__.startswith("backend."):
    from ..config import Config
else:
    from config import Config


def _timestamp(value: Any) -> str:
    if not value:
        return "unknown time"
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.strftime("%d %b %Y, %I:%M %p")
    except (ValueError, TypeError):
        return str(value)


def _confidence(value: Any) -> Optional[str]:
    try:
        return f"{float(value) * 100:.1f}%"
    except (TypeError, ValueError):
        return None


def _context(event: Dict[str, Any], camera_name: Optional[str] = None) -> Dict[str, str]:
    event_type = str(event.get("anomaly_type") or event.get("type") or "Anomaly")
    camera = camera_name or str(event.get("camera_id") or event.get("source") or "Unknown camera")
    confidence = _confidence(event.get("confidence"))
    return {
        "event_type": event_type,
        "event_label": f"{event_type} Detected",
        "camera": camera,
        "time": _timestamp(event.get("timestamp")),
        "confidence": confidence or "not available",
        "event_id": str(event.get("event_id") or event.get("id") or "unknown"),
        "dashboard": f"{Config.DASHBOARD_BASE_URL}/alerts",
    }


def build_sms(event: Dict[str, Any], camera_name: Optional[str] = None) -> str:
    ctx = _context(event, camera_name)
    return (
        "VeoNex EMERGENCY ALERT!\n\n"
        "A possible fight/violence incident has been detected.\n\n"
        f"Camera: {ctx['camera']}\n"
        f"Time: {ctx['time']}\n"
        f"Event: {ctx['event_label']}\n"
        f"Dashboard: {ctx['dashboard']}\n\n"
        "Please check the monitoring dashboard immediately."
    )


def build_whatsapp(event: Dict[str, Any], camera_name: Optional[str] = None) -> str:
    ctx = _context(event, camera_name)
    return (
        "🚨 VeoNex EMERGENCY ALERT\n\n"
        "A possible fight has been detected!\n\n"
        f"📍 Camera: {ctx['camera']}\n"
        f"🕒 Time: {ctx['time']}\n"
        f"⚠️ Event: {ctx['event_label']}\n"
        f"📊 Confidence: {ctx['confidence']}\n"
        f"🔗 Dashboard: {ctx['dashboard']}\n\n"
        "Please check your monitoring dashboard immediately."
    )


def build_email(
    event: Dict[str, Any],
    camera_name: Optional[str] = None,
    user_name: Optional[str] = None,
) -> Tuple[str, str, str]:
    """Return (subject, html_body, plain_text_body)."""
    ctx = _context(event, camera_name)
    greeting = f"Dear {user_name}," if user_name else "Dear VeoNex user,"
    subject = (
        "VeoNex - Violence Detection Alert"
        if ctx["event_type"].lower() == "fight"
        else f"VeoNex - {ctx['event_type']} Detection Alert"
    )

    rows = [
        ("Event Type", ctx["event_label"]),
        ("Camera/Source", ctx["camera"]),
        ("Detection Time", ctx["time"]),
        ("Confidence Score", ctx["confidence"]),
        ("Event ID", ctx["event_id"]),
    ]
    detail_rows = "".join(
        f"<tr><td style=\"padding:8px 12px;color:#6b7280;font-size:13px;border-bottom:1px solid #e5e7eb;\">{escape(label)}</td>"
        f"<td style=\"padding:8px 12px;color:#111827;font-size:13px;font-weight:600;border-bottom:1px solid #e5e7eb;\">{escape(value)}</td></tr>"
        for label, value in rows
    )
    html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(subject)}</title></head>
<body style="margin:0;padding:24px;background:#f3f4f6;font-family:Arial,Helvetica,sans-serif;color:#111827;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;margin:0 auto;background:#ffffff;border-radius:10px;overflow:hidden;border:1px solid #e5e7eb;">
<tr><td style="padding:20px 24px;background:#111111;color:#f9fafb;">
  <span style="font-size:19px;font-weight:700;letter-spacing:-.02em;">VeoNex</span>
  <div style="margin-top:4px;font-size:11px;letter-spacing:.14em;text-transform:uppercase;color:#9ca3af;">AI Video Security Monitoring</div>
</td></tr>
<tr><td style="padding:20px 24px;background:#7f1d1d;color:#ffffff;">
  <div style="font-size:11px;letter-spacing:.16em;text-transform:uppercase;opacity:.85;">Emergency Alert</div>
  <h1 style="margin:6px 0 0;font-size:22px;line-height:1.25;">🚨 Possible fight/violence incident detected</h1>
</td></tr>
<tr><td style="padding:24px;">
  <p style="margin:0 0 14px;font-size:14px;line-height:1.6;">{escape(greeting)}</p>
  <p style="margin:0 0 18px;font-size:14px;line-height:1.6;">VeoNex has detected a possible fight/violence incident.</p>
  <h2 style="margin:0 0 8px;font-size:12px;letter-spacing:.12em;text-transform:uppercase;color:#6b7280;">Incident details</h2>
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border:1px solid #e5e7eb;border-radius:8px;border-collapse:separate;overflow:hidden;">{detail_rows}</table>
  <p style="margin:20px 0 8px;font-size:12px;letter-spacing:.12em;text-transform:uppercase;color:#6b7280;">Action required</p>
  <p style="margin:0 0 18px;font-size:14px;line-height:1.6;">Please access the VeoNex monitoring dashboard immediately and review the detected incident.</p>
  <a href="{escape(ctx['dashboard'])}" style="display:inline-block;padding:11px 18px;border-radius:8px;background:#111111;color:#ffffff;font-size:14px;font-weight:600;text-decoration:none;">Open monitoring dashboard</a>
  <p style="margin:20px 0 0;font-size:12px;line-height:1.6;color:#6b7280;">This is an automated security notification.</p>
</td></tr>
<tr><td style="padding:16px 24px;background:#f9fafb;border-top:1px solid #e5e7eb;font-size:11px;color:#6b7280;">
  VeoNex Security Monitoring System · Automated message, do not reply.
</td></tr></table></body></html>"""

    text = f"""{greeting}

VeoNex has detected a possible fight/violence incident.

INCIDENT DETAILS
Event Type: {ctx['event_label']}
Camera/Source: {ctx['camera']}
Detection Time: {ctx['time']}
Confidence Score: {ctx['confidence']}
Event ID: {ctx['event_id']}

ACTION REQUIRED:
Please access the VeoNex monitoring dashboard immediately and review the detected incident.
Dashboard: {ctx['dashboard']}

This is an automated security notification.
VeoNex Security Monitoring System.
"""
    return subject, html, text


def build_verification_email(user_name: str, verify_url: str, expires_hours: int) -> Tuple[str, str, str]:
    subject = "Verify your VeoNex email address"
    html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(subject)}</title></head>
<body style="margin:0;padding:24px;background:#f3f4f6;font-family:Arial,Helvetica,sans-serif;color:#111827;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;margin:0 auto;background:#ffffff;border:1px solid #e5e7eb;border-radius:10px;overflow:hidden;">
<tr><td style="padding:20px 24px;background:#111111;color:#f9fafb;font-size:18px;font-weight:700;">VeoNex <span style="color:#c8b28a;">AI</span></td></tr>
<tr><td style="padding:24px;">
  <h1 style="margin:0 0 12px;font-size:20px;">Verify your email address</h1>
  <p style="margin:0 0 16px;font-size:14px;line-height:1.6;">Hi {escape(user_name or 'there')}, confirm this address to receive emergency VeoNex alerts.</p>
  <a href="{escape(verify_url)}" style="display:inline-block;padding:11px 18px;border-radius:8px;background:#111111;color:#ffffff;font-size:14px;font-weight:600;text-decoration:none;">Verify email</a>
  <p style="margin:16px 0 0;font-size:12px;color:#6b7280;">This link expires in {expires_hours} hours. If you did not request it, ignore this email.</p>
</td></tr></table></body></html>"""
    text = (
        f"Hi {user_name or 'there'},\n\n"
        "Confirm your email address to receive emergency VeoNex alerts:\n"
        f"{verify_url}\n\n"
        f"This link expires in {expires_hours} hours. If you did not request it, ignore this email.\n"
    )
    return subject, html, text
