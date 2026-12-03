from typing import Optional
from backend.uncertainty import assess_data_completeness


RELATED_SOILS = {
    "Lateritic": {"Red Loam", "Coastal Sandy", "Clay Loam"},
    "Alluvial": {"Clay Loam", "Red Loam"},
    "Red Loam": {"Red Sandy Loam", "Lateritic", "Alluvial"},
    "Red Sandy Loam": {"Red Loam", "Coastal Sandy"},
    "Black Cotton": {"Clay Loam"},
    "Clay Loam": {"Alluvial", "Black Cotton", "Lateritic"},
    "Coastal Sandy": {"Red Sandy Loam", "Lateritic"},
}

WATER_TIER = {"Low": 1, "Medium": 2, "High": 3}


def score_soil_factor(
    crop,
    soil_type: Optional[str],
    soil_ph: Optional[float],
    nitrogen: Optional[float],
    phosphorus: Optional[float],
    potassium: Optional[float],
) -> tuple[Optional[float], list[str], list[str], list[str], list[str]]:
    """
    Compute soil suitability score (0-100) using only non-null soil inputs.
    Returns (soil_score_or_None, reasons_en, limitations_en, reasons_kn, limitations_kn).
    """
    sub_scores: list[tuple[float, float]] = []  # (score, sub_weight)
    reasons_en: list[str] = []
    limitations_en: list[str] = []
    reasons_kn: list[str] = []
    limitations_kn: list[str] = []

    if soil_type:
        suitable_soils = crop.soil_list()
        if soil_type in suitable_soils:
            sub_scores.append((100.0, 0.40))
            reasons_en.append(f"{soil_type} soil matches {crop.crop_name}'s preferred soil types.")
            reasons_kn.append(f"{soil_type} ಮಣ್ಣು {crop.crop_name_kn or crop.crop_name} ಬೆಳೆಗೆ ಸೂಕ್ತವಾಗಿದೆ.")
        elif any(s in RELATED_SOILS.get(soil_type, set()) for s in suitable_soils):
            sub_scores.append((68.0, 0.40))
            reasons_en.append(f"{soil_type} soil is moderately compatible with {crop.crop_name}.")
            reasons_kn.append(f"{soil_type} ಮಣ್ಣು {crop.crop_name_kn or crop.crop_name} ಬೆಳೆಗೆ ಮಧ್ಯಮವಾಗಿ ಸೂಕ್ತವಾಗಿದೆ.")
        else:
            sub_scores.append((25.0, 0.40))
            limitations_en.append(
                f"{soil_type} soil differs from preferred types ({', '.join(suitable_soils)})."
            )
            limitations_kn.append(
                f"{soil_type} ಮಣ್ಣು ಅಪೇಕ್ಷಿತ ಮಣ್ಣಿನ ಪ್ರಕಾರಕ್ಕಿಂತ ಭಿನ್ನವಾಗಿದೆ ({', '.join(suitable_soils)})."
            )

    if soil_ph is not None:
        if crop.min_ph <= soil_ph <= crop.max_ph:
            sub_scores.append((100.0, 0.35))
            reasons_en.append(f"Soil pH {soil_ph:.1f} is within optimal range ({crop.min_ph}-{crop.max_ph}).")
            reasons_kn.append(f"ಮಣ್ಣಿನ pH {soil_ph:.1f} ಸೂಕ್ತ ಮಿತಿಯಲ್ಲಿದೆ ({crop.min_ph}-{crop.max_ph}).")
        else:
            diff = min(abs(soil_ph - crop.min_ph), abs(soil_ph - crop.max_ph))
            if diff <= 0.5:
                ph_score = 70.0 - 40.0 * (diff / 0.5)
            else:
                ph_score = max(10.0, 50.0 - 25.0 * (diff - 0.5))
            sub_scores.append((round(ph_score, 1), 0.35))
            limitations_en.append(
                f"Soil pH {soil_ph:.1f} is outside optimal range ({crop.min_ph}-{crop.max_ph}); soil amendment may be needed."
            )
            limitations_kn.append(
                f"ಮಣ್ಣಿನ pH {soil_ph:.1f} ಸೂಕ್ತ ಮಿತಿ ({crop.min_ph}-{crop.max_ph}) ಹೊರಗಿದೆ; ಸುಣ್ಣ/ಸಾವಯವ ಸುಧಾರಣೆ ಬೇಕಾಗಬಹುದು."
            )

    npk_scores: list[float] = []
    npk_deficits: list[str] = []
    for actual, req, name in [
        (nitrogen, crop.n_req_kg_ha, "Nitrogen"),
        (phosphorus, crop.p_req_kg_ha, "Phosphorus"),
        (potassium, crop.k_req_kg_ha, "Potassium"),
    ]:
        if actual is not None and req and req > 0:
            ratio = actual / req
            if 0.85 <= ratio <= 2.8:
                npk_scores.append(100.0)
            elif ratio < 0.85:
                s = max(25.0, round(100.0 * (ratio / 0.85), 1))
                npk_scores.append(s)
                if ratio < 0.65:
                    npk_deficits.append(name)
            else:
                npk_scores.append(85.0)

    if npk_scores:
        avg_npk = sum(npk_scores) / len(npk_scores)
        sub_scores.append((round(avg_npk, 1), 0.25))
        if npk_deficits:
            limitations_en.append(f"Available {', '.join(npk_deficits)} is below crop requirement; balanced fertilization advised.")
            limitations_kn.append(f"{', '.join(npk_deficits)} ಪೋಷಕಾಂಶ ಕಡಿಮೆಯಿದೆ; ಸಮತೋಲಿತ ಗೊಬ್ಬರ ಅಗತ್ಯ.")
        elif avg_npk >= 85.0:
            reasons_en.append("Available NPK nutrient levels support healthy crop growth.")
            reasons_kn.append("ಲಭ್ಯವಿರುವ NPK ಪೋಷಕಾಂಶಗಳು ಬೆಳೆಗೆ ಪೂರಕವಾಗಿವೆ.")

    if not sub_scores:
        return None, reasons_en, limitations_en, reasons_kn, limitations_kn

    total_w = sum(w for _, w in sub_scores)
    weighted = sum(s * w for s, w in sub_scores) / total_w
    return round(weighted, 1), reasons_en, limitations_en, reasons_kn, limitations_kn


def score_season_factor(
    crop,
    season: Optional[str],
    district: Optional[str],
) -> tuple[Optional[float], list[str], list[str], list[str], list[str]]:
    """Compute season & district agro-climatic suitability score (0-100)."""
    reasons_en: list[str] = []
    limitations_en: list[str] = []
    reasons_kn: list[str] = []
    limitations_kn: list[str] = []

    if not season:
        return None, reasons_en, limitations_en, reasons_kn, limitations_kn

    suitable_seasons = crop.season_list()
    suitable_districts = crop.district_list()
    district_match = bool(district and district in suitable_districts)

    if season in suitable_seasons:
        if district_match:
            score = 100.0
            reasons_en.append(f"{season} season and {district} district align with recorded crop suitability.")
            reasons_kn.append(f"{season} ಹಂಗಾಮು ಮತ್ತು {district} ಜಿಲ್ಲೆ ಈ ಬೆಳೆಗೆ ಸಂಪೂರ್ಣ ಸೂಕ್ತವಾಗಿದೆ.")
        else:
            score = 65.0
            reasons_en.append(f"{season} is a suitable season for {crop.crop_name}.")
            reasons_kn.append(f"{season} ಹಂಗಾಮು {crop.crop_name_kn or crop.crop_name} ಬೆಳೆಗೆ ಸೂಕ್ತವಾಗಿದೆ.")
            if district:
                limitations_en.append(
                    f"{crop.crop_name} is less commonly recommended in {district} compared to {', '.join(suitable_districts[:3])}."
                )
                limitations_kn.append(
                    f"{district} ಜಿಲ್ಲೆಯಲ್ಲಿ {crop.crop_name_kn or crop.crop_name} ಸಾಮಾನ್ಯವಾಗಿ ಕಡಿಮೆ ಪ್ರಚಲಿತದಲ್ಲಿದೆ."
                )
    elif "Perennial" in suitable_seasons and season == "Kharif":
        # Perennial crops are established at monsoon onset in Kharif
        score = 80.0 if district_match else 50.0
        reasons_en.append(f"Perennial {crop.crop_name} can be planted at Kharif monsoon onset.")
        reasons_kn.append(f"ಬಹುವಾರ್ಷಿಕ {crop.crop_name_kn or crop.crop_name} ಬೆಳೆಯನ್ನು ಮುಂಗಾರು ಆರಂಭದಲ್ಲಿ ನಾಟಿ ಮಾಡಬಹುದು.")
        if not district_match and district:
            limitations_en.append(f"District suitability in {district} is unverified for {crop.crop_name}.")
            limitations_kn.append(f"{district} ಜಿಲ್ಲೆಗೆ ಈ ಬೆಳೆಯ ಸೂಕ್ತತೆ ಪರಿಶೀಲಿತವಾಗಿಲ್ಲ.")
    else:
        score = 30.0 if district_match else 18.0
        limitations_en.append(
            f"{season} is outside the primary recorded seasons ({', '.join(suitable_seasons)})."
        )
        limitations_kn.append(
            f"{season} ಹಂಗಾಮು ಮುಖ್ಯ ಬೆಳೆ ಹಂಗಾಮಿಗಿಂತ ({', '.join(suitable_seasons)}) ಭಿನ್ನವಾಗಿದೆ."
        )

    return round(score, 1), reasons_en, limitations_en, reasons_kn, limitations_kn


def score_water_factor(
    crop,
    water_availability: Optional[str],
    expected_rainfall_mm: Optional[float],
    historical_rainfall_mm: Optional[float],
) -> tuple[Optional[float], list[str], list[str], list[str], list[str]]:
    """Compute water and rainfall suitability score (0-100) without inventing missing inputs."""
    sub_scores: list[tuple[float, float]] = []
    reasons_en: list[str] = []
    limitations_en: list[str] = []
    reasons_kn: list[str] = []
    limitations_kn: list[str] = []

    if water_availability and water_availability in WATER_TIER:
        farm_w = WATER_TIER[water_availability]
        crop_w = WATER_TIER.get(crop.water_requirement, 2)
        if farm_w == crop_w:
            w_score = 100.0
            reasons_en.append(f"{water_availability} water availability matches crop water demand.")
            reasons_kn.append(f"{water_availability} ನೀರಿನ ಲಭ್ಯತೆ ಬೆಳೆಯ ಅಗತ್ಯಕ್ಕೆ ಸರಿಯಾಗಿ ಹೊಂದಿಕೆಯಾಗುತ್ತದೆ.")
        elif farm_w > crop_w:
            w_score = 88.0
            reasons_en.append(f"{water_availability} water availability comfortably meets {crop.water_requirement.lower()} water demand.")
            reasons_kn.append(f"{water_availability} ನೀರಿನ ಲಭ್ಯತೆ ಬೆಳೆಯ ಅಗತ್ಯವನ್ನು ಸುಲಭವಾಗಿ ಪೂರೈಸುತ್ತದೆ.")
            if farm_w - crop_w >= 2:
                limitations_en.append("Ensure good field drainage so excess water does not cause root rot.")
                limitations_kn.append("ಹೆಚ್ಚುವರಿ ನೀರು ನಿಲ್ಲದಂತೆ ಉತ್ತಮ ಬಸಿದುಕೊಳ್ಳುವ ವ್ಯವಸ್ಥೆ ಮಾಡಿಕೊಳ್ಳಿ.")
        else:
            deficit = crop_w - farm_w
            w_score = 45.0 if deficit == 1 else 15.0
            limitations_en.append(
                f"{water_availability} water availability is insufficient for {crop.crop_name} ({crop.water_requirement} water requirement)."
            )
            limitations_kn.append(
                f"{crop.crop_name_kn or crop.crop_name} ಬೆಳೆಗೆ ({crop.water_requirement} ನೀರು ಅಗತ್ಯ) {water_availability} ನೀರಿನ ಲಭ್ಯತೆ ಸಾಲದು."
            )
        sub_scores.append((w_score, 0.60))

    rainfall_val = expected_rainfall_mm if expected_rainfall_mm is not None else historical_rainfall_mm
    if rainfall_val is not None:
        if crop.min_rainfall_mm <= rainfall_val <= crop.max_rainfall_mm:
            r_score = 100.0
            reasons_en.append(
                f"Rainfall ({rainfall_val:.0f} mm) fits recorded requirement ({crop.min_rainfall_mm:.0f}-{crop.max_rainfall_mm:.0f} mm)."
            )
            reasons_kn.append(
                f"ಮಳೆ ಪ್ರಮಾಣ ({rainfall_val:.0f} ಮಿ.ಮೀ) ಅಗತ್ಯವಿರುವ ಮಿತಿಯಲ್ಲಿದೆ ({crop.min_rainfall_mm:.0f}-{crop.max_rainfall_mm:.0f} ಮಿ.ಮೀ)."
            )
        elif rainfall_val < crop.min_rainfall_mm:
            deficit_ratio = (crop.min_rainfall_mm - rainfall_val) / max(crop.min_rainfall_mm, 1.0)
            raw_score = max(15.0, 100.0 - 110.0 * deficit_ratio)
            if water_availability == "High":
                r_score = min(82.0, raw_score + 30.0)
                reasons_en.append("Supplemental irrigation partially offsets low expected rainfall.")
                reasons_kn.append("ಹೆಚ್ಚುವರಿ ನೀರಾವರಿ ಕಡಿಮೆ ಮಳೆಯ ಕೊರತೆಯನ್ನು ಭಾಗಶಃ ಸರಿದೂಗಿಸುತ್ತದೆ.")
            else:
                r_score = raw_score
            limitations_en.append(
                f"Rainfall ({rainfall_val:.0f} mm) is below crop minimum ({crop.min_rainfall_mm:.0f} mm)."
            )
            limitations_kn.append(
                f"ಮಳೆ ಪ್ರಮಾಣ ({rainfall_val:.0f} ಮಿ.ಮೀ) ಕನಿಷ್ಠ ಅಗತ್ಯಕ್ಕಿಂತ ({crop.min_rainfall_mm:.0f} ಮಿ.ಮೀ) ಕಡಿಮೆಯಿದೆ."
            )
        else:
            excess_ratio = (rainfall_val - crop.max_rainfall_mm) / max(crop.max_rainfall_mm, 1.0)
            r_score = max(20.0, 100.0 - 90.0 * excess_ratio)
            limitations_en.append(
                f"Heavy rainfall ({rainfall_val:.0f} mm) exceeds upper crop tolerance ({crop.max_rainfall_mm:.0f} mm); drainage & disease risk."
            )
            limitations_kn.append(
                f"ಹೆಚ್ಚಿನ ಮಳೆ ({rainfall_val:.0f} ಮಿ.ಮೀ) ಗರಿಷ್ಠ ಮಿತಿಗಿಂತ ({crop.max_rainfall_mm:.0f} ಮಿ.ಮೀ) ಅಧಿಕವಾಗಿದೆ."
            )
        sub_scores.append((round(r_score, 1), 0.40))

    if not sub_scores:
        return None, reasons_en, limitations_en, reasons_kn, limitations_kn

    total_w = sum(w for _, w in sub_scores)
    weighted = sum(s * w for s, w in sub_scores) / total_w
    return round(weighted, 1), reasons_en, limitations_en, reasons_kn, limitations_kn


def score_risk_factor(
    crop,
    rainfall_cv: Optional[float] = None,
    market_cv: Optional[float] = None,
    expected_rainfall_mm: Optional[float] = None,
    historical_rainfall_mm: Optional[float] = None,
) -> tuple[float, str, list[str], list[str], list[str], list[str]]:
    """
    Compute risk score (0-100, where HIGHER score means LOWER risk).
    Blends agronomic production risk, rainfall variability risk, and market variability risk.
    """
    reasons_en: list[str] = []
    limitations_en: list[str] = []
    reasons_kn: list[str] = []
    limitations_kn: list[str] = []

    prod_risk = float(crop.production_risk)
    base_mkt_risk = float(crop.market_risk)

    if market_cv is not None:
        # Scale typical APMC CV (0.02 - 0.25) into 0-1 risk and blend with crop baseline
        cv_risk = min(1.0, market_cv * 3.0)
        mkt_risk = 0.65 * base_mkt_risk + 0.35 * cv_risk
        if market_cv > 0.12:
            limitations_en.append(f"Recorded APMC market price variation is elevated (CV {market_cv:.2f}).")
            limitations_kn.append(f"ಹಿಂದಿನ ಮಾರುಕಟ್ಟೆ ದರಗಳಲ್ಲಿ ಏರಿಳಿತ ಹೆಚ್ಚಾಗಿದೆ (CV {market_cv:.2f}).")
    else:
        mkt_risk = base_mkt_risk
        limitations_en.append("Local market price history is unavailable; using baseline market risk reference.")
        limitations_kn.append("ಸ್ಥಳೀಯ ಮಾರುಕಟ್ಟೆ ದರ ಮಾಹಿತಿ ಲಭ್ಯವಿಲ್ಲದ ಕಾರಣ ಮೂಲ ಅಂದಾಜು ಬಳಸಲಾಗಿದೆ.")

    rain_val = expected_rainfall_mm if expected_rainfall_mm is not None else historical_rainfall_mm
    rain_risk = 0.25
    if rainfall_cv is not None:
        rain_risk = min(0.9, max(0.1, rainfall_cv * 0.9))
    if rain_val is not None and (rain_val < crop.min_rainfall_mm or rain_val > crop.max_rainfall_mm):
        rain_risk = min(0.95, rain_risk + 0.25)

    combined_risk = 0.45 * prod_risk + 0.30 * mkt_risk + 0.25 * rain_risk
    combined_risk = max(0.05, min(0.95, combined_risk))
    risk_score = round((1.0 - combined_risk) * 100.0, 1)

    if risk_score >= 70.0:
        risk_category = "Low Risk"
        reasons_en.append("Production and market risk profile is relatively stable.")
        reasons_kn.append("ಉತ್ಪಾದನೆ ಮತ್ತು ಮಾರುಕಟ್ಟೆ ಅಪಾಯದ ಮಟ್ಟ ಕಡಿಮೆಯಿದೆ.")
    elif risk_score >= 45.0:
        risk_category = "Moderate Risk"
        limitations_en.append("Moderate production or market price risk; consider crop insurance and staggered selling.")
        limitations_kn.append("ಮಧ್ಯಮ ಉತ್ಪಾದನೆ ಅಥವಾ ಮಾರುಕಟ್ಟೆ ಅಪಾಯವಿದೆ; ಬೆಳೆ ವಿಮೆ ಪರಿಗಣಿಸಿ.")
    else:
        risk_category = "High Risk"
        limitations_en.append("High disease, weather, or price volatility risk recorded for this crop.")
        limitations_kn.append("ಹೆಚ್ಚಿನ ರೋಗ, ಹವಾಮಾನ ಅಥವಾ ಬೆಲೆ ಏರಿಳಿತದ ಅಪಾಯ ದಾಖಲಾಗಿದೆ.")

    return risk_score, risk_category, reasons_en, limitations_en, reasons_kn, limitations_kn


def calculate_crop_suitability(
    crop,
    farm_inputs: dict,
    weights: dict,
    rainfall_cv: Optional[float] = None,
    market_cv: Optional[float] = None,
) -> dict:
    """
    Evaluate a single crop against farm inputs, configurable weights, and uncertainty checks.
    Weights dict expects keys: soil, season, water, risk (summing to 1.0).
    """
    completeness = assess_data_completeness(
        soil_type=farm_inputs.get("soil_type"),
        soil_ph=farm_inputs.get("soil_ph"),
        nitrogen=farm_inputs.get("nitrogen"),
        phosphorus=farm_inputs.get("phosphorus"),
        potassium=farm_inputs.get("potassium"),
        season=farm_inputs.get("season"),
        water_availability=farm_inputs.get("water_availability"),
        expected_rainfall_mm=farm_inputs.get("expected_rainfall_mm"),
        historical_rainfall_mm=farm_inputs.get("historical_rainfall_mm"),
    )

    soil_s, s_r_en, s_l_en, s_r_kn, s_l_kn = score_soil_factor(
        crop,
        farm_inputs.get("soil_type"),
        farm_inputs.get("soil_ph"),
        farm_inputs.get("nitrogen"),
        farm_inputs.get("phosphorus"),
        farm_inputs.get("potassium"),
    )
    season_s, se_r_en, se_l_en, se_r_kn, se_l_kn = score_season_factor(
        crop,
        farm_inputs.get("season"),
        farm_inputs.get("district"),
    )
    water_s, w_r_en, w_l_en, w_r_kn, w_l_kn = score_water_factor(
        crop,
        farm_inputs.get("water_availability"),
        farm_inputs.get("expected_rainfall_mm"),
        farm_inputs.get("historical_rainfall_mm"),
    )
    risk_s, risk_cat, r_r_en, r_l_en, r_r_kn, r_l_kn = score_risk_factor(
        crop,
        rainfall_cv=rainfall_cv,
        market_cv=market_cv,
        expected_rainfall_mm=farm_inputs.get("expected_rainfall_mm"),
        historical_rainfall_mm=farm_inputs.get("historical_rainfall_mm"),
    )

    # Combine available weighted factor scores without turning missing factors into 0
    factor_pairs = [
        (soil_s, float(weights.get("soil", 0.30))),
        (season_s, float(weights.get("season", 0.25))),
        (water_s, float(weights.get("water", 0.25))),
        (risk_s, float(weights.get("risk", 0.20))),
    ]
    available_pairs = [(val, w) for val, w in factor_pairs if val is not None and w > 0]
    if available_pairs:
        total_avail_w = sum(w for _, w in available_pairs)
        final_score = round(sum(val * w for val, w in available_pairs) / total_avail_w, 1)
    else:
        final_score = 0.0

    comp_pct = completeness["completeness_pct"]
    if comp_pct < 50.0:
        suitability_label = "Insufficient data"
    elif final_score >= 75.0:
        suitability_label = "Highly suitable"
    elif final_score >= 50.0:
        suitability_label = "Moderately suitable"
    else:
        suitability_label = "Low suitability"

    reasons_en = s_r_en + se_r_en + w_r_en + r_r_en
    limitations_en = s_l_en + se_l_en + w_l_en + r_l_en
    reasons_kn = s_r_kn + se_r_kn + w_r_kn + r_r_kn
    limitations_kn = s_l_kn + se_l_kn + w_l_kn + r_l_kn

    # Build human-readable farmer explanation in English & Kannada
    missing_en = completeness["missing_labels_en"]
    missing_kn = completeness["missing_labels_kn"]
    strengths_text = reasons_en[0] if reasons_en else f"{crop.crop_name} was evaluated against recorded criteria."
    strengths_text_kn = reasons_kn[0] if reasons_kn else f"{crop.crop_name_kn or crop.crop_name} ಲಭ್ಯವಿರುವ ಮಾನದಂಡಗಳ ಪ್ರಕಾರ ಮೌಲ್ಯಮಾಪನ ಮಾಡಲಾಗಿದೆ."

    if suitability_label == "Insufficient data":
        explanation_en = (
            f"{crop.crop_name} cannot be reliably scored because key inputs are missing "
            f"({', '.join(missing_en)}). Please update your farm soil and water details."
        )
        explanation_kn = (
            f"ಪ್ರಮುಖ ಮಾಹಿತಿ ಕೊರತೆಯಿರುವುದರಿಂದ ({', '.join(missing_kn)}) {crop.crop_name_kn or crop.crop_name} ಬೆಳೆಗೆ ವಿಶ್ವಾಸಾರ್ಹ ಅಂಕ ನೀಡಲು ಸಾಧ್ಯವಿಲ್ಲ. ದಯವಿಟ್ಟು ಜಮೀನಿನ ವಿವರಗಳನ್ನು ನವೀಕರಿಸಿ."
        )
    elif completeness["is_provisional"]:
        explanation_en = (
            f"{crop.crop_name} received a {suitability_label.lower()} score ({final_score}/100) because {strengths_text.lower()} "
            f"However, {', '.join(missing_en).lower()} information is incomplete ({comp_pct:.0f}% coverage), so this recommendation is provisional."
        )
        explanation_kn = (
            f"{crop.crop_name_kn or crop.crop_name} ಬೆಳೆಗೆ {final_score}/100 ಅಂಕ ({suitability_label}) ದೊರೆತಿದೆ. {strengths_text_kn} "
            f"ಆದರೆ {', '.join(missing_kn)} ಮಾಹಿತಿ ಅಪೂರ್ಣವಾಗಿರುವುದರಿಂದ ({comp_pct:.0f}% ವ್ಯಾಪ್ತಿ), ಈ ಶಿಫಾರಸು ತಾತ್ಕಾಲಿಕವಾಗಿದೆ."
        )
    else:
        lim_note_en = f" Note: {limitations_en[0]}" if limitations_en else ""
        lim_note_kn = f" ಗಮನಿಸಿ: {limitations_kn[0]}" if limitations_kn else ""
        explanation_en = (
            f"{crop.crop_name} received a {suitability_label.lower()} score ({final_score}/100) because {strengths_text.lower()}{lim_note_en}"
        )
        explanation_kn = (
            f"{crop.crop_name_kn or crop.crop_name} ಬೆಳೆಗೆ {final_score}/100 ಅಂಕ ದೊರೆತಿದೆ. {strengths_text_kn}{lim_note_kn}"
        )

    return {
        "crop": crop,
        "final_score": final_score,
        "soil_score": soil_s,
        "season_score": season_s,
        "water_score": water_s,
        "risk_score": risk_s,
        "suitability_label": suitability_label,
        "risk_category": risk_cat,
        "completeness": completeness,
        "reasons_en": reasons_en,
        "limitations_en": limitations_en,
        "reasons_kn": reasons_kn,
        "limitations_kn": limitations_kn,
        "explanation_en": explanation_en,
        "explanation_kn": explanation_kn,
    }
