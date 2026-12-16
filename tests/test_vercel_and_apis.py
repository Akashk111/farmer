import importlib
import os
import sys

from tests.test_routes import login_as_farmer


def test_vercel_config_and_entrypoint_read_only_safe(monkeypatch):
    """Verify Vercel mode routes SQLite and uploads to /tmp and exports api.index.app cleanly."""
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("SECRET_KEY", raising=False)

    import config
    importlib.reload(config)
    assert config.IS_VERCEL is True
    assert config.Config.SQLALCHEMY_DATABASE_URI == "sqlite:////tmp/crop_planner.db"
    assert config.Config.UPLOAD_FOLDER == "/tmp/uploads"
    assert len(config.Config.SECRET_KEY) >= 32

    import api.index as vercel_entry
    importlib.reload(vercel_entry)
    assert vercel_entry.app is not None

    # Restore non-Vercel config for subsequent tests
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    importlib.reload(config)


def test_api_health_and_json_error_handling(client):
    """Verify /api/health, all public API endpoints, and JSON 404/400 error handling."""
    health = client.get("/api/health")
    assert health.status_code == 200
    data = health.get_json()
    assert data["status"] == "ok"
    assert data["database"] == "connected"
    assert data["crops_count"] > 0

    # Unknown API route must return JSON 404, not HTML
    missing = client.get("/api/does-not-exist")
    assert missing.status_code == 404
    assert missing.get_json()["code"] == 404

    # Public API endpoints
    assert client.get("/api/crops").status_code == 200
    assert client.get("/api/weather?district=Udupi").status_code == 200
    assert client.get("/api/market?crop=Paddy").status_code == 200
    assert client.get("/api/districts/UnknownDistrict").status_code == 404

    # Voice query empty payload returns 400 JSON
    vq_empty = client.post("/api/voice-query", json={"query": ""})
    assert vq_empty.status_code == 400
    assert "error" in vq_empty.get_json()

    vq_ok = client.post("/api/voice-query", json={"query": "best crop for Udupi", "lang": "en"})
    assert vq_ok.status_code == 200


def test_authenticated_api_farms_and_recommendations(client, farmer_user):
    """Verify /api/farms and /api/recommendations work and validate bad inputs."""
    unauth = client.get("/api/farms")
    assert unauth.status_code == 401

    login_as_farmer(client)
    farms_resp = client.get("/api/farms")
    assert farms_resp.status_code == 200
    assert isinstance(farms_resp.get_json(), list)

    bad_rec = client.post("/api/recommendations", json={"district": "Udupi"})
    assert bad_rec.status_code == 400

    bad_farm = client.post(
        "/api/recommendations",
        json={"district": "Udupi", "season": "Kharif", "farm_id": 999999},
    )
    assert bad_farm.status_code == 404

    good_rec = client.post(
        "/api/recommendations",
        json={
            "district": "Udupi",
            "season": "Kharif",
            "soil_type": "Lateritic",
            "soil_ph": 5.6,
            "water_availability": "High",
        },
    )
    assert good_rec.status_code == 201
    rec_json = good_rec.get_json()
    assert rec_json["recommendation_id"] > 0
    assert len(rec_json["top_five"]) == 5
