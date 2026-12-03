import io
import math
import re
from datetime import datetime, date
from typing import Any, Optional
import pandas as pd


REQUIRED_CSV_COLUMNS = {
    "crops": [
        "crop_code",
        "crop_name",
        "scientific_name",
        "category",
        "suitable_soil_types",
        "min_ph",
        "max_ph",
        "suitable_seasons",
        "min_rainfall_mm",
        "max_rainfall_mm",
        "water_requirement",
        "growing_duration_days",
        "suitable_districts",
        "production_risk",
        "market_risk",
        "description",
        "data_source",
    ],
    "soil": [
        "district",
        "dominant_soil_type",
        "data_source",
    ],
    "rainfall": [
        "district",
        "year",
        "month",
        "season",
        "data_source",
    ],
    "market": [
        "crop_name",
        "market_name",
        "district",
        "recorded_date",
        "unit",
        "data_source",
    ],
}


def parse_optional_float(val: Any) -> Optional[float]:
    """Convert value to float or return None if blank/NaN. Never coerces missing to 0."""
    if val is None:
        return None
    if isinstance(val, float) and math.isnan(val):
        return None
    s = str(val).strip()
    if s == "" or s.lower() in {"nan", "none", "null", "na", "n/a"}:
        return None
    return float(s)


def parse_optional_int(val: Any) -> Optional[int]:
    f = parse_optional_float(val)
    if f is None:
        return None
    return int(round(f))


def parse_optional_date(val: Any, default: Optional[date] = None) -> Optional[date]:
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return default
    s = str(val).strip()
    if not s or s.lower() in {"nan", "none", "null"}:
        return default
    return datetime.strptime(s[:10], "%Y-%m-%d").date()


def validate_email(email: str) -> bool:
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", (email or "").strip()))


def validate_mobile(mobile: str) -> bool:
    cleaned = re.sub(r"[\s\-+]", "", (mobile or "").strip())
    return bool(re.match(r"^(91)?[6-9]\d{9}$", cleaned))


def validate_farm_payload(data: dict) -> tuple[bool, list[str], dict]:
    """Validate and clean farm profile fields, preserving empty optional fields as None."""
    errors: list[str] = []
    cleaned: dict[str, Any] = {}

    farm_name = (data.get("farm_name") or "").strip()
    if not farm_name or len(farm_name) < 2:
        errors.append("Farm name is required (minimum 2 characters).")
    cleaned["farm_name"] = farm_name

    district = (data.get("district") or "").strip()
    if not district:
        errors.append("District is required.")
    cleaned["district"] = district
    cleaned["state"] = (data.get("state") or "Karnataka").strip() or "Karnataka"
    cleaned["taluk"] = (data.get("taluk") or "").strip() or None
    cleaned["village"] = (data.get("village") or "").strip() or None

    try:
        land_area = parse_optional_float(data.get("land_area"))
        if land_area is None or land_area <= 0 or land_area > 10000:
            errors.append("Land area must be a positive number up to 10,000.")
        cleaned["land_area"] = land_area
    except (ValueError, TypeError):
        errors.append("Land area must be a valid number.")

    unit = (data.get("land_area_unit") or "Acre").strip()
    if unit not in {"Acre", "Hectare", "Gunta", "Cent"}:
        errors.append("Land area unit must be Acre, Hectare, Gunta, or Cent.")
    cleaned["land_area_unit"] = unit

    cleaned["soil_type"] = (data.get("soil_type") or "").strip() or None

    for field, low, high, label in [
        ("soil_ph", 3.0, 10.5, "Soil pH"),
        ("nitrogen", 0.0, 2000.0, "Nitrogen (kg/ha)"),
        ("phosphorus", 0.0, 1000.0, "Phosphorus (kg/ha)"),
        ("potassium", 0.0, 2000.0, "Potassium (kg/ha)"),
    ]:
        try:
            val = parse_optional_float(data.get(field))
            if val is not None and (val < low or val > high):
                errors.append(f"{label} must be between {low} and {high}.")
            cleaned[field] = val
        except (ValueError, TypeError):
            errors.append(f"{label} must be a valid number.")

    fertility = (data.get("soil_fertility") or "").strip() or None
    if fertility and fertility not in {"Low", "Medium", "High"}:
        errors.append("Soil fertility must be Low, Medium, or High.")
    cleaned["soil_fertility"] = fertility

    irrigation = (data.get("irrigation_availability") or "").strip() or None
    if irrigation and irrigation not in {"Low", "Medium", "High"}:
        errors.append("Irrigation availability must be Low, Medium, or High.")
    cleaned["irrigation_availability"] = irrigation

    cleaned["water_source"] = (data.get("water_source") or "").strip() or None
    cleaned["previous_crop"] = (data.get("previous_crop") or "").strip() or None

    return len(errors) == 0, errors, cleaned


def validate_csv_dataframe(dataset_type: str, file_bytes: bytes) -> tuple[bool, str, Optional[pd.DataFrame]]:
    """Validate uploaded CSV structure, types, and agronomic bounds."""
    if dataset_type not in REQUIRED_CSV_COLUMNS:
        return False, f"Unsupported dataset type: {dataset_type}", None

    if not file_bytes or len(file_bytes) == 0:
        return False, "Uploaded CSV file is empty.", None

    try:
        text = file_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        return False, "CSV file must be UTF-8 encoded.", None

    try:
        df = pd.read_csv(io.StringIO(text), keep_default_na=True)
    except Exception as exc:
        return False, f"Malformed CSV format: {exc}", None

    if df.empty:
        return False, "CSV file contains header only and zero data rows.", None

    df.columns = [str(c).strip() for c in df.columns]
    missing_cols = [c for c in REQUIRED_CSV_COLUMNS[dataset_type] if c not in df.columns]
    if missing_cols:
        return False, f"Missing required columns for {dataset_type}: {', '.join(missing_cols)}", None

    row_errors: list[str] = []
    for idx, row in df.iterrows():
        line_no = idx + 2
        if dataset_type == "crops":
            if not str(row.get("crop_name", "")).strip() or pd.isna(row.get("crop_name")):
                row_errors.append(f"Row {line_no}: crop_name is required.")
            try:
                min_ph = float(row["min_ph"])
                max_ph = float(row["max_ph"])
                if not (0 <= min_ph <= max_ph <= 14):
                    row_errors.append(f"Row {line_no}: Invalid pH range ({min_ph}-{max_ph}).")
                min_rf = float(row["min_rainfall_mm"])
                max_rf = float(row["max_rainfall_mm"])
                if not (0 <= min_rf <= max_rf):
                    row_errors.append(f"Row {line_no}: Invalid rainfall range.")
                pr = float(row["production_risk"])
                mr = float(row["market_risk"])
                if not (0 <= pr <= 1) or not (0 <= mr <= 1):
                    row_errors.append(f"Row {line_no}: Risk scores must be between 0 and 1.")
                if str(row["water_requirement"]).strip() not in {"Low", "Medium", "High"}:
                    row_errors.append(f"Row {line_no}: water_requirement must be Low, Medium, or High.")
                if int(row["growing_duration_days"]) <= 0:
                    row_errors.append(f"Row {line_no}: growing_duration_days must be positive.")
            except (ValueError, TypeError):
                row_errors.append(f"Row {line_no}: Invalid numeric value in crop row.")

        elif dataset_type == "soil":
            if pd.isna(row.get("district")) or not str(row.get("district")).strip():
                row_errors.append(f"Row {line_no}: district is required.")
            try:
                ph = parse_optional_float(row.get("soil_ph"))
                if ph is not None and not (0 <= ph <= 14):
                    row_errors.append(f"Row {line_no}: soil_ph out of range (0-14).")
                for col in ["nitrogen_kg_ha", "phosphorus_kg_ha", "potassium_kg_ha"]:
                    v = parse_optional_float(row.get(col))
                    if v is not None and v < 0:
                        row_errors.append(f"Row {line_no}: {col} cannot be negative.")
            except (ValueError, TypeError):
                row_errors.append(f"Row {line_no}: Invalid numeric value in soil row.")

        elif dataset_type == "rainfall":
            if pd.isna(row.get("district")) or not str(row.get("district")).strip():
                row_errors.append(f"Row {line_no}: district is required.")
            try:
                yr = int(row["year"])
                mo = int(row["month"])
                if not (1900 <= yr <= 2100) or not (1 <= mo <= 12):
                    row_errors.append(f"Row {line_no}: Invalid year/month ({yr}/{mo}).")
                rf = parse_optional_float(row.get("rainfall_mm"))
                if rf is not None and rf < 0:
                    row_errors.append(f"Row {line_no}: rainfall_mm cannot be negative.")
            except (ValueError, TypeError):
                row_errors.append(f"Row {line_no}: Invalid numeric value in rainfall row.")

        elif dataset_type == "market":
            if pd.isna(row.get("crop_name")) or not str(row.get("crop_name")).strip():
                row_errors.append(f"Row {line_no}: crop_name is required.")
            try:
                parse_optional_date(row.get("recorded_date"))
                p_min = parse_optional_float(row.get("min_price_inr_qtl"))
                p_max = parse_optional_float(row.get("max_price_inr_qtl"))
                p_mod = parse_optional_float(row.get("modal_price_inr_qtl"))
                for p_val in (p_min, p_max, p_mod):
                    if p_val is not None and p_val < 0:
                        row_errors.append(f"Row {line_no}: Price cannot be negative.")
                if p_min is not None and p_max is not None and p_min > p_max:
                    row_errors.append(f"Row {line_no}: min_price exceeds max_price.")
            except (ValueError, TypeError):
                row_errors.append(f"Row {line_no}: Invalid date or price in market row.")

        if len(row_errors) >= 5:
            break

    if row_errors:
        return False, " | ".join(row_errors), None

    return True, f"Validated {len(df)} rows successfully.", df
