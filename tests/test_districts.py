import json
from shapely.geometry import shape
from backend.models import Recommendation


EXPECTED_31_DISTRICTS = {
    "Bagalkote", "Ballari", "Belagavi", "Bengaluru Rural", "Bengaluru South",
    "Bengaluru Urban", "Bidar", "Chamarajanagar", "Chikkaballapura", "Chikkamagaluru",
    "Chitradurga", "Dakshina Kannada", "Davanagere", "Dharwad", "Gadag",
    "Hassan", "Haveri", "Kalaburagi", "Kodagu", "Kolar",
    "Koppal", "Mandya", "Mysuru", "Raichur", "Shivamogga",
    "Tumakuru", "Udupi", "Uttara Kannada", "Vijayanagara", "Vijayapura", "Yadgir",
}


def test_all_31_karnataka_districts_api_and_unique_profiles(client):
    """Verify all 31 Karnataka districts exist and return distinct agricultural info."""
    resp = client.get("/api/districts")
    assert resp.status_code == 200
    payload = resp.get_json()
    assert payload["count"] == 31

    names = [d["name"] for d in payload["districts"]]
    assert set(names) == EXPECTED_31_DISTRICTS

    seen_profiles = set()
    for name in names:
        d_resp = client.get(f"/api/districts/{name}")
        assert d_resp.status_code == 200
        d = d_resp.get_json()
        assert len(d["taluks"]) >= 4
        assert len(d["major_crops"]) >= 4
        assert len(d["soil_types"]) >= 2
        assert d["avg_annual_rainfall_mm"] > 400
        assert d["db_rainfall_summary"]["record_count"] >= 12
        assert len(d["challenges_en"]) >= 2
        assert d["recommendations_en"]

        # Ensure districts do not return identical cloned info
        sig = (d["avg_annual_rainfall_mm"], tuple(d["major_crops"]), d["recommendations_en"])
        seen_profiles.add(sig)

        # Weather page works for every district
        w_resp = client.get(f"/weather?district={name}")
        assert w_resp.status_code == 200

    assert len(seen_profiles) == 31


def test_karnataka_geojson_boundaries_and_containment(client):
    """Verify official GeoJSON state boundary & all 31 district polygons sit inside Karnataka."""
    st_resp = client.get("/api/geojson/karnataka-state")
    assert st_resp.status_code == 200
    st_gj = json.loads(st_resp.data)
    assert len(st_gj["features"]) == 1
    state_geom = shape(st_gj["features"][0]["geometry"])
    assert state_geom.is_valid

    minx, miny, maxx, maxy = state_geom.bounds
    assert 74.0 <= minx <= 74.2 and 78.4 <= maxx <= 78.7
    assert 11.5 <= miny <= 11.7 and 18.4 <= maxy <= 18.6

    dist_resp = client.get("/api/geojson/karnataka-districts")
    assert dist_resp.status_code == 200
    dist_gj = json.loads(dist_resp.data)
    assert len(dist_gj["features"]) == 31

    geo_names = set()
    for ft in dist_gj["features"]:
        dname = ft["properties"]["district"]
        geo_names.add(dname)
        poly = shape(ft["geometry"])
        assert poly.is_valid
        assert poly.area > 0
        # Every district polygon must lie within Karnataka's state boundary (buffer 0.01 for simplification tolerance)
        assert state_geom.buffer(0.01).contains(poly), f"{dname} exceeds Karnataka boundary!"
        assert state_geom.contains(poly.representative_point()), f"{dname} representative point outside state!"

    assert geo_names == EXPECTED_31_DISTRICTS


def test_districts_explorer_page_and_map(client):
    resp = client.get("/districts?district=Kalaburagi")
    assert resp.status_code == 200
    assert b"karnatakaLeafletMap" in resp.data
    assert b"kaZoomInBtn" in resp.data
    assert b"kaResetMapBtn" in resp.data
    assert b"karnatakaDistrictMap" not in resp.data
    assert b"Kalaburagi" in resp.data
    assert b"Tur (Red Gram)" in resp.data

    # Legacy alias Ramanagara resolves cleanly to Bengaluru South
    alias_resp = client.get("/api/districts/Ramanagara")
    assert alias_resp.status_code == 200
    assert alias_resp.get_json()["name"] == "Bengaluru South"


def test_smart_recommendation_varies_across_31_districts_and_includes_expenses(client, app, farmer_user):
    """Verify Kalaburagi vs Dakshina Kannada produce distinct top crops and expense estimates."""
    client.post("/login", data={"identifier": "farmer@test.local", "password": "FarmerPass123"})

    # 1. Kalaburagi dryland Black Cotton Kharif (2.5 acres)
    r1 = client.post(
        "/recommend",
        data={
            "district": "Kalaburagi",
            "taluk": "Aland",
            "season": "Kharif",
            "water_availability": "Low",
            "land_size": "2.5",
            "land_unit": "Acre",
            "soil_type": "Black Cotton",
            "soil_ph": "7.5",
            "expected_rainfall_mm": "720",
        },
        follow_redirects=True,
    )
    assert r1.status_code == 200
    assert b"Est. Cultivation Expense" in r1.data
    assert b"2.5 ac" in r1.data

    # 2. Dakshina Kannada coastal Lateritic Perennial (2.5 acres)
    r2 = client.post(
        "/recommend",
        data={
            "district": "Dakshina Kannada",
            "taluk": "Puttur",
            "season": "Perennial",
            "water_availability": "Medium",
            "land_size": "2.5",
            "land_unit": "Acre",
            "soil_type": "Lateritic",
            "soil_ph": "5.3",
            "expected_rainfall_mm": "3200",
        },
        follow_redirects=True,
    )
    assert r2.status_code == 200

    with app.app_context():
        recs = Recommendation.query.order_by(Recommendation.id.asc()).all()
        assert len(recs) >= 2
        rec_kalaburagi = recs[-2]
        rec_dk = recs[-1]
        assert rec_kalaburagi.land_size == 2.5
        assert rec_kalaburagi.top_crop_name != rec_dk.top_crop_name
        assert rec_kalaburagi.top_crop_name in {"Tur (Red Gram)", "Jowar", "Green gram", "Black gram", "Cotton"}
        assert rec_dk.top_crop_name in {"Cashew", "Coconut", "Black Pepper", "Arecanut", "Banana"}
