from datetime import date


def test_historical_data_page_and_api(client):
    """Verify /historical-data and /api/historical-data support 2022-2026 + LIVE YEAR comparison."""
    current_year = date.today().year
    page_live = client.get("/historical-data?district=Dakshina+Kannada&year=live&compare_year=2024")
    assert page_live.status_code == 200
    assert b"LIVE YEAR" in page_live.data
    assert b"histRainCompareChart" in page_live.data
    assert b"histMarketChart" in page_live.data

    for yr in [2022, 2023, 2024, 2025, current_year]:
        api_r = client.get(f"/api/historical-data?district=Dakshina+Kannada&year={yr}&compare_year=2024")
        assert api_r.status_code == 200
        d = api_r.get_json()
        assert d["selected_year"] == yr
        assert d["compare_year"] == 2024


def test_market_sorting_and_voice_assistant_market_qa(client):
    """Verify /api/market sorting and AI assistant market price Q&A."""
    resp = client.get("/api/market?sort=modal_desc")
    assert resp.status_code == 200
    recs = resp.get_json()["records"]
    modals = [r["modal"] for r in recs if r["modal"] is not None]
    assert modals == sorted(modals, reverse=True)

    vq = client.post("/api/voice-query", json={"query": "what is the market price of Paddy", "lang": "en"})
    assert vq.status_code == 200
    v_data = vq.get_json()
    assert v_data["kind"] == "market_qa"
    assert "Paddy" in v_data["reply"]
    assert "source_type" in v_data


def test_redesigned_dashboard_filters_and_preferences(client, farmer_user):
    """Verify redesigned /dashboard filters (district, year, crop search) and /api/dashboard/preferences."""
    from tests.test_routes import login_as_farmer

    login_as_farmer(client)
    resp = client.get("/dashboard?district=Udupi&year=2024&q=Paddy")
    assert resp.status_code == 200
    for marker in [
        b"Precision Crop, Weather",
        b"Soil Health Summary",
        b"Market Price Overview",
        b"Farmer Workspace Settings",
        b"sidebarCollapseBtn",
        b"Historical Data",
    ]:
        assert marker in resp.data

    pref_resp = client.post(
        "/api/dashboard/preferences",
        json={"district": "Kodagu", "preferred_language": "kn"},
    )
    assert pref_resp.status_code == 200
    p_data = pref_resp.get_json()
    assert p_data["status"] == "saved"
    assert p_data["district"] == "Kodagu"
    assert p_data["preferred_language"] == "kn"
