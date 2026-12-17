import io
from backend.models import Farm, Recommendation, SoilData


def login_as_farmer(client):
    return client.post(
        "/login",
        data={"identifier": "farmer@test.local", "password": "FarmerPass123"},
        follow_redirects=True,
    )


def login_as_admin(client):
    return client.post(
        "/login",
        data={"identifier": "admin@test.local", "password": "AdminPass123"},
        follow_redirects=True,
    )


def test_farm_creation_and_editing(client, app, farmer_user):
    """Scenarios 4 & 5: Create and edit farm profile while preserving NULL soil fields."""
    login_as_farmer(client)
    create_resp = client.post(
        "/farms",
        data={
            "farm_name": "Sullia Spice Plot",
            "district": "Dakshina Kannada",
            "taluk": "Sullia",
            "village": "Bellare",
            "land_area": "3.5",
            "land_area_unit": "Acre",
            "soil_type": "Lateritic",
            "soil_ph": "",  # Intentionally blank -> NULL
            "irrigation_availability": "Medium",
        },
        follow_redirects=True,
    )
    assert create_resp.status_code == 200
    assert b"Sullia Spice Plot" in create_resp.data

    with app.app_context():
        farm = Farm.query.filter_by(farm_name="Sullia Spice Plot").first()
        assert farm is not None
        assert farm.soil_ph is None  # Never coerced to 0!
        farm_id = farm.id

    edit_resp = client.post(
        f"/farms/{farm_id}/edit",
        data={
            "farm_name": "Sullia Spice Plot Updated",
            "district": "Dakshina Kannada",
            "taluk": "Sullia",
            "land_area": "4.0",
            "land_area_unit": "Acre",
            "soil_type": "Lateritic",
            "soil_ph": "5.4",
            "irrigation_availability": "High",
        },
        follow_redirects=True,
    )
    assert edit_resp.status_code == 200
    with app.app_context():
        farm = Farm.query.get(farm_id)
        assert farm.farm_name == "Sullia Spice Plot Updated"
        assert farm.soil_ph == 5.4
        assert farm.irrigation_availability == "High"


def test_recommendation_workflow_history_comparison_and_pdf(client, app, farmer_user):
    """Scenarios 6, 11, 15: Run recommendation, compare crops, and generate PDF report."""
    login_as_farmer(client)
    resp = client.post(
        "/recommend",
        data={
            "district": "Dakshina Kannada",
            "taluk": "Bantwal",
            "season": "Kharif",
            "water_availability": "High",
            "soil_type": "Lateritic",
            "soil_ph": "5.4",
            "nitrogen": "250",
            "phosphorus": "25",
            "potassium": "160",
            "expected_rainfall_mm": "2800",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"Top 5 Suitable Crops" in resp.data

    with app.app_context():
        rec = Recommendation.query.order_by(Recommendation.id.desc()).first()
        assert rec is not None
        rec_id = rec.id
        top_ids = [str(d.crop_id) for d in rec.details[:3]]

    # Scenario 11: Crop comparison
    cmp_resp = client.get(f"/compare?crops={','.join(top_ids)}&rec_id={rec_id}")
    assert cmp_resp.status_code == 200
    assert b"Overall Suitability" in cmp_resp.data

    # Scenario 15: PDF Report generation
    pdf_resp = client.get(f"/reports/{rec_id}/pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.mimetype == "application/pdf"
    assert pdf_resp.data.startswith(b"%PDF")


def test_csv_upload_valid_and_invalid(client, app, admin_user):
    """Scenarios 12 & 13: Valid CSV upload succeeds; malformed/invalid CSV is rejected."""
    login_as_admin(client)

    valid_csv = (
        b"district,taluk,dominant_soil_type,soil_ph,nitrogen_kg_ha,phosphorus_kg_ha,potassium_kg_ha,data_source\n"
        b"Dakshina Kannada,Kadaba,Lateritic,5.3,265,22,165,Test Verified Upload\n"
    )
    ok_resp = client.post(
        "/admin/data",
        data={"dataset_type": "soil", "csv_file": (io.BytesIO(valid_csv), "soil_extra.csv")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert ok_resp.status_code == 200
    assert b"Uploaded and ingested 1 rows" in ok_resp.data
    with app.app_context():
        assert SoilData.query.filter_by(taluk="Kadaba").first() is not None

    # Invalid CSV (missing required column & invalid extension)
    bad_csv = b"wrong_col,another\n1,2\n"
    bad_resp = client.post(
        "/admin/data",
        data={"dataset_type": "soil", "csv_file": (io.BytesIO(bad_csv), "bad.csv")},
        content_type="multipart/form-data",
    )
    assert bad_resp.status_code == 400


def test_market_data_unavailable_and_weather_and_kannada_and_responsive(client, farmer_user):
    """Scenarios 14, 17, 18: Market unavailable state, Kannada toggle, mobile responsive markup."""
    # Scenario 14: Market data unavailable for an unrecorded crop/market combo
    mkt_resp = client.get("/market?crop=Sugarcane&market=Mangaluru+APMC")
    assert mkt_resp.status_code == 200
    assert b"Market Data Unavailable" in mkt_resp.data

    # Scenario 18: Kannada language selection
    lang_resp = client.get("/set-language/kn", follow_redirects=True)
    assert lang_resp.status_code == 200
    assert "ಬೆಳೆ ಆಯ್ಕೆ ಯೋಜಕ".encode("utf-8") in lang_resp.data

    # Scenario 17: Mobile responsiveness markup + 3D Hero & Interactive 3D Farm (in English)
    client.get("/set-language/en")
    home = client.get("/")
    assert home.status_code == 200
    assert b'name="viewport"' in home.data
    assert b"navbar-toggler" in home.data
    assert b"Grow Smarter." in home.data
    assert b"Choose Better." in home.data
    assert b"Find My Best Crop" in home.data
    assert b"Explore Crop Advisor" in home.data
    assert b"Explore Platform" in home.data
    assert b"Smart Agriculture for Better Farming" in home.data
    assert b"openingIntroOverlay" in home.data
    assert b"skipIntroBtn" in home.data
    assert b"enterFullscreenFarmBtn" in home.data
    assert b"exitFullscreenFarmBtn" in home.data
    assert b"homeNpkChart" in home.data
    assert b"data-countup" in home.data
    assert b"opening_intro.js" in home.data
    assert b"Soil Testing Progress" in home.data
    assert b"Crop Recommendation" in home.data
    assert b"Weather &amp; Rainfall" in home.data
    assert b"hero3dCanvas" in home.data
    assert b"farm3dCanvas" in home.data
    assert b"three_hero.js" in home.data
    assert b"three_farm.js" in home.data

    # Public routes check including new /soil-health & /districts
    for route in ["/crops", "/weather", "/soil-health", "/districts", "/about", "/contact"]:
        assert client.get(route).status_code == 200

    # Authenticated farmer workspace routes check
    login_as_farmer(client)
    for route in ["/dashboard", "/farms", "/recommend", "/history", "/reports", "/api/crops", "/api/weather", "/api/market", "/api/farms"]:
        assert client.get(route).status_code == 200


def test_admin_crop_crud_and_weights_update(client, app, admin_user):
    """Verify admin crop CRUD, weight customization, and REST recommendation API."""
    login_as_admin(client)

    # Update weights
    w_resp = client.post(
        "/admin/weights",
        data={"soil_weight": "0.40", "season_weight": "0.20", "water_weight": "0.20", "risk_weight": "0.20"},
        follow_redirects=True,
    )
    assert w_resp.status_code == 200
    assert b"Crop scoring weights updated" in w_resp.data

    # Add new crop via admin CRUD
    c_resp = client.post(
        "/admin/crops",
        data={
            "crop_code": "CRP099",
            "crop_name": "Ginger",
            "scientific_name": "Zingiber officinale",
            "category": "Spice",
            "suitable_soil_types": "Lateritic|Red Loam",
            "suitable_seasons": "Kharif",
            "suitable_districts": "Dakshina Kannada|Hassan|Kodagu",
            "water_requirement": "Medium",
            "min_ph": "5.5",
            "max_ph": "6.8",
            "min_rainfall_mm": "1500",
            "max_rainfall_mm": "3500",
            "growing_duration_days": "240",
            "production_risk": "0.35",
            "market_risk": "0.45",
            "description": "High-value rhizome spice crop.",
            "data_source": "Test Admin Entry",
        },
        follow_redirects=True,
    )
    assert c_resp.status_code == 200
    assert b"Ginger" in c_resp.data

    # REST API recommendation endpoint
    api_resp = client.post(
        "/api/recommendations",
        json={
            "district": "Dakshina Kannada",
            "season": "Kharif",
            "soil_type": "Lateritic",
            "soil_ph": 5.3,
            "water_availability": "High",
        },
    )
    assert api_resp.status_code == 201
    data = api_resp.get_json()
    assert len(data["top_five"]) == 5
    assert data["is_provisional"] is True  # NPK & expected_rainfall omitted

