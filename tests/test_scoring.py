from backend.models import Crop
from backend.scoring import calculate_crop_suitability


def test_weighted_score_calculation(app):
    """Verify exact weighted score formula when all inputs are present."""
    with app.app_context():
        paddy = Crop.query.filter_by(crop_name="Paddy").first()
        assert paddy is not None

        inputs = {
            "district": "Dakshina Kannada",
            "season": "Kharif",
            "soil_type": "Lateritic",
            "soil_ph": 5.8,
            "nitrogen": 120.0,
            "phosphorus": 60.0,
            "potassium": 60.0,
            "water_availability": "High",
            "expected_rainfall_mm": 2400.0,
            "historical_rainfall_mm": 2400.0,
        }
        weights = {"soil": 0.30, "season": 0.25, "water": 0.25, "risk": 0.20}
        res = calculate_crop_suitability(paddy, inputs, weights, rainfall_cv=0.15, market_cv=0.05)

        expected = round(
            res["soil_score"] * 0.30
            + res["season_score"] * 0.25
            + res["water_score"] * 0.25
            + res["risk_score"] * 0.20,
            1,
        )
        assert res["final_score"] == expected
        assert res["completeness"]["completeness_pct"] == 100.0
        assert res["completeness"]["is_provisional"] is False
        assert res["suitability_label"] == "Highly suitable"


def test_low_water_availability_penalizes_high_water_crops(app):
    """Scenario 10: Low water availability must rank drought-hardy crops above Paddy."""
    with app.app_context():
        paddy = Crop.query.filter_by(crop_name="Paddy").first()
        cashew = Crop.query.filter_by(crop_name="Cashew").first()
        weights = {"soil": 0.30, "season": 0.25, "water": 0.25, "risk": 0.20}

        low_water_inputs = {
            "district": "Dakshina Kannada",
            "season": "Perennial",
            "soil_type": "Lateritic",
            "soil_ph": 5.5,
            "nitrogen": 100.0,
            "phosphorus": 40.0,
            "potassium": 80.0,
            "water_availability": "Low",
            "expected_rainfall_mm": 1400.0,
            "historical_rainfall_mm": None,
        }
        paddy_res = calculate_crop_suitability(paddy, low_water_inputs, weights)
        cashew_res = calculate_crop_suitability(cashew, low_water_inputs, weights)

        assert paddy_res["water_score"] < 60.0
        assert cashew_res["water_score"] >= 90.0
        assert cashew_res["final_score"] > paddy_res["final_score"]


def test_district_specificity_not_uniform(app):
    """Ensure Dakshina Kannada coastal crops differ from dryland Mandya/Tumakuru rankings."""
    with app.app_context():
        ragi = Crop.query.filter_by(crop_name="Ragi").first()
        weights = {"soil": 0.30, "season": 0.25, "water": 0.25, "risk": 0.20}

        dk_inputs = {
            "district": "Dakshina Kannada",
            "season": "Kharif",
            "soil_type": "Lateritic",
            "soil_ph": 5.2,
            "water_availability": "Medium",
            "expected_rainfall_mm": 3200.0,
        }
        hassan_inputs = {
            "district": "Hassan",
            "season": "Kharif",
            "soil_type": "Red Loam",
            "soil_ph": 6.4,
            "water_availability": "Low",
            "expected_rainfall_mm": 850.0,
        }
        res_dk = calculate_crop_suitability(ragi, dk_inputs, weights)
        res_ha = calculate_crop_suitability(ragi, hassan_inputs, weights)
        assert res_ha["final_score"] > res_dk["final_score"]
