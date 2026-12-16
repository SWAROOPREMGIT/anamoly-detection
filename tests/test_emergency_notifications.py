"""Multi-channel emergency notifications (SMS, WhatsApp, Email)."""

import re

import pytest

from backend.app import create_app
from backend.config import Config
from backend.services import (
    account_service,
    email_service,
    emergency_notification_service,
    sms_service,
    whatsapp_service,
)
from backend.services.notification_config import DeliveryResult
from backend.services.notification_templates import build_email, build_sms, build_whatsapp

ALERT = {
    "id": "evt-100",
    "anomaly_type": "Fight",
    "camera_id": "camera_0",
    "confidence": 0.91,
    "timestamp": "2026-12-16T10:35:00+00:00",
}


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "RESULTS_FOLDER", str(tmp_path / "results"))
    monkeypatch.setattr(Config, "EVENTS_FOLDER", str(tmp_path / "events"))
    monkeypatch.setattr(Config, "NOTIFICATION_WORKER_ENABLED", False)
    monkeypatch.setattr(Config, "NOTIFICATION_RETRY_DELAY_SECONDS", 0.0)
    monkeypatch.setattr(Config, "NOTIFICATION_MAX_ATTEMPTS", 3)
    monkeypatch.setattr(Config, "NOTIFICATION_TEST_MODE", False)
    monkeypatch.setattr(Config, "EMAIL_PROVIDER", "smtp")
    account_service._INITIALIZED.clear()
    emergency_notification_service.reset_for_tests()
    return tmp_path


def _make_user(username, *, email=None, mobile=None, whatsapp=None, verified=True, prefs=(True, True, True)):
    user = account_service.register_user(
        username, "secret12", email=email, mobile_number=mobile,
        whatsapp_number=whatsapp, country_code="+91",
    )
    if verified:
        with account_service._db() as conn:
            conn.execute(
                "UPDATE users SET email_verified=1, phone_verified=1, whatsapp_verified=1 WHERE id=?",
                (user["id"],),
            )
    account_service.set_preferences(user["id"], sms=prefs[0], whatsapp=prefs[1], email=prefs[2])
    return user


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


def test_templates_use_real_event_data():
    sms = build_sms(ALERT, "Main gate")
    assert "Main gate" in sms and "Fight Detected" in sms and "10:35" in sms
    assert "Dashboard:" in sms

    whatsapp = build_whatsapp(ALERT, "Main gate")
    assert "Main gate" in whatsapp and "91.0%" in whatsapp
    assert "Dashboard:" in whatsapp

    subject, html, text = build_email(ALERT, "Main gate", "Alice")
    assert subject == "VeoNex - Violence Detection Alert"
    assert "Main gate" in html and "91.0%" in html and "evt-100" in html
    assert "VeoNex" in html
    assert "<html" in html
    assert "Alice" in text and "Main gate" in text and "evt-100" in text
    assert "VeoNex" in text


def test_contact_validation_and_e164(db):
    assert account_service.normalize_phone("+91", "9876543210") == "+919876543210"
    assert account_service.normalize_phone("+1", "(415) 555-2671") == "+14155552671"
    with pytest.raises(ValueError):
        account_service.normalize_phone("+91", "12345")
    with pytest.raises(ValueError):
        account_service.register_user("dave", "secret12", email="not-an-email")


def test_sms_provider_paths(db, monkeypatch):
    assert sms_service.send_sms("919876543210", "hello").status == "failed"
    assert sms_service.send_sms("+919876543210", "hello").status == "not_configured"

    monkeypatch.setattr(Config, "SMS_PROVIDER", "twilio")
    monkeypatch.setattr(Config, "SMS_ACCOUNT_SID", "AC123")
    monkeypatch.setattr(Config, "SMS_AUTH_TOKEN", "token")
    monkeypatch.setattr(Config, "SMS_FROM_NUMBER", "+15550001111")
    monkeypatch.setattr(sms_service.requests, "post", lambda *a, **k: _FakeResponse({"sid": "SM-1"}))

    sent = sms_service.send_sms("+919876543210", "hello")
    assert sent.status == "sent" and sent.provider_message_id == "SM-1"

    def boom(*args, **kwargs):
        raise RuntimeError("provider down")

    monkeypatch.setattr(sms_service.requests, "post", boom)
    assert sms_service.send_sms("+919876543210", "hello").status == "failed"


def test_whatsapp_provider_paths(db, monkeypatch):
    assert whatsapp_service.send_whatsapp("bad", "hello").status == "failed"
    assert whatsapp_service.send_whatsapp("+919876543210", "hello").status == "not_configured"

    monkeypatch.setattr(Config, "WHATSAPP_ACCESS_TOKEN", "token")
    monkeypatch.setattr(Config, "WHATSAPP_PHONE_NUMBER_ID", "12345")
    monkeypatch.setattr(whatsapp_service.requests, "post",
                        lambda *a, **k: _FakeResponse({"messages": [{"id": "wamid.1"}]}))

    sent = whatsapp_service.send_whatsapp("+919876543210", "hello")
    assert sent.status == "sent" and sent.provider_message_id == "wamid.1"

    captured = {}

    def template_post(url, json=None, headers=None, timeout=None):
        captured.update(json or {})
        return _FakeResponse({"messages": [{"id": "wamid.2"}]})

    monkeypatch.setattr(Config, "WHATSAPP_TEMPLATE_NAME", "anomaly_alert")
    monkeypatch.setattr(whatsapp_service.requests, "post", template_post)
    assert whatsapp_service.send_whatsapp("+919876543210", "hello", ["Fight", "Lobby"]).status == "sent"
    assert captured["type"] == "template"

    def boom(*args, **kwargs):
        raise RuntimeError("meta down")

    monkeypatch.setattr(whatsapp_service.requests, "post", boom)
    assert whatsapp_service.send_whatsapp("+919876543210", "hello").status == "failed"


def test_email_message_has_html_and_plain_text(db, monkeypatch):
    monkeypatch.setattr(Config, "SMTP_HOST", "smtp.example.test")
    monkeypatch.setattr(Config, "SMTP_PORT", 587)
    monkeypatch.setattr(Config, "EMAIL_FROM_ADDRESS", "alerts@example.test")
    monkeypatch.setattr(Config, "SMTP_USERNAME", "")
    monkeypatch.setattr(Config, "SMTP_PASSWORD", "")
    monkeypatch.setattr(Config, "SMTP_USE_TLS", False)
    captured = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def starttls(self):
            pass

        def login(self, username, password):
            pass

        def send_message(self, message):
            captured["message"] = message

    monkeypatch.setattr(email_service.smtplib, "SMTP", FakeSMTP)
    result = email_service.send_email("user@example.test", "Subject", "<p>Hello</p>", "Hello")
    assert result.status == "sent"

    message = captured["message"]
    assert message.get_body(("plain",)).get_content().strip() == "Hello"
    assert "<p>Hello</p>" in message.get_body(("html",)).get_content()


def test_deliveries_respect_verification_preferences_and_duplicates(db):
    user = _make_user("alice", email="alice@example.com", mobile="9876543210", verified=False)
    account_service.add_user_camera(user["id"], "camera_0", "Lobby")

    assert emergency_notification_service.create_event_deliveries(ALERT) == []

    with account_service._db() as conn:
        conn.execute("UPDATE users SET email_verified=1, phone_verified=1, whatsapp_verified=1 WHERE id=?",
                     (user["id"],))
    assert len(emergency_notification_service.create_event_deliveries(ALERT)) == 3
    assert emergency_notification_service.create_event_deliveries(ALERT) == []

    account_service.set_preferences(user["id"], sms=False)
    assert len(emergency_notification_service.create_event_deliveries({**ALERT, "id": "evt-101"})) == 2


@pytest.mark.parametrize("prefs,expected", [
    ((True, False, False), {"sms"}),
    ((False, True, False), {"whatsapp"}),
    ((False, False, True), {"email"}),
    ((True, True, True), {"sms", "whatsapp", "email"}),
    ((False, False, False), set()),
])
def test_channel_preferences_matrix(db, prefs, expected):
    suffix = "".join("1" if value else "0" for value in prefs)
    user = _make_user(f"user-{suffix}", email=f"user{suffix}@example.com",
                      mobile="9876543210", prefs=prefs)
    account_service.add_user_camera(user["id"], "camera_0", "Lobby")

    created = emergency_notification_service.create_event_deliveries({**ALERT, "id": f"evt-matrix-{suffix}"})
    assert len(created) == len(expected)
    assert {item["channel"] for item in account_service.list_channel_history(user["id"])} == expected


def test_unverified_channel_is_not_contacted(db):
    user = _make_user("partial", email="partial@example.com", mobile="9876543210",
                      verified=False, prefs=(True, True, True))
    with account_service._db() as conn:
        conn.execute("UPDATE users SET phone_verified=1 WHERE id=?", (user["id"],))
    account_service.add_user_camera(user["id"], "camera_0", "Lobby")

    emergency_notification_service.create_event_deliveries({**ALERT, "id": "evt-partial"})
    assert {item["channel"] for item in account_service.list_channel_history(user["id"])} == {"sms"}


def test_multiple_users_same_camera_get_own_deliveries(db):
    alice = _make_user("alice", email="alice@example.com", mobile="9876543210", prefs=(False, False, True))
    bob = _make_user("bob", email="bob@example.com", mobile="9123456780", prefs=(False, False, True))
    account_service.add_user_camera(alice["id"], "camera_0", "Lobby")
    account_service.add_user_camera(bob["id"], "camera_0", "Lobby")

    created = emergency_notification_service.create_event_deliveries({**ALERT, "id": "evt-shared-camera"})
    assert len(created) == 2
    alice_history = account_service.list_channel_history(alice["id"])
    bob_history = account_service.list_channel_history(bob["id"])
    assert len(alice_history) == 1 and len(bob_history) == 1
    assert alice_history[0]["recipient"] != bob_history[0]["recipient"]


def test_multiple_users_and_privacy(db):
    alice = _make_user("alice", email="alice@example.com", mobile="9876543210")
    bob = _make_user("bob", email="bob@example.com", mobile="9123456780")
    account_service.add_user_camera(alice["id"], "camera_0", "Lobby")
    account_service.add_user_camera(bob["id"], "camera_1", "Gate")

    assert len(emergency_notification_service.create_event_deliveries(ALERT)) == 3

    alice_history = account_service.list_channel_history(alice["id"])
    bob_history = account_service.list_channel_history(bob["id"])
    assert len(alice_history) == 3
    assert bob_history == []

    for item in alice_history:
        assert item["recipient"]
        assert "*" in item["recipient"]


def test_live_pipeline_enqueues_without_blocking(db, monkeypatch):
    from backend.services.live_pipeline import LivePipeline

    user = _make_user("alice", email="alice@example.com", mobile="9876543210")
    account_service.add_user_camera(user["id"], "camera_live", "Live camera")
    pipeline = LivePipeline()

    pipeline._dispatch_personal_notifications({**ALERT, "camera_id": "camera_live"})
    assert emergency_notification_service.pending_count() == 3

    monkeypatch.setattr(sms_service, "send_sms",
                        lambda *a, **k: DeliveryResult("sms", "sent", provider_message_id="s1"))
    monkeypatch.setattr(whatsapp_service, "send_whatsapp",
                        lambda *a, **k: DeliveryResult("whatsapp", "sent", provider_message_id="w1"))
    monkeypatch.setattr(email_service, "send_email",
                        lambda *a, **k: DeliveryResult("email", "sent", provider_message_id="e1"))

    assert emergency_notification_service.process_all_pending() == 3
    assert len(account_service.list_channel_history(user["id"])) == 3


def test_retry_records_final_status(db, monkeypatch):
    user = _make_user("alice", mobile="9876543210", prefs=(True, False, False))
    account_service.add_user_camera(user["id"], "camera_0", "Lobby")
    assert emergency_notification_service.enqueue_alert(ALERT) == 1

    calls = []

    def flaky(to, message, event_id=None):
        calls.append(to)
        if len(calls) < 3:
            return DeliveryResult("sms", "failed", "temporary failure")
        return DeliveryResult("sms", "sent", "ok", provider_message_id="SM-9")

    monkeypatch.setattr(sms_service, "send_sms", flaky)
    assert emergency_notification_service.process_all_pending() == 1

    history = account_service.list_channel_history(user["id"], channel="sms")
    assert history[0]["status"] == "sent"
    assert history[0]["providerMessageId"] == "SM-9"
    assert history[0]["attempts"] == 3


def test_api_profile_verification_and_test_notification(tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "RESULTS_FOLDER", str(tmp_path / "results"))
    monkeypatch.setattr(Config, "EVENTS_FOLDER", str(tmp_path / "events"))
    monkeypatch.setattr(Config, "NOTIFICATION_WORKER_ENABLED", False)
    monkeypatch.setattr(Config, "NOTIFICATION_RETRY_DELAY_SECONDS", 0.0)
    monkeypatch.setattr(Config, "NOTIFICATION_TEST_MODE", False)
    account_service._INITIALIZED.clear()
    emergency_notification_service.reset_for_tests()

    captured_email = {}
    captured_sms = {}

    def fake_email(to, subject, html, text):
        captured_email.update({"to": to, "text": text, "html": html})
        return DeliveryResult("email", "mocked", provider_message_id="em-1", recipient=to)

    def fake_sms(to, message, event_id=None):
        captured_sms.update({"to": to, "message": message})
        return DeliveryResult("sms", "mocked", provider_message_id="sm-1", recipient=to)

    monkeypatch.setattr(email_service, "send_email", fake_email)
    monkeypatch.setattr(sms_service, "send_sms", fake_sms)

    app = create_app()
    app.config.update(TESTING=True)
    client = app.test_client()

    assert client.get("/api/account/profile").status_code == 401

    registered = client.post("/api/account/register", json={
        "username": "api-user", "password": "secret12", "fullName": "API User",
        "email": "api@example.com", "mobileNumber": "9876543210", "countryCode": "+91",
    })
    assert registered.status_code == 201

    token = re.search(r"/verify-email/([A-Za-z0-9_-]+)", captured_email["text"]).group(1)
    assert client.post("/api/account/verify-email", json={"token": token}).status_code == 200

    assert client.post("/api/account/send-otp", json={"channel": "phone"}).status_code == 200
    code = re.search(r"code: (\d{6})", captured_sms["message"]).group(1)
    assert client.post("/api/account/verify-phone", json={"code": code}).status_code == 200
    # Already verified: no new code is generated.
    assert client.post("/api/account/send-otp", json={"channel": "phone"}).status_code == 200

    # OTP requests are throttled per user.
    account_service.reset_otp_rate_limit()
    assert client.post("/api/account/send-otp", json={"channel": "whatsapp"}).status_code == 200
    assert client.post("/api/account/send-otp", json={"channel": "whatsapp"}).status_code == 400

    profile = client.get("/api/account/profile").get_json()["profile"]
    assert profile["verification"]["email"] is True
    assert profile["verification"]["phone"] is True

    assert client.post("/api/account/notifications/test", json={"channel": "sms"}).status_code == 200
    assert client.post("/api/account/notifications/test", json={"channel": "sms"}).status_code == 400

    history = client.get("/api/account/notifications/history").get_json()["history"]
    assert history and history[0]["channel"] == "sms"
    assert "*" in history[0]["recipient"]

    other = app.test_client()
    other.post("/api/account/register", json={"username": "other-user", "password": "secret12"})
    assert other.get("/api/account/notifications/history").get_json()["history"] == []
