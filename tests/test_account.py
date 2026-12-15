"""Optional accounts and personal notifications."""

import pytest

from backend.app import create_app
from backend.config import Config
from backend.services import account_service


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "RESULTS_FOLDER", str(tmp_path / "results"))
    monkeypatch.setattr(Config, "EVENTS_FOLDER", str(tmp_path / "events"))
    monkeypatch.setattr(Config, "UPLOAD_FOLDER", str(tmp_path / "uploads"))
    account_service._INITIALIZED.clear()
    application = create_app()
    application.config.update(TESTING=True)
    return application


def test_anonymous_access_is_unchanged(app):
    client = app.test_client()

    assert client.get("/api/system/health").status_code == 200
    assert client.get("/api/live/status").status_code == 200
    assert client.get("/api/cameras/").status_code == 200
    assert client.get("/api/alerts/").status_code == 200

    me = client.get("/api/account/me")
    assert me.status_code == 200
    assert me.get_json() == {"authenticated": False, "user": None}

    assert client.get("/api/account/notifications").status_code == 401
    assert client.get("/api/account/notifications/stream").status_code == 401
    assert client.post("/api/account/logout").status_code == 200


def test_register_login_logout_and_validation(app):
    client = app.test_client()

    created = client.post("/api/account/register", json={"username": "alice", "password": "secret12"})
    assert created.status_code == 201
    assert created.get_json()["user"]["username"] == "alice"
    assert client.get("/api/account/me").get_json()["authenticated"] is True

    assert client.post("/api/account/logout").status_code == 200
    assert client.get("/api/account/me").get_json()["authenticated"] is False

    assert client.post("/api/account/login", json={"username": "alice", "password": "wrong"}).status_code == 401
    assert client.post("/api/account/login", json={"username": "alice", "password": "secret12"}).status_code == 200

    assert client.post("/api/account/logout").status_code == 200
    assert client.post("/api/account/register", json={"username": "alice", "password": "secret12"}).status_code == 409
    assert client.post("/api/account/register", json={"username": "ab", "password": "secret12"}).status_code == 400
    assert client.post("/api/account/register", json={"username": "bob", "password": "123"}).status_code == 400


def test_camera_association_and_notification_isolation(app):
    alice = app.test_client()
    bob = app.test_client()

    alice.post("/api/account/register", json={"username": "alice", "password": "secret12"})
    bob.post("/api/account/register", json={"username": "bob", "password": "secret12"})

    assert alice.post("/api/account/cameras", json={"cameraId": "camera_0", "cameraName": "Lobby"}).status_code == 201
    assert bob.post("/api/account/cameras", json={"cameraId": "camera_1", "cameraName": "Gate"}).status_code == 201

    alert = {
        "id": "evt-1",
        "anomaly_type": "Fight",
        "camera_id": "camera_0",
        "confidence": 0.91,
        "timestamp": "2026-12-15T10:00:00+00:00",
    }
    assert account_service.notify_camera_alert(alert) == 1

    alice_items = alice.get("/api/account/notifications").get_json()
    bob_items = bob.get("/api/account/notifications").get_json()

    assert len(alice_items["notifications"]) == 1
    assert alice_items["unread"] == 1
    notification = alice_items["notifications"][0]
    assert notification["alertType"] == "Fight"
    assert notification["cameraName"] == "Lobby"
    assert notification["confidence"] == pytest.approx(0.91)
    assert notification["read"] is False
    assert bob_items["notifications"] == []
    assert bob_items["unread"] == 0

    # One user cannot read another user's notification.
    assert bob.post(f"/api/account/notifications/{notification['id']}/read").status_code == 404
    read = alice.post(f"/api/account/notifications/{notification['id']}/read")
    assert read.status_code == 200
    assert read.get_json()["unread"] == 0
    assert alice.get("/api/account/notifications/unread-count").get_json()["unread"] == 0

    account_service.notify_camera_alert({**alert, "id": "evt-2"})
    account_service.notify_camera_alert({**alert, "id": "evt-3"})
    assert alice.get("/api/account/notifications/unread-count").get_json()["unread"] == 2
    assert alice.post("/api/account/notifications/read-all").get_json()["updated"] == 2
    assert alice.get("/api/account/notifications/unread-count").get_json()["unread"] == 0

    # Real-time subscriber receives the payload for the associated user.
    subscriber = account_service.subscribe(1)
    try:
        account_service.notify_camera_alert({**alert, "id": "evt-4"})
        payload = subscriber.get_nowait()
        assert payload["alertId"] == "evt-4"
        assert payload["alertType"] == "Fight"
    finally:
        account_service.unsubscribe(1, subscriber)

    # Removing the association stops further notifications.
    assert alice.delete("/api/account/cameras/camera_0").status_code == 200
    assert account_service.notify_camera_alert({**alert, "id": "evt-5"}) == 0


def test_notification_stream_delivers_in_real_time(app):
    client = app.test_client()
    client.post("/api/account/register", json={"username": "carol", "password": "secret12"})
    client.post("/api/account/cameras", json={"cameraId": "camera_9", "cameraName": "Lab"})

    response = client.get("/api/account/notifications/stream", buffered=False)
    chunks = iter(response.response)

    assert b"retry:" in next(chunks)

    account_service.notify_camera_alert({
        "id": "evt-stream", "anomaly_type": "Intrusion", "camera_id": "camera_9",
        "confidence": 0.77, "timestamp": "2026-12-15T11:00:00+00:00",
    })

    event = next(chunks)
    assert b"event: notification" in event
    assert b"evt-stream" in event
    assert b"Intrusion" in event
    response.close()
