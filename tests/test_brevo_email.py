"""Brevo Transactional Email integration, with mocked HTTP responses."""

import pytest
import requests

from backend.config import Config
from backend.services import account_service, email_service, emergency_notification_service

ALERT = {
    "id": "evt-brevo-1",
    "anomaly_type": "Fight",
    "camera_id": "camera_0",
    "confidence": 0.93,
    "timestamp": "2026-12-16T10:35:00+00:00",
}


class FakeResponse:
    def __init__(self, status_code=201, payload=None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self):
        return self._payload


@pytest.fixture
def brevo(tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "RESULTS_FOLDER", str(tmp_path / "results"))
    monkeypatch.setattr(Config, "EVENTS_FOLDER", str(tmp_path / "events"))
    monkeypatch.setattr(Config, "EMAIL_PROVIDER", "brevo")
    monkeypatch.setattr(Config, "BREVO_API_KEY", "xkeysib-test")
    monkeypatch.setattr(Config, "BREVO_SENDER_EMAIL", "alerts@veonex.example")
    monkeypatch.setattr(Config, "BREVO_SENDER_NAME", "VeoNex")
    monkeypatch.setattr(Config, "NOTIFICATION_TEST_MODE", False)
    monkeypatch.setattr(Config, "NOTIFICATION_WORKER_ENABLED", False)
    monkeypatch.setattr(Config, "NOTIFICATION_RETRY_DELAY_SECONDS", 0.0)
    account_service._INITIALIZED.clear()
    emergency_notification_service.reset_for_tests()
    return tmp_path


def _user(username, email, *, verified=True, email_pref=True, camera="camera_0"):
    user = account_service.register_user(
        username, "secret12", email=email, mobile_number="9876543210", country_code="+91",
    )
    if verified:
        with account_service._db() as conn:
            conn.execute("UPDATE users SET email_verified=1 WHERE id=?", (user["id"],))
    account_service.set_preferences(user["id"], sms=False, whatsapp=False, email=email_pref)
    account_service.add_user_camera(user["id"], camera, camera.upper())
    return user


def test_brevo_success_payload_and_message_id(brevo, monkeypatch):
    captured = {}

    def post(url, json=None, headers=None, timeout=None):
        captured.update({"url": url, "json": json, "headers": headers, "timeout": timeout})
        return FakeResponse(201, {"messageId": "<abc@brevo>"})

    monkeypatch.setattr(email_service.requests, "post", post)
    result = email_service.send_email(
        "user@example.com", "VeoNex - Violence Detection Alert", "<p>hi</p>", "hi",
    )

    assert result.status == "sent"
    assert result.provider_message_id == "<abc@brevo>"
    assert captured["url"] == email_service.BREVO_ENDPOINT
    assert captured["headers"]["api-key"] == "xkeysib-test"
    assert captured["json"]["sender"] == {"name": "VeoNex", "email": "alerts@veonex.example"}
    assert captured["json"]["to"] == [{"email": "user@example.com"}]
    assert captured["json"]["htmlContent"] == "<p>hi</p>"
    assert captured["json"]["textContent"] == "hi"
    assert "api-key" not in captured["json"]


def test_brevo_missing_api_key(brevo, monkeypatch):
    monkeypatch.setattr(Config, "BREVO_API_KEY", "")
    result = email_service.send_email("user@example.com", "Subject", "<p>hi</p>", "hi")
    assert result.status == "not_configured"
    assert "BREVO_API_KEY" in result.detail


def test_brevo_invalid_api_key(brevo, monkeypatch):
    monkeypatch.setattr(email_service.requests, "post",
                        lambda *a, **k: FakeResponse(401, {"message": "Key not found"}))
    result = email_service.send_email("user@example.com", "Subject", "<p>hi</p>", "hi")
    assert result.status == "failed"
    assert "API key" in result.detail


def test_brevo_invalid_sender(brevo, monkeypatch):
    monkeypatch.setattr(Config, "BREVO_SENDER_EMAIL", "not-an-email")
    called = []
    monkeypatch.setattr(email_service.requests, "post", lambda *a, **k: called.append(1))
    result = email_service.send_email("user@example.com", "Subject", "<p>hi</p>", "hi")
    assert result.status == "failed"
    assert "SENDER" in result.detail
    assert called == []


def test_brevo_invalid_recipient(brevo):
    result = email_service.send_email("not-an-email", "Subject", "<p>hi</p>", "hi")
    assert result.status == "failed"


def test_brevo_api_failure(brevo, monkeypatch):
    monkeypatch.setattr(email_service.requests, "post",
                        lambda *a, **k: FakeResponse(500, {"message": "internal error"}))
    result = email_service.send_email("user@example.com", "Subject", "<p>hi</p>", "hi")
    assert result.status == "failed"
    assert "500" in result.detail


def test_brevo_timeout(brevo, monkeypatch):
    def timeout(*args, **kwargs):
        raise requests.Timeout("timed out")

    monkeypatch.setattr(email_service.requests, "post", timeout)
    result = email_service.send_email("user@example.com", "Subject", "<p>hi</p>", "hi")
    assert result.status == "failed"
    assert "timed out" in result.detail.lower()


def test_unverified_email_and_disabled_preference_are_skipped(brevo):
    _user("unverified", "unverified@example.com", verified=False)
    _user("disabled", "disabled@example.com", email_pref=False)
    assert emergency_notification_service.create_event_deliveries(ALERT) == []


def test_confirmed_event_triggers_brevo_email(brevo, monkeypatch):
    user = _user("alice", "alice@example.com")
    monkeypatch.setattr(email_service.requests, "post",
                        lambda *a, **k: FakeResponse(201, {"messageId": "<m1@brevo>"}))

    assert emergency_notification_service.enqueue_alert(ALERT) == 1
    # Duplicate event is ignored.
    assert emergency_notification_service.enqueue_alert(ALERT) == 0
    assert emergency_notification_service.process_all_pending() == 1

    history = account_service.list_channel_history(user["id"])
    assert len(history) == 1
    assert history[0]["channel"] == "email"
    assert history[0]["status"] == "sent"
    assert history[0]["providerMessageId"] == "<m1@brevo>"
    assert history[0]["eventId"] == "evt-brevo-1"
    assert "***" in history[0]["recipient"]


def test_multiple_users_only_associated_camera_recipient(brevo, monkeypatch):
    alice = _user("alice", "alice@example.com", camera="camera_0")
    bob = _user("bob", "bob@example.com", camera="camera_1")
    monkeypatch.setattr(email_service.requests, "post",
                        lambda *a, **k: FakeResponse(201, {"messageId": "<m2@brevo>"}))

    emergency_notification_service.enqueue_alert(ALERT)
    emergency_notification_service.process_all_pending()

    assert len(account_service.list_channel_history(alice["id"])) == 1
    assert account_service.list_channel_history(bob["id"]) == []


def test_brevo_failure_is_recorded_in_history(brevo, monkeypatch):
    user = _user("alice", "alice@example.com")
    monkeypatch.setattr(email_service.requests, "post",
                        lambda *a, **k: FakeResponse(500, {"message": "provider down"}))

    emergency_notification_service.enqueue_alert(ALERT)
    emergency_notification_service.process_all_pending()

    history = account_service.list_channel_history(user["id"])
    assert history[0]["status"] == "failed"
    assert history[0]["attempts"] == 3
    assert "500" in (history[0]["error"] or "")
