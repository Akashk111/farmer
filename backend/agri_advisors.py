"""Smart Agriculture Analytical Advisors (Irrigation, Profit, Soil Nutrients, Crop Calendar, Voice AI).

All quantitative calculations are explicitly grounded in agronomic reference formulas
and clearly labelled as estimates/decision-support guidance.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Optional


CROP_KC_PROFILES: dict[str, dict[str, float]] = {
    "Paddy": {"Initial": 1.05, "Vegetative": 1.15, "Flowering": 1.20, "Maturity": 0.90},
    "Sugarcane": {"Initial": 0.50, "Vegetative": 0.95, "Flowering": 1.25, "Maturity": 0.85},
    "Banana": {"Initial": 0.65, "Vegetative": 1.00, "Flowering": 1.15, "Maturity": 1.00},
    "Maize": {"Initial": 0.45, "Vegetative": 0.90, "Flowering": 1.20, "Maturity": 0.60},
    "Ragi": {"Initial": 0.40, "Vegetative": 0.75, "Flowering": 1.00, "Maturity": 0.50},
    "Jowar": {"Initial": 0.40, "Vegetative": 0.75, "Flowering": 1.05, "Maturity": 0.55},
    "Cotton": {"Initial": 0.45, "Vegetative": 0.85, "Flowering": 1.15, "Maturity": 0.65},
    "Groundnut": {"Initial": 0.45, "Vegetative": 0.80, "Flowering": 1.05, "Maturity": 0.60},
    "Vegetables": {"Initial": 0.60, "Vegetative": 0.90, "Flowering": 1.15, "Maturity": 0.85},
    "Coconut": {"Initial": 0.75, "Vegetative": 0.85, "Flowering": 0.95, "Maturity": 0.85},
    "Arecanut": {"Initial": 0.80, "Vegetative": 0.90, "Flowering": 1.00, "Maturity": 0.90},
    "Coffee": {"Initial": 0.70, "Vegetative": 0.85, "Flowering": 0.95, "Maturity": 0.80},
    "Wheat": {"Initial": 0.45, "Vegetative": 0.85, "Flowering": 1.15, "Maturity": 0.45},
}

SOIL_RETENTION_INTERVAL_DAYS: dict[str, int] = {
    "Coastal Sandy": 3,
    "Sandy Soil": 3,
    "Red Sandy Loam": 4,
    "Lateritic": 4,
    "Red Loam": 5,
    "Alluvial": 6,
    "Clay Loam": 7,
    "Black Cotton": 8,
}


def calculate_smart_irrigation(
    crop_name: str,
    crop_stage: str,
    soil_type: str,
    area_acres: float,
    base_et0_mm_day: float = 4.6,
    forecast_7d: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Compute approximate daily/weekly crop water requirements & a 7-day rain-adjusted schedule."""
    clean_area = max(0.1, float(area_acres or 1.0))
    # Match crop family Kc profile cleanly
    profile = CROP_KC_PROFILES.get(crop_name)
    if not profile:
        for key, prof in CROP_KC_PROFILES.items():
            if key.lower() in (crop_name or "").lower():
                profile = prof
                break
    if not profile:
        profile = {"Initial": 0.50, "Vegetative": 0.85, "Flowering": 1.10, "Maturity": 0.65}

    kc = profile.get(crop_stage, profile["Vegetative"])
    daily_etc_mm = round(base_et0_mm_day * kc, 2)
    # 1 mm on 1 acre = 4,046.86 liters
    daily_liters = round(daily_etc_mm * 4046.86 * clean_area)
    weekly_gross_mm = round(daily_etc_mm * 7, 1)

    base_interval = SOIL_RETENTION_INTERVAL_DAYS.get(soil_type, 5)
    if crop_stage == "Flowering":
        base_interval = max(2, base_interval - 1)
    if crop_name == "Paddy":
        base_interval = 2

    forecast = forecast_7d or []
    schedule: list[dict[str, Any]] = []
    total_forecast_rain = 0.0
    effective_rain_total = 0.0
    today = date.today()

    for idx in range(7):
        day_date = today + timedelta(days=idx)
        fc = forecast[idx] if idx < len(forecast) else {}
        rain_mm = float(fc.get("rain_mm") or 0.0)
        total_forecast_rain += rain_mm
        eff_rain = round(rain_mm * 0.75, 1)  # ~75% effective root-zone rainfall estimate
        effective_rain_total += eff_rain

        is_scheduled_day = (idx % base_interval == 0)
        if rain_mm >= 12.0:
            action = "Skip Irrigation (Heavy Rain Forecast)"
            apply_mm = 0.0
        elif rain_mm >= 5.0 and is_scheduled_day:
            apply_mm = round(max(0.0, daily_etc_mm * base_interval - eff_rain), 1)
            action = "Reduced Top-Up" if apply_mm > 0 else "Delay 24h (Light Rain Covers Demand)"
        elif is_scheduled_day:
            apply_mm = round(daily_etc_mm * base_interval, 1)
            action = "Irrigate Root Zone"
        else:
            apply_mm = 0.0
            action = "Monitor Soil Moisture"

        schedule.append(
            {
                "day": fc.get("day_label") or day_date.strftime("%a, %d %b"),
                "condition": fc.get("condition") or "Reference Estimate",
                "forecast_rain_mm": round(rain_mm, 1),
                "recommended_mm": apply_mm,
                "liters": round(apply_mm * 4046.86 * clean_area),
                "action": action,
            }
        )

    net_weekly_mm = round(max(0.0, weekly_gross_mm - effective_rain_total), 1)
    net_weekly_liters = round(net_weekly_mm * 4046.86 * clean_area)

    tips = [
        "Schedule irrigation in early morning or late evening to cut evaporation loss by 15–25%.",
        "Use dry organic leaf mulch around plant basins to retain soil moisture between intervals.",
    ]
    if soil_type in ("Coastal Sandy", "Lateritic", "Red Sandy Loam"):
        tips.append(f"{soil_type} drains rapidly; drip micro-irrigation with shorter split cycles prevents percolation loss.")
    else:
        tips.append(f"{soil_type} holds moisture longer; inspect 15 cm soil depth before irrigating to avoid waterlogging.")
    if "Paddy" in (crop_name or ""):
        tips.append("Consider Alternate Wetting & Drying (AWD) during vegetative phase (~2–3 cm water depth) to save up to 25% water.")

    return {
        "crop_name": crop_name,
        "crop_stage": crop_stage,
        "soil_type": soil_type,
        "area_acres": round(clean_area, 2),
        "kc_factor": kc,
        "daily_need_mm": daily_etc_mm,
        "daily_liters": daily_liters,
        "weekly_gross_mm": weekly_gross_mm,
        "forecast_rain_7d_mm": round(total_forecast_rain, 1),
        "net_weekly_mm": net_weekly_mm,
        "net_weekly_liters": net_weekly_liters,
        "interval_days": base_interval,
        "schedule": schedule,
        "water_saving_tips": tips,
        "is_forecast_backed": bool(forecast_7d),
    }


def calculate_farm_profit(
    area_acres: float,
    seed_cost: float,
    fertilizer_cost: float,
    labour_cost: float,
    irrigation_cost: float,
    other_cost: float,
    expected_yield_qtl: float,
    selling_price_per_qtl: float,
) -> dict[str, Any]:
    """Compute clearly-labelled estimated cultivation expense, revenue, net profit/loss, and break-even price."""
    area = max(0.01, float(area_acres or 1.0))
    costs = {
        "Seed": max(0.0, float(seed_cost or 0.0)),
        "Fertilizer & Manure": max(0.0, float(fertilizer_cost or 0.0)),
        "Labour": max(0.0, float(labour_cost or 0.0)),
        "Irrigation & Power": max(0.0, float(irrigation_cost or 0.0)),
        "Other / Transport": max(0.0, float(other_cost or 0.0)),
    }
    total_expense = round(sum(costs.values()), 2)
    cost_per_acre = round(total_expense / area, 2)

    qty = max(0.0, float(expected_yield_qtl or 0.0))
    price = max(0.0, float(selling_price_per_qtl or 0.0))
    est_revenue = round(qty * price, 2)
    est_profit = round(est_revenue - total_expense, 2)
    roi_pct = round((est_profit / total_expense) * 100.0, 1) if total_expense > 0 else None
    breakeven_price = round(total_expense / qty, 2) if qty > 0 else None
    breakeven_yield = round(total_expense / price, 2) if price > 0 else None

    return {
        "is_estimate": True,
        "area_acres": round(area, 2),
        "cost_breakdown": costs,
        "total_expense": total_expense,
        "cost_per_acre": cost_per_acre,
        "expected_yield_qtl": round(qty, 2),
        "selling_price_per_qtl": round(price, 2),
        "estimated_revenue": est_revenue,
        "estimated_profit": est_profit,
        "status_label": "Estimated Net Profit" if est_profit >= 0 else "Estimated Net Loss",
        "roi_pct": roi_pct,
        "breakeven_price_per_qtl": breakeven_price,
        "breakeven_yield_qtl": breakeven_yield,
        "disclaimer": "Planning Estimate Only: Actual harvest yield and mandi selling price vary with weather, pest pressure, and daily APMC demand. Never a guaranteed return.",
    }


def _classify_level(val: Optional[float], low_t: float, high_t: float) -> str:
    if val is None:
        return "Missing (Unknown)"
    if val < low_t:
        return "Low"
    if val <= high_t:
        return "Medium / Optimal"
    return "High"


def analyze_soil_nutrients(
    soil_ph: Optional[float],
    nitrogen: Optional[float],
    phosphorus: Optional[float],
    potassium: Optional[float],
    organic_carbon_pct: Optional[float],
    sulphur_status: str = "Missing",
    zinc_status: str = "Missing",
    iron_status: str = "Missing",
    copper_status: str = "Missing",
    manganese_status: str = "Missing",
    boron_status: str = "Missing",
    soil_type: str = "",
) -> dict[str, Any]:
    """Evaluate all 11 Soil Health parameters without unsupported chemical dosage prescriptions."""
    n_status = _classify_level(nitrogen, 280.0, 560.0)
    p_status = _classify_level(phosphorus, 11.0, 25.0)
    k_status = _classify_level(potassium, 120.0, 280.0)
    oc_status = _classify_level(organic_carbon_pct, 0.5, 0.75)

    if soil_ph is None:
        ph_status = "Missing (Unknown)"
    elif soil_ph < 5.5:
        ph_status = "Strongly Acidic"
    elif soil_ph < 6.5:
        ph_status = "Slightly Acidic"
    elif soil_ph <= 7.5:
        ph_status = "Neutral (Optimal)"
    elif soil_ph <= 8.2:
        ph_status = "Mildly Alkaline"
    else:
        ph_status = "Strongly Alkaline"

    deficiencies: list[dict[str, str]] = []
    recommendations: list[str] = []

    if soil_ph is not None:
        if soil_ph < 5.5:
            deficiencies.append({
                "nutrient": f"Acidic Soil pH ({soil_ph})",
                "symptom": "Locks up Phosphorus and Molybdenum; increases Aluminium toxicity risk in roots.",
            })
            recommendations.append(
                "Acidic pH management: Discuss soil test-based agricultural lime or dolomite incorporation before sowing with your Soil Testing Lab."
            )
        elif soil_ph > 7.8:
            deficiencies.append({
                "nutrient": f"Alkaline Soil pH ({soil_ph})",
                "symptom": "Reduces root uptake of Zinc, Iron, Phosphorus, Copper, Manganese, and Boron in calcareous tracts.",
            })
            recommendations.append(
                "Alkaline pH management: Incorporate well-decomposed compost, dhaincha green manure, and consult your KVK on gypsum reclamation if sodic."
            )

    if n_status == "Low":
        deficiencies.append({
            "nutrient": f"Nitrogen Low ({nitrogen} kg/ha)",
            "symptom": "Uniform pale green or yellowing starting in older lower leaves; slower vegetative growth.",
        })
        recommendations.append("Build natural Nitrogen by rotating with pulses (Green gram / Black gram / Tur), Rhizobium biofertilizer, and split organic/nutrient timing.")

    if p_status == "Low":
        deficiencies.append({
            "nutrient": f"Phosphorus Low ({phosphorus} kg/ha)",
            "symptom": "Stunted early root establishment and purplish tint along older leaf undersides.",
        })
        recommendations.append("Improve Phosphorus availability using Phosphate Solubilizing Bacteria (PSB) and enriched compost mixed near seed furrows.")

    if k_status == "Low":
        deficiencies.append({
            "nutrient": f"Potassium Low ({potassium} kg/ha)",
            "symptom": "Scorched yellowing/browning along older leaf edges and weaker stalk strength.",
        })
        recommendations.append("Recycle crop residues, wood-ash compost, or vermicompost to support stem sturdiness and drought resilience.")

    if oc_status == "Low":
        deficiencies.append({
            "nutrient": f"Organic Carbon Low ({organic_carbon_pct}%)",
            "symptom": "Hard soil crusting, low earthworm activity, and poor water retention.",
        })
        recommendations.append("Add farmyard manure (FYM), green leaf manuring, and retain stubble mulch rather than burning crop residues.")

    micro_defs = [
        ("Sulphur (S)", sulphur_status, "Pale yellowing in younger upper leaves and reduced oilseed/pulse protein synthesis."),
        ("Zinc (Zn)", zinc_status, "Short internodes, khaira-like bronzing in paddy, and small pale leaves."),
        ("Iron (Fe)", iron_status, "Interveinal yellowing (green veins on yellow blade) in young upper leaves."),
        ("Copper (Cu)", copper_status, "Withered/curled young tips, pale foliage, and poor grain filling."),
        ("Manganese (Mn)", manganese_status, "Chequered interveinal chlorosis and greyish specks on middle-upper foliage."),
        ("Boron (B)", boron_status, "Hollow stems, cracking roots/fruits, poor pollination/pod set, and brittle shoots."),
    ]
    for m_name, m_val, m_sym in micro_defs:
        if m_val == "Low":
            deficiencies.append({"nutrient": f"{m_name} Reported Low", "symptom": m_sym})
            recommendations.append(f"Confirm {m_name} deficiency with an accredited Soil Health Card lab report before applying crop-specific secondary/micronutrient amendments.")

    if not recommendations:
        recommendations.append(
            "Maintain balanced organic matter with FYM/compost and re-test your plot at the District Soil Testing Lab every 2–3 years."
        )

    def _score_qual(st: str) -> int:
        if "Optimal" in st or "Sufficient" in st:
            return 85
        if "High" in st:
            return 95
        if "Slightly" in st or "Mildly" in st:
            return 65
        if "Low" in st or "Strongly" in st:
            return 35
        return 0

    chart_labels = ["pH", "Nitrogen", "Phosphorus", "Potassium", "Org. Carbon", "Sulphur", "Zinc", "Iron", "Copper", "Manganese", "Boron"]
    chart_statuses = [
        ph_status, n_status, p_status, k_status, oc_status,
        sulphur_status, zinc_status, iron_status, copper_status, manganese_status, boron_status,
    ]
    chart_scores = [_score_qual(s) for s in chart_statuses]

    return {
        "soil_type": soil_type or "Not Specified",
        "ph_status": ph_status,
        "n_status": n_status,
        "p_status": p_status,
        "k_status": k_status,
        "oc_status": oc_status,
        "micronutrients": {
            "Sulphur": sulphur_status,
            "Zinc": zinc_status,
            "Iron": iron_status,
            "Copper": copper_status,
            "Manganese": manganese_status,
            "Boron": boron_status,
        },
        "chart_labels": chart_labels,
        "chart_scores": chart_scores,
        "deficiencies": deficiencies,
        "recommendations": recommendations,
        "disclaimer": "Safety Advisory: Avoid applying fixed chemical fertilizer dosages without an accredited laboratory Soil Health Card prescription for your exact crop variety and target yield.",
    }


def generate_crop_calendar(
    crop_name: str,
    growing_duration_days: int,
    start_date: Optional[date] = None,
    district: str = "Karnataka",
) -> list[dict[str, Any]]:
    """Build a 7-stage visual farming calendar scaled to crop duration."""
    s_date = start_date or date.today()
    dur = max(60, min(int(growing_duration_days or 115), 365))

    def span(start_frac: float, end_frac: float) -> tuple[date, date]:
        d1 = s_date + timedelta(days=round(dur * start_frac))
        d2 = s_date + timedelta(days=max(round(dur * start_frac) + 3, round(dur * end_frac)))
        return d1, d2

    templates = [
        ("Land Preparation", -0.10, 0.0, "bi-tractor", "Deep ploughing, bund maintenance, drainage channels, and incorporating well-rotted FYM/compost."),
        ("Seed Selection", -0.05, 0.02, "bi-award", f"Choose certified, region-adapted {crop_name} varieties suited for {district} rainfall & soil pH."),
        ("Sowing / Transplanting", 0.0, 0.07, "bi-seed", "Sow at recommended spacing & depth after onset of adequate soil moisture or irrigation readiness."),
        ("Irrigation Management", 0.08, 0.80, "bi-droplet-half", "Maintain critical root-zone moisture during germination, vegetative flush, and flowering/grain-fill."),
        ("Fertilization & Top-Dressing", 0.12, 0.55, "bi-layers", "Apply basal & split nutrient management strictly aligned with Soil Health Card & moisture state."),
        ("Crop Monitoring & IPM", 0.15, 0.85, "bi-binoculars", "Weekly leaf-underside inspection, pheromone/sticky traps, weed control, and disease prevention."),
        ("Harvesting & Storage", 0.92, 1.0, "bi-basket2", "Harvest at physiological maturity on dry days; sun-dry to safe moisture before APMC sale or storage."),
    ]
    stages = []
    for idx, (title, f1, f2, icon, desc) in enumerate(templates, start=1):
        d1, d2 = span(f1, f2)
        stages.append(
            {
                "step": idx,
                "stage": title,
                "icon": icon,
                "start_date": d1.isoformat(),
                "end_date": d2.isoformat(),
                "window_label": f"{d1.strftime('%d %b')} – {d2.strftime('%d %b %Y')}",
                "pct_start": max(0, round(max(0.0, f1) * 100)),
                "pct_width": max(8, round((min(1.0, f2) - max(0.0, f1)) * 100)),
                "tasks": desc,
            }
        )
    return stages


def answer_voice_query(
    query_text: str,
    lang: str = "en",
    districts_list: Optional[list[dict[str, Any]]] = None,
    crops_list: Optional[list[Any]] = None,
    live_weather_fn: Any = None,
    market_lookup_fn: Any = None,
) -> dict[str, Any]:
    """Interpret farmer voice/text chatbot query for district/crop/weather Q&A with clear source attribution."""
    q = (query_text or "").strip().lower()
    if not q:
        return {
            "reply": "ದಯವಿಟ್ಟು ಪ್ರಶ್ನೆಯನ್ನು ಕೇಳಿ." if lang == "kn" else "Please ask a crop, soil, weather, or market question.",
            "navigate_url": None,
            "matched": False,
            "source_type": "System Help",
        }

    weather_words = ("weather", "rain", "forecast", "temperature", "humidity", "ಹವಾಮಾನ", "ಮಳೆ", "ತಾಪಮಾನ")
    is_weather_q = any(w in q for w in weather_words)

    # 1. Check if farmer asked about a specific Karnataka district (weather or general)
    for d in (districts_list or []):
        d_name = d.get("name", "")
        d_kn = d.get("name_kn", "")
        if (d_name and d_name.lower() in q) or (d_kn and d_kn in query_text):
            if is_weather_q and callable(live_weather_fn):
                lw = live_weather_fn(d_name)
                if lw and lw.get("available"):
                    reply = (
                        f"{d_kn} ({d_name}) ಲೈವ್ ಹವಾಮಾನ: {lw.get('temperature_c')}°C, {lw.get('condition')}, ತೇವಾಂಶ {lw.get('humidity_pct')}%, ಮಳೆ {lw.get('precipitation_mm')} mm."
                        if lang == "kn"
                        else f"Live weather for {d_name}: {lw.get('temperature_c')}°C, {lw.get('condition')}, Humidity {lw.get('humidity_pct')}%, Precipitation {lw.get('precipitation_mm')} mm (Updated {lw.get('fetched_at_utc')})."
                    )
                    return {
                        "reply": reply,
                        "navigate_url": f"/weather?district={d_name}",
                        "matched": True,
                        "kind": "live_weather_qa",
                        "source_type": "Verified Live Weather (Open-Meteo)",
                    }
            crops_txt = ", ".join(d.get("major_crops", [])[:5])
            soils_txt = ", ".join(d.get("soil_types", []))
            rain = d.get("avg_annual_rainfall_mm", "-")
            rec_txt = d.get("recommendations_kn") if lang == "kn" else d.get("recommendations_en")
            reply = (
                f"{d_kn} ({d_name}): ಪ್ರಮುಖ ಬೆಳೆಗಳು - {crops_txt}. ಸರಾಸರಿ ಮಳೆ {rain} mm. {rec_txt}"
                if lang == "kn"
                else f"{d_name}: Major crops are {crops_txt}. Soils: {soils_txt}. Avg rainfall: {rain} mm/yr. Advisory: {rec_txt}"
            )
            return {
                "reply": reply,
                "navigate_url": f"/districts?district={d_name}",
                "matched": True,
                "kind": "district_qa",
                "source_type": "Verified District Dataset + AI Advisory",
            }

    # 2. Check if farmer asked about a specific crop in the library (or its market price)
    market_words = ("price", "rate", "market", "mandi", "apmc", "ಬೆಲೆ", "ದರ", "ಮಾರುಕಟ್ಟೆ")
    is_market_q = any(w in q for w in market_words)
    for c in (crops_list or []):
        c_name = getattr(c, "crop_name", "")
        c_kn = getattr(c, "crop_name_kn", "") or ""
        if (c_name and c_name.lower() in q) or (c_kn and c_kn in query_text):
            if is_market_q and callable(market_lookup_fn):
                m_row = market_lookup_fn(c_name)
                if m_row:
                    src_label = "Live AGMARKNET" if m_row.get("is_live") else "Sample/Reference APMC Dataset"
                    reply = (
                        f"{c_kn or c_name} ({m_row['market_name']}): ಮಾದರಿ ಬೆಲೆ ₹{int(m_row['modal'])}/ಕ್ವಿಂಟಾಲ್ (ದಿನಾಂಕ: {m_row['date']})."
                        if lang == "kn"
                        else f"{c_name} in {m_row['market_name']} ({m_row['district']}): Modal ₹{int(m_row['modal'])}/Qtl (Min ₹{int(m_row['min'])}, Max ₹{int(m_row['max'])}) on {m_row['date']} [{src_label}]."
                    )
                    return {
                        "reply": reply,
                        "navigate_url": f"/market?crop={c_name}",
                        "matched": True,
                        "kind": "market_qa",
                        "source_type": src_label,
                    }
            soils = (c.suitable_soil_types or "").replace("|", ", ")
            seasons = (c.suitable_seasons or "").replace("|", ", ")
            reply = (
                f"{c_kn or c_name}: ನೀರಿನ ಅಗತ್ಯ {c.water_requirement}, ಅವಧಿ {c.growing_duration_days} ದಿನಗಳು. ಹಂಗಾಮು: {seasons}."
                if lang == "kn"
                else f"{c_name} ({c.scientific_name}): Suits {soils} (pH {c.min_ph}-{c.max_ph}), Seasons: {seasons}, Water: {c.water_requirement}, Duration: {c.growing_duration_days} days."
            )
            return {
                "reply": reply,
                "navigate_url": f"/crops/{c.id}",
                "matched": True,
                "kind": "crop_qa",
                "source_type": "Verified Crop Library",
            }

    # 3. Check page navigation / feature shortcuts
    routes_map = [
        (["weather", "rain", "forecast", "ಹವಾಮಾನ", "ಮಳೆ"], "/weather",
         "Opening Live Weather & 7-Day Karnataka Forecast.",
         "ಲೈವ್ ಹವಾಮಾನ ಮತ್ತು 7 ದಿನಗಳ ಮಳೆ ಮುನ್ಸೂಚನೆ ಪುಟವನ್ನು ತೆರೆಯಲಾಗುತ್ತಿದೆ."),
        (["market", "price", "apmc", "mandi", "ಮಾರುಕಟ್ಟೆ", "ದರ", "ಬೆಲೆ"], "/market",
         "Opening APMC Market Price Intelligence & Comparison.",
         "ಎಪಿಎಂಸಿ ಮಾರುಕಟ್ಟೆ ದರ ಮತ್ತು ಬೆಲೆ ವಿಶ್ಲೇಷಣೆ ಪುಟವನ್ನು ತೆರೆಯಲಾಗುತ್ತಿದೆ."),
        (["soil", "fertilizer", "npk", "ph", "ಮಣ್ಣು", "ಗೊಬ್ಬರ"], "/fertilizer-advisor",
         "Opening 11-Parameter Soil Health & Nutrient Advisor.",
         "11-ಪರಾಮಿತಿ ಮಣ್ಣಿನ ಆರೋಗ್ಯ ಮತ್ತು ಪೋಷಕಾಂಶ ಸಲಹೆಗಾರ ಪುಟವನ್ನು ತೆರೆಯಲಾಗುತ್ತಿದೆ."),
        (["disease", "leaf", "pest", "ರೋಗ", "ಎಲೆ"], "/disease-detection",
         "Opening Crop Disease Photo Screening tool. Upload a clear leaf photo to inspect possible symptoms.",
         "ಬೆಳೆ ರೋಗ ಪತ್ತೆ ಸಾಧನವನ್ನು ತೆರೆಯಲಾಗುತ್ತಿದೆ. ಸ್ಪಷ್ಟವಾದ ಎಲೆಯ ಫೋಟೋ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ."),
        (["irrigation", "water", "drip", "ನೀರಾವರಿ", "ನೀರು"], "/smart-irrigation",
         "Opening Smart Irrigation Schedule Calculator.",
         "ಸ್ಮಾರ್ಟ್ ನೀರಾವರಿ ವೇಳಾಪಟ್ಟಿ ಕ್ಯಾಲ್ಕುಲೇಟರ್ ತೆರೆಯಲಾಗುತ್ತಿದೆ."),
        (["profit", "expense", "cost", "income", "ಲಾಭ", "ಖರ್ಚು"], "/profit-calculator",
         "Opening Farm Profit & Break-Even Estimate Calculator.",
         "ಜಮೀನು ಲಾಭ ಮತ್ತು ವೆಚ್ಚ ಅಂದಾಜು ಕ್ಯಾಲ್ಕುಲೇಟರ್ ತೆರೆಯಲಾಗುತ್ತಿದೆ."),
        (["calendar", "schedule", "ಕ್ಯಾಲೆಂಡರ್"], "/crop-calendar",
         "Opening 7-Stage Visual Crop Calendar.",
         "ಬೆಳೆ ಕೃಷಿ ಕ್ಯಾಲೆಂಡರ್ ಪುಟವನ್ನು ತೆರೆಯಲಾಗುತ್ತಿದೆ."),
        (["scheme", "subsidy", "pm kisan", "pmfby", "ಯೋಜನೆ", "ಸಹಾಯಧನ"], "/schemes",
         "Opening Verified Government Agricultural Schemes directory.",
         "ಸರ್ಕಾರಿ ಕೃಷಿ ಯೋಜನೆಗಳ ಪಟ್ಟಿಯನ್ನು ತೆರೆಯಲಾಗುತ್ತಿದೆ."),
        (["community", "forum", "question", "ಸಮುದಾಯ"], "/community",
         "Opening Farmer Community Discussion forum.",
         "ರೈತ ಸಮುದಾಯ ಚರ್ಚಾ ವೇದಿಕೆಯನ್ನು ತೆರೆಯಲಾಗುತ್ತಿದೆ."),
        (["district", "map", "karnataka", "ಜಿಲ್ಲೆ", "ನಕ್ಷೆ"], "/districts",
         "Opening Karnataka 31-District Interactive Map Explorer.",
         "ಕರ್ನಾಟಕದ 31 ಜಿಲ್ಲೆಗಳ ನಕ್ಷೆ ಮತ್ತು ಕೃಷಿ ಮಾಹಿತಿ ಪುಟವನ್ನು ತೆರೆಯಲಾಗುತ್ತಿದೆ."),
        (["advisor", "recommend", "plan", "ಶಿಫಾರಸು", "ಸಲಹೆ"], "/recommend",
         "Opening AI Crop Advisor.",
         "AI ಬೆಳೆ ಸಲಹೆಗಾರ ಪುಟವನ್ನು ತೆರೆಯಲಾಗುತ್ತಿದೆ."),
        (["crop", "library", "ಬೆಳೆ"], "/crops",
         "Opening Real-Photo Crop Library.",
         "ಬೆಳೆ ಮಾಹಿತಿ ಗ್ರಂಥಾಲಯವನ್ನು ತೆರೆಯಲಾಗುತ್ತಿದೆ."),
    ]
    for keywords, url, msg_en, msg_kn in routes_map:
        if any(kw in q for kw in keywords):
            return {
                "reply": msg_kn if lang == "kn" else msg_en,
                "navigate_url": url,
                "matched": True,
                "kind": "nav",
            }

    fallback_en = "Ask about any Karnataka district (e.g. Mandya crops, Kodagu), any crop (Paddy, Ragi, Coffee), Soil pH, PM-KISAN schemes, or say 'Open weather'."
    fallback_kn = "ಯಾವುದೇ ಜಿಲ್ಲೆ (ಉದಾ: ಮಂಡ್ಯ, ಕೊಡಗು), ಬೆಳೆ (ಭತ್ತ, ರಾಗಿ, ಕಾಫಿ), ಮಣ್ಣು, ಹವಾಮಾನ ಅಥವಾ ಸರ್ಕಾರಿ ಯೋಜನೆಗಳ ಬಗ್ಗೆ ಕೇಳಿ."
    return {
        "reply": fallback_kn if lang == "kn" else fallback_en,
        "navigate_url": None,
        "matched": False,
        "kind": "help",
    }
