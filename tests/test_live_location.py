from backend.live_location import haversine_km
from backend.models import FarmLocation


def test_haversine_distance_and_location_analyze(client):
    # Mysuru to Bengaluru ~ 125-145 km
    dist = haversine_km(12.2958, 76.6394, 12.9716, 77.5946)
    assert 120.0 <= dist <= 150.0

    page = client.get("/live-location")
    assert page.status_code == 200
    assert b"Detect My Location" in page.data
    assert b"gpsLeafletMap" in page.data

    # Analyze Mysuru coordinates
    resp = client.post("/api/location/analyze", json={"latitude": 12.2958, "longitude": 76.6394})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["ok"] is True
    assert data["district"] == "Mysuru"
    assert len(data["recommended_crops"]) >= 1
    assert len(data["nearby_apmc_markets"]) >= 1
    assert data["nearby_apmc_markets"][0]["distance_km"] >= 0
    assert "openstreetmap.org/directions" in data["nearby_apmc_markets"][0]["directions_url"]


def test_location_privacy_and_crud(client, farmer_user):
    # Public access to saved coordinates must be blocked
    unauth = client.get("/api/location/farms")
    assert unauth.status_code == 401

    with client.session_transaction() as sess:
        sess["user_id"] = farmer_user

    # Consent required
    no_consent = client.post(
        "/api/location/save",
        json={"latitude": 12.2958, "longitude": 76.6394, "label": "North Plot", "consent_granted": False},
    )
    assert no_consent.status_code == 400

    # Save with consent
    saved = client.post(
        "/api/location/save",
        json={"latitude": 12.2958, "longitude": 76.6394, "label": "North Plot", "accuracy_m": 18.5, "consent_granted": True},
    )
    assert saved.status_code == 200
    loc_id = saved.get_json()["location"]["id"]
    assert saved.get_json()["location"]["district"] == "Mysuru"

    # List saved
    listed = client.get("/api/location/farms")
    assert listed.status_code == 200
    assert len(listed.get_json()["locations"]) == 1

    # Edit saved
    edited = client.post(
        "/api/location/save",
        json={"id": loc_id, "latitude": 12.30, "longitude": 76.64, "label": "Updated Plot", "consent_granted": True},
    )
    assert edited.status_code == 200
    assert edited.get_json()["location"]["label"] == "Updated Plot"

    # Delete saved
    deleted = client.delete(f"/api/location/{loc_id}")
    assert deleted.status_code == 200
    assert FarmLocation.query.filter_by(id=loc_id).count() == 0
