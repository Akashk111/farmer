from datetime import date
import json
from unittest.mock import patch

from backend.live_market import fetch_live_agmarknet_prices, sync_live_market_prices_to_db
from backend.models import MarketPrice


class _FakeHTTPResponse:
    def __init__(self, payload: dict, status: int = 200):
        self._body = json.dumps(payload).encode("utf-8")
        self.status = status
        self.headers = {}

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def test_market_api_filtering_and_validation(client):
    """Verify /api/market supports commodity, district, state, market filters and validates limit."""
    bad = client.get("/api/market?limit=abc")
    assert bad.status_code == 400
    assert "error" in bad.get_json()

    resp = client.get("/api/market?crop=Paddy&district=Dakshina+Kannada&state=Karnataka")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["count"] >= 1
    assert data["latest_available_date"] is not None
    assert data["stats"] is not None
    assert len(data["apmc_comparison"]) >= 1
    assert len(data["crop_trends"]) >= 1
    assert all(r["crop_name"] == "Paddy" and r["district"] == "Dakshina Kannada" for r in data["records"])


def test_live_market_fetch_and_deduplicated_db_sync(app):
    """Verify live AGMARKNET fetch normalizes records and syncs to DB without duplicates."""
    mock_api_response = {
        "records": [
            {
                "commodity": "Paddy",
                "variety": "Sona Masuri",
                "market": "Mangaluru",
                "district": "Dakshina Kannada",
                "state": "Karnataka",
                "arrival_date": "16/12/2026",
                "min_price": "2400",
                "max_price": "2700",
                "modal_price": "2550",
            }
        ]
    }
    with patch("urllib.request.urlopen", return_value=_FakeHTTPResponse(mock_api_response)):
        res = fetch_live_agmarknet_prices(
            api_key="test-key-only",
            crop_filter="Paddy",
            district_filter="Dakshina Kannada",
            state_filter="Karnataka",
            allow_network=True,
            force_refresh=True,
        )

    assert res["available"] is True
    assert res["is_live"] is True
    assert len(res["records"]) == 1
    assert res["records"][0]["modal_price_inr_qtl"] == 2550.0

    with app.app_context():
        before_count = MarketPrice.query.count()
        inserted = sync_live_market_prices_to_db(res["records"])
        assert inserted == 1
        assert MarketPrice.query.count() == before_count + 1

        # Re-syncing the same record must not create a duplicate
        inserted_again = sync_live_market_prices_to_db(res["records"])
        assert inserted_again == 0
        assert MarketPrice.query.count() == before_count + 1

        row = MarketPrice.query.filter_by(
            crop_name="Paddy",
            market_name="Mangaluru",
            recorded_date=date(2026, 12, 16),
        ).first()
        assert row is not None
        assert row.is_live is True
        assert row.modal_price_inr_qtl == 2550.0


def test_market_page_renders_charts_trends_and_missing_state(client):
    """Verify /market renders comparison charts, crop trends, and honest missing-data fallback."""
    ok_resp = client.get("/market?crop=Paddy")
    assert ok_resp.status_code == 200
    assert b"marketPriceChart" in ok_resp.data
    assert b"marketCompareChart" in ok_resp.data
    assert b"Crop-wise Price Trends" in ok_resp.data
    assert b"SAMPLE" in ok_resp.data

    miss_resp = client.get("/market?crop=Sugarcane&market=Mangaluru+APMC")
    assert miss_resp.status_code == 200
    assert b"Market Data Unavailable" in miss_resp.data
    assert b"Available crops:" in miss_resp.data
