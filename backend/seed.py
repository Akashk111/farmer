import os
from datetime import date
from typing import Optional
import pandas as pd
from sqlalchemy.exc import IntegrityError

from backend.models import (
    db,
    User,
    Crop,
    SoilData,
    RainfallData,
    MarketPrice,
    DataSource,
    ScoringWeight,
    Notification,
    NotificationTemplate,
)
from backend.data_validation import (
    parse_optional_float,
    parse_optional_int,
    parse_optional_date,
)


def ingest_dataframe(dataset_type: str, df: pd.DataFrame) -> int:
    """Insert or update rows from a validated pandas DataFrame into the database."""
    count = 0
    if dataset_type == "crops":
        for _, row in df.iterrows():
            code = str(row["crop_code"]).strip()
            crop = Crop.query.filter_by(crop_code=code).first()
            if not crop:
                crop = Crop.query.filter_by(crop_name=str(row["crop_name"]).strip()).first()
            if not crop:
                crop = Crop(crop_code=code)
                db.session.add(crop)

            crop.crop_code = code
            crop.crop_name = str(row["crop_name"]).strip()
            crop.crop_name_kn = (
                str(row["crop_name_kn"]).strip()
                if "crop_name_kn" in row and not pd.isna(row["crop_name_kn"])
                else None
            )
            crop.scientific_name = str(row["scientific_name"]).strip()
            crop.category = str(row["category"]).strip()
            crop.suitable_soil_types = str(row["suitable_soil_types"]).strip()
            crop.min_ph = float(row["min_ph"])
            crop.max_ph = float(row["max_ph"])
            crop.suitable_seasons = str(row["suitable_seasons"]).strip()
            crop.min_rainfall_mm = float(row["min_rainfall_mm"])
            crop.max_rainfall_mm = float(row["max_rainfall_mm"])
            crop.water_requirement = str(row["water_requirement"]).strip()
            crop.growing_duration_days = int(row["growing_duration_days"])
            crop.min_temp_c = parse_optional_float(row.get("min_temp_c"))
            crop.max_temp_c = parse_optional_float(row.get("max_temp_c"))
            crop.n_req_kg_ha = parse_optional_float(row.get("n_req_kg_ha"))
            crop.p_req_kg_ha = parse_optional_float(row.get("p_req_kg_ha"))
            crop.k_req_kg_ha = parse_optional_float(row.get("k_req_kg_ha"))
            crop.suitable_districts = str(row["suitable_districts"]).strip()
            crop.production_risk = float(row["production_risk"])
            crop.market_risk = float(row["market_risk"])
            crop.estimated_cost_per_acre_inr = parse_optional_float(row.get("estimated_cost_per_acre_inr"))
            crop.description = str(row["description"]).strip()
            crop.description_kn = (
                str(row["description_kn"]).strip()
                if "description_kn" in row and not pd.isna(row["description_kn"])
                else None
            )
            crop.image_filename = (
                str(row["image_filename"]).strip()
                if "image_filename" in row and not pd.isna(row["image_filename"])
                else "default_crop.svg"
            )
            crop.data_source = str(row["data_source"]).strip()
            crop.last_updated = parse_optional_date(row.get("last_updated"), default=date.today())
            count += 1

    elif dataset_type == "soil":
        for _, row in df.iterrows():
            entry = SoilData(
                district=str(row["district"]).strip(),
                taluk=(
                    str(row["taluk"]).strip()
                    if "taluk" in row and not pd.isna(row["taluk"])
                    else None
                ),
                dominant_soil_type=str(row["dominant_soil_type"]).strip(),
                soil_ph=parse_optional_float(row.get("soil_ph")),
                nitrogen_kg_ha=parse_optional_float(row.get("nitrogen_kg_ha")),
                phosphorus_kg_ha=parse_optional_float(row.get("phosphorus_kg_ha")),
                potassium_kg_ha=parse_optional_float(row.get("potassium_kg_ha")),
                organic_carbon_pct=parse_optional_float(row.get("organic_carbon_pct")),
                fertility_level=(
                    str(row["fertility_level"]).strip()
                    if "fertility_level" in row and not pd.isna(row["fertility_level"])
                    else None
                ),
                data_source=str(row["data_source"]).strip(),
                collection_date=parse_optional_date(row.get("collection_date")),
                last_updated=parse_optional_date(row.get("last_updated"), default=date.today()),
            )
            db.session.add(entry)
            count += 1

    elif dataset_type == "rainfall":
        for _, row in df.iterrows():
            entry = RainfallData(
                district=str(row["district"]).strip(),
                year=int(row["year"]),
                month=int(row["month"]),
                season=str(row["season"]).strip(),
                rainfall_mm=parse_optional_float(row.get("rainfall_mm")),
                normal_rainfall_mm=parse_optional_float(row.get("normal_rainfall_mm")),
                rainy_days=parse_optional_int(row.get("rainy_days")),
                avg_temp_c=parse_optional_float(row.get("avg_temp_c")),
                data_source=str(row["data_source"]).strip(),
                last_updated=parse_optional_date(row.get("last_updated"), default=date.today()),
            )
            db.session.add(entry)
            count += 1

    elif dataset_type == "market":
        for _, row in df.iterrows():
            c_name = str(row["crop_name"]).strip()
            m_name = str(row["market_name"]).strip()
            rec_dt = parse_optional_date(row.get("recorded_date"), default=date.today())
            existing = MarketPrice.query.filter_by(
                crop_name=c_name,
                market_name=m_name,
                recorded_date=rec_dt,
            ).first()
            if existing:
                existing.district = str(row["district"]).strip()
                existing.state = (
                    str(row["state"]).strip()
                    if "state" in row and not pd.isna(row["state"])
                    else (existing.state or "Karnataka")
                )
                existing.min_price_inr_qtl = parse_optional_float(row.get("min_price_inr_qtl"))
                existing.max_price_inr_qtl = parse_optional_float(row.get("max_price_inr_qtl"))
                existing.modal_price_inr_qtl = parse_optional_float(row.get("modal_price_inr_qtl"))
                existing.unit = str(row["unit"]).strip()
                existing.data_source = str(row["data_source"]).strip()
            else:
                entry = MarketPrice(
                    crop_name=c_name,
                    market_name=m_name,
                    district=str(row["district"]).strip(),
                    state=(
                        str(row["state"]).strip()
                        if "state" in row and not pd.isna(row["state"])
                        else "Karnataka"
                    ),
                    recorded_date=rec_dt,
                    min_price_inr_qtl=parse_optional_float(row.get("min_price_inr_qtl")),
                    max_price_inr_qtl=parse_optional_float(row.get("max_price_inr_qtl")),
                    modal_price_inr_qtl=parse_optional_float(row.get("modal_price_inr_qtl")),
                    unit=str(row["unit"]).strip(),
                    data_source=str(row["data_source"]).strip(),
                    is_live=False,
                )
                db.session.add(entry)
                count += 1

    db.session.commit()
    return count


def seed_initial_data(datasets_folder: str, app_config: Optional[dict] = None) -> None:
    """Seed reference datasets, data source provenance, default scoring weights, and optional env admin."""
    # Migrate legacy district name Ramanagara -> Bengaluru South if present
    SoilData.query.filter_by(district="Ramanagara").update({"district": "Bengaluru South"})
    RainfallData.query.filter_by(district="Ramanagara").update({"district": "Bengaluru South"})
    for crop in Crop.query.filter(Crop.suitable_districts.contains("Ramanagara")).all():
        crop.suitable_districts = crop.suitable_districts.replace("Ramanagara", "Bengaluru South")
    db.session.commit()

    if not ScoringWeight.query.first():
        db.session.add(
            ScoringWeight(
                soil_weight=0.30,
                season_weight=0.25,
                water_weight=0.25,
                risk_weight=0.20,
            )
        )
        db.session.commit()

    if not DataSource.query.first():
        sources = [
            DataSource(
                dataset_name="Karnataka Crop Agronomic Requirements (Demo)",
                source_organization="ICAR Institutes / Karnataka Agriculture Dept. / UAS Bangalore",
                source_url="https://icar.org.in",
                collection_date=date(2025, 10, 1),
                last_updated=date(2025, 11, 15),
                measurement_unit="pH, mm, Days, kg/ha",
                geographic_coverage="Dakshina Kannada & Selected Karnataka Districts",
                quality_status="Demonstration Dataset (Reference Agronomic Ranges)",
                notes="Compiled from published ICAR/KAU crop packages of practices for decision-support demonstration.",
            ),
            DataSource(
                dataset_name="District & Taluk Soil Baseline (Demo)",
                source_organization="Karnataka Land Resource Inventory (LRI) / Soil Health Portal",
                source_url="https://raitamitra.karnataka.gov.in",
                collection_date=date(2025, 9, 10),
                last_updated=date(2025, 11, 10),
                measurement_unit="pH, kg/ha (NPK), % Organic Carbon",
                geographic_coverage="Dakshina Kannada, Udupi, Mandya, Hassan, Haveri, Tumakuru",
                quality_status="Demonstration Dataset (District Baseline)",
                notes="Farmers should enter their own Soil Health Card test results for plot-level accuracy.",
            ),
            DataSource(
                dataset_name="Monthly District Rainfall Normals & History (Demo)",
                source_organization="India Meteorological Department (IMD)",
                source_url="https://mausam.imd.gov.in",
                collection_date=date(2025, 10, 15),
                last_updated=date(2025, 11, 1),
                measurement_unit="mm (Rainfall), Days, °C",
                geographic_coverage="Dakshina Kannada & Selected Karnataka Districts (2024-2025)",
                quality_status="Demonstration Dataset (Historical Normals Reference)",
                notes="Live weather forecast requires configuring OPENWEATHER_API_KEY in environment.",
            ),
            DataSource(
                dataset_name="APMC Mandi Commodity Price Series (Demo)",
                source_organization="AGMARKNET / Directorate of Marketing & Inspection",
                source_url="https://agmarknet.gov.in",
                collection_date=date(2025, 11, 15),
                last_updated=date(2025, 11, 15),
                measurement_unit="INR per Quintal (100 kg)",
                geographic_coverage="Mangaluru, Puttur, Hassan, Haveri, Tumakuru APMCs",
                quality_status="Demonstration Dataset (Historical Mandi Reference)",
                notes="Historical prices only; never a guarantee of future harvest selling prices.",
            ),
        ]
        db.session.add_all(sources)
        db.session.commit()

    dataset_map = [
        ("crops", Crop, os.path.join(datasets_folder, "crop_data.csv")),
        ("soil", SoilData, os.path.join(datasets_folder, "soil_data.csv")),
        ("rainfall", RainfallData, os.path.join(datasets_folder, "rainfall_data.csv")),
        ("market", MarketPrice, os.path.join(datasets_folder, "market_data.csv")),
    ]
    for dtype, model_cls, csv_path in dataset_map:
        if not os.path.exists(csv_path):
            continue
        df = pd.read_csv(csv_path, keep_default_na=True)
        if dtype == "crops":
            has_legacy_svg = model_cls.query.filter(Crop.image_filename.endswith(".svg")).first() is not None
            if (
                model_cls.query.count() < len(df)
                or model_cls.query.filter(Crop.estimated_cost_per_acre_inr.is_(None)).first()
                or has_legacy_svg
            ):
                ingest_dataframe(dtype, df)
        elif dtype == "soil":
            existing_dists = {r[0] for r in db.session.query(SoilData.district).distinct().all()}
            missing_df = df[~df["district"].isin(existing_dists)]
            if not missing_df.empty:
                ingest_dataframe(dtype, missing_df)
        elif dtype == "rainfall":
            existing_keys = {
                (r.district, r.year, r.month)
                for r in RainfallData.query.all()
            }
            missing_df = df[
                ~df.apply(
                    lambda r: (str(r["district"]).strip(), int(r["year"]), int(r["month"])) in existing_keys,
                    axis=1,
                )
            ]
            if not missing_df.empty:
                ingest_dataframe(dtype, missing_df)
        elif dtype == "market":
            if model_cls.query.count() < len(df):
                existing_keys = {
                    (r.crop_name, r.market_name, r.recorded_date.isoformat())
                    for r in MarketPrice.query.all()
                }
                missing_rows = df[
                    ~df.apply(
                        lambda r: (str(r["crop_name"]).strip(), str(r["market_name"]).strip(), str(r["recorded_date"]).strip()[:10]) in existing_keys,
                        axis=1,
                    )
                ]
                if not missing_rows.empty:
                    ingest_dataframe(dtype, missing_rows)

    if not Notification.query.first():
        db.session.add(
            Notification(
                user_id=None,
                title="Soil Health Card Reminder",
                title_kn="ಮಣ್ಣಿನ ಆರೋಗ್ಯ ಕಾರ್ಡ್ ಜ್ಞಾಪನೆ",
                message="Enter your latest plot-level Soil pH and NPK test values in Farm Profile for higher recommendation completeness.",
                message_kn="ಹೆಚ್ಚು ನಿಖರವಾದ ಬೆಳೆ ಶಿಫಾರಸಿಗಾಗಿ ನಿಮ್ಮ ಜಮೀನಿನ ಮಣ್ಣು ಪರೀಕ್ಷೆಯ pH ಮತ್ತು NPK ವಿವರಗಳನ್ನು ನಮೂದಿಸಿ.",
                category="advisory",
            )
        )
        db.session.commit()

    if not NotificationTemplate.query.first():
        default_templates = [
            NotificationTemplate(
                template_key="crop_recommendation",
                category="crop_recommendation",
                channel="both",
                meta_template_name="crop_recommendation_alert",
                body_en="Your crop recommendation is ready! Check suitable crops for your district in Crop Choice Planner.",
                body_kn="ನಿಮ್ಮ ಬೆಳೆ ಶಿಫಾರಸು ಸಿದ್ಧವಾಗಿದೆ! ನಿಮ್ಮ ಜಿಲ್ಲೆಯ ಸೂಕ್ತ ಬೆಳೆಗಳನ್ನು Crop Choice Planner ನಲ್ಲಿ ಪರಿಶೀಲಿಸಿ.",
                is_approved=True,
            ),
            NotificationTemplate(
                template_key="market_alert",
                category="market_alert",
                channel="both",
                meta_template_name="market_price_update",
                body_en="Market price update: The latest mandi price for your selected crop is available.",
                body_kn="ಮಾರುಕಟ್ಟೆ ಬೆಲೆ ನವೀಕರಣ: ನೀವು ಆಯ್ಕೆ ಮಾಡಿದ ಬೆಳೆಯ ಇತ್ತೀಚಿನ ಮಾರುಕಟ್ಟೆ ಬೆಲೆ ಲಭ್ಯವಿದೆ.",
                is_approved=True,
            ),
            NotificationTemplate(
                template_key="weather_alert",
                category="weather_alert",
                channel="both",
                meta_template_name="weather_forecast_alert",
                body_en="Weather update: Please check the latest rainfall forecast for your district.",
                body_kn="ಹವಾಮಾನ ಮಾಹಿತಿ: ನಿಮ್ಮ ಜಿಲ್ಲೆಯ ಇತ್ತೀಚಿನ ಮಳೆಯ ಮುನ್ಸೂಚನೆಯನ್ನು ಪರಿಶೀಲಿಸಿ.",
                is_approved=True,
            ),
            NotificationTemplate(
                template_key="farming_reminder",
                category="farming_reminder",
                channel="both",
                meta_template_name="farming_calendar_reminder",
                body_en="Farming reminder: Check your upcoming Crop Calendar stage and irrigation schedule in Crop Choice Planner.",
                body_kn="ಕೃಷಿ ಜ್ಞಾಪನೆ: ನಿಮ್ಮ Crop Choice Planner ನಲ್ಲಿ ಮುಂಬರುವ ಬೆಳೆ ಕ್ಯಾಲೆಂಡರ್ ಮತ್ತು ನೀರಾವರಿ ವೇಳಾಪಟ್ಟಿಯನ್ನು ಪರಿಶೀಲಿಸಿ.",
                is_approved=True,
            ),
            NotificationTemplate(
                template_key="announcement",
                category="announcement",
                channel="both",
                meta_template_name="agri_announcement",
                body_en="Crop Choice Planner Advisory: New agricultural update available for your district.",
                body_kn="Crop Choice Planner ಪ್ರಕಟಣೆ: ನಿಮ್ಮ ಜಿಲ್ಲೆಗೆ ಹೊಸ ಕೃಷಿ ಮಾಹಿತಿ ಲಭ್ಯವಿದೆ.",
                is_approved=True,
            ),
        ]
        db.session.add_all(default_templates)
        db.session.commit()

    # Optional admin bootstrap via environment variables (no hardcoded passwords in code)
    if app_config:
        admin_email = (app_config.get("ADMIN_EMAIL") or "").strip().lower()
        admin_pw = app_config.get("ADMIN_PASSWORD") or ""
        if admin_email and admin_pw and not User.query.filter_by(email=admin_email).first():
            admin_user = User(
                full_name="System Administrator",
                mobile_number="9000000000",
                email=admin_email,
                district="Dakshina Kannada",
                village="Mangaluru",
                preferred_language="en",
                role="admin",
            )
            admin_user.set_password(admin_pw)
            db.session.add(admin_user)
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
