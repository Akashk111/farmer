from datetime import date

from backend.live_sync import sync_market_prices
from backend.models import MarketPrice, SyncStatus


def test_live_snapshot_and_status_labels_and_ai_advisory(client, farmer_user):
    resp = client.get("/api/live/snapshot?district=Mysuru")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["district"] == "Mysuru"
    assert set(data["status_labels"].keys()) == {"market", "weather", "forecast", "rainfall"}
    for lbl in data["status_labels"].values():
        assert lbl in {"LIVE", "DELAYED", "HISTORICAL", "FORECAST", "UNAVAILABLE"}
    assert "ai_advisory" in data
    assert len(data["ai_advisory"]["top_crops"]) == 3
    assert data["ai_advisory"]["irrigation_suggestion"]
    assert len(data["ai_advisory"]["alerts"]) >= 1
    assert "sync_meta" in data
    assert data["sync_meta"]["market_interval_min"] == 30
    assert data["sync_meta"]["weather_interval_min"] == 15


def test_live_sync_preserves_valid_data_on_failure_and_cron_and_sse(client, app):
    with app.app_context():
        # Insert a valid live record first
        db_row = MarketPrice(
            crop_name="Ragi",
            market_name="Mysuru APMC",
            district="Mysuru",
            state="Karnataka",
            recorded_date=date.today(),
            min_price_inr_qtl=3900.0,
            max_price_inr_qtl=4300.0,
            modal_price_inr_qtl=4150.0,
            data_source="AGMARKNET Live (data.gov.in)",
            is_live=True,
        )
        from backend.models import db
        db.session.add(db_row)
        db.session.commit()

        # Sync without API key -> must return DELAYED (since valid live data exists) and keep DB row
        res = sync_market_prices(api_key="", allow_network=False, force=True)
        assert res["status_label"] == "DELAYED"
        assert MarketPrice.query.filter_by(crop_name="Ragi", is_live=True).count() >= 1
        assert SyncStatus.query.filter_by(feed_name="agmarknet_market").first() is not None

    # Cron endpoint
    cron_resp = client.get("/api/cron/sync")
    assert cron_resp.status_code == 200
    assert cron_resp.get_json()["ok"] is True

    # SSE stream endpoint
    sse_resp = client.get("/api/live/stream?district=Belagavi")
    assert sse_resp.status_code == 200
    assert "text/event-stream" in sse_resp.content_type
    assert b"event: live_update" in sse_resp.data


def test_dashboard_renders_live_sync_and_ai_cards(client, farmer_user):
    with client.session_transaction() as sess:
        sess["user_id"] = farmer_user
    resp = client.get("/dashboard?district=Mysuru")
    assert resp.status_code == 200
    assert b"Live API Sync" in resp.data
    assert b"Live AI Farming Assistant" in resp.data
    assert b"dashLiveSyncBtn" in resp.data
