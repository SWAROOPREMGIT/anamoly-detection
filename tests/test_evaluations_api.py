"""Model-evaluation evidence served to the dashboard."""

import json

from backend.app import create_app
from backend.config import Config


def test_evaluations_endpoint_returns_only_genuine_reports(tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "RESULTS_FOLDER", str(tmp_path))
    monkeypatch.setattr(Config, "EVENTS_FOLDER", str(tmp_path / "events"))

    genuine = {
        "version": 1, "model": "two-stream", "kind": "validation",
        "dataset": "RWF-2000", "split": "validation", "samples": 400,
        "metrics": {"accuracy": 0.795, "precision": 0.7731, "recall": 0.835, "f1": 0.8029, "auc": 0.8768},
        "confusion": {"labels": ["NonFight", "Fight"], "counts": [[151, 49], [33, 167]]},
    }
    (tmp_path / "twostream_400_evaluation.json").write_text(json.dumps(genuine), encoding="utf-8")
    (tmp_path / "incomplete_evaluation.json").write_text(
        json.dumps({"version": 1, "model": "r3d-18", "kind": "validation", "metrics": {}}), encoding="utf-8")
    (tmp_path / "alerts.json").write_text("[]", encoding="utf-8")

    client = create_app().test_client()
    response = client.get("/api/analytics/evaluations")

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["total"] == 1
    assert payload["evaluations"][0]["model"] == "two-stream"
    assert payload["evaluations"][0]["metrics"]["accuracy"] == 0.795
