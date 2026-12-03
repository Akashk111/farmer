from datetime import date
from typing import Optional
import numpy as np


COMPLETENESS_WEIGHTS = {
    "soil_type": 10.0,
    "soil_ph": 10.0,
    "npk": 10.0,
    "season": 25.0,
    "water_availability": 15.0,
    "rainfall": 10.0,
    "production_risk_ref": 10.0,
    "market_risk_ref": 10.0,
}

FIELD_LABELS_EN = {
    "soil_type": "Soil type",
    "soil_ph": "Soil pH",
    "nitrogen": "Nitrogen (N)",
    "phosphorus": "Phosphorus (P)",
    "potassium": "Potassium (K)",
    "season": "Cropping season",
    "water_availability": "Water / irrigation availability",
    "rainfall": "Expected or historical rainfall",
    "market_history": "Local APMC market price history",
}

FIELD_LABELS_KN = {
    "soil_type": "ಮಣ್ಣಿನ ಪ್ರಕಾರ",
    "soil_ph": "ಮಣ್ಣಿನ pH ಮೌಲ್ಯ",
    "nitrogen": "ಸಾರಜನಕ (N)",
    "phosphorus": "ರಂಜಕ (P)",
    "potassium": "ಪೊಟ್ಯಾಶ್ (K)",
    "season": "ಬೆಳೆ ಹಂಗಾಮು",
    "water_availability": "ನೀರು / ನೀರಾವರಿ ಲಭ್ಯತೆ",
    "rainfall": "ನಿರೀಕ್ಷಿತ ಅಥವಾ ಹಿಂದಿನ ಮಳೆ ಪ್ರಮಾಣ",
    "market_history": "ಸ್ಥಳೀಯ ಎಪಿಎಂಸಿ ಮಾರುಕಟ್ಟೆ ದರ ಇತಿಹಾಸ",
}


def assess_data_completeness(
    soil_type: Optional[str],
    soil_ph: Optional[float],
    nitrogen: Optional[float],
    phosphorus: Optional[float],
    potassium: Optional[float],
    season: Optional[str],
    water_availability: Optional[str],
    expected_rainfall_mm: Optional[float],
    historical_rainfall_mm: Optional[float],
    has_production_ref: bool = True,
    has_market_ref: bool = True,
) -> dict:
    """
    Calculate data completeness independently from suitability score.
    Missing values are never silently converted to zero.
    """
    total_weight = sum(COMPLETENESS_WEIGHTS.values())
    available_weight = 0.0
    missing_fields: list[str] = []

    if soil_type:
        available_weight += COMPLETENESS_WEIGHTS["soil_type"]
    else:
        missing_fields.append("soil_type")

    if soil_ph is not None:
        available_weight += COMPLETENESS_WEIGHTS["soil_ph"]
    else:
        missing_fields.append("soil_ph")

    # NPK contributes 10 points total (~3.33 each)
    npk_present = 0
    for key, val in [("nitrogen", nitrogen), ("phosphorus", phosphorus), ("potassium", potassium)]:
        if val is not None:
            npk_present += 1
        else:
            missing_fields.append(key)
    available_weight += COMPLETENESS_WEIGHTS["npk"] * (npk_present / 3.0)

    if season:
        available_weight += COMPLETENESS_WEIGHTS["season"]
    else:
        missing_fields.append("season")

    if water_availability:
        available_weight += COMPLETENESS_WEIGHTS["water_availability"]
    else:
        missing_fields.append("water_availability")

    if expected_rainfall_mm is not None or historical_rainfall_mm is not None:
        available_weight += COMPLETENESS_WEIGHTS["rainfall"]
    else:
        missing_fields.append("rainfall")

    if has_production_ref:
        available_weight += COMPLETENESS_WEIGHTS["production_risk_ref"]
    if has_market_ref:
        available_weight += COMPLETENESS_WEIGHTS["market_risk_ref"]

    completeness_pct = round((available_weight / total_weight) * 100.0, 1)

    if completeness_pct >= 95.0:
        coverage_label = "Complete inputs"
        coverage_label_kn = "ಸಂಪೂರ್ಣ ಮಾಹಿತಿ"
    elif completeness_pct >= 70.0:
        coverage_label = "Partial inputs"
        coverage_label_kn = "ಭಾಗಶಃ ಮಾಹಿತಿ"
    else:
        coverage_label = "Limited inputs"
        coverage_label_kn = "ಸೀಮಿತ ಮಾಹಿತಿ"

    is_provisional = completeness_pct < 95.0 or len(missing_fields) > 0

    return {
        "completeness_pct": completeness_pct,
        "available_weight": round(available_weight, 1),
        "total_weight": total_weight,
        "missing_fields": missing_fields,
        "missing_labels_en": [FIELD_LABELS_EN.get(f, f) for f in missing_fields],
        "missing_labels_kn": [FIELD_LABELS_KN.get(f, f) for f in missing_fields],
        "coverage_label": coverage_label,
        "coverage_label_kn": coverage_label_kn,
        "is_provisional": is_provisional,
    }


def compute_coefficient_of_variation(values: list[float]) -> Optional[float]:
    """Compute statistical coefficient of variation (std / mean) when >= 3 non-null observations exist."""
    clean = [float(v) for v in values if v is not None]
    if len(clean) < 3:
        return None
    arr = np.array(clean, dtype=float)
    mean_val = float(np.mean(arr))
    if mean_val <= 0:
        return None
    std_val = float(np.std(arr, ddof=1))
    return round(std_val / mean_val, 3)


def check_dataset_staleness(last_updated: Optional[date], stale_days: int = 365) -> dict:
    """Flag datasets older than stale_days so users see outdated-data warnings."""
    if not last_updated:
        return {"is_stale": True, "age_days": None, "warning": "Dataset update date unavailable."}
    age_days = (date.today() - last_updated).days
    is_stale = age_days > stale_days
    warning = (
        f"Dataset was last updated {age_days} days ago ({last_updated.isoformat()}) and may be outdated."
        if is_stale
        else None
    )
    return {"is_stale": is_stale, "age_days": age_days, "warning": warning}
