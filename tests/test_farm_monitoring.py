def test_farm_monitoring_and_central_status(client):
    page = client.get("/farm-monitoring")
    assert page.status_code == 200
    assert b"Live Farm &amp; Satellite Monitoring" in page.data

    mon_resp = client.post("/api/farm-monitoring", json={"latitude": 12.2958, "longitude": 76.6394})
    assert mon_resp.status_code == 200
    data = mon_resp.get_json()
    assert data["ok"] is True
    assert "satellite" in data
    assert "vegetation" in data
    assert data["satellite"]["status_badge"] in {"LATEST AVAILABLE", "HISTORICAL", "OFFLINE"}

    status_resp = client.get("/api/central-status")
    assert status_resp.status_code == 200
    sdata = status_resp.get_json()
    assert "open_meteo_weather" in sdata["providers"]
    assert "agmarknet_data_gov_in" in sdata["providers"]
    assert "planetary_computer_sentinel2" in sdata["providers"]
