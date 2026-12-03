import json
from typing import Optional
from backend.models import (
    db,
    Crop,
    RainfallData,
    MarketPrice,
    ScoringWeight,
    Recommendation,
    RecommendationDetail,
)
from backend.scoring import calculate_crop_suitability
from backend.uncertainty import compute_coefficient_of_variation, check_dataset_staleness


def get_active_weights() -> dict:
    w = ScoringWeight.query.order_by(ScoringWeight.id.desc()).first()
    if not w:
        return {"soil": 0.30, "season": 0.25, "water": 0.25, "risk": 0.20}
    total = w.soil_weight + w.season_weight + w.water_weight + w.risk_weight
    if total <= 0:
        return {"soil": 0.30, "season": 0.25, "water": 0.25, "risk": 0.20}
    return {
        "soil": round(w.soil_weight / total, 4),
        "season": round(w.season_weight / total, 4),
        "water": round(w.water_weight / total, 4),
        "risk": round(w.risk_weight / total, 4),
    }


def get_district_rainfall_summary(district: str, season: Optional[str] = None) -> dict:
    """Summarize recorded rainfall history & CV for a district without fabricating missing records."""
    query = RainfallData.query.filter_by(district=district)
    rows = query.all()
    if not rows:
        return {
            "annual_avg_mm": None,
            "seasonal_avg_mm": None,
            "rainfall_cv": None,
            "last_updated": None,
            "record_count": 0,
        }

    # Sum annual rainfall per year where data exists
    yearly_totals: dict[int, float] = {}
    seasonal_totals: dict[int, float] = {}
    latest_date = None
    for r in rows:
        if r.last_updated and (latest_date is None or r.last_updated > latest_date):
            latest_date = r.last_updated
        if r.rainfall_mm is not None:
            yearly_totals[r.year] = yearly_totals.get(r.year, 0.0) + float(r.rainfall_mm)
            if season and (season == "Perennial" or r.season == season):
                seasonal_totals[r.year] = seasonal_totals.get(r.year, 0.0) + float(r.rainfall_mm)

    annual_vals = list(yearly_totals.values())
    annual_avg = round(sum(annual_vals) / len(annual_vals), 1) if annual_vals else None

    seasonal_vals = list(seasonal_totals.values())
    seasonal_avg = round(sum(seasonal_vals) / len(seasonal_vals), 1) if seasonal_vals else None

    monthly_vals = [float(r.rainfall_mm) for r in rows if r.rainfall_mm is not None]
    rain_cv = compute_coefficient_of_variation(monthly_vals)

    return {
        "annual_avg_mm": annual_avg,
        "seasonal_avg_mm": seasonal_avg,
        "rainfall_cv": rain_cv,
        "last_updated": latest_date,
        "record_count": len(rows),
    }


def get_crop_market_snapshot(crop_name: str, district: Optional[str] = None) -> Optional[dict]:
    """Return latest recorded market price for a crop (preferring district, else state-wide), or None."""
    row = None
    if district:
        row = (
            MarketPrice.query.filter_by(crop_name=crop_name, district=district)
            .order_by(MarketPrice.recorded_date.desc())
            .first()
        )
    if not row:
        row = (
            MarketPrice.query.filter_by(crop_name=crop_name)
            .order_by(MarketPrice.recorded_date.desc())
            .first()
        )
    if not row:
        return None
    return {
        "market_name": row.market_name,
        "district": row.district,
        "modal_price": row.modal_price_inr_qtl,
        "min_price": row.min_price_inr_qtl,
        "max_price": row.max_price_inr_qtl,
        "unit": row.unit,
        "recorded_date": row.recorded_date.isoformat(),
        "data_source": row.data_source,
    }


def convert_to_acres(land_size: Optional[float], land_unit: Optional[str]) -> Optional[float]:
    if land_size is None:
        return None
    u = (land_unit or "Acre").lower()
    if u == "hectare":
        return round(land_size * 2.47105, 2)
    if u == "gunta":
        return round(land_size / 40.0, 2)
    if u == "cent":
        return round(land_size / 100.0, 2)
    return round(land_size, 2)


def get_crop_market_cv(crop_name: str, district: Optional[str] = None) -> Optional[float]:
    """Compute modal price CV for a crop (preferring district, else state-wide) when >= 3 rows exist."""
    rows = MarketPrice.query.filter_by(crop_name=crop_name, district=district).all() if district else []
    if len(rows) < 3:
        rows = MarketPrice.query.filter_by(crop_name=crop_name).all()
    prices = [float(r.modal_price_inr_qtl) for r in rows if r.modal_price_inr_qtl is not None]
    return compute_coefficient_of_variation(prices)


def run_crop_recommendation(
    user_id: int,
    farm_inputs: dict,
    farm_id: Optional[int] = None,
    stale_days: int = 365,
    save_history: bool = True,
) -> dict:
    """
    Execute full crop recommendation pipeline across all crops in DB,
    rank from highest to lowest suitability, check dataset staleness, and optionally persist history.
    """
    weights = get_active_weights()
    crops = Crop.query.order_by(Crop.crop_name.asc()).all()

    district = farm_inputs.get("district") or ""
    season = farm_inputs.get("season")
    rf_summary = get_district_rainfall_summary(district, season=season)
    rainfall_cv = rf_summary["rainfall_cv"]

    # Only use historical_rainfall_mm if explicitly supplied or retrieved from district dataset;
    # keep None if neither exists (never invent 0).
    hist_rain = farm_inputs.get("historical_rainfall_mm")
    if hist_rain is None and farm_inputs.get("use_district_rainfall_baseline", True):
        # For Perennial crops use annual avg; for seasonal crops use annual or seasonal if available
        if season == "Perennial":
            hist_rain = rf_summary["annual_avg_mm"]
        else:
            hist_rain = rf_summary["annual_avg_mm"]

    enriched_inputs = dict(farm_inputs)
    enriched_inputs["historical_rainfall_mm"] = hist_rain

    results = []
    stale_warnings = []
    for crop in crops:
        mkt_cv = get_crop_market_cv(crop.crop_name, district=district)
        res = calculate_crop_suitability(
            crop=crop,
            farm_inputs=enriched_inputs,
            weights=weights,
            rainfall_cv=rainfall_cv,
            market_cv=mkt_cv,
        )
        staleness = check_dataset_staleness(crop.last_updated, stale_days=stale_days)
        if staleness["is_stale"] and staleness["warning"]:
            stale_warnings.append(f"{crop.crop_name}: {staleness['warning']}")
        res["staleness"] = staleness
        res["market_cv"] = mkt_cv
        results.append(res)

    # Sort descending by final_score, then higher risk_score (lower risk), then alphabetical
    results.sort(key=lambda x: (-x["final_score"], -(x["risk_score"] or 0), x["crop"].crop_name))

    rf_stale = check_dataset_staleness(rf_summary["last_updated"], stale_days=stale_days)
    if rf_summary["record_count"] > 0 and rf_stale["is_stale"] and rf_stale["warning"]:
        stale_warnings.append(f"Rainfall dataset ({district}): {rf_stale['warning']}")

    top_res = results[0] if results else None
    completeness = top_res["completeness"] if top_res else {
        "completeness_pct": 0.0,
        "missing_fields": [],
        "missing_labels_en": [],
        "missing_labels_kn": [],
        "coverage_label": "Limited inputs",
        "coverage_label_kn": "ಸೀಮಿತ ಮಾಹಿತಿ",
        "is_provisional": True,
    }

    recommendation_record = None
    if save_history and results:
        recommendation_record = Recommendation(
            user_id=user_id,
            farm_id=farm_id,
            state=enriched_inputs.get("state") or "Karnataka",
            district=district,
            taluk=enriched_inputs.get("taluk"),
            season=season or "Kharif",
            water_availability=enriched_inputs.get("water_availability"),
            land_size=enriched_inputs.get("land_size"),
            land_unit=enriched_inputs.get("land_unit"),
            expected_rainfall_mm=enriched_inputs.get("expected_rainfall_mm"),
            historical_rainfall_mm=hist_rain,
            soil_type=enriched_inputs.get("soil_type"),
            soil_ph=enriched_inputs.get("soil_ph"),
            nitrogen=enriched_inputs.get("nitrogen"),
            phosphorus=enriched_inputs.get("phosphorus"),
            potassium=enriched_inputs.get("potassium"),
            data_completeness_pct=completeness["completeness_pct"],
            missing_fields_json=json.dumps(completeness["missing_fields"]),
            is_provisional=completeness["is_provisional"],
            weights_snapshot_json=json.dumps(weights),
            top_crop_name=top_res["crop"].crop_name if top_res else None,
            top_score=top_res["final_score"] if top_res else None,
            notes=enriched_inputs.get("notes"),
        )
        db.session.add(recommendation_record)
        db.session.flush()

        for idx, r in enumerate(results, start=1):
            detail = RecommendationDetail(
                recommendation_id=recommendation_record.id,
                crop_id=r["crop"].id,
                rank_position=idx,
                final_score=r["final_score"],
                soil_score=r["soil_score"],
                season_score=r["season_score"],
                water_score=r["water_score"],
                risk_score=r["risk_score"],
                suitability_label=r["suitability_label"],
                risk_category=r["risk_category"],
                data_completeness_pct=r["completeness"]["completeness_pct"],
                reasons_json=json.dumps(r["reasons_en"]),
                limitations_json=json.dumps(r["limitations_en"]),
                explanation_en=r["explanation_en"],
                explanation_kn=r["explanation_kn"],
            )
            db.session.add(detail)
        db.session.commit()

    return {
        "recommendation": recommendation_record,
        "results": results,
        "top_five": results[:5],
        "weights": weights,
        "completeness": completeness,
        "rainfall_summary": rf_summary,
        "stale_warnings": stale_warnings[:5],
    }
