from datetime import date, timedelta
from backend.models import Crop
from backend.scoring import calculate_crop_suitability
from backend.uncertainty import check_dataset_staleness


def test_missing_soil_information_stays_null_and_provisional(app):
    """Scenario 8: Missing soil fields must remain NULL, not zero, and flag provisional."""
    with app.app_context():
        coconut = Crop.query.filter_by(crop_name="Coconut").first()
        weights = {"soil": 0.30, "season": 0.25, "water": 0.25, "risk": 0.20}

        inputs = {
            "district": "Dakshina Kannada",
            "season": "Perennial",
            "soil_type": None,
            "soil_ph": None,
            "nitrogen": None,
            "phosphorus": None,
            "potassium": None,
            "water_availability": "Medium",
            "expected_rainfall_mm": 2500.0,
        }
        res = calculate_crop_suitability(coconut, inputs, weights)

        assert res["soil_score"] is None
        assert res["completeness"]["is_provisional"] is True
        assert res["completeness"]["completeness_pct"] == 70.0
        assert set(["soil_type", "soil_ph", "nitrogen", "phosphorus", "potassium"]).issubset(
            set(res["completeness"]["missing_fields"])
        )
        assert "provisional" in res["explanation_en"].lower()
        # Final score is computed across available factors (not dragged down by soil=0)
        assert res["final_score"] > 70.0


def test_missing_rainfall_information_flagged(app):
    """Scenario 9: Missing rainfall keeps rainfall out of water sub-score and flags missing."""
    with app.app_context():
        paddy = Crop.query.filter_by(crop_name="Paddy").first()
        weights = {"soil": 0.30, "season": 0.25, "water": 0.25, "risk": 0.20}

        inputs = {
            "district": "Dakshina Kannada",
            "season": "Kharif",
            "soil_type": "Lateritic",
            "soil_ph": 5.5,
            "nitrogen": 110.0,
            "phosphorus": 55.0,
            "potassium": 55.0,
            "water_availability": "High",
            "expected_rainfall_mm": None,
            "historical_rainfall_mm": None,
        }
        res = calculate_crop_suitability(paddy, inputs, weights)
        assert "rainfall" in res["completeness"]["missing_fields"]
        assert res["completeness"]["completeness_pct"] == 90.0
        assert res["completeness"]["is_provisional"] is True
        assert res["water_score"] == 100.0  # Based purely on water_availability without inventing rainfall


def test_insufficient_data_below_50_percent(app):
    """When completeness < 50%, suitability label must be 'Insufficient data'."""
    with app.app_context():
        paddy = Crop.query.filter_by(crop_name="Paddy").first()
        weights = {"soil": 0.30, "season": 0.25, "water": 0.25, "risk": 0.20}

        minimal_inputs = {
            "district": "Dakshina Kannada",
            "season": "Kharif",
            "soil_type": None,
            "soil_ph": None,
            "nitrogen": None,
            "phosphorus": None,
            "potassium": None,
            "water_availability": None,
            "expected_rainfall_mm": None,
            "historical_rainfall_mm": None,
        }
        res = calculate_crop_suitability(paddy, minimal_inputs, weights)
        assert res["completeness"]["completeness_pct"] < 50.0
        assert res["suitability_label"] == "Insufficient data"


def test_stale_dataset_warning():
    old_date = date.today() - timedelta(days=450)
    res = check_dataset_staleness(old_date, stale_days=365)
    assert res["is_stale"] is True
    assert "outdated" in res["warning"]
