import io
import os
from unittest.mock import patch
from PIL import Image

from backend.models import Crop, CropCalendarPlan, CommunityPost, Farm, FarmCultivationLog
from backend.live_weather import get_live_district_weather
from backend.live_market import fetch_live_agmarknet_prices
from backend.media_registry import SOIL_GALLERY_ITEMS


def _login_farmer(client):
    return client.post(
        "/login",
        data={"identifier": "farmer@test.local", "password": "FarmerPass123"},
        follow_redirects=True,
    )


def _login_admin(client):
    return client.post(
        "/login",
        data={"identifier": "admin@test.local", "password": "AdminPass123"},
        follow_redirects=True,
    )


def _make_test_jpeg(color=(45, 145, 60)) -> io.BytesIO:
    buf = io.BytesIO()
    Image.new("RGB", (120, 120), color=color).save(buf, format="JPEG")
    buf.seek(0)
    return buf


def test_all_crops_and_soils_have_unique_real_photos(app, client):
    """Every crop has a unique existing JPG image; all 6 soil photos & hero/cards exist."""
    static_img_dir = os.path.join(app.static_folder, "images")
    with app.app_context():
        crops = Crop.query.all()
        assert len(crops) >= 24
        seen_paths = set()
        for c in crops:
            assert c.image_filename and c.image_filename.endswith(".jpg"), f"{c.crop_name} missing .jpg"
            full = os.path.join(static_img_dir, c.image_filename)
            assert os.path.exists(full), f"Missing photo file: {full}"
            assert c.image_filename not in seen_paths, f"Duplicate crop image: {c.image_filename}"
            seen_paths.add(c.image_filename)

    for s in SOIL_GALLERY_ITEMS:
        assert os.path.exists(os.path.join(static_img_dir, s["image"])), f"Missing soil photo: {s['image']}"

    for fixed in [
        "hero/hero_karnataka_farm.jpg",
        "cards/card_soil_photo.jpg",
        "cards/card_crop_photo.jpg",
        "cards/card_weather_photo.jpg",
        "soils/soil_testing.jpg",
    ]:
        assert os.path.exists(os.path.join(static_img_dir, fixed)), f"Missing photo: {fixed}"

    crops_resp = client.get("/crops")
    assert crops_resp.status_code == 200
    assert b"Cardamom" in crops_resp.data
    assert b"Turmeric" in crops_resp.data
    assert b"Mango" in crops_resp.data
    assert b"Sunflower" in crops_resp.data
    assert b"Wheat" in crops_resp.data


def test_disease_detection_upload_and_disclaimer(client):
    """Module 2: Leaf photo upload returns non-certain preliminary screening & prevention."""
    resp_get = client.get("/disease-detection")
    assert resp_get.status_code == 200

    img_buf = _make_test_jpeg(color=(165, 130, 55))
    resp_post = client.post(
        "/disease-detection",
        data={"crop_name": "Paddy", "crop_photo": (img_buf, "leaf_spot.jpg")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert resp_post.status_code == 200
    assert b"Not Certain" in resp_post.data or b"Uncertain" in resp_post.data
    assert b"Safe Prevention" in resp_post.data

    bad_post = client.post(
        "/disease-detection",
        data={"crop_name": "Paddy", "crop_photo": (io.BytesIO(b"not an image"), "bad.txt")},
        content_type="multipart/form-data",
    )
    assert bad_post.status_code == 200
    assert b"Please upload a valid JPG" in bad_post.data


def test_smart_irrigation_profit_fertilizer_calendar_and_schemes(client, app, farmer_user):
    """Modules 3, 7, 8, 9, 11, 12 end-to-end verification."""
    # Module 3: Smart Irrigation
    irr = client.get("/smart-irrigation?district=Mandya&crop_name=Sugarcane&crop_stage=Flowering&soil_type=Alluvial&area_acres=3")
    assert irr.status_code == 200
    assert b"7-Day Rain-Adjusted Irrigation Schedule" in irr.data

    # Module 7: Profit Calculator
    prof = client.post(
        "/profit-calculator",
        data={
            "crop_name": "Maize",
            "area_acres": "2",
            "seed_cost": "2500",
            "fertilizer_cost": "4500",
            "labour_cost": "10000",
            "irrigation_cost": "1500",
            "other_cost": "1500",
            "expected_yield_qtl": "40",
            "selling_price": "2000",
        },
    )
    assert prof.status_code == 200
    assert b"80,000" in prof.data  # Estimated Revenue
    assert b"60,000" in prof.data  # Estimated Net Profit
    assert b"500 / Qtl" in prof.data  # Break-even price (20000 / 40)
    assert b"Planning Estimates Only" in prof.data

    # Module 8: 11-Parameter Soil & Fertilizer Advisor + PDF Report
    fert = client.post(
        "/fertilizer-advisor",
        data={
            "soil_type": "Lateritic",
            "soil_ph": "5.1",
            "nitrogen": "",
            "phosphorus": "9",
            "potassium": "150",
            "sulphur_status": "Low",
            "copper_status": "Sufficient",
            "manganese_status": "Low",
        },
    )
    assert fert.status_code == 200
    assert b"Strongly Acidic" in fert.data
    assert b"Missing (Unknown)" in fert.data
    assert b"Sulphur (S) Reported Low" in fert.data
    assert b"Manganese (Mn) Reported Low" in fert.data
    assert b"No Unsupported Chemical Dosage Claims" in fert.data

    soil_pdf = client.post(
        "/soil-health/report/pdf",
        data={"soil_type": "Lateritic", "soil_ph": "5.1", "sulphur_status": "Low", "copper_status": "Low", "manganese_status": "Low"},
    )
    assert soil_pdf.status_code == 200
    assert soil_pdf.mimetype == "application/pdf"
    assert soil_pdf.data.startswith(b"%PDF")

    # Module 9: Crop Calendar (save & delete)
    _login_farmer(client)
    cal = client.post(
        "/crop-calendar",
        data={"action": "save", "crop_name": "Ragi", "district": "Hassan", "start_date": "2026-07-01", "notes": "Kharif plot"},
        follow_redirects=True,
    )
    assert cal.status_code == 200
    assert b"Saved crop calendar schedule for Ragi" in cal.data
    with app.app_context():
        assert CropCalendarPlan.query.filter_by(crop_name="Ragi", district="Hassan").first() is not None

    # Module 11/13: Bilingual Voice & Chatbot API (Nav + District Q&A + Crop Q&A)
    v_en = client.post("/api/voice-query", json={"query": "open weather forecast", "lang": "en"})
    assert v_en.status_code == 200
    assert v_en.get_json()["navigate_url"] == "/weather"

    v_dist = client.post("/api/voice-query", json={"query": "what crops grow in Mandya", "lang": "en"})
    assert v_dist.status_code == 200
    assert "Mandya" in v_dist.get_json()["reply"]
    assert v_dist.get_json()["kind"] == "district_qa"

    v_kn = client.post("/api/voice-query", json={"query": "ಮಾರುಕಟ್ಟೆ ದರ", "lang": "kn"})
    assert v_kn.status_code == 200
    assert v_kn.get_json()["navigate_url"] == "/market"

    # Module 12: Government Schemes
    sch = client.get("/schemes")
    assert sch.status_code == 200
    assert b"PM-KISAN" in sch.data
    assert b"https://pmkisan.gov.in/" in sch.data
    assert b"2025-11-15" in sch.data


def test_farm_cultivation_log_and_community_moderation(client, app, farmer_user, admin_user):
    """Modules 6 & 13: Cultivation logs, community post + photo + comment + report + admin moderation."""
    _login_farmer(client)
    with app.app_context():
        farm = Farm(user_id=farmer_user, farm_name="Hassan Test Plot", district="Hassan", land_area=2.5, land_area_unit="Acre")
        db_session = __import__("backend.models", fromlist=["db"]).db.session
        db_session.add(farm)
        db_session.commit()
        farm_id = farm.id

    log_resp = client.post(
        f"/farms/{farm_id}/logs",
        data={
            "crop_name": "Ragi",
            "season": "Kharif",
            "area_acres": "2.5",
            "planting_date": "2026-07-10",
            "expenses_inr": "14000",
            "harvest_qty_qtl": "16.5",
            "status": "Harvested",
            "notes": "GPU-28 variety",
        },
        follow_redirects=True,
    )
    assert log_resp.status_code == 200
    assert b"GPU-28 variety" in log_resp.data
    with app.app_context():
        assert FarmCultivationLog.query.filter_by(farm_id=farm_id, crop_name="Ragi").first() is not None

    # Irrigation Log
    irr_resp = client.post(
        f"/farms/{farm_id}/irrigation",
        data={
            "crop_name": "Ragi",
            "irrigation_date": "2026-07-18",
            "method": "Sprinkler",
            "duration_hours": "3.5",
            "water_mm": "22",
            "notes": "Post-sowing irrigation",
        },
        follow_redirects=True,
    )
    assert irr_resp.status_code == 200
    assert b"Post-sowing irrigation" in irr_resp.data

    # Community Post + Photo + Reply + Report + Admin Hide
    post_resp = client.post(
        "/community",
        data={
            "title": "Drip spacing for Arecanut in Puttur",
            "category": "Water & Soil",
            "district": "Dakshina Kannada",
            "body": "Sharing my observation on drip emitters per palm during summer.",
            "photo": (_make_test_jpeg(), "garden.jpg"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert post_resp.status_code == 200
    assert b"Drip spacing for Arecanut in Puttur" in post_resp.data

    with app.app_context():
        p = CommunityPost.query.filter_by(title="Drip spacing for Arecanut in Puttur").first()
        assert p is not None
        pid = p.id

    c_resp = client.post(f"/community/{pid}/comment", data={"body": "Two 8 LPH drippers work well!"}, follow_redirects=True)
    assert c_resp.status_code == 200
    assert b"Two 8 LPH drippers work well!" in c_resp.data

    rep_resp = client.post(f"/community/{pid}/report", data={"reason": "Check review"}, follow_redirects=True)
    assert rep_resp.status_code == 200
    assert b"Post reported for moderator review" in rep_resp.data

    client.get("/logout")
    _login_admin(client)
    mod_resp = client.post(f"/admin/community/{pid}/toggle", follow_redirects=True)
    assert mod_resp.status_code == 200
    with app.app_context():
        assert CommunityPost.query.get(pid).is_hidden is True


def test_live_weather_and_market_honest_fallback(app):
    """Verify live weather & market helpers return structured error when offline/unconfigured without inventing numbers."""
    # Weather test mode disabled network -> available=False with error message
    w_off = get_live_district_weather("Kodagu", app.config["DATASETS_FOLDER"], allow_network=False)
    assert w_off["available"] is False
    assert w_off["error"]

    # Mocked Open-Meteo response
    mock_payload = {
        "current": {"time": "2026-12-04T00:15", "temperature_2m": 24.5, "relative_humidity_2m": 82, "precipitation": 1.2, "weather_code": 61, "wind_speed_10m": 8.4},
        "daily": {
            "time": ["2026-12-04", "2026-12-05"],
            "weather_code": [61, 2],
            "temperature_2m_max": [28.0, 29.0],
            "temperature_2m_min": [18.0, 18.5],
            "precipitation_sum": [12.5, 0.0],
            "wind_speed_10m_max": [11.0, 9.0],
        },
    }
    with patch("backend.live_weather._http_get_json", return_value=mock_payload):
        w_live = get_live_district_weather("Kodagu", app.config["DATASETS_FOLDER"], allow_network=True)
        assert w_live["available"] is True
        assert w_live["temperature_c"] == 24.5
        assert len(w_live["forecast_7d"]) == 2

    # Market without API key returns honest disclosure
    m_off = fetch_live_agmarknet_prices("", crop_filter="Paddy", allow_network=False)
    assert m_off["available"] is False
    assert "DATA_GOV_IN_API_KEY" in m_off["reason"]
