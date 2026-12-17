import json
import os
from typing import Optional
from datetime import date, datetime
from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    session,
    g,
    abort,
    jsonify,
    Response,
    current_app,
)
from werkzeug.utils import secure_filename

from backend.models import (
    db,
    User,
    Farm,
    Crop,
    SoilData,
    RainfallData,
    MarketPrice,
    Recommendation,
    RecommendationDetail,
    DataSource,
    DatasetUpload,
    ScoringWeight,
    Notification,
    FarmCultivationLog,
    CropCalendarPlan,
    CommunityPost,
    CommunityComment,
    CommunityReport,
    FarmIrrigationLog,
    NotificationPreference,
    NotificationTemplate,
    NotificationConsent,
    NotificationLog,
    NotificationQueue,
    ProviderWebhookEvent,
)
from backend.auth import (
    login_user_session,
    logout_user_session,
    login_required,
    admin_required,
)
from backend.data_validation import (
    parse_optional_float,
    parse_optional_date,
    validate_email,
    validate_mobile,
    validate_farm_payload,
    validate_csv_dataframe,
)
from backend.seed import ingest_dataframe
from backend.recommendation import (
    run_crop_recommendation,
    get_active_weights,
    get_district_rainfall_summary,
    get_crop_market_snapshot,
    convert_to_acres,
)
from backend.uncertainty import compute_coefficient_of_variation, check_dataset_staleness
from backend.report_generator import build_recommendation_pdf, build_soil_health_pdf
from backend.i18n import get_translator
from backend.live_weather import get_live_district_weather, fetch_historical_year_rainfall
from backend.live_market import fetch_live_agmarknet_prices, sync_live_market_prices_to_db
from backend.media_registry import (
    load_media_credits,
    resolve_crop_image,
    get_soil_gallery,
    build_district_photo_gallery,
)
from backend.disease_advisor import analyze_crop_photo
from backend.agri_advisors import (
    calculate_smart_irrigation,
    calculate_farm_profit,
    analyze_soil_nutrients,
    generate_crop_calendar,
    answer_voice_query,
)
from backend.messaging import (
    ALL_CATEGORIES,
    get_or_create_preference,
    get_preference_categories,
    get_preference_crops,
    get_provider_readiness,
    mask_mobile_number,
    notify_user_on_event,
    process_webhook_status,
    record_consent,
    retry_failed_notifications,
    send_farmer_notification,
    unsubscribe_user,
    verify_sms_signature,
    verify_whatsapp_signature,
)
from flask import send_from_directory

main_bp = Blueprint("main", __name__)


def _allow_live_network() -> bool:
    return not bool(current_app.config.get("TESTING"))


def _static_images_dir() -> str:
    return os.path.join(current_app.static_folder, "images")


def _crop_img_rel(crop_name: str, image_filename: Optional[str] = None) -> str:
    rel = resolve_crop_image(crop_name, image_filename, _static_images_dir())
    return f"images/{rel}"


def load_app_config_json() -> dict:
    path = os.path.join(current_app.config["DATASETS_FOLDER"], "app_config.json")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"districts": {"Dakshina Kannada": {"taluks": ["Mangaluru"]}}, "soil_types": [], "seasons": []}


def load_karnataka_districts() -> list[dict]:
    path = os.path.join(current_app.config["DATASETS_FOLDER"], "karnataka_districts.json")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return sorted(data, key=lambda d: d["name"])
    return []


def build_district_payload(district_obj: dict) -> dict:
    """Attach live DB soil, rainfall, and market records to a Karnataka district profile."""
    name = district_obj["name"]
    rf_summary = get_district_rainfall_summary(name)
    soil_rows = SoilData.query.filter_by(district=name).all()
    market_rows = (
        MarketPrice.query.filter_by(district=name)
        .order_by(MarketPrice.recorded_date.desc())
        .limit(8)
        .all()
    )
    market_scope = "district"
    if not market_rows and district_obj.get("major_crops"):
        market_rows = (
            MarketPrice.query.filter(MarketPrice.crop_name.in_(district_obj["major_crops"]))
            .order_by(MarketPrice.recorded_date.desc())
            .limit(8)
            .all()
        )
        market_scope = "reference_apmc" if market_rows else "unavailable"

    payload = dict(district_obj)
    payload["db_rainfall_summary"] = {
        "annual_avg_mm": rf_summary["annual_avg_mm"],
        "rainfall_cv": rf_summary["rainfall_cv"],
        "record_count": rf_summary["record_count"],
        "last_updated": rf_summary["last_updated"].isoformat() if rf_summary["last_updated"] else None,
    }
    payload["db_soil_samples"] = [
        {
            "taluk": s.taluk,
            "soil_type": s.dominant_soil_type,
            "ph": s.soil_ph,
            "n": s.nitrogen_kg_ha,
            "p": s.phosphorus_kg_ha,
            "k": s.potassium_kg_ha,
            "fertility": s.fertility_level,
        }
        for s in soil_rows[:6]
    ]
    payload["db_market_scope"] = market_scope
    payload["db_market_prices"] = [
        {
            "crop_name": m.crop_name,
            "market_name": m.market_name,
            "district": m.district,
            "modal_price": m.modal_price_inr_qtl,
            "min_price": m.min_price_inr_qtl,
            "max_price": m.max_price_inr_qtl,
            "unit": m.unit,
            "recorded_date": m.recorded_date.isoformat(),
        }
        for m in market_rows
    ]
    payload["data_source"] = "Demonstration Reference (Karnataka LRI / IMD Normals / KAU Zone Profiles)"
    payload["photo_gallery"] = build_district_photo_gallery(
        district_obj,
        current_app.config["DATASETS_FOLDER"],
        _static_images_dir(),
    )
    return payload


@main_bp.app_context_processor
def inject_globals():
    lang = session.get("lang", "en")
    t = get_translator(lang)
    cfg = load_app_config_json()
    return {
        "current_user": getattr(g, "user", None),
        "lang": lang,
        "t": t,
        "app_cfg": cfg,
        "crop_img_rel": _crop_img_rel,
        "media_credits": load_media_credits(current_app.config["DATASETS_FOLDER"]),
    }


@main_bp.route("/set-language/<lang_code>")
def set_language(lang_code: str):
    if lang_code not in {"en", "kn"}:
        lang_code = "en"
    session["lang"] = lang_code
    if getattr(g, "user", None):
        g.user.preferred_language = lang_code
        db.session.commit()
    next_url = request.referrer or url_for("main.index")
    return redirect(next_url)


# =========================================================
# 1. LANDING, ABOUT & CONTACT
# =========================================================

@main_bp.route("/")
def index():
    featured_codes = ["CRP001", "CRP002", "CRP003", "CRP007", "CRP008", "CRP012", "CRP016", "CRP019"]
    crops = Crop.query.filter(Crop.crop_code.in_(featured_codes)).order_by(Crop.crop_name.asc()).all()
    if len(crops) < 8:
        crops = Crop.query.order_by(Crop.crop_name.asc()).limit(8).all()
    total_crops = Crop.query.count()
    total_sources = DataSource.query.count()
    sources = DataSource.query.all()
    cfg = load_app_config_json()
    districts_list = load_karnataka_districts()
    focus_dist_name = g.user.district if getattr(g, "user", None) else "Dakshina Kannada"
    default_dist = next((d for d in districts_list if d["name"] == focus_dist_name), districts_list[0] if districts_list else None)
    default_dist_payload = build_district_payload(default_dist) if default_dist else None

    soil_baseline_count = SoilData.query.count()
    farm_count = Farm.query.count()
    soil_tested_count = (
        SoilData.query.filter(SoilData.soil_ph.isnot(None)).count()
        + Farm.query.filter(Farm.soil_ph.isnot(None)).count()
    )
    recs_generated = Recommendation.query.count()

    rf_summary = get_district_rainfall_summary(focus_dist_name)
    latest_rf_row = (
        RainfallData.query.filter_by(district=focus_dist_name)
        .order_by(RainfallData.year.desc(), RainfallData.month.desc())
        .first()
    )
    live_weather = get_live_district_weather(
        focus_dist_name,
        current_app.config["DATASETS_FOLDER"],
        openweather_api_key=current_app.config.get("OPENWEATHER_API_KEY", ""),
        allow_network=_allow_live_network(),
    )

    soil_stats = {
        "total_samples": soil_baseline_count + farm_count,
        "samples_collected": soil_baseline_count,
        "tests_completed": soil_tested_count,
        "cards_generated": recs_generated,
    }
    crop_stats = {
        "total_crops": total_crops,
        "soil_types_count": len(cfg.get("soil_types", [])),
        "water_tiers": "Low / Medium / High",
        "seasons": ", ".join(cfg.get("seasons", ["Kharif", "Rabi", "Summer", "Perennial"])),
    }
    weather_stats = {
        "district": focus_dist_name,
        "temp_display": (
            f"{live_weather['temperature_c']} °C (Live)"
            if live_weather.get("available") and live_weather.get("temperature_c") is not None
            else (
                f"{latest_rf_row.avg_temp_c:.1f} °C (Ref)"
                if (latest_rf_row and latest_rf_row.avg_temp_c is not None)
                else (f"{default_dist['temperature_range_c']} °C" if default_dist else "Unavailable")
            )
        ),
        "rainfall_display": f"{rf_summary['annual_avg_mm']} mm/yr" if rf_summary["annual_avg_mm"] is not None else "Unavailable",
        "humidity_profile": (
            f"{live_weather['humidity_pct']}% RH · {live_weather['condition']}"
            if live_weather.get("available")
            else (default_dist["region"] if default_dist else "Karnataka")
        ),
        "forecast_status": (
            live_weather["provider"]
            if live_weather.get("available")
            else "Historical IMD Normals (Demo)"
        ),
    }

    soil_rows_dist = SoilData.query.filter_by(district=focus_dist_name).all()
    if not soil_rows_dist:
        soil_rows_dist = SoilData.query.all()
    n_vals = [float(s.nitrogen_kg_ha) for s in soil_rows_dist if s.nitrogen_kg_ha is not None]
    p_vals = [float(s.phosphorus_kg_ha) for s in soil_rows_dist if s.phosphorus_kg_ha is not None]
    k_vals = [float(s.potassium_kg_ha) for s in soil_rows_dist if s.potassium_kg_ha is not None]
    nutrient_summary = {
        "district": focus_dist_name,
        "nitrogen": round(sum(n_vals) / len(n_vals), 1) if n_vals else None,
        "phosphorus": round(sum(p_vals) / len(p_vals), 1) if p_vals else None,
        "potassium": round(sum(k_vals) / len(k_vals), 1) if k_vals else None,
    }
    market_preview = MarketPrice.query.order_by(MarketPrice.recorded_date.desc()).limit(4).all()

    return render_template(
        "index.html",
        preview_crops=crops,
        total_crops=total_crops,
        total_sources=total_sources,
        total_districts=len(districts_list) or len(cfg.get("districts", {})),
        sources=sources,
        districts_list=districts_list,
        selected_district_info=default_dist_payload,
        soil_stats=soil_stats,
        crop_stats=crop_stats,
        weather_stats=weather_stats,
        nutrient_summary=nutrient_summary,
        market_preview=market_preview,
    )


@main_bp.route("/soil-health")
def soil_health():
    districts_list = load_karnataka_districts()
    selected_name = (request.args.get("district") or (g.user.district if getattr(g, "user", None) else "Dakshina Kannada")).strip()
    selected_obj = next((d for d in districts_list if d["name"].lower() == selected_name.lower()), None)
    if not selected_obj and districts_list:
        selected_obj = districts_list[0]
    soil_rows = SoilData.query.filter_by(district=selected_obj["name"]).all() if selected_obj else []
    user_farms = Farm.query.filter_by(user_id=g.user.id).all() if getattr(g, "user", None) else []
    soil_gallery = get_soil_gallery(current_app.config["DATASETS_FOLDER"], _static_images_dir())
    return render_template(
        "soil_health.html",
        districts_list=districts_list,
        selected_district=selected_obj,
        soil_rows=soil_rows,
        user_farms=user_farms,
        soil_gallery=soil_gallery,
    )


@main_bp.route("/districts")
def districts_explorer():
    districts_list = load_karnataka_districts()
    selected_name = (request.args.get("district") or (g.user.district if getattr(g, "user", None) else "Dakshina Kannada")).strip()
    if selected_name.lower() == "ramanagara":
        selected_name = "Bengaluru South"
    selected_obj = next((d for d in districts_list if d["name"].lower() == selected_name.lower()), None)
    if not selected_obj and districts_list:
        selected_obj = districts_list[0]
    selected_payload = build_district_payload(selected_obj) if selected_obj else None
    return render_template(
        "districts.html",
        districts_list=districts_list,
        selected_district=selected_payload,
    )


@main_bp.route("/about")
def about():
    sources = DataSource.query.all()
    weights = get_active_weights()
    return render_template("about.html", sources=sources, weights=weights)


@main_bp.route("/contact", methods=["GET", "POST"])
def contact():
    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        contact_info = (request.form.get("contact_info") or "").strip()
        topic = (request.form.get("topic") or "General").strip()
        message = (request.form.get("message") or "").strip()
        if not name or not contact_info or not message:
            flash("Please fill in your name, contact details, and question.", "danger")
        else:
            if getattr(g, "user", None):
                db.session.add(
                    Notification(
                        user_id=g.user.id,
                        title=f"Support Inquiry Received: {topic}",
                        title_kn="ಸಹಾಯ ವಿನಂತಿ ಸ್ವೀಕರಿಸಲಾಗಿದೆ",
                        message=f"Thank you {name}. Your query regarding '{topic}' has been logged for review.",
                        message_kn=f"ಧನ್ಯವಾದಗಳು {name}. ನಿಮ್ಮ ಪ್ರಶ್ನೆಯನ್ನು ದಾಖಲಿಸಲಾಗಿದೆ.",
                        category="system",
                    )
                )
                db.session.commit()
            flash("Your help request has been recorded. Please also check your local KVK helpline.", "success")
            return redirect(url_for("main.contact"))
    return render_template("contact.html")


# =========================================================
# 2 & 3. FARMER REGISTRATION & LOGIN
# =========================================================

@main_bp.route("/register", methods=["GET", "POST"])
def register():
    if getattr(g, "user", None):
        return redirect(url_for("main.dashboard"))

    cfg = load_app_config_json()
    if request.method == "POST":
        full_name = (request.form.get("full_name") or "").strip()
        mobile = (request.form.get("mobile_number") or "").strip()
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        confirm_password = request.form.get("confirm_password") or ""
        district = (request.form.get("district") or "Dakshina Kannada").strip()
        village = (request.form.get("village") or "").strip()
        preferred_language = request.form.get("preferred_language") or "en"
        if preferred_language not in {"en", "kn"}:
            preferred_language = "en"

        errors = []
        if len(full_name) < 2:
            errors.append("Full name must be at least 2 characters.")
        if not validate_mobile(mobile):
            errors.append("Enter a valid 10-digit Indian mobile number.")
        if not validate_email(email):
            errors.append("Enter a valid email address.")
        if len(password) < 6:
            errors.append("Password must be at least 6 characters.")
        if password != confirm_password:
            errors.append("Passwords do not match.")

        if User.query.filter_by(email=email).first():
            errors.append("An account with this email already exists.")
        if User.query.filter_by(mobile_number=mobile).first():
            errors.append("An account with this mobile number already exists.")

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template("register.html", districts=list(cfg.get("districts", {}).keys())), 400

        user = User(
            full_name=full_name,
            mobile_number=mobile,
            email=email,
            district=district,
            village=village or None,
            preferred_language=preferred_language,
            role="farmer",
        )
        user.set_password(password)
        db.session.add(user)
        db.session.commit()

        flash("Registration successful! Please log in to start planning.", "success")
        return redirect(url_for("main.login"))

    return render_template("register.html", districts=list(cfg.get("districts", {}).keys()))


@main_bp.route("/login", methods=["GET", "POST"])
def login():
    if getattr(g, "user", None):
        return redirect(url_for("main.dashboard"))

    if request.method == "POST":
        identifier = (request.form.get("identifier") or "").strip()
        password = request.form.get("password") or ""
        remember = bool(request.form.get("remember_me"))

        user = User.query.filter(
            (User.email == identifier.lower()) | (User.mobile_number == identifier)
        ).first()

        if not user or not user.check_password(password):
            flash("Invalid email/mobile number or password.", "danger")
            return render_template("login.html"), 401

        if not user.is_active:
            flash("This account has been deactivated. Contact an administrator.", "danger")
            return render_template("login.html"), 403

        login_user_session(user, remember=remember)
        flash(f"Welcome back, {user.full_name}!", "success")
        next_url = request.args.get("next") or request.form.get("next")
        if next_url and next_url.startswith("/"):
            return redirect(next_url)
        return redirect(url_for("main.admin_dashboard" if user.is_admin else "main.dashboard"))

    return render_template("login.html")


@main_bp.route("/logout", methods=["POST", "GET"])
def logout():
    logout_user_session()
    flash("You have been logged out securely.", "info")
    return redirect(url_for("main.index"))


# =========================================================
# 4. FARMER DASHBOARD
# =========================================================

@main_bp.route("/dashboard")
@login_required
def dashboard():
    farms = Farm.query.filter_by(user_id=g.user.id).order_by(Farm.updated_at.desc()).all()
    total_area_acres = round(sum(f.area_in_acres for f in farms), 2)
    total_crops = Crop.query.count()
    recs = (
        Recommendation.query.filter_by(user_id=g.user.id)
        .order_by(Recommendation.created_at.desc())
        .all()
    )
    latest_rec = recs[0] if recs else None

    # Chart data from latest recommendation (real stored data)
    suitability_chart = {"labels": [], "scores": []}
    risk_chart = {"Low Risk": 0, "Moderate Risk": 0, "High Risk": 0}
    if latest_rec and latest_rec.details:
        for d in latest_rec.details[:6]:
            suitability_chart["labels"].append(d.crop.crop_name)
            suitability_chart["scores"].append(d.final_score)
        for d in latest_rec.details:
            risk_chart[d.risk_category] = risk_chart.get(d.risk_category, 0) + 1
    else:
        # Show recorded risk distribution across crop library if user has no recommendations yet
        for c in Crop.query.all():
            avg_r = (c.production_risk + c.market_risk) / 2.0
            if avg_r < 0.30:
                risk_chart["Low Risk"] += 1
            elif avg_r < 0.45:
                risk_chart["Moderate Risk"] += 1
            else:
                risk_chart["High Risk"] += 1

    k_districts = load_karnataka_districts()
    all_districts = sorted({d["name"] for d in k_districts})
    default_district = farms[0].district if farms else g.user.district
    district = (request.args.get("district") or default_district or "Dakshina Kannada").strip()
    if all_districts and district not in all_districts:
        district = default_district if default_district in all_districts else all_districts[0]

    current_year = date.today().year
    historical_years = sorted(set([2022, 2023, 2024, 2025, 2026, current_year]), reverse=True)
    raw_year = (request.args.get("year") or "live").strip().lower()
    is_live_mode = raw_year == "live"
    selected_year = current_year if is_live_mode else (int(raw_year) if raw_year.isdigit() else current_year)
    search_q = (request.args.get("q") or "").strip()

    year_weather = _build_weather_payload(district, selected_year)
    weather_summary = year_weather["rf_summary"]
    live_weather = year_weather["live_weather"]
    district_profile = next(
        (d for d in k_districts if d["name"].lower() == district.lower()),
        None,
    )
    soil_row = SoilData.query.filter_by(district=district).first()
    recent_logs = (
        FarmCultivationLog.query.filter_by(user_id=g.user.id)
        .order_by(FarmCultivationLog.created_at.desc())
        .limit(4)
        .all()
    )

    live_market = fetch_live_agmarknet_prices(
        current_app.config.get("DATA_GOV_IN_API_KEY", ""),
        crop_filter=search_q,
        district_filter=district,
        state_filter="Karnataka",
        limit=5,
        allow_network=_allow_live_network(),
    )
    mkt_q = MarketPrice.query.filter_by(district=district)
    if search_q:
        mkt_q = mkt_q.filter(MarketPrice.crop_name.ilike(f"%{search_q}%"))
    latest_market = mkt_q.order_by(MarketPrice.recorded_date.desc()).limit(5).all()
    if not latest_market:
        fb_q = MarketPrice.query
        if search_q:
            fb_q = fb_q.filter(MarketPrice.crop_name.ilike(f"%{search_q}%"))
        latest_market = fb_q.order_by(MarketPrice.recorded_date.desc()).limit(5).all()

    crop_q = Crop.query
    if search_q:
        crop_q = crop_q.filter(Crop.crop_name.ilike(f"%{search_q}%"))
    crop_cards = crop_q.order_by(Crop.crop_name.asc()).limit(6).all()

    notifications = (
        Notification.query.filter((Notification.user_id == g.user.id) | (Notification.user_id.is_(None)))
        .order_by(Notification.created_at.desc())
        .limit(4)
        .all()
    )

    notif_pref = get_or_create_preference(g.user)
    notif_logs = (
        NotificationLog.query.filter_by(user_id=g.user.id)
        .order_by(NotificationLog.created_at.desc())
        .limit(12)
        .all()
    )
    user_all_logs = NotificationLog.query.filter_by(user_id=g.user.id).all()
    notif_stats = {
        "total": len(user_all_logs),
        "sms_sent": sum(1 for x in user_all_logs if x.channel == "sms"),
        "whatsapp_sent": sum(1 for x in user_all_logs if x.channel == "whatsapp"),
        "delivered": sum(1 for x in user_all_logs if x.delivery_status in {"delivered", "read", "sent"}),
        "read": sum(1 for x in user_all_logs if x.delivery_status == "read"),
        "failed": sum(1 for x in user_all_logs if x.delivery_status == "failed"),
        "pending": sum(1 for x in user_all_logs if x.delivery_status in {"pending", "queued"}),
        "en_count": sum(1 for x in user_all_logs if x.language == "en"),
        "kn_count": sum(1 for x in user_all_logs if x.language == "kn"),
    }

    return render_template(
        "dashboard.html",
        farms=farms,
        total_area_acres=total_area_acres,
        total_crops=total_crops,
        recs_count=len(recs),
        recent_recs=recs[:5],
        recent_logs=recent_logs,
        latest_rec=latest_rec,
        suitability_chart=suitability_chart,
        risk_chart=risk_chart,
        weather_summary=weather_summary,
        year_weather=year_weather,
        live_weather=live_weather,
        district_profile=district_profile,
        soil_row=soil_row,
        all_districts=all_districts,
        weather_district=district,
        historical_years=historical_years,
        current_year=current_year,
        is_live_mode=is_live_mode,
        selected_year=selected_year,
        search_q=search_q,
        live_market=live_market,
        latest_market=latest_market,
        crop_cards=crop_cards,
        notifications=notifications,
        notif_pref=notif_pref,
        notif_categories=get_preference_categories(notif_pref),
        notif_logs=notif_logs,
        notif_stats=notif_stats,
        notif_providers=get_provider_readiness(),
        masked_mobile=mask_mobile_number(g.user.mobile_number),
        live_weather_configured=bool(live_weather.get("available")),
    )


@main_bp.route("/api/dashboard/preferences", methods=["POST"])
@login_required
def api_save_dashboard_preferences():
    """Persist farmer's preferred district and language in database."""
    try:
        payload = request.get_json(silent=True) or {}
        district = (payload.get("district") or "").strip()
        lang = (payload.get("preferred_language") or "").strip()
        if district:
            g.user.district = district
        if lang in {"en", "kn"}:
            g.user.preferred_language = lang
            session["lang"] = lang
        db.session.commit()
        return jsonify({
            "status": "saved",
            "district": g.user.district,
            "preferred_language": g.user.preferred_language,
        })
    except Exception as exc:
        current_app.logger.exception("Failed to save dashboard preferences")
        db.session.rollback()
        return jsonify({"error": f"Failed to save preferences: {exc}"}), 500


# =========================================================
# 5. FARM PROFILE MANAGEMENT
# =========================================================

@main_bp.route("/farms", methods=["GET", "POST"])
@login_required
def farms():
    cfg = load_app_config_json()
    if request.method == "POST":
        ok, errors, cleaned = validate_farm_payload(request.form)
        if not ok:
            for e in errors:
                flash(e, "danger")
        else:
            farm = Farm(user_id=g.user.id, **cleaned)
            db.session.add(farm)
            db.session.commit()
            flash(f"Farm '{farm.farm_name}' saved successfully.", "success")
            return redirect(url_for("main.farms"))

    user_farms = Farm.query.filter_by(user_id=g.user.id).order_by(Farm.updated_at.desc()).all()
    crop_names = [c.crop_name for c in Crop.query.order_by(Crop.crop_name.asc()).all()]
    return render_template(
        "farm_profile.html",
        farms=user_farms,
        districts_map=cfg.get("districts", {}),
        soil_types=cfg.get("soil_types", []),
        water_levels=cfg.get("water_levels", []),
        water_sources=cfg.get("water_sources", []),
        land_units=cfg.get("land_units", []),
        crop_names=crop_names,
    )


@main_bp.route("/farms/<int:farm_id>")
@login_required
def farm_detail(farm_id: int):
    farm = Farm.query.get_or_404(farm_id)
    if farm.user_id != g.user.id and not g.user.is_admin:
        abort(403)
    farm_recs = (
        Recommendation.query.filter_by(farm_id=farm.id)
        .order_by(Recommendation.created_at.desc())
        .all()
    )
    cultivation_logs = (
        FarmCultivationLog.query.filter_by(farm_id=farm.id)
        .order_by(FarmCultivationLog.created_at.desc())
        .all()
    )
    irrigation_logs = (
        FarmIrrigationLog.query.filter_by(farm_id=farm.id)
        .order_by(FarmIrrigationLog.irrigation_date.desc(), FarmIrrigationLog.id.desc())
        .all()
    )
    crop_names = [c.crop_name for c in Crop.query.order_by(Crop.crop_name.asc()).all()]
    return render_template(
        "farm_detail.html",
        farm=farm,
        recommendations=farm_recs,
        cultivation_logs=cultivation_logs,
        irrigation_logs=irrigation_logs,
        crop_names=crop_names,
    )


@main_bp.route("/farms/<int:farm_id>/irrigation", methods=["POST"])
@login_required
def add_farm_irrigation_log(farm_id: int):
    farm = Farm.query.get_or_404(farm_id)
    if farm.user_id != g.user.id and not g.user.is_admin:
        abort(403)
    crop_name = (request.form.get("crop_name") or "").strip()
    if not crop_name:
        flash("Crop name is required to log irrigation.", "danger")
        return redirect(url_for("main.farm_detail", farm_id=farm.id))
    il = FarmIrrigationLog(
        farm_id=farm.id,
        user_id=g.user.id,
        crop_name=crop_name,
        irrigation_date=parse_optional_date(request.form.get("irrigation_date"), default=date.today()),
        method=(request.form.get("method") or "Drip").strip(),
        duration_hours=parse_optional_float(request.form.get("duration_hours")),
        water_mm=parse_optional_float(request.form.get("water_mm")),
        notes=(request.form.get("notes") or "").strip() or None,
    )
    db.session.add(il)
    db.session.commit()
    flash(f"Irrigation record saved for {crop_name}.", "success")
    return redirect(url_for("main.farm_detail", farm_id=farm.id))


@main_bp.route("/farms/<int:farm_id>/logs", methods=["POST"])
@login_required
def add_farm_cultivation_log(farm_id: int):
    farm = Farm.query.get_or_404(farm_id)
    if farm.user_id != g.user.id and not g.user.is_admin:
        abort(403)
    crop_name = (request.form.get("crop_name") or "").strip()
    if not crop_name:
        flash("Crop name is required to record cultivation history.", "danger")
        return redirect(url_for("main.farm_detail", farm_id=farm.id))
    log = FarmCultivationLog(
        farm_id=farm.id,
        user_id=g.user.id,
        crop_name=crop_name,
        season=(request.form.get("season") or "Kharif").strip(),
        area_acres=parse_optional_float(request.form.get("area_acres")),
        planting_date=parse_optional_date(request.form.get("planting_date")),
        harvest_date=parse_optional_date(request.form.get("harvest_date")),
        expenses_inr=parse_optional_float(request.form.get("expenses_inr")),
        harvest_qty_qtl=parse_optional_float(request.form.get("harvest_qty_qtl")),
        status=(request.form.get("status") or "Active").strip(),
        notes=(request.form.get("notes") or "").strip() or None,
    )
    db.session.add(log)
    db.session.commit()
    flash(f"Cultivation log for {crop_name} recorded.", "success")
    return redirect(url_for("main.farm_detail", farm_id=farm.id))


@main_bp.route("/farms/<int:farm_id>/logs/<int:log_id>/delete", methods=["POST"])
@login_required
def delete_farm_cultivation_log(farm_id: int, log_id: int):
    log = FarmCultivationLog.query.get_or_404(log_id)
    if log.user_id != g.user.id and not g.user.is_admin:
        abort(403)
    db.session.delete(log)
    db.session.commit()
    flash("Cultivation log deleted.", "info")
    return redirect(url_for("main.farm_detail", farm_id=farm_id))


@main_bp.route("/farms/<int:farm_id>/edit", methods=["POST"])
@login_required
def edit_farm(farm_id: int):
    farm = Farm.query.get_or_404(farm_id)
    if farm.user_id != g.user.id and not g.user.is_admin:
        abort(403)

    ok, errors, cleaned = validate_farm_payload(request.form)
    if not ok:
        for e in errors:
            flash(e, "danger")
        return redirect(url_for("main.farms")), 400

    for k, v in cleaned.items():
        setattr(farm, k, v)
    db.session.commit()
    flash(f"Farm '{farm.farm_name}' updated successfully.", "success")
    return redirect(url_for("main.farms"))


@main_bp.route("/farms/<int:farm_id>/delete", methods=["POST"])
@login_required
def delete_farm(farm_id: int):
    farm = Farm.query.get_or_404(farm_id)
    if farm.user_id != g.user.id and not g.user.is_admin:
        abort(403)
    name = farm.farm_name
    db.session.delete(farm)
    db.session.commit()
    flash(f"Farm '{name}' deleted.", "info")
    return redirect(url_for("main.farms"))


# =========================================================
# 6 & 7. CROP RECOMMENDATION FORM & RESULTS
# =========================================================

@main_bp.route("/recommend", methods=["GET", "POST"])
@login_required
def recommend():
    cfg = load_app_config_json()
    user_farms = Farm.query.filter_by(user_id=g.user.id).order_by(Farm.farm_name.asc()).all()
    selected_farm = None
    farm_id_param = request.args.get("farm_id", type=int)
    if farm_id_param:
        f_obj = Farm.query.get(farm_id_param)
        if f_obj and (f_obj.user_id == g.user.id or g.user.is_admin):
            selected_farm = f_obj

    if request.method == "POST":
        farm_id = request.form.get("farm_id", type=int)
        linked_farm = None
        if farm_id:
            linked_farm = Farm.query.get(farm_id)
            if not linked_farm or (linked_farm.user_id != g.user.id and not g.user.is_admin):
                abort(403)

        district = (request.form.get("district") or (linked_farm.district if linked_farm else g.user.district)).strip()
        taluk = (request.form.get("taluk") or (linked_farm.taluk if linked_farm else "")).strip() or None
        season = (request.form.get("season") or "").strip() or None

        if not season or season not in {"Kharif", "Rabi", "Summer", "Perennial"}:
            flash("Please select a valid cropping season (Kharif, Rabi, Summer, or Perennial).", "danger")
            return redirect(url_for("main.recommend"))

        # Keep missing values strictly as None (NULL), never substitute 0
        soil_type = (request.form.get("soil_type") or "").strip() or None
        water_availability = (request.form.get("water_availability") or "").strip() or None
        land_unit = (request.form.get("land_unit") or (linked_farm.land_area_unit if linked_farm else "Acre")).strip()
        try:
            land_size = parse_optional_float(request.form.get("land_size"))
            if land_size is None and linked_farm:
                land_size = linked_farm.land_area
            soil_ph = parse_optional_float(request.form.get("soil_ph"))
            nitrogen = parse_optional_float(request.form.get("nitrogen"))
            phosphorus = parse_optional_float(request.form.get("phosphorus"))
            potassium = parse_optional_float(request.form.get("potassium"))
            expected_rain = parse_optional_float(request.form.get("expected_rainfall_mm"))
        except ValueError:
            flash("Numeric soil, land size, or rainfall fields must contain valid numbers.", "danger")
            return redirect(url_for("main.recommend")), 400

        use_district_rf = request.form.get("use_district_rainfall") != "off"

        farm_inputs = {
            "state": "Karnataka",
            "district": district,
            "taluk": taluk,
            "season": season,
            "soil_type": soil_type,
            "soil_ph": soil_ph,
            "nitrogen": nitrogen,
            "phosphorus": phosphorus,
            "potassium": potassium,
            "water_availability": water_availability,
            "land_size": land_size,
            "land_unit": land_unit,
            "expected_rainfall_mm": expected_rain,
            "use_district_rainfall_baseline": use_district_rf,
            "notes": (request.form.get("notes") or "").strip() or None,
        }

        out = run_crop_recommendation(
            user_id=g.user.id,
            farm_inputs=farm_inputs,
            farm_id=linked_farm.id if linked_farm else None,
            stale_days=current_app.config["DATA_STALE_DAYS"],
            save_history=True,
        )
        rec = out["recommendation"]
        try:
            notify_user_on_event(
                g.user,
                "crop_recommendation",
                details=f"Top crop: {rec.top_crop_name} ({rec.district})",
                event_uid=f"rec_{rec.id}",
            )
        except Exception:
            current_app.logger.exception("Non-blocking notification trigger failed for rec %s", rec.id)
        return redirect(url_for("main.recommendation_results", rec_id=rec.id))

    return render_template(
        "recommend_form.html",
        farms=user_farms,
        selected_farm=selected_farm,
        districts_map=cfg.get("districts", {}),
        soil_types=cfg.get("soil_types", []),
        seasons=cfg.get("seasons", []),
        water_levels=cfg.get("water_levels", []),
        land_units=cfg.get("land_units", []),
        weights=get_active_weights(),
    )


@main_bp.route("/recommendations")
@login_required
def recommendations_index():
    latest = (
        Recommendation.query.filter_by(user_id=g.user.id)
        .order_by(Recommendation.created_at.desc())
        .first()
    )
    if latest:
        return redirect(url_for("main.recommendation_results", rec_id=latest.id))
    flash("Create your first crop plan to see recommendations.", "info")
    return redirect(url_for("main.recommend"))


@main_bp.route("/recommendations/<int:rec_id>")
@login_required
def recommendation_results(rec_id: int):
    rec = Recommendation.query.get_or_404(rec_id)
    if rec.user_id != g.user.id and not g.user.is_admin:
        abort(403)

    details = rec.details
    top_five = details[:5]
    missing_fields = json.loads(rec.missing_fields_json or "[]")
    weights = json.loads(rec.weights_snapshot_json or "{}")
    sources = DataSource.query.all()

    stale_warnings = []
    for d in top_five:
        st = check_dataset_staleness(d.crop.last_updated, current_app.config["DATA_STALE_DAYS"])
        if st["is_stale"] and st["warning"]:
            stale_warnings.append(f"{d.crop.crop_name}: {st['warning']}")

    acres = convert_to_acres(rec.land_size, rec.land_unit)
    parsed_details = []
    for d in top_five:
        cost_per_acre = d.crop.estimated_cost_per_acre_inr
        est_total_expense = round(cost_per_acre * acres, 0) if (cost_per_acre and acres) else None
        market_snap = get_crop_market_snapshot(d.crop.crop_name, rec.district)
        parsed_details.append(
            {
                "detail": d,
                "reasons": json.loads(d.reasons_json or "[]"),
                "limitations": json.loads(d.limitations_json or "[]"),
                "cost_per_acre": cost_per_acre,
                "est_total_expense": est_total_expense,
                "market_snapshot": market_snap,
            }
        )

    return render_template(
        "recommendations.html",
        rec=rec,
        acres=acres,
        top_five=parsed_details,
        all_details=details,
        missing_fields=missing_fields,
        weights=weights,
        sources=sources,
        stale_warnings=stale_warnings,
    )


# =========================================================
# 8 & 9. CROP COMPARISON & CROP DETAILS
# =========================================================

@main_bp.route("/compare")
def compare():
    all_crops = Crop.query.order_by(Crop.crop_name.asc()).all()
    raw_ids = request.args.get("crops", "")
    rec_id = request.args.get("rec_id", type=int)

    selected_ids = []
    if raw_ids:
        for part in raw_ids.split(","):
            part = part.strip()
            if part.isdigit():
                selected_ids.append(int(part))
    else:
        for c_id in request.args.getlist("crop_id", type=int):
            if c_id not in selected_ids:
                selected_ids.append(c_id)

    selected_ids = selected_ids[:3]
    if not selected_ids and all_crops:
        selected_ids = [c.id for c in all_crops[:3]]

    selected_crops = Crop.query.filter(Crop.id.in_(selected_ids)).all() if selected_ids else []

    # Attach latest user recommendation scores if available (or matching rec_id)
    rec_scores = {}
    rec_obj = None
    if getattr(g, "user", None):
        if rec_id:
            candidate = Recommendation.query.get(rec_id)
            if candidate and (candidate.user_id == g.user.id or g.user.is_admin):
                rec_obj = candidate
        if not rec_obj:
            rec_obj = (
                Recommendation.query.filter_by(user_id=g.user.id)
                .order_by(Recommendation.created_at.desc())
                .first()
            )
        if rec_obj:
            for d in rec_obj.details:
                rec_scores[d.crop_id] = d

    return render_template(
        "comparison.html",
        all_crops=all_crops,
        selected_crops=selected_crops,
        selected_ids=selected_ids,
        rec_scores=rec_scores,
        rec_obj=rec_obj,
    )


@main_bp.route("/crops")
def crops_catalog():
    search = (request.args.get("q") or "").strip()
    category = (request.args.get("category") or "").strip()
    query = Crop.query
    if search:
        query = query.filter(
            Crop.crop_name.ilike(f"%{search}%") | Crop.scientific_name.ilike(f"%{search}%")
        )
    if category:
        query = query.filter_by(category=category)
    crops = query.order_by(Crop.crop_name.asc()).all()
    categories = [r[0] for r in db.session.query(Crop.category).distinct().all()]
    return render_template(
        "crops_catalog.html",
        crops=crops,
        categories=categories,
        search=search,
        selected_category=category,
    )


@main_bp.route("/crops/<int:crop_id>")
def crop_details(crop_id: int):
    crop = Crop.query.get_or_404(crop_id)
    market_rows = (
        MarketPrice.query.filter_by(crop_name=crop.crop_name)
        .order_by(MarketPrice.recorded_date.desc())
        .limit(6)
        .all()
    )
    staleness = check_dataset_staleness(crop.last_updated, current_app.config["DATA_STALE_DAYS"])
    return render_template(
        "crop_details.html",
        crop=crop,
        market_rows=market_rows,
        staleness=staleness,
    )


# =========================================================
# 10. WEATHER & RAINFALL MODULE
# =========================================================

def _build_weather_payload(selected_district: str, selected_year: Optional[int] = None) -> dict:
    """Build complete historical (2021-2025) & current live year (2026+) weather & rainfall context."""
    current_year = date.today().year
    available_years = list(range(current_year, 2020, -1))
    if selected_year not in available_years:
        selected_year = current_year

    is_current_year = selected_year == current_year

    all_district_rows = (
        RainfallData.query.filter_by(district=selected_district)
        .order_by(RainfallData.year.desc(), RainfallData.month.asc())
        .all()
    )
    # Build IMD normal lookup per month from existing DB records for this district
    normal_by_month: dict[int, float] = {}
    for r in all_district_rows:
        if 1 <= r.month <= 12 and r.normal_rainfall_mm is not None and r.month not in normal_by_month:
            normal_by_month[r.month] = float(r.normal_rainfall_mm)

    year_rows_db = [r for r in all_district_rows if r.year == selected_year]
    archive_data = None

    # For current live year -> always try live YTD observations from Open-Meteo Archive
    # For historical years (e.g. 2021-2025) -> use DB first, otherwise fetch & cache from Open-Meteo Archive
    if is_current_year or not year_rows_db:
        archive_data = fetch_historical_year_rainfall(
            selected_district,
            selected_year,
            current_app.config["DATASETS_FOLDER"],
            allow_network=_allow_live_network(),
        )
        if not is_current_year and archive_data.get("available") and archive_data.get("months"):
            try:
                for m_item in archive_data["months"]:
                    m_num = int(m_item["month"])
                    exists = RainfallData.query.filter_by(
                        district=selected_district,
                        year=selected_year,
                        month=m_num,
                    ).first()
                    if not exists:
                        db.session.add(
                            RainfallData(
                                district=selected_district,
                                year=selected_year,
                                month=m_num,
                                season=m_item["season"],
                                rainfall_mm=m_item.get("rainfall_mm"),
                                normal_rainfall_mm=normal_by_month.get(m_num),
                                rainy_days=m_item.get("rainy_days"),
                                avg_temp_c=m_item.get("avg_temp_c"),
                                data_source=archive_data["source"],
                                last_updated=date.today(),
                            )
                        )
                db.session.commit()
                year_rows_db = (
                    RainfallData.query.filter_by(district=selected_district, year=selected_year)
                    .order_by(RainfallData.month.asc())
                    .all()
                )
            except Exception:
                current_app.logger.exception("Failed to cache historical rainfall archive to DB")
                db.session.rollback()

    monthly_labels = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    monthly_actual: list[Optional[float]] = [None] * 12
    monthly_normal: list[Optional[float]] = [normal_by_month.get(m) for m in range(1, 13)]
    seasonal_totals = {"Kharif": 0.0, "Rabi": 0.0, "Summer": 0.0}
    observation_rows: list[dict] = []

    if is_current_year and archive_data and archive_data.get("available"):
        for m_item in archive_data["months"]:
            m_num = int(m_item["month"])
            norm_val = normal_by_month.get(m_num)
            if 1 <= m_num <= 12:
                monthly_actual[m_num - 1] = m_item.get("rainfall_mm")
                if norm_val is not None:
                    monthly_normal[m_num - 1] = norm_val
            if m_item.get("rainfall_mm") is not None and m_item["season"] in seasonal_totals:
                seasonal_totals[m_item["season"]] += float(m_item["rainfall_mm"])
            observation_rows.append({
                "month": m_num,
                "season": m_item["season"],
                "rainfall_mm": m_item.get("rainfall_mm"),
                "normal_rainfall_mm": norm_val,
                "rainy_days": m_item.get("rainy_days"),
                "avg_temp_c": m_item.get("avg_temp_c"),
                "data_source": archive_data["source"],
                "last_updated": archive_data.get("latest_observation_date") or date.today().isoformat(),
            })
    elif year_rows_db:
        for r in year_rows_db:
            if 1 <= r.month <= 12:
                monthly_actual[r.month - 1] = r.rainfall_mm
                if r.normal_rainfall_mm is not None:
                    monthly_normal[r.month - 1] = r.normal_rainfall_mm
            if r.rainfall_mm is not None and r.season in seasonal_totals:
                seasonal_totals[r.season] += float(r.rainfall_mm)
            observation_rows.append({
                "month": r.month,
                "season": r.season,
                "rainfall_mm": r.rainfall_mm,
                "normal_rainfall_mm": r.normal_rainfall_mm,
                "rainy_days": r.rainy_days,
                "avg_temp_c": r.avg_temp_c,
                "data_source": r.data_source,
                "last_updated": r.last_updated.isoformat() if r.last_updated else None,
            })
    elif archive_data and archive_data.get("available"):
        for m_item in archive_data["months"]:
            m_num = int(m_item["month"])
            norm_val = normal_by_month.get(m_num)
            if 1 <= m_num <= 12:
                monthly_actual[m_num - 1] = m_item.get("rainfall_mm")
            if m_item.get("rainfall_mm") is not None and m_item["season"] in seasonal_totals:
                seasonal_totals[m_item["season"]] += float(m_item["rainfall_mm"])
            observation_rows.append({
                "month": m_num,
                "season": m_item["season"],
                "rainfall_mm": m_item.get("rainfall_mm"),
                "normal_rainfall_mm": norm_val,
                "rainy_days": m_item.get("rainy_days"),
                "avg_temp_c": m_item.get("avg_temp_c"),
                "data_source": archive_data["source"],
                "last_updated": archive_data.get("latest_observation_date") or date.today().isoformat(),
            })

    year_stats = None
    if observation_rows:
        rain_vals = [float(r["rainfall_mm"]) for r in observation_rows if r.get("rainfall_mm") is not None]
        norm_vals = [float(r["normal_rainfall_mm"]) for r in observation_rows if r.get("normal_rainfall_mm") is not None]
        rd_vals = [int(r["rainy_days"]) for r in observation_rows if r.get("rainy_days") is not None]
        temp_vals = [float(r["avg_temp_c"]) for r in observation_rows if r.get("avg_temp_c") is not None]
        total_rain = round(sum(rain_vals), 1) if rain_vals else None
        total_norm = round(sum(norm_vals), 1) if norm_vals else None
        departure_pct = (
            round(((total_rain - total_norm) / total_norm) * 100.0, 1)
            if total_rain is not None and total_norm and total_norm > 0
            else None
        )
        year_stats = {
            "year": selected_year,
            "is_ytd": is_current_year,
            "total_rainfall_mm": total_rain,
            "total_normal_mm": total_norm,
            "departure_pct": departure_pct,
            "total_rainy_days": sum(rd_vals) if rd_vals else None,
            "avg_temp_c": round(sum(temp_vals) / len(temp_vals), 1) if temp_vals else None,
            "months_recorded": len(observation_rows),
            "latest_observation_date": (
                archive_data.get("latest_observation_date")
                if archive_data and archive_data.get("available")
                else observation_rows[-1].get("last_updated")
            ),
            "data_source": observation_rows[0]["data_source"],
        }

    rf_summary = get_district_rainfall_summary(selected_district)
    live_weather = get_live_district_weather(
        selected_district,
        current_app.config["DATASETS_FOLDER"],
        openweather_api_key=current_app.config.get("OPENWEATHER_API_KEY", ""),
        allow_network=_allow_live_network(),
    )

    weather_alerts: list[dict[str, str]] = []
    farming_tips: list[str] = []
    if live_weather.get("available"):
        fc = live_weather.get("forecast_7d") or []
        max_rain = max((float(d.get("rain_mm") or 0.0) for d in fc), default=0.0)
        total_7d_rain = round(sum(float(d.get("rain_mm") or 0.0) for d in fc), 1)
        max_temp = max((float(d.get("temp_max_c") or 0.0) for d in fc), default=0.0)
        if max_rain >= 64.5:
            weather_alerts.append({
                "level": "danger",
                "title": f"Heavy Rainfall Alert (Peak {max_rain} mm/day forecast)",
                "message": "Clear field drainage trenches immediately, pause fertilizer top-dressing, and postpone harvest operations.",
            })
        elif max_rain >= 25.0 or total_7d_rain >= 50.0:
            weather_alerts.append({
                "level": "warning",
                "title": f"Active Rain Window ({total_7d_rain} mm expected over 7 days)",
                "message": "Skip scheduled irrigation and schedule pesticide/fungicide spraying only during dry windows.",
            })
        if max_temp >= 37.5:
            weather_alerts.append({
                "level": "warning",
                "title": f"High Temperature Advisory (Up to {max_temp} °C forecast)",
                "message": "Irrigate during early morning/evening, maintain basin mulch, and watch seedlings for moisture stress.",
            })
        if not weather_alerts:
            weather_alerts.append({
                "level": "success",
                "title": "Favorable Field Weather Window",
                "message": "No extreme 7-day heavy rain or heatwave threshold crossed; continue routine scouting and moisture checks.",
            })

        if total_7d_rain >= 15.0:
            farming_tips.append("Check bunds & drains in low-lying Paddy/Arecanut plots ahead of forecasted showers.")
        else:
            farming_tips.append("Dry spell forecast ahead; schedule morning irrigation and mulching for shallow-rooted crops.")
        if float(live_weather.get("humidity_pct") or 0) >= 82:
            farming_tips.append("High relative humidity increases fungal blight/rust risk — inspect leaf undersides for early spots.")
        if float(live_weather.get("wind_speed_kmh") or 0) >= 20:
            farming_tips.append("Moderate-strong winds noted; avoid boom/foliar spraying during windy afternoon hours and check Banana propping.")
    else:
        farming_tips.append("Connect to live forecast or inspect seasonal IMD rainfall normals below before scheduling sowing.")

    return {
        "current_year": current_year,
        "years": available_years,
        "selected_year": selected_year,
        "is_current_year": is_current_year,
        "rows": observation_rows,
        "monthly_labels": monthly_labels,
        "monthly_actual": monthly_actual,
        "monthly_normal": monthly_normal,
        "seasonal_totals": seasonal_totals,
        "year_stats": year_stats,
        "archive_error": archive_data.get("error") if (archive_data and not archive_data.get("available")) else None,
        "rf_summary": rf_summary,
        "live_weather": live_weather,
        "weather_alerts": weather_alerts,
        "farming_tips": farming_tips,
    }


@main_bp.route("/historical-data")
def historical_data():
    cfg = load_app_config_json()
    k_districts = [d["name"] for d in load_karnataka_districts()]
    districts = sorted(
        set(list(cfg.get("districts", {}).keys()) + k_districts + [r[0] for r in db.session.query(RainfallData.district).distinct().all()])
    )
    selected_district = (request.args.get("district") or "Dakshina Kannada").strip()
    if selected_district not in districts and districts:
        selected_district = "Dakshina Kannada" if "Dakshina Kannada" in districts else districts[0]

    current_year = date.today().year
    historical_years = [2022, 2023, 2024, 2025, 2026]
    if current_year not in historical_years:
        historical_years.append(current_year)
    historical_years = sorted(set(historical_years), reverse=True)

    raw_year = (request.args.get("year") or "live").strip().lower()
    is_live_mode = raw_year == "live"
    selected_year = current_year if is_live_mode else (int(raw_year) if raw_year.isdigit() else current_year)
    compare_year = request.args.get("compare_year", type=int) or (selected_year - 1 if selected_year > 2022 else 2024)

    primary_ctx = _build_weather_payload(selected_district, selected_year)
    compare_ctx = _build_weather_payload(selected_district, compare_year)

    # Market price history for district (fallback to overall if district has no mandi rows)
    mkt_rows = (
        MarketPrice.query.filter_by(district=selected_district)
        .order_by(MarketPrice.recorded_date.asc())
        .all()
    )
    mkt_scope = selected_district
    if not mkt_rows:
        mkt_rows = MarketPrice.query.order_by(MarketPrice.recorded_date.asc()).limit(30).all()
        mkt_scope = "Karnataka Reference APMCs"

    # Crop yield/cost baseline from Crop library for district
    district_crops = [
        c for c in Crop.query.order_by(Crop.crop_name.asc()).all()
        if selected_district.lower() in (c.suitable_districts or "").lower()
    ]

    return render_template(
        "historical_data.html",
        districts=districts,
        selected_district=selected_district,
        historical_years=historical_years,
        current_year=current_year,
        is_live_mode=is_live_mode,
        selected_year=selected_year,
        compare_year=compare_year,
        primary_ctx=primary_ctx,
        compare_ctx=compare_ctx,
        mkt_rows=mkt_rows,
        mkt_scope=mkt_scope,
        district_crops=district_crops,
    )


@main_bp.route("/api/historical-data")
def api_historical_data():
    try:
        district = (request.args.get("district") or "Dakshina Kannada").strip()
        raw_year = (request.args.get("year") or "live").strip().lower()
        current_year = date.today().year
        is_live_mode = raw_year == "live"
        selected_year = current_year if is_live_mode else (int(raw_year) if raw_year.isdigit() else current_year)
        compare_year = request.args.get("compare_year", type=int) or 2024

        primary_ctx = _build_weather_payload(district, selected_year)
        compare_ctx = _build_weather_payload(district, compare_year)
        return jsonify({
            "district": district,
            "current_year": current_year,
            "is_live_mode": is_live_mode,
            "selected_year": selected_year,
            "compare_year": compare_year,
            "primary_stats": primary_ctx["year_stats"],
            "compare_stats": compare_ctx["year_stats"],
            "monthly_labels": primary_ctx["monthly_labels"],
            "primary_monthly_actual": primary_ctx["monthly_actual"],
            "compare_monthly_actual": compare_ctx["monthly_actual"],
            "is_incomplete_year": selected_year == current_year,
        })
    except Exception as exc:
        current_app.logger.exception("Failed to load historical data")
        db.session.rollback()
        return jsonify({"error": f"Failed to load historical data: {exc}"}), 500


@main_bp.route("/weather")
def weather():
    cfg = load_app_config_json()
    k_districts = [d["name"] for d in load_karnataka_districts()]
    districts = sorted(
        set(list(cfg.get("districts", {}).keys()) + k_districts + [r[0] for r in db.session.query(RainfallData.district).distinct().all()])
    )
    selected_district = (request.args.get("district") or "Dakshina Kannada").strip()
    if selected_district not in districts and districts:
        selected_district = "Dakshina Kannada" if "Dakshina Kannada" in districts else districts[0]

    selected_year = request.args.get("year", type=int)
    ctx = _build_weather_payload(selected_district, selected_year)

    return render_template(
        "weather.html",
        districts=districts,
        selected_district=selected_district,
        current_year=ctx["current_year"],
        years=ctx["years"],
        selected_year=ctx["selected_year"],
        is_current_year=ctx["is_current_year"],
        rows=ctx["rows"],
        monthly_labels=ctx["monthly_labels"],
        monthly_actual=ctx["monthly_actual"],
        monthly_normal=ctx["monthly_normal"],
        seasonal_totals=ctx["seasonal_totals"],
        year_stats=ctx["year_stats"],
        archive_error=ctx["archive_error"],
        rf_summary=ctx["rf_summary"],
        live_weather=ctx["live_weather"],
        weather_alerts=ctx["weather_alerts"],
        farming_tips=ctx["farming_tips"],
        live_api_configured=bool(ctx["live_weather"].get("available")),
    )


# =========================================================
# 11. MARKET PRICE ANALYSIS MODULE
# =========================================================

def _build_market_analysis(
    selected_crop: str = "",
    selected_market: str = "",
    selected_district: str = "",
    selected_state: str = "Karnataka",
    search_q: str = "",
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    sort_by: str = "date_asc",
    force_refresh: bool = False,
    live_limit: int = 30,
) -> dict:
    """Fetch live AGMARKNET prices (if configured), sync to DB, and compute historical/comparison analytics."""
    live_market = fetch_live_agmarknet_prices(
        current_app.config.get("DATA_GOV_IN_API_KEY", ""),
        crop_filter=selected_crop or search_q,
        market_filter=selected_market,
        district_filter=selected_district,
        state_filter=selected_state,
        limit=live_limit,
        allow_network=_allow_live_network(),
        force_refresh=force_refresh,
    )

    if live_market.get("available") and live_market.get("records"):
        try:
            sync_live_market_prices_to_db(live_market["records"])
        except Exception:
            current_app.logger.exception("Failed to sync live market records to database")
            db.session.rollback()

    query = MarketPrice.query
    if selected_crop:
        query = query.filter(MarketPrice.crop_name == selected_crop)
    if selected_market:
        query = query.filter(MarketPrice.market_name == selected_market)
    if selected_district:
        query = query.filter(MarketPrice.district == selected_district)
    if selected_state and selected_state.lower() != "all":
        query = query.filter(MarketPrice.state == selected_state)
    if search_q:
        like_pat = f"%{search_q}%"
        query = query.filter(
            db.or_(
                MarketPrice.crop_name.ilike(like_pat),
                MarketPrice.market_name.ilike(like_pat),
                MarketPrice.district.ilike(like_pat),
                MarketPrice.variety.ilike(like_pat),
            )
        )
    if date_from:
        query = query.filter(MarketPrice.recorded_date >= date_from)
    if date_to:
        query = query.filter(MarketPrice.recorded_date <= date_to)

    sort_map = {
        "date_asc": MarketPrice.recorded_date.asc(),
        "date_desc": MarketPrice.recorded_date.desc(),
        "modal_desc": MarketPrice.modal_price_inr_qtl.desc(),
        "modal_asc": MarketPrice.modal_price_inr_qtl.asc(),
        "crop_asc": MarketPrice.crop_name.asc(),
    }
    order_clause = sort_map.get(sort_by, MarketPrice.recorded_date.asc())
    records = query.order_by(order_clause, MarketPrice.recorded_date.asc()).all()

    # Cross-APMC comparison rows for selected crop/district (or overall top markets)
    cmp_query = MarketPrice.query
    if selected_crop:
        cmp_query = cmp_query.filter_by(crop_name=selected_crop)
    if selected_district:
        cmp_query = cmp_query.filter_by(district=selected_district)
    if date_from:
        cmp_query = cmp_query.filter(MarketPrice.recorded_date >= date_from)
    if date_to:
        cmp_query = cmp_query.filter(MarketPrice.recorded_date <= date_to)
    cmp_rows = cmp_query.order_by(MarketPrice.recorded_date.desc()).all()
    apmc_map: dict[str, dict] = {}
    for m in cmp_rows:
        key = f"{m.market_name} ({m.district})|{m.crop_name}"
        if key not in apmc_map:
            apmc_map[key] = {
                "crop_name": m.crop_name,
                "market_name": m.market_name,
                "district": m.district,
                "state": getattr(m, "state", "Karnataka"),
                "latest_modal": m.modal_price_inr_qtl,
                "min_price": m.min_price_inr_qtl,
                "max_price": m.max_price_inr_qtl,
                "unit": m.unit,
                "latest_date": m.recorded_date,
                "source": m.data_source,
                "is_live": bool(getattr(m, "is_live", False)),
            }
    apmc_comparison = list(apmc_map.values())[:12]

    # Crop-wise price trends across available records
    trend_source_rows = records if records else MarketPrice.query.order_by(MarketPrice.recorded_date.asc()).all()
    by_crop: dict[str, list[MarketPrice]] = {}
    for r in trend_source_rows:
        by_crop.setdefault(r.crop_name, []).append(r)

    crop_trends: list[dict] = []
    for c_name, c_rows in sorted(by_crop.items()):
        c_modals = [float(x.modal_price_inr_qtl) for x in c_rows if x.modal_price_inr_qtl is not None]
        if not c_modals:
            continue
        pct = ((c_modals[-1] - c_modals[0]) / max(c_modals[0], 1.0)) * 100.0 if len(c_modals) >= 2 else 0.0
        direction = "Upward" if pct > 3.0 else ("Downward" if pct < -3.0 else "Stable")
        crop_trends.append({
            "crop_name": c_name,
            "latest_modal": c_modals[-1],
            "min_price": min(float(x.min_price_inr_qtl) for x in c_rows if x.min_price_inr_qtl is not None) if any(x.min_price_inr_qtl is not None for x in c_rows) else None,
            "max_price": max(float(x.max_price_inr_qtl) for x in c_rows if x.max_price_inr_qtl is not None) if any(x.max_price_inr_qtl is not None for x in c_rows) else None,
            "pct_change": round(pct, 1),
            "direction": direction,
            "latest_date": c_rows[-1].recorded_date,
            "records_count": len(c_rows),
            "source": c_rows[-1].data_source,
            "is_live": any(bool(getattr(x, "is_live", False)) for x in c_rows),
        })

    stats = None
    if records:
        modals = [float(r.modal_price_inr_qtl) for r in records if r.modal_price_inr_qtl is not None]
        mins = [float(r.min_price_inr_qtl) for r in records if r.min_price_inr_qtl is not None]
        maxs = [float(r.max_price_inr_qtl) for r in records if r.max_price_inr_qtl is not None]
        cv = compute_coefficient_of_variation(modals)
        trend = "Stable"
        if len(modals) >= 2:
            pct_change = ((modals[-1] - modals[0]) / max(modals[0], 1.0)) * 100.0
            if pct_change > 3.0:
                trend = f"Upward (+{pct_change:.1f}%)"
            elif pct_change < -3.0:
                trend = f"Downward ({pct_change:.1f}%)"
            else:
                trend = f"Stable ({pct_change:+.1f}%)"
        has_live = any(bool(getattr(r, "is_live", False)) for r in records)
        latest_rec_date = records[-1].recorded_date
        if has_live:
            from datetime import timedelta as _td
            status_label = "LIVE DATA" if latest_rec_date >= (date.today() - _td(days=1)) else "DELAYED"
        else:
            status_label = "SAMPLE DATA"
        stats = {
            "min_price": min(mins) if mins else None,
            "max_price": max(maxs) if maxs else None,
            "latest_modal": modals[-1] if modals else None,
            "avg_modal": round(sum(modals) / len(modals), 1) if modals else None,
            "cv": cv,
            "trend": trend,
            "latest_date": latest_rec_date,
            "unit": records[-1].unit,
            "source": records[-1].data_source,
            "is_live": has_live,
            "status_label": status_label,
            "record_count": len(records),
        }

    alternative_markets: list[dict] = []
    alternative_crops: list[dict] = []
    if not records:
        if selected_crop:
            alt_m_rows = (
                MarketPrice.query.filter_by(crop_name=selected_crop)
                .order_by(MarketPrice.recorded_date.desc())
                .all()
            )
            seen_m: set[tuple[str, str]] = set()
            for am in alt_m_rows:
                k = (am.market_name, am.district)
                if k not in seen_m:
                    seen_m.add(k)
                    alternative_markets.append({
                        "crop_name": am.crop_name,
                        "market_name": am.market_name,
                        "district": am.district,
                        "latest_modal": am.modal_price_inr_qtl,
                        "latest_date": am.recorded_date,
                    })
        if selected_market or selected_district:
            alt_c_q = MarketPrice.query
            if selected_market:
                alt_c_q = alt_c_q.filter_by(market_name=selected_market)
            elif selected_district:
                alt_c_q = alt_c_q.filter_by(district=selected_district)
            seen_c: set[str] = set()
            for ac in alt_c_q.order_by(MarketPrice.recorded_date.desc()).all():
                if ac.crop_name not in seen_c:
                    seen_c.add(ac.crop_name)
                    alternative_crops.append({
                        "crop_name": ac.crop_name,
                        "market_name": ac.market_name,
                        "district": ac.district,
                        "latest_modal": ac.modal_price_inr_qtl,
                        "latest_date": ac.recorded_date,
                    })

    latest_row = MarketPrice.query.order_by(MarketPrice.recorded_date.desc()).first()
    return {
        "live_market": live_market,
        "records": records,
        "apmc_comparison": apmc_comparison,
        "crop_trends": crop_trends,
        "stats": stats,
        "alternative_markets": alternative_markets,
        "alternative_crops": alternative_crops,
        "latest_available_date": latest_row.recorded_date if latest_row else None,
    }


@main_bp.route("/market")
def market():
    all_crops = sorted(
        {c.crop_name for c in Crop.query.all()}
        | {r[0] for r in db.session.query(MarketPrice.crop_name).distinct().all()}
    )
    all_markets = sorted(
        {r[0] for r in db.session.query(MarketPrice.market_name).distinct().all()}
    )
    all_districts = sorted(
        {r[0] for r in db.session.query(MarketPrice.district).distinct().all()}
    )
    crops_with_data = sorted(
        {r[0] for r in db.session.query(MarketPrice.crop_name).distinct().all()}
    )

    selected_crop = (request.args.get("crop") or "").strip()
    selected_market = (request.args.get("market") or "").strip()
    selected_district = (request.args.get("district") or "").strip()
    selected_state = (request.args.get("state") or "Karnataka").strip() or "Karnataka"
    search_q = (request.args.get("q") or "").strip()
    date_from = parse_optional_date(request.args.get("date_from"))
    date_to = parse_optional_date(request.args.get("date_to"))
    sort_by = (request.args.get("sort") or "date_asc").strip()
    force_refresh = request.args.get("refresh") in ("1", "true", "yes")

    analysis = _build_market_analysis(
        selected_crop=selected_crop,
        selected_market=selected_market,
        selected_district=selected_district,
        selected_state=selected_state,
        search_q=search_q,
        date_from=date_from,
        date_to=date_to,
        sort_by=sort_by,
        force_refresh=force_refresh,
    )

    return render_template(
        "market.html",
        crops=all_crops,
        crops_with_data=crops_with_data,
        markets=all_markets,
        districts=all_districts,
        selected_crop=selected_crop,
        selected_market=selected_market,
        selected_district=selected_district,
        selected_state=selected_state,
        search_q=search_q,
        sort_by=sort_by,
        date_from=date_from.isoformat() if date_from else "",
        date_to=date_to.isoformat() if date_to else "",
        records=analysis["records"],
        apmc_comparison=analysis["apmc_comparison"],
        crop_trends=analysis["crop_trends"],
        live_market=analysis["live_market"],
        stats=analysis["stats"],
        alternative_markets=analysis["alternative_markets"],
        alternative_crops=analysis["alternative_crops"],
        latest_available_date=analysis["latest_available_date"],
        live_api_configured=bool(current_app.config.get("DATA_GOV_IN_API_KEY")),
    )


@main_bp.route("/market/export.csv")
def market_export_csv():
    """Export filtered APMC market price records to CSV."""
    import csv
    import io

    selected_crop = (request.args.get("crop") or "").strip()
    selected_market = (request.args.get("market") or "").strip()
    selected_district = (request.args.get("district") or "").strip()
    selected_state = (request.args.get("state") or "Karnataka").strip() or "Karnataka"
    search_q = (request.args.get("q") or "").strip()
    date_from = parse_optional_date(request.args.get("date_from"))
    date_to = parse_optional_date(request.args.get("date_to"))

    analysis = _build_market_analysis(
        selected_crop=selected_crop,
        selected_market=selected_market,
        selected_district=selected_district,
        selected_state=selected_state,
        search_q=search_q,
        date_from=date_from,
        date_to=date_to,
    )

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "State", "District", "Market", "Commodity", "Variety", "Grade",
        "Arrival_Date", "Min_Price", "Max_Price", "Modal_Price",
        "Unit", "Data_Source", "Status",
    ])
    for r in analysis["records"]:
        writer.writerow([
            getattr(r, "state", "Karnataka"),
            r.district,
            r.market_name,
            r.crop_name,
            getattr(r, "variety", "") or "",
            getattr(r, "grade", "") or "",
            r.recorded_date.isoformat(),
            r.min_price_inr_qtl if r.min_price_inr_qtl is not None else "",
            r.max_price_inr_qtl if r.max_price_inr_qtl is not None else "",
            r.modal_price_inr_qtl if r.modal_price_inr_qtl is not None else "",
            r.unit,
            r.data_source,
            "LIVE" if getattr(r, "is_live", False) else "SAMPLE",
        ])

    return Response(
        buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=karnataka_market_prices.csv"},
    )


# =========================================================
# 12 & 13. RECOMMENDATION HISTORY & PDF REPORTS
# =========================================================

@main_bp.route("/history")
@login_required
def history():
    page = request.args.get("page", 1, type=int)
    pagination = (
        Recommendation.query.filter_by(user_id=g.user.id)
        .order_by(Recommendation.created_at.desc())
        .paginate(page=page, per_page=current_app.config["ITEMS_PER_PAGE"], error_out=False)
    )
    return render_template("history.html", pagination=pagination)


@main_bp.route("/reports")
@login_required
def reports():
    recs = (
        Recommendation.query.filter_by(user_id=g.user.id)
        .order_by(Recommendation.created_at.desc())
        .all()
    )
    return render_template("reports.html", recommendations=recs)


@main_bp.route("/reports/<int:rec_id>/pdf")
@login_required
def download_report_pdf(rec_id: int):
    rec = Recommendation.query.get_or_404(rec_id)
    if rec.user_id != g.user.id and not g.user.is_admin:
        abort(403)

    farmer = User.query.get(rec.user_id)
    farm = Farm.query.get(rec.farm_id) if rec.farm_id else None
    sources = DataSource.query.all()
    pdf_bytes = build_recommendation_pdf(rec, farmer, farm, sources)

    filename = f"crop_recommendation_report_{rec.id}.pdf"
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


# =========================================================
# 14, 15 & 16. ADMIN DASHBOARD, CROPS & DATA MANAGEMENT
# =========================================================

@main_bp.route("/admin")
@admin_required
def admin_dashboard():
    total_farmers = User.query.filter_by(role="farmer").count()
    total_farms = Farm.query.count()
    total_crops = Crop.query.count()
    total_recs = Recommendation.query.count()

    # Missing data statistics across saved farms
    farms = Farm.query.all()
    missing_stats = {
        "missing_soil_type": sum(1 for f in farms if not f.soil_type),
        "missing_ph": sum(1 for f in farms if f.soil_ph is None),
        "missing_npk": sum(
            1 for f in farms if f.nitrogen is None or f.phosphorus is None or f.potassium is None
        ),
        "missing_irrigation": sum(1 for f in farms if not f.irrigation_availability),
        "provisional_recs": Recommendation.query.filter_by(is_provisional=True).count(),
    }

    weights = get_active_weights()
    sources = DataSource.query.all()
    recent_uploads = DatasetUpload.query.order_by(DatasetUpload.uploaded_at.desc()).limit(6).all()
    recent_recs = Recommendation.query.order_by(Recommendation.created_at.desc()).limit(6).all()

    return render_template(
        "admin.html",
        total_farmers=total_farmers,
        total_farms=total_farms,
        total_crops=total_crops,
        total_recs=total_recs,
        missing_stats=missing_stats,
        weights=weights,
        sources=sources,
        recent_uploads=recent_uploads,
        recent_recs=recent_recs,
    )


@main_bp.route("/admin/weights", methods=["POST"])
@admin_required
def admin_update_weights():
    try:
        soil_w = float(request.form.get("soil_weight", 0.30))
        season_w = float(request.form.get("season_weight", 0.25))
        water_w = float(request.form.get("water_weight", 0.25))
        risk_w = float(request.form.get("risk_weight", 0.20))
    except (ValueError, TypeError):
        flash("Weights must be valid numbers.", "danger")
        return redirect(url_for("main.admin_dashboard")), 400

    if any(w < 0 for w in (soil_w, season_w, water_w, risk_w)):
        flash("Weights cannot be negative.", "danger")
        return redirect(url_for("main.admin_dashboard")), 400

    total = soil_w + season_w + water_w + risk_w
    if abs(total - 1.0) > 0.01 and abs(total - 100.0) > 1.0:
        flash("Scoring weights must sum to 1.0 (or 100%).", "danger")
        return redirect(url_for("main.admin_dashboard")), 400

    if total > 1.5:  # Entered as percentages (e.g. 30, 25, 25, 20)
        soil_w /= 100.0
        season_w /= 100.0
        water_w /= 100.0
        risk_w /= 100.0

    db.session.add(
        ScoringWeight(
            soil_weight=round(soil_w, 4),
            season_weight=round(season_w, 4),
            water_weight=round(water_w, 4),
            risk_weight=round(risk_w, 4),
            updated_by_id=g.user.id,
        )
    )
    db.session.commit()
    flash("Crop scoring weights updated successfully.", "success")
    return redirect(url_for("main.admin_dashboard"))


@main_bp.route("/admin/crops", methods=["GET", "POST"])
@admin_required
def admin_crops():
    if request.method == "POST":
        crop_code = (request.form.get("crop_code") or "").strip()
        crop_name = (request.form.get("crop_name") or "").strip()
        scientific_name = (request.form.get("scientific_name") or "").strip()
        category = (request.form.get("category") or "").strip()
        suitable_soil_types = (request.form.get("suitable_soil_types") or "").strip()
        suitable_seasons = (request.form.get("suitable_seasons") or "").strip()
        suitable_districts = (request.form.get("suitable_districts") or "").strip()
        water_requirement = (request.form.get("water_requirement") or "Medium").strip()
        description = (request.form.get("description") or "").strip()
        data_source = (request.form.get("data_source") or "Admin Entry").strip()

        try:
            min_ph = float(request.form.get("min_ph", 5.5))
            max_ph = float(request.form.get("max_ph", 7.5))
            min_rf = float(request.form.get("min_rainfall_mm", 500))
            max_rf = float(request.form.get("max_rainfall_mm", 2000))
            duration = int(request.form.get("growing_duration_days", 120))
            prod_risk = float(request.form.get("production_risk", 0.3))
            mkt_risk = float(request.form.get("market_risk", 0.3))
        except (ValueError, TypeError):
            flash("Invalid numeric value in crop form.", "danger")
            return redirect(url_for("main.admin_crops")), 400

        if not crop_code or not crop_name or min_ph > max_ph or min_rf > max_rf or duration <= 0:
            flash("Check crop code, name, pH bounds, rainfall bounds, and duration.", "danger")
            return redirect(url_for("main.admin_crops")), 400

        if Crop.query.filter((Crop.crop_code == crop_code) | (Crop.crop_name == crop_name)).first():
            flash("A crop with that code or name already exists.", "danger")
            return redirect(url_for("main.admin_crops")), 400

        crop = Crop(
            crop_code=crop_code,
            crop_name=crop_name,
            crop_name_kn=(request.form.get("crop_name_kn") or "").strip() or None,
            scientific_name=scientific_name,
            category=category,
            suitable_soil_types=suitable_soil_types,
            min_ph=min_ph,
            max_ph=max_ph,
            suitable_seasons=suitable_seasons,
            min_rainfall_mm=min_rf,
            max_rainfall_mm=max_rf,
            water_requirement=water_requirement,
            growing_duration_days=duration,
            n_req_kg_ha=parse_optional_float(request.form.get("n_req_kg_ha")),
            p_req_kg_ha=parse_optional_float(request.form.get("p_req_kg_ha")),
            k_req_kg_ha=parse_optional_float(request.form.get("k_req_kg_ha")),
            suitable_districts=suitable_districts,
            production_risk=prod_risk,
            market_risk=mkt_risk,
            description=description,
            image_filename="default_crop.svg",
            data_source=data_source,
            last_updated=date.today(),
        )
        db.session.add(crop)
        db.session.commit()
        flash(f"Crop '{crop.crop_name}' added to database.", "success")
        return redirect(url_for("main.admin_crops"))

    page = request.args.get("page", 1, type=int)
    q = (request.args.get("q") or "").strip()
    cat = (request.args.get("category") or "").strip()
    query = Crop.query
    if q:
        query = query.filter(Crop.crop_name.ilike(f"%{q}%") | Crop.crop_code.ilike(f"%{q}%"))
    if cat:
        query = query.filter_by(category=cat)

    pagination = query.order_by(Crop.crop_name.asc()).paginate(
        page=page, per_page=current_app.config["ITEMS_PER_PAGE"], error_out=False
    )
    categories = [r[0] for r in db.session.query(Crop.category).distinct().all()]
    return render_template(
        "admin_crops.html",
        pagination=pagination,
        categories=categories,
        q=q,
        selected_category=cat,
    )


@main_bp.route("/admin/crops/<int:crop_id>/edit", methods=["POST"])
@admin_required
def admin_edit_crop(crop_id: int):
    crop = Crop.query.get_or_404(crop_id)
    try:
        crop.crop_name = (request.form.get("crop_name") or crop.crop_name).strip()
        crop.category = (request.form.get("category") or crop.category).strip()
        crop.water_requirement = (request.form.get("water_requirement") or crop.water_requirement).strip()
        crop.min_ph = float(request.form.get("min_ph", crop.min_ph))
        crop.max_ph = float(request.form.get("max_ph", crop.max_ph))
        crop.min_rainfall_mm = float(request.form.get("min_rainfall_mm", crop.min_rainfall_mm))
        crop.max_rainfall_mm = float(request.form.get("max_rainfall_mm", crop.max_rainfall_mm))
        crop.production_risk = float(request.form.get("production_risk", crop.production_risk))
        crop.market_risk = float(request.form.get("market_risk", crop.market_risk))
        crop.suitable_districts = (request.form.get("suitable_districts") or crop.suitable_districts).strip()
        crop.last_updated = date.today()
    except (ValueError, TypeError):
        flash("Invalid values provided while editing crop.", "danger")
        return redirect(url_for("main.admin_crops")), 400

    db.session.commit()
    flash(f"Crop '{crop.crop_name}' updated.", "success")
    return redirect(url_for("main.admin_crops"))


@main_bp.route("/admin/crops/<int:crop_id>/delete", methods=["POST"])
@admin_required
def admin_delete_crop(crop_id: int):
    crop = Crop.query.get_or_404(crop_id)
    name = crop.crop_name
    db.session.delete(crop)
    db.session.commit()
    flash(f"Crop '{name}' removed.", "info")
    return redirect(url_for("main.admin_crops"))


@main_bp.route("/admin/data", methods=["GET", "POST"])
@admin_required
def admin_data():
    if request.method == "POST":
        dataset_type = (request.form.get("dataset_type") or "").strip()
        file_obj = request.files.get("csv_file")
        if not file_obj or not file_obj.filename:
            flash("Please select a CSV file to upload.", "danger")
            return redirect(url_for("main.admin_data")), 400

        filename = secure_filename(file_obj.filename)
        if "." not in filename or filename.rsplit(".", 1)[1].lower() not in current_app.config["ALLOWED_UPLOAD_EXTENSIONS"]:
            db.session.add(
                DatasetUpload(
                    dataset_type=dataset_type or "unknown",
                    filename=filename,
                    uploaded_by_id=g.user.id,
                    rows_processed=0,
                    validation_status="Rejected",
                    validation_message="Only .csv files are permitted.",
                )
            )
            db.session.commit()
            flash("Invalid file type. Only .csv files are allowed.", "danger")
            return redirect(url_for("main.admin_data")), 400

        file_bytes = file_obj.read()
        ok, msg, df = validate_csv_dataframe(dataset_type, file_bytes)
        if not ok or df is None:
            db.session.add(
                DatasetUpload(
                    dataset_type=dataset_type,
                    filename=filename,
                    uploaded_by_id=g.user.id,
                    rows_processed=0,
                    validation_status="Rejected",
                    validation_message=msg,
                )
            )
            db.session.commit()
            flash(f"CSV validation failed: {msg}", "danger")
            return redirect(url_for("main.admin_data")), 400

        # Save validated copy to uploads/ with timestamp
        save_name = f"{datetime.utcnow().strftime('%Y%m%d%H%M%S')}_{filename}"
        os.makedirs(current_app.config["UPLOAD_FOLDER"], exist_ok=True)
        with open(os.path.join(current_app.config["UPLOAD_FOLDER"], save_name), "wb") as f:
            f.write(file_bytes)

        inserted = ingest_dataframe(dataset_type, df)
        db.session.add(
            DatasetUpload(
                dataset_type=dataset_type,
                filename=filename,
                uploaded_by_id=g.user.id,
                rows_processed=inserted,
                validation_status="Valid",
                validation_message=msg,
            )
        )
        db.session.commit()
        flash(f"Uploaded and ingested {inserted} rows into {dataset_type} dataset.", "success")
        return redirect(url_for("main.admin_data"))

    tab = request.args.get("tab", "soil")
    page = request.args.get("page", 1, type=int)
    district_filter = (request.args.get("district") or "").strip()

    soil_q = SoilData.query
    rain_q = RainfallData.query
    mkt_q = MarketPrice.query
    if district_filter:
        soil_q = soil_q.filter_by(district=district_filter)
        rain_q = rain_q.filter_by(district=district_filter)
        mkt_q = mkt_q.filter_by(district=district_filter)

    soil_page = soil_q.order_by(SoilData.district.asc()).paginate(page=page if tab == "soil" else 1, per_page=10, error_out=False)
    rain_page = rain_q.order_by(RainfallData.year.desc(), RainfallData.month.asc()).paginate(page=page if tab == "rainfall" else 1, per_page=10, error_out=False)
    mkt_page = mkt_q.order_by(MarketPrice.recorded_date.desc()).paginate(page=page if tab == "market" else 1, per_page=10, error_out=False)

    uploads = DatasetUpload.query.order_by(DatasetUpload.uploaded_at.desc()).limit(15).all()
    sources = DataSource.query.all()
    return render_template(
        "admin_data.html",
        tab=tab,
        district_filter=district_filter,
        soil_page=soil_page,
        rain_page=rain_page,
        mkt_page=mkt_page,
        uploads=uploads,
        sources=sources,
    )


@main_bp.route("/admin/data/<dataset_type>/<int:row_id>/delete", methods=["POST"])
@admin_required
def admin_delete_data_row(dataset_type: str, row_id: int):
    model_map = {"soil": SoilData, "rainfall": RainfallData, "market": MarketPrice}
    model = model_map.get(dataset_type)
    if not model:
        abort(404)
    obj = model.query.get_or_404(row_id)
    db.session.delete(obj)
    db.session.commit()
    flash("Dataset record deleted.", "info")
    return redirect(url_for("main.admin_data", tab=dataset_type))


# =========================================================
# REST API ENDPOINTS
# =========================================================

@main_bp.route("/api/health")
def api_health():
    """Health check endpoint verifying database connectivity and dataset readiness."""
    try:
        from sqlalchemy import text
        db.session.execute(text("SELECT 1"))
        crop_count = Crop.query.count()
        return jsonify({
            "status": "ok",
            "database": "connected",
            "crops_count": crop_count,
            "environment": "vercel" if current_app.config.get("IS_VERCEL") else "standard",
        })
    except Exception as exc:
        current_app.logger.exception("Health check failed")
        try:
            db.session.rollback()
        except Exception:
            pass
        return jsonify({
            "status": "degraded",
            "database": "error",
            "error": str(exc),
        }), 500


@main_bp.route("/api/geojson/karnataka-districts")
def api_geojson_districts():
    try:
        path = os.path.join(current_app.config["DATASETS_FOLDER"], "karnataka_districts.geojson")
        if not os.path.exists(path):
            return jsonify({"error": "Districts GeoJSON not found"}), 404
        with open(path, "r", encoding="utf-8") as f:
            return Response(f.read(), mimetype="application/geo+json")
    except OSError as exc:
        current_app.logger.exception("Failed to read districts GeoJSON")
        return jsonify({"error": f"Failed to load districts GeoJSON: {exc}"}), 500


@main_bp.route("/api/geojson/karnataka-state")
def api_geojson_state():
    try:
        path = os.path.join(current_app.config["DATASETS_FOLDER"], "karnataka_state.geojson")
        if not os.path.exists(path):
            return jsonify({"error": "State GeoJSON not found"}), 404
        with open(path, "r", encoding="utf-8") as f:
            return Response(f.read(), mimetype="application/geo+json")
    except OSError as exc:
        current_app.logger.exception("Failed to read state GeoJSON")
        return jsonify({"error": f"Failed to load state GeoJSON: {exc}"}), 500


@main_bp.route("/api/districts")
def api_districts():
    try:
        districts_list = load_karnataka_districts()
        return jsonify({"count": len(districts_list), "districts": districts_list})
    except Exception as exc:
        current_app.logger.exception("Failed to load districts")
        return jsonify({"error": f"Failed to load districts: {exc}"}), 500


@main_bp.route("/api/districts/<district_name>")
def api_district_detail(district_name: str):
    try:
        districts_list = load_karnataka_districts()
        norm_name = district_name.strip().lower()
        if norm_name == "ramanagara":
            norm_name = "bengaluru south"
        match = next((d for d in districts_list if d["name"].lower() == norm_name), None)
        if not match:
            return jsonify({"error": "District not found"}), 404
        return jsonify(build_district_payload(match))
    except Exception as exc:
        current_app.logger.exception("Failed to load district detail for %s", district_name)
        db.session.rollback()
        return jsonify({"error": f"Failed to load district details: {exc}"}), 500


@main_bp.route("/api/crops")
def api_crops():
    try:
        crops = Crop.query.order_by(Crop.crop_name.asc()).all()
        return jsonify(
            [
                {
                    "id": c.id,
                    "crop_code": c.crop_code,
                    "crop_name": c.crop_name,
                    "crop_name_kn": c.crop_name_kn,
                    "category": c.category,
                    "water_requirement": c.water_requirement,
                    "min_ph": c.min_ph,
                    "max_ph": c.max_ph,
                    "suitable_seasons": c.season_list(),
                    "suitable_districts": c.district_list(),
                }
                for c in crops
            ]
        )
    except Exception as exc:
        current_app.logger.exception("Failed to fetch crops")
        db.session.rollback()
        return jsonify({"error": f"Failed to fetch crops: {exc}"}), 500


@main_bp.route("/api/weather")
def api_weather():
    try:
        district = (request.args.get("district") or "Dakshina Kannada").strip()
        year = request.args.get("year", type=int)
        ctx = _build_weather_payload(district, year)
        live_weather = ctx["live_weather"]
        return jsonify(
            {
                "district": district,
                "current_year": ctx["current_year"],
                "selected_year": ctx["selected_year"],
                "is_current_year": ctx["is_current_year"],
                "available_years": ctx["years"],
                "live_weather": live_weather,
                "year_stats": ctx["year_stats"],
                "archive_error": ctx["archive_error"],
                "source_status": live_weather["provider"] if live_weather.get("available") else "Demonstration Dataset (IMD Normals Reference)",
                "records": ctx["rows"],
            }
        )
    except Exception as exc:
        current_app.logger.exception("Failed to fetch weather data")
        db.session.rollback()
        return jsonify({"error": f"Failed to fetch weather data: {exc}"}), 500


@main_bp.route("/api/market")
def api_market():
    try:
        crop = (request.args.get("crop") or "").strip()
        market_name = (request.args.get("market") or "").strip()
        district = (request.args.get("district") or "").strip()
        state = (request.args.get("state") or "Karnataka").strip() or "Karnataka"
        search_q = (request.args.get("q") or "").strip()
        date_from = parse_optional_date(request.args.get("date_from"))
        date_to = parse_optional_date(request.args.get("date_to"))
        sort_by = (request.args.get("sort") or "date_asc").strip()
        force_refresh = request.args.get("refresh") in ("1", "true", "yes")
        raw_limit = request.args.get("limit", "50")
        try:
            limit = max(1, min(int(raw_limit), 100))
        except ValueError:
            return jsonify({"error": "limit must be an integer between 1 and 100"}), 400

        analysis = _build_market_analysis(
            selected_crop=crop,
            selected_market=market_name,
            selected_district=district,
            selected_state=state,
            search_q=search_q,
            date_from=date_from,
            date_to=date_to,
            sort_by=sort_by,
            force_refresh=force_refresh,
            live_limit=limit,
        )
        live_market = analysis["live_market"]
        rows = analysis["records"]
        stats_data = None
        if analysis["stats"]:
            stats_data = dict(analysis["stats"])
            if stats_data.get("latest_date"):
                stats_data["latest_date"] = stats_data["latest_date"].isoformat()

        return jsonify(
            {
                "count": len(rows),
                "status_label": (
                    live_market.get("status_label")
                    if live_market.get("is_live")
                    else (stats_data.get("status_label") if stats_data else "UNAVAILABLE")
                ),
                "latest_available_date": (
                    analysis["latest_available_date"].isoformat()
                    if analysis["latest_available_date"]
                    else None
                ),
                "filters": {
                    "crop": crop,
                    "market": market_name,
                    "district": district,
                    "state": state,
                    "q": search_q,
                    "date_from": date_from.isoformat() if date_from else None,
                    "date_to": date_to.isoformat() if date_to else None,
                },
                "stats": stats_data,
                "live_market": {
                    "available": live_market["available"],
                    "is_live": live_market["is_live"],
                    "status_label": live_market.get("status_label", "SAMPLE DATA"),
                    "connection_status": live_market.get("connection_status", "Unknown"),
                    "source": live_market["source"],
                    "reason": live_market["reason"],
                    "latest_arrival_date": live_market.get("latest_arrival_date"),
                    "api_updated_date": live_market.get("api_updated_date"),
                    "fetched_at_utc": live_market.get("fetched_at_utc"),
                    "records": live_market["records"][:limit],
                },
                "alternative_markets": [
                    {**am, "latest_date": am["latest_date"].isoformat() if am.get("latest_date") else None}
                    for am in analysis["alternative_markets"]
                ],
                "alternative_crops": [
                    {**ac, "latest_date": ac["latest_date"].isoformat() if ac.get("latest_date") else None}
                    for ac in analysis["alternative_crops"]
                ],
                "apmc_comparison": [
                    {
                        **ap,
                        "latest_date": ap["latest_date"].isoformat() if ap.get("latest_date") else None,
                    }
                    for ap in analysis["apmc_comparison"]
                ],
                "crop_trends": [
                    {
                        **ct,
                        "latest_date": ct["latest_date"].isoformat() if ct.get("latest_date") else None,
                    }
                    for ct in analysis["crop_trends"]
                ],
                "records": [
                    {
                        "crop_name": r.crop_name,
                        "variety": getattr(r, "variety", None),
                        "grade": getattr(r, "grade", None),
                        "market_name": r.market_name,
                        "district": r.district,
                        "state": getattr(r, "state", "Karnataka"),
                        "date": r.recorded_date.isoformat(),
                        "min": r.min_price_inr_qtl,
                        "max": r.max_price_inr_qtl,
                        "modal": r.modal_price_inr_qtl,
                        "unit": r.unit,
                        "data_source": r.data_source,
                        "is_live": bool(getattr(r, "is_live", False)),
                        "status_label": "LIVE" if getattr(r, "is_live", False) else "SAMPLE",
                    }
                    for r in rows
                ],
            }
        )
    except Exception as exc:
        current_app.logger.exception("Failed to fetch market prices")
        db.session.rollback()
        return jsonify({"error": f"Failed to fetch market prices: {exc}"}), 500


@main_bp.route("/api/farms")
@login_required
def api_farms():
    try:
        user_farms = Farm.query.filter_by(user_id=g.user.id).all()
        return jsonify(
            [
                {
                    "id": f.id,
                    "farm_name": f.farm_name,
                    "district": f.district,
                    "taluk": f.taluk,
                    "soil_type": f.soil_type,
                    "soil_ph": f.soil_ph,
                    "nitrogen": f.nitrogen,
                    "phosphorus": f.phosphorus,
                    "potassium": f.potassium,
                    "irrigation_availability": f.irrigation_availability,
                }
                for f in user_farms
            ]
        )
    except Exception as exc:
        current_app.logger.exception("Failed to fetch user farms")
        db.session.rollback()
        return jsonify({"error": f"Failed to fetch farms: {exc}"}), 500


@main_bp.route("/api/recommendations", methods=["POST"])
@login_required
def api_create_recommendation():
    payload = request.get_json(silent=True) or {}
    if not payload.get("district") or not payload.get("season"):
        return jsonify({"error": "district and season are required"}), 400

    farm_id = payload.get("farm_id")
    if farm_id is not None and farm_id != "":
        try:
            farm_id = int(farm_id)
        except (TypeError, ValueError):
            return jsonify({"error": "Invalid farm_id"}), 400
        farm = Farm.query.filter_by(id=farm_id, user_id=g.user.id).first()
        if not farm:
            return jsonify({"error": "Farm not found"}), 404
    else:
        farm_id = None

    try:
        out = run_crop_recommendation(
            user_id=g.user.id,
            farm_inputs={
                "state": payload.get("state", "Karnataka"),
                "district": payload["district"],
                "taluk": payload.get("taluk"),
                "season": payload["season"],
                "soil_type": payload.get("soil_type") or None,
                "soil_ph": parse_optional_float(payload.get("soil_ph")),
                "nitrogen": parse_optional_float(payload.get("nitrogen")),
                "phosphorus": parse_optional_float(payload.get("phosphorus")),
                "potassium": parse_optional_float(payload.get("potassium")),
                "water_availability": payload.get("water_availability") or None,
                "expected_rainfall_mm": parse_optional_float(payload.get("expected_rainfall_mm")),
                "use_district_rainfall_baseline": payload.get("use_district_rainfall_baseline", True),
            },
            farm_id=farm_id,
            stale_days=current_app.config["DATA_STALE_DAYS"],
            save_history=True,
        )
        rec = out["recommendation"]
        try:
            notify_user_on_event(
                g.user,
                "crop_recommendation",
                details=f"Top crop: {rec.top_crop_name} ({rec.district})",
                event_uid=f"rec_{rec.id}",
            )
        except Exception:
            current_app.logger.exception("Non-blocking API notification trigger failed for rec %s", rec.id)
        return jsonify(
            {
                "recommendation_id": rec.id,
                "data_completeness_pct": out["completeness"]["completeness_pct"],
                "is_provisional": out["completeness"]["is_provisional"],
                "missing_fields": out["completeness"]["missing_fields"],
                "top_five": [
                    {
                        "crop_name": r["crop"].crop_name,
                        "final_score": r["final_score"],
                        "soil_score": r["soil_score"],
                        "season_score": r["season_score"],
                        "water_score": r["water_score"],
                        "risk_score": r["risk_score"],
                        "suitability_label": r["suitability_label"],
                        "risk_category": r["risk_category"],
                    }
                    for r in out["top_five"]
                ],
            }
        ), 201
    except Exception as exc:
        current_app.logger.exception("Failed to create recommendation")
        db.session.rollback()
        return jsonify({"error": f"Failed to generate recommendation: {exc}"}), 500


# =========================================================
# 17. ADVANCED SMART AGRICULTURE MODULES (2, 3, 7, 8, 9, 11, 12, 13)
# =========================================================

def _save_safe_image_upload(file_storage, subdir: str) -> Optional[str]:
    if not file_storage or not getattr(file_storage, "filename", ""):
        return None
    raw_name = secure_filename(file_storage.filename)
    if "." not in raw_name:
        return None
    ext = raw_name.rsplit(".", 1)[1].lower()
    if ext not in current_app.config.get("ALLOWED_IMAGE_EXTENSIONS", {"jpg", "jpeg", "png", "webp"}):
        return None
    stamp = datetime.utcnow().strftime("%Y%m%d%H%M%S%f")
    final_name = f"{stamp}_{raw_name}"
    target_dir = os.path.join(current_app.config["UPLOAD_FOLDER"], subdir)
    os.makedirs(target_dir, exist_ok=True)
    save_path = os.path.join(target_dir, final_name)
    file_storage.save(save_path)
    return final_name


@main_bp.route("/uploads/<subdir>/<path:filename>")
def serve_user_upload(subdir: str, filename: str):
    if subdir not in {"disease", "community"}:
        abort(404)
    target_dir = os.path.join(current_app.config["UPLOAD_FOLDER"], subdir)
    return send_from_directory(target_dir, secure_filename(filename))


@main_bp.route("/disease-detection", methods=["GET", "POST"])
def disease_detection():
    crop_options = ["Paddy", "Ragi", "Coffee", "Arecanut", "Vegetables", "General"]
    selected_crop = (request.form.get("crop_name") or "Paddy").strip()
    analysis = None
    uploaded_url = None
    error_msg = None

    if request.method == "POST":
        img_file = request.files.get("crop_photo")
        saved_name = _save_safe_image_upload(img_file, "disease")
        if not saved_name:
            error_msg = "Please upload a valid JPG, JPEG, PNG, or WEBP crop photograph (max 5 MB)."
        else:
            full_path = os.path.join(current_app.config["UPLOAD_FOLDER"], "disease", saved_name)
            try:
                analysis = analyze_crop_photo(
                    full_path,
                    crop_name=selected_crop,
                    plant_id_api_key=current_app.config.get("PLANT_ID_API_KEY", ""),
                    allow_network=_allow_live_network(),
                )
                uploaded_url = url_for("main.serve_user_upload", subdir="disease", filename=saved_name)
            except Exception as exc:
                error_msg = f"Could not read uploaded image ({type(exc).__name__}). Please upload a valid crop photo."

    return render_template(
        "disease_detection.html",
        crop_options=crop_options,
        selected_crop=selected_crop,
        analysis=analysis,
        uploaded_url=uploaded_url,
        error_msg=error_msg,
    )


@main_bp.route("/smart-irrigation", methods=["GET", "POST"])
def smart_irrigation():
    districts_list = load_karnataka_districts()
    cfg = load_app_config_json()
    crops = Crop.query.order_by(Crop.crop_name.asc()).all()
    soil_types = cfg.get("soil_types", ["Red Loam", "Lateritic", "Black Cotton", "Alluvial", "Clay Loam", "Coastal Sandy"])
    stages = ["Initial", "Vegetative", "Flowering", "Maturity"]

    district_name = (request.values.get("district") or (g.user.district if getattr(g, "user", None) else "Dakshina Kannada")).strip()
    crop_name = (request.values.get("crop_name") or "Paddy").strip()
    crop_stage = (request.values.get("crop_stage") or "Vegetative").strip()
    soil_type = (request.values.get("soil_type") or "Red Loam").strip()
    area_acres = parse_optional_float(request.values.get("area_acres")) or 2.0

    live_weather = get_live_district_weather(
        district_name,
        current_app.config["DATASETS_FOLDER"],
        openweather_api_key=current_app.config.get("OPENWEATHER_API_KEY", ""),
        allow_network=_allow_live_network(),
    )
    forecast = live_weather.get("forecast_7d") if live_weather.get("available") else []
    plan = calculate_smart_irrigation(
        crop_name=crop_name,
        crop_stage=crop_stage,
        soil_type=soil_type,
        area_acres=area_acres,
        forecast_7d=forecast,
    )
    return render_template(
        "smart_irrigation.html",
        districts_list=districts_list,
        crops=crops,
        soil_types=soil_types,
        stages=stages,
        selected={"district": district_name, "crop_name": crop_name, "crop_stage": crop_stage, "soil_type": soil_type, "area_acres": area_acres},
        live_weather=live_weather,
        plan=plan,
    )


@main_bp.route("/profit-calculator", methods=["GET", "POST"])
def profit_calculator():
    crops = Crop.query.order_by(Crop.crop_name.asc()).all()
    selected_crop = (request.values.get("crop_name") or "Paddy").strip()
    area_acres = parse_optional_float(request.values.get("area_acres")) or 2.0

    def _num(key, default):
        v = parse_optional_float(request.values.get(key))
        return v if v is not None else default

    seed_cost = _num("seed_cost", 3500.0)
    fertilizer_cost = _num("fertilizer_cost", 6500.0)
    labour_cost = _num("labour_cost", 18000.0)
    irrigation_cost = _num("irrigation_cost", 3000.0)
    other_cost = _num("other_cost", 4000.0)
    expected_yield = _num("expected_yield_qtl", 32.0)
    selling_price = _num("selling_price", 2300.0)

    result = calculate_farm_profit(
        area_acres=area_acres,
        seed_cost=seed_cost,
        fertilizer_cost=fertilizer_cost,
        labour_cost=labour_cost,
        irrigation_cost=irrigation_cost,
        other_cost=other_cost,
        expected_yield_qtl=expected_yield,
        selling_price_per_qtl=selling_price,
    )
    return render_template(
        "profit_calculator.html",
        crops=crops,
        selected_crop=selected_crop,
        form_vals={
            "area_acres": area_acres,
            "seed_cost": seed_cost,
            "fertilizer_cost": fertilizer_cost,
            "labour_cost": labour_cost,
            "irrigation_cost": irrigation_cost,
            "other_cost": other_cost,
            "expected_yield_qtl": expected_yield,
            "selling_price": selling_price,
        },
        result=result,
    )


@main_bp.route("/fertilizer-advisor", methods=["GET", "POST"])
def fertilizer_advisor():
    cfg = load_app_config_json()
    soil_types = cfg.get("soil_types", ["Red Loam", "Lateritic", "Black Cotton", "Alluvial", "Clay Loam", "Coastal Sandy"])
    user_farms = Farm.query.filter_by(user_id=g.user.id).all() if getattr(g, "user", None) else []

    soil_type = (request.values.get("soil_type") or "Lateritic").strip()
    soil_ph = parse_optional_float(request.values.get("soil_ph"))
    nitrogen = parse_optional_float(request.values.get("nitrogen"))
    phosphorus = parse_optional_float(request.values.get("phosphorus"))
    potassium = parse_optional_float(request.values.get("potassium"))
    organic_carbon = parse_optional_float(request.values.get("organic_carbon"))
    sulphur_status = (request.values.get("sulphur_status") or "Missing").strip()
    zinc_status = (request.values.get("zinc_status") or "Missing").strip()
    iron_status = (request.values.get("iron_status") or "Missing").strip()
    copper_status = (request.values.get("copper_status") or "Missing").strip()
    manganese_status = (request.values.get("manganese_status") or "Missing").strip()
    boron_status = (request.values.get("boron_status") or "Missing").strip()

    # Load from saved farm if chosen on GET
    farm_id = request.args.get("farm_id", type=int)
    if farm_id and getattr(g, "user", None):
        f_obj = Farm.query.filter_by(id=farm_id, user_id=g.user.id).first()
        if f_obj:
            soil_type = f_obj.soil_type or soil_type
            soil_ph = f_obj.soil_ph
            nitrogen = f_obj.nitrogen
            phosphorus = f_obj.phosphorus
            potassium = f_obj.potassium

    analysis = None
    if request.method == "POST" or any(v is not None for v in (soil_ph, nitrogen, phosphorus, potassium, organic_carbon)):
        analysis = analyze_soil_nutrients(
            soil_ph=soil_ph,
            nitrogen=nitrogen,
            phosphorus=phosphorus,
            potassium=potassium,
            organic_carbon_pct=organic_carbon,
            sulphur_status=sulphur_status,
            zinc_status=zinc_status,
            iron_status=iron_status,
            copper_status=copper_status,
            manganese_status=manganese_status,
            boron_status=boron_status,
            soil_type=soil_type,
        )

    return render_template(
        "fertilizer_advisor.html",
        soil_types=soil_types,
        user_farms=user_farms,
        inputs={
            "soil_type": soil_type,
            "soil_ph": soil_ph,
            "nitrogen": nitrogen,
            "phosphorus": phosphorus,
            "potassium": potassium,
            "organic_carbon": organic_carbon,
            "sulphur_status": sulphur_status,
            "zinc_status": zinc_status,
            "iron_status": iron_status,
            "copper_status": copper_status,
            "manganese_status": manganese_status,
            "boron_status": boron_status,
        },
        analysis=analysis,
    )


@main_bp.route("/soil-health/report/pdf", methods=["POST"])
def soil_health_report_pdf():
    inputs = {
        "soil_ph": parse_optional_float(request.form.get("soil_ph")),
        "nitrogen": parse_optional_float(request.form.get("nitrogen")),
        "phosphorus": parse_optional_float(request.form.get("phosphorus")),
        "potassium": parse_optional_float(request.form.get("potassium")),
        "organic_carbon": parse_optional_float(request.form.get("organic_carbon")),
    }
    analysis = analyze_soil_nutrients(
        soil_ph=inputs["soil_ph"],
        nitrogen=inputs["nitrogen"],
        phosphorus=inputs["phosphorus"],
        potassium=inputs["potassium"],
        organic_carbon_pct=inputs["organic_carbon"],
        sulphur_status=(request.form.get("sulphur_status") or "Missing").strip(),
        zinc_status=(request.form.get("zinc_status") or "Missing").strip(),
        iron_status=(request.form.get("iron_status") or "Missing").strip(),
        copper_status=(request.form.get("copper_status") or "Missing").strip(),
        manganese_status=(request.form.get("manganese_status") or "Missing").strip(),
        boron_status=(request.form.get("boron_status") or "Missing").strip(),
        soil_type=(request.form.get("soil_type") or "Not Specified").strip(),
    )
    pdf_bytes = build_soil_health_pdf(inputs, analysis)
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": "attachment; filename=soil_health_11param_report.pdf"},
    )


@main_bp.route("/crop-calendar", methods=["GET", "POST"])
def crop_calendar():
    crops = Crop.query.order_by(Crop.crop_name.asc()).all()
    districts_list = load_karnataka_districts()

    crop_name = (request.values.get("crop_name") or "Paddy").strip()
    district = (request.values.get("district") or (g.user.district if getattr(g, "user", None) else "Dakshina Kannada")).strip()
    start_date_obj = parse_optional_date(request.values.get("start_date"), default=date.today())

    crop_obj = Crop.query.filter_by(crop_name=crop_name).first()
    duration = crop_obj.growing_duration_days if crop_obj else 120
    stages = generate_crop_calendar(crop_name, duration, start_date_obj, district)

    if request.method == "POST" and request.form.get("action") == "save":
        if not getattr(g, "user", None):
            flash("Please log in to save custom crop schedules.", "warning")
            return redirect(url_for("main.login"))
        plan = CropCalendarPlan(
            user_id=g.user.id,
            crop_name=crop_name,
            district=district,
            start_date=start_date_obj,
            duration_days=duration,
            stages_json=json.dumps(stages),
            notes=(request.form.get("notes") or "").strip() or None,
        )
        db.session.add(plan)
        db.session.commit()
        flash(f"Saved crop calendar schedule for {crop_name} ({district}).", "success")
        return redirect(url_for("main.crop_calendar", crop_name=crop_name, district=district, start_date=start_date_obj.isoformat()))

    saved_plans = (
        CropCalendarPlan.query.filter_by(user_id=g.user.id).order_by(CropCalendarPlan.created_at.desc()).all()
        if getattr(g, "user", None)
        else []
    )
    return render_template(
        "crop_calendar.html",
        crops=crops,
        districts_list=districts_list,
        selected={"crop_name": crop_name, "district": district, "start_date": start_date_obj.isoformat(), "duration": duration},
        stages=stages,
        saved_plans=saved_plans,
    )


@main_bp.route("/crop-calendar/<int:plan_id>/delete", methods=["POST"])
@login_required
def delete_crop_calendar(plan_id: int):
    plan = CropCalendarPlan.query.get_or_404(plan_id)
    if plan.user_id != g.user.id and not g.user.is_admin:
        abort(403)
    db.session.delete(plan)
    db.session.commit()
    flash("Saved calendar schedule removed.", "info")
    return redirect(url_for("main.crop_calendar"))


@main_bp.route("/schemes")
def government_schemes():
    path = os.path.join(current_app.config["DATASETS_FOLDER"], "schemes.json")
    schemes = []
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            schemes = json.load(f)
    category_filter = (request.args.get("category") or "").strip()
    categories = sorted({s["category"] for s in schemes})
    if category_filter:
        schemes = [s for s in schemes if s["category"] == category_filter]
    return render_template("schemes.html", schemes=schemes, categories=categories, selected_category=category_filter)


@main_bp.route("/community", methods=["GET", "POST"])
def community():
    if request.method == "POST":
        if not getattr(g, "user", None):
            flash("Please login to publish questions or farming experiences.", "warning")
            return redirect(url_for("main.login"))
        title = (request.form.get("title") or "").strip()
        body = (request.form.get("body") or "").strip()
        category = (request.form.get("category") or "Question").strip()
        district = (request.form.get("district") or g.user.district).strip()
        if len(title) < 4 or len(body) < 8:
            flash("Please provide a descriptive title and post body.", "danger")
        else:
            photo_name = _save_safe_image_upload(request.files.get("photo"), "community")
            post = CommunityPost(
                user_id=g.user.id,
                title=title,
                category=category,
                district=district,
                body=body,
                photo_filename=photo_name,
            )
            db.session.add(post)
            db.session.commit()
            flash("Your community post has been published.", "success")
            return redirect(url_for("main.community"))

    search = (request.args.get("q") or "").strip()
    category = (request.args.get("category") or "").strip()
    q = CommunityPost.query
    if not (getattr(g, "user", None) and g.user.is_admin):
        q = q.filter_by(is_hidden=False)
    if search:
        q = q.filter(CommunityPost.title.ilike(f"%{search}%") | CommunityPost.body.ilike(f"%{search}%"))
    if category:
        q = q.filter_by(category=category)
    posts = q.order_by(CommunityPost.created_at.desc()).limit(30).all()
    districts_list = load_karnataka_districts()
    return render_template(
        "community.html",
        posts=posts,
        districts_list=districts_list,
        search=search,
        selected_category=category,
    )


@main_bp.route("/community/<int:post_id>/comment", methods=["POST"])
@login_required
def community_comment(post_id: int):
    post = CommunityPost.query.get_or_404(post_id)
    body = (request.form.get("body") or "").strip()
    if len(body) < 2:
        flash("Comment cannot be empty.", "danger")
    else:
        c = CommunityComment(post_id=post.id, user_id=g.user.id, body=body)
        db.session.add(c)
        db.session.commit()
        flash("Comment added.", "success")
    return redirect(url_for("main.community"))


@main_bp.route("/community/<int:post_id>/report", methods=["POST"])
@login_required
def community_report(post_id: int):
    post = CommunityPost.query.get_or_404(post_id)
    reason = (request.form.get("reason") or "Off-topic or misleading advice").strip()
    rep = CommunityReport(post_id=post.id, reporter_id=g.user.id, reason=reason)
    post.report_count = (post.report_count or 0) + 1
    db.session.add(rep)
    db.session.commit()
    flash("Post reported for moderator review. Thank you for keeping the community safe.", "info")
    return redirect(url_for("main.community"))


@main_bp.route("/admin/community/<int:post_id>/toggle", methods=["POST"])
@admin_required
def admin_toggle_community_post(post_id: int):
    post = CommunityPost.query.get_or_404(post_id)
    post.is_hidden = not post.is_hidden
    db.session.commit()
    flash(f"Post #{post.id} moderation updated (hidden={post.is_hidden}).", "success")
    return redirect(url_for("main.community"))


@main_bp.route("/api/voice-query", methods=["POST"])
def api_voice_query():
    try:
        payload = request.get_json(silent=True) or {}
        text = (payload.get("query") or "").strip()
        lang = payload.get("lang") or session.get("lang", "en")
        if not text:
            return jsonify({"error": "Empty voice query"}), 400
        districts_list = load_karnataka_districts()
        crops_list = Crop.query.all()
        def _lookup_latest_crop_price(c_name: str):
            r = MarketPrice.query.filter_by(crop_name=c_name).order_by(MarketPrice.recorded_date.desc()).first()
            if not r:
                return None
            return {
                "market_name": r.market_name,
                "district": r.district,
                "modal": r.modal_price_inr_qtl or 0,
                "min": r.min_price_inr_qtl or 0,
                "max": r.max_price_inr_qtl or 0,
                "date": r.recorded_date.isoformat(),
                "is_live": bool(getattr(r, "is_live", False)),
            }

        res = answer_voice_query(
            text,
            lang=lang,
            districts_list=districts_list,
            crops_list=crops_list,
            live_weather_fn=lambda d_name: get_live_district_weather(
                d_name,
                current_app.config["DATASETS_FOLDER"],
                openweather_api_key=current_app.config.get("OPENWEATHER_API_KEY", ""),
                allow_network=_allow_live_network(),
            ),
            market_lookup_fn=_lookup_latest_crop_price,
        )
        return jsonify(res)
    except Exception as exc:
        current_app.logger.exception("Voice query failed")
        db.session.rollback()
        return jsonify({"error": f"Voice query failed: {exc}"}), 500


# =========================================================
# 18. SMS & WHATSAPP NOTIFICATION ENGINE + ADMIN + WEBHOOKS
# =========================================================

def _serialize_notification_log(log_row: NotificationLog) -> dict:
    return {
        "id": log_row.id,
        "message_id": log_row.message_id,
        "farmer_name": log_row.user.full_name if log_row.user else "Farmer",
        "recipient_masked": log_row.recipient_masked,
        "channel": log_row.channel,
        "language": log_row.language,
        "category": log_row.category,
        "message_body": log_row.message_body,
        "delivery_status": log_row.delivery_status,
        "provider_name": log_row.provider_name,
        "retry_count": log_row.retry_count,
        "created_at": log_row.created_at.isoformat() if log_row.created_at else None,
        "delivered_at": log_row.delivered_at.isoformat() if log_row.delivered_at else None,
    }


@main_bp.route("/api/notifications")
@login_required
def api_notifications_overview():
    try:
        logs = NotificationLog.query.filter_by(user_id=g.user.id).all()
        pref = get_or_create_preference(g.user)
        return jsonify({
            "overview": {
                "total_sent": len(logs),
                "sms_sent": sum(1 for x in logs if x.channel == "sms"),
                "whatsapp_sent": sum(1 for x in logs if x.channel == "whatsapp"),
                "delivered": sum(1 for x in logs if x.delivery_status in {"delivered", "read", "sent"}),
                "read": sum(1 for x in logs if x.delivery_status == "read"),
                "failed": sum(1 for x in logs if x.delivery_status == "failed"),
                "pending": sum(1 for x in logs if x.delivery_status in {"pending", "queued"}),
            },
            "providers": get_provider_readiness(),
            "preferences": {
                "sms_enabled": pref.sms_enabled,
                "whatsapp_enabled": pref.whatsapp_enabled,
                "preferred_language": pref.preferred_language,
                "mobile_verified": pref.mobile_verified,
                "categories": get_preference_categories(pref),
                "masked_mobile": mask_mobile_number(g.user.mobile_number),
            },
        })
    except Exception as exc:
        current_app.logger.exception("Failed to fetch notifications overview")
        db.session.rollback()
        return jsonify({"error": f"Failed to load notifications: {exc}"}), 500


@main_bp.route("/api/notifications/history")
@login_required
def api_notifications_history():
    try:
        channel = (request.args.get("channel") or "").strip().lower()
        status = (request.args.get("status") or "").strip().lower()
        q = NotificationLog.query
        if not g.user.is_admin or request.args.get("scope") != "all":
            q = q.filter_by(user_id=g.user.id)
        if channel in {"sms", "whatsapp"}:
            q = q.filter_by(channel=channel)
        if status:
            q = q.filter_by(delivery_status=status)
        rows = q.order_by(NotificationLog.created_at.desc()).limit(50).all()
        return jsonify({
            "count": len(rows),
            "history": [_serialize_notification_log(r) for r in rows],
        })
    except Exception as exc:
        current_app.logger.exception("Failed to fetch notification history")
        db.session.rollback()
        return jsonify({"error": f"Failed to load notification history: {exc}"}), 500


@main_bp.route("/api/notifications/preferences", methods=["GET", "PUT"])
@login_required
def api_notifications_preferences():
    try:
        pref = get_or_create_preference(g.user)
        if request.method == "GET":
            return jsonify({
                "farmer_name": g.user.full_name,
                "masked_mobile": mask_mobile_number(g.user.mobile_number),
                "district": g.user.district,
                "sms_enabled": pref.sms_enabled,
                "whatsapp_enabled": pref.whatsapp_enabled,
                "preferred_language": pref.preferred_language,
                "mobile_verified": pref.mobile_verified,
                "categories": get_preference_categories(pref),
                "preferred_crops": get_preference_crops(pref),
                "unsubscribed_at": pref.unsubscribed_at.isoformat() if pref.unsubscribed_at else None,
            })

        payload = request.get_json(silent=True) or {}
        if "preferred_language" in payload and payload["preferred_language"] in {"en", "kn"}:
            pref.preferred_language = payload["preferred_language"]
            g.user.preferred_language = payload["preferred_language"]
            session["lang"] = payload["preferred_language"]
        if "categories" in payload and isinstance(payload["categories"], list):
            clean_cats = [c for c in payload["categories"] if c in ALL_CATEGORIES]
            pref.categories_json = json.dumps(clean_cats)
        if "preferred_crops" in payload and isinstance(payload["preferred_crops"], list):
            pref.preferred_crops_json = json.dumps([str(c).strip() for c in payload["preferred_crops"] if str(c).strip()])
        if "sms_enabled" in payload:
            record_consent(
                g.user,
                "sms",
                bool(payload["sms_enabled"]),
                source="preferences_api",
                ip_address=request.remote_addr,
                verify_mobile=bool(payload.get("verify_mobile")),
            )
        if "whatsapp_enabled" in payload:
            record_consent(
                g.user,
                "whatsapp",
                bool(payload["whatsapp_enabled"]),
                source="preferences_api",
                ip_address=request.remote_addr,
                verify_mobile=bool(payload.get("verify_mobile")),
            )
        db.session.commit()
        return jsonify({
            "status": "updated",
            "sms_enabled": pref.sms_enabled,
            "whatsapp_enabled": pref.whatsapp_enabled,
            "preferred_language": pref.preferred_language,
            "mobile_verified": pref.mobile_verified,
            "categories": get_preference_categories(pref),
        })
    except Exception as exc:
        current_app.logger.exception("Failed to update notification preferences")
        db.session.rollback()
        return jsonify({"error": f"Failed to update preferences: {exc}"}), 500


@main_bp.route("/api/notifications/consent", methods=["POST"])
@login_required
def api_notifications_consent():
    try:
        payload = request.get_json(silent=True) or {}
        channel = (payload.get("channel") or "").strip().lower()
        if channel not in {"sms", "whatsapp"}:
            return jsonify({"error": "channel must be 'sms' or 'whatsapp'"}), 400
        consented = bool(payload.get("consented", True))
        verify_mobile = bool(payload.get("verify_mobile", False))
        pref = record_consent(
            user=g.user,
            channel=channel,
            consented=consented,
            source=(payload.get("source") or "dashboard_consent")[:80],
            ip_address=request.remote_addr,
            verify_mobile=verify_mobile,
        )
        return jsonify({
            "status": "recorded",
            "channel": channel,
            "consented": consented,
            "mobile_verified": pref.mobile_verified,
            "sms_enabled": pref.sms_enabled,
            "whatsapp_enabled": pref.whatsapp_enabled,
        })
    except Exception as exc:
        current_app.logger.exception("Failed to record consent")
        db.session.rollback()
        return jsonify({"error": f"Failed to record consent: {exc}"}), 500


@main_bp.route("/api/notifications/unsubscribe", methods=["POST"])
@login_required
def api_notifications_unsubscribe():
    try:
        payload = request.get_json(silent=True) or {}
        channels = payload.get("channels")
        if channels is not None and not isinstance(channels, list):
            return jsonify({"error": "channels must be a list"}), 400
        pref = unsubscribe_user(
            g.user,
            channels=[c for c in channels if c in {"sms", "whatsapp"}] if channels else None,
            ip_address=request.remote_addr,
        )
        return jsonify({
            "status": "unsubscribed",
            "sms_enabled": pref.sms_enabled,
            "whatsapp_enabled": pref.whatsapp_enabled,
            "unsubscribed_at": pref.unsubscribed_at.isoformat() if pref.unsubscribed_at else None,
        })
    except Exception as exc:
        current_app.logger.exception("Failed to unsubscribe")
        db.session.rollback()
        return jsonify({"error": f"Failed to unsubscribe: {exc}"}), 500


@main_bp.route("/api/notifications/test", methods=["POST"])
@login_required
def api_notifications_test():
    try:
        payload = request.get_json(silent=True) or {}
        channel = (payload.get("channel") or "sms").strip().lower()
        lang = (payload.get("language") or g.user.preferred_language or "en").strip().lower()
        template_key = (payload.get("template_key") or "crop_recommendation").strip()
        if channel not in {"sms", "whatsapp"}:
            return jsonify({"error": "channel must be 'sms' or 'whatsapp'"}), 400
        res = send_farmer_notification(
            user=g.user,
            channel=channel,
            template_key=template_key,
            category=template_key,
            language="kn" if lang == "kn" else "en",
            custom_body=payload.get("message"),
            idempotency_key=payload.get("idempotency_key"),
        )
        if res.get("skipped"):
            return jsonify({"ok": False, "skipped": True, "reason": res.get("reason")}), 400
        log_row = res["log"]
        return jsonify({"ok": res["ok"], "log": _serialize_notification_log(log_row)}), 201 if res["ok"] else 502
    except Exception as exc:
        current_app.logger.exception("Test notification failed")
        db.session.rollback()
        return jsonify({"error": f"Test notification failed: {exc}"}), 500


@main_bp.route("/api/notifications/send", methods=["POST"])
@admin_required
def api_notifications_send():
    try:
        payload = request.get_json(silent=True) or {}
        channel = (payload.get("channel") or "sms").strip().lower()
        lang = (payload.get("language") or "en").strip().lower()
        template_key = (payload.get("template_key") or "announcement").strip()
        custom_body = (payload.get("message") or "").strip() or None
        user_ids = payload.get("user_ids") or []
        confirm_bulk = bool(payload.get("confirm_bulk", False))
        scheduled_at = None
        if payload.get("scheduled_for"):
            try:
                scheduled_at = datetime.fromisoformat(str(payload["scheduled_for"]).replace("Z", ""))
            except ValueError:
                return jsonify({"error": "Invalid scheduled_for ISO timestamp"}), 400

        if channel not in {"sms", "whatsapp"}:
            return jsonify({"error": "channel must be 'sms' or 'whatsapp'"}), 400

        if user_ids:
            targets = User.query.filter(User.id.in_(user_ids)).all()
        else:
            targets = User.query.filter_by(is_active=True).all()

        if len(targets) > 1 and not confirm_bulk:
            return jsonify({"error": "Bulk announcement requires confirm_bulk=true confirmation."}), 400

        sent_count = 0
        skipped_count = 0
        failed_count = 0
        batch_stamp = datetime.utcnow().strftime("%Y%m%d%H%M%S")
        for u in targets:
            idem = payload.get("idempotency_key")
            if idem and len(targets) > 1:
                idem = f"{idem}:{u.id}"
            elif not idem:
                idem = f"admin:{template_key}:{channel}:{u.id}:{batch_stamp}" if len(targets) > 1 else None
            r = send_farmer_notification(
                user=u,
                channel=channel,
                template_key=template_key,
                category=template_key,
                language=lang,
                custom_body=custom_body,
                idempotency_key=idem,
                scheduled_for=scheduled_at,
            )
            if r.get("skipped"):
                skipped_count += 1
            elif r.get("ok"):
                sent_count += 1
            else:
                failed_count += 1

        return jsonify({
            "ok": True,
            "targeted": len(targets),
            "sent": sent_count,
            "skipped": skipped_count,
            "failed": failed_count,
        })
    except Exception as exc:
        current_app.logger.exception("Admin notification send failed")
        db.session.rollback()
        return jsonify({"error": f"Failed to send notifications: {exc}"}), 500


@main_bp.route("/api/webhooks/sms", methods=["POST"])
def api_webhook_sms():
    try:
        raw_body = request.get_data() or b""
        sig = request.headers.get("X-SMS-Signature") or request.headers.get("X-Webhook-Signature")
        sig_ok = verify_sms_signature(raw_body, sig)
        payload = request.get_json(silent=True) or request.form.to_dict() or {}
        ext_id = str(payload.get("message_id") or payload.get("MessageSid") or payload.get("request_id") or "")
        status = str(payload.get("status") or payload.get("MessageStatus") or "delivered")
        if not sig_ok:
            process_webhook_status("sms", ext_id, status, payload, signature_valid=False)
            return jsonify({"error": "Invalid webhook signature"}), 403
        updated = process_webhook_status("sms", ext_id, status, payload, signature_valid=True)
        return jsonify({"ok": True, "matched": bool(updated), "status": status})
    except Exception as exc:
        current_app.logger.exception("SMS webhook processing error")
        db.session.rollback()
        return jsonify({"error": str(exc)}), 500


@main_bp.route("/api/webhooks/whatsapp", methods=["GET", "POST"])
def api_webhook_whatsapp():
    if request.method == "GET":
        mode = request.args.get("hub.mode")
        token = request.args.get("hub.verify_token")
        challenge = request.args.get("hub.challenge", "")
        expected = current_app.config.get("WHATSAPP_WEBHOOK_VERIFY_TOKEN", "")
        if mode == "subscribe" and expected and token == expected:
            return Response(challenge, status=200, mimetype="text/plain")
        return jsonify({"error": "Webhook verification failed"}), 403

    try:
        raw_body = request.get_data() or b""
        sig = request.headers.get("X-Hub-Signature-256")
        sig_ok = verify_whatsapp_signature(raw_body, sig)
        payload = request.get_json(silent=True) or {}
        if not sig_ok:
            process_webhook_status("whatsapp", "", "failed", payload, signature_valid=False)
            return jsonify({"error": "Invalid X-Hub-Signature-256"}), 403

        # Parse Meta Cloud API status update or direct test payload
        ext_id = str(payload.get("message_id") or "")
        status = str(payload.get("status") or "")
        if not ext_id and isinstance(payload.get("entry"), list):
            for ent in payload["entry"]:
                for chg in ent.get("changes", []):
                    for st in (chg.get("value") or {}).get("statuses", []):
                        ext_id = str(st.get("id") or "")
                        status = str(st.get("status") or "delivered")
                        process_webhook_status("whatsapp", ext_id, status, payload, signature_valid=True)
            return jsonify({"ok": True})

        updated = process_webhook_status("whatsapp", ext_id, status or "delivered", payload, signature_valid=True)
        return jsonify({"ok": True, "matched": bool(updated), "status": status or "delivered"})
    except Exception as exc:
        current_app.logger.exception("WhatsApp webhook processing error")
        db.session.rollback()
        return jsonify({"error": str(exc)}), 500


@main_bp.route("/admin/notifications", methods=["GET", "POST"])
@admin_required
def admin_notifications():
    if request.method == "POST":
        action = request.form.get("action", "")
        if action == "create_template":
            t_key = (request.form.get("template_key") or "").strip().lower().replace(" ", "_")
            body_en = (request.form.get("body_en") or "").strip()
            body_kn = (request.form.get("body_kn") or "").strip()
            if not t_key or not body_en or not body_kn:
                flash("Template key, English body, and Kannada body are required.", "danger")
            elif NotificationTemplate.query.filter_by(template_key=t_key).first():
                flash("Template key already exists.", "warning")
            else:
                db.session.add(
                    NotificationTemplate(
                        template_key=t_key,
                        category=request.form.get("category") or "announcement",
                        channel=request.form.get("channel") or "both",
                        dlt_template_id=(request.form.get("dlt_template_id") or "").strip() or None,
                        meta_template_name=(request.form.get("meta_template_name") or "").strip() or None,
                        body_en=body_en,
                        body_kn=body_kn,
                        is_approved=True,
                    )
                )
                db.session.commit()
                flash(f"Template '{t_key}' created.", "success")
        elif action == "retry_failed":
            out = retry_failed_notifications()
            flash(f"Retried {out['retried']} failed messages ({out['succeeded']} succeeded).", "info")
        return redirect(url_for("main.admin_notifications"))

    templates = NotificationTemplate.query.order_by(NotificationTemplate.created_at.desc()).all()
    logs = NotificationLog.query.order_by(NotificationLog.created_at.desc()).limit(50).all()
    farmers = User.query.order_by(User.full_name.asc()).all()
    prefs_map = {p.user_id: p for p in NotificationPreference.query.all()}
    all_logs = NotificationLog.query.all()
    stats = {
        "total": len(all_logs),
        "sms_sent": sum(1 for x in all_logs if x.channel == "sms"),
        "whatsapp_sent": sum(1 for x in all_logs if x.channel == "whatsapp"),
        "delivered": sum(1 for x in all_logs if x.delivery_status in {"delivered", "read", "sent"}),
        "read": sum(1 for x in all_logs if x.delivery_status == "read"),
        "failed": sum(1 for x in all_logs if x.delivery_status == "failed"),
        "pending": sum(1 for x in all_logs if x.delivery_status in {"pending", "queued"}),
    }
    return render_template(
        "admin_notifications.html",
        templates=templates,
        logs=logs,
        farmers=farmers,
        prefs_map=prefs_map,
        stats=stats,
        providers=get_provider_readiness(),
        mask_mobile=mask_mobile_number,
    )


@main_bp.route("/admin/notifications/run-alerts", methods=["POST"])
@admin_required
def admin_run_automatic_alerts():
    from backend.messaging import run_automatic_alert_engine

    res = run_automatic_alert_engine(
        datasets_folder=current_app.config["DATASETS_FOLDER"],
        allow_network=bool(current_app.config.get("ENABLE_LIVE_EXTERNAL_APIS", True)),
    )
    flash(
        f"Automatic Alert Engine checked {res['checked_farmers']} consented farmer(s) and triggered {res['alerts_triggered']} alert(s).",
        "success",
    )
    return redirect(url_for("main.admin_notifications"))


@main_bp.route("/api/notifications/preview")
def api_notifications_preview():
    from backend.messaging import render_bilingual_message

    key = (request.args.get("template_key") or "weather_alert").strip()
    details = (request.args.get("details") or "").strip() or None
    en_txt, _ = render_bilingual_message(key, "en", details=details)
    kn_txt, _ = render_bilingual_message(key, "kn", details=details)
    return jsonify({
        "template_key": key,
        "en": en_txt,
        "kn": kn_txt,
    })


@main_bp.route("/admin/notifications/export.csv")
@admin_required
def admin_notifications_export_csv():
    import csv
    import io

    rows = NotificationLog.query.order_by(NotificationLog.created_at.desc()).all()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["ID", "Message_ID", "Farmer", "Masked_Mobile", "Channel", "Language", "Category", "Status", "Provider", "Created_At", "Delivered_At"])
    for r in rows:
        writer.writerow([
            r.id,
            r.message_id,
            r.user.full_name if r.user else "",
            r.recipient_masked,
            r.channel,
            r.language,
            r.category,
            r.delivery_status,
            r.provider_name,
            r.created_at.isoformat() if r.created_at else "",
            r.delivered_at.isoformat() if r.delivered_at else "",
        ])
    return Response(
        buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=notification_delivery_report.csv"},
    )


@main_bp.route("/api/live/snapshot")
def api_live_snapshot():
    """Return unified live weather, market, rainfall, sync metadata, and AI advisory."""
    from backend.live_sync import get_live_dashboard_snapshot

    district = (request.args.get("district") or "").strip()
    if not district:
        user = getattr(g, "user", None)
        district = user.district if user and user.district else "Bengaluru Urban"
    force = request.args.get("force") == "1"

    snap = get_live_dashboard_snapshot(
        district=district,
        datasets_folder=current_app.config["DATASETS_FOLDER"],
        api_key=current_app.config.get("DATA_GOV_IN_API_KEY", ""),
        openweather_api_key=current_app.config.get("OPENWEATHER_API_KEY", ""),
        allow_network=bool(current_app.config.get("ENABLE_LIVE_EXTERNAL_APIS", True)),
        force_sync=force,
    )
    return jsonify(snap)


@main_bp.route("/api/live/sync", methods=["POST"])
def api_live_sync_now():
    """Trigger immediate live synchronization for market + district weather."""
    from backend.live_sync import get_live_dashboard_snapshot

    payload = request.get_json(silent=True) or {}
    district = (payload.get("district") or request.form.get("district") or "").strip()
    if not district:
        user = getattr(g, "user", None)
        district = user.district if user and user.district else "Bengaluru Urban"

    snap = get_live_dashboard_snapshot(
        district=district,
        datasets_folder=current_app.config["DATASETS_FOLDER"],
        api_key=current_app.config.get("DATA_GOV_IN_API_KEY", ""),
        openweather_api_key=current_app.config.get("OPENWEATHER_API_KEY", ""),
        allow_network=bool(current_app.config.get("ENABLE_LIVE_EXTERNAL_APIS", True)),
        force_sync=True,
    )
    return jsonify({"ok": True, **snap})


@main_bp.route("/api/cron/sync", methods=["GET", "POST"])
def api_cron_sync():
    """Production cron endpoint to refresh Karnataka AGMARKNET market + key district weather."""
    from backend.live_sync import sync_district_weather, sync_market_prices

    allow_net = bool(current_app.config.get("ENABLE_LIVE_EXTERNAL_APIS", True))
    api_key = current_app.config.get("DATA_GOV_IN_API_KEY", "")
    ow_key = current_app.config.get("OPENWEATHER_API_KEY", "")
    ds_folder = current_app.config["DATASETS_FOLDER"]

    mkt_res = sync_market_prices(api_key=api_key, allow_network=allow_net, force=False)
    weather_results = {}
    for dist in ("Bengaluru Urban", "Dakshina Kannada", "Mysuru", "Belagavi", "Raichur"):
        w_res = sync_district_weather(
            district=dist,
            datasets_folder=ds_folder,
            openweather_api_key=ow_key,
            allow_network=allow_net,
            force=False,
        )
        weather_results[dist] = w_res.get("weather_status_label", "UNAVAILABLE")

    return jsonify({"ok": True, "market": mkt_res, "weather": weather_results})


@main_bp.route("/api/live/stream")
def api_live_stream():
    """Server-Sent Events (SSE) endpoint emitting the latest live dashboard snapshot."""
    import json as _json
    from backend.live_sync import get_live_dashboard_snapshot

    district = (request.args.get("district") or "").strip() or "Bengaluru Urban"
    snap = get_live_dashboard_snapshot(
        district=district,
        datasets_folder=current_app.config["DATASETS_FOLDER"],
        api_key=current_app.config.get("DATA_GOV_IN_API_KEY", ""),
        openweather_api_key=current_app.config.get("OPENWEATHER_API_KEY", ""),
        allow_network=bool(current_app.config.get("ENABLE_LIVE_EXTERNAL_APIS", True)),
        force_sync=False,
    )

    def _generate():
        yield f"event: live_update\ndata: {_json.dumps(snap)}\n\n"

    return Response(_generate(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache"})


EQUIPMENT_CATEGORIES = [
    "Tractor",
    "Power Tiller",
    "Paddy Harvester",
    "Combine Harvester",
    "Rotavator",
    "Seed Drill",
    "Sprayer",
    "Thresher",
    "Other",
]


@main_bp.route("/equipment", methods=["GET", "POST"])
def equipment_rental():
    from werkzeug.utils import secure_filename
    from backend.models import EquipmentBooking, EquipmentListing, EquipmentProvider

    # Ensure zero demo records ever exist
    EquipmentListing.query.filter_by(is_demo=True).delete()
    db.session.commit()

    user = getattr(g, "user", None)
    my_provider = EquipmentProvider.query.filter_by(user_id=user.id).first() if user else None

    if request.method == "POST":
        if not user:
            flash("Please login to register as an equipment provider or publish equipment.", "warning")
            return redirect(url_for("main.login"))

        action = request.form.get("action", "add_listing")

        if action == "register_provider":
            owner_name = (request.form.get("owner_name") or user.full_name or "").strip()
            business_name = (request.form.get("business_name") or "").strip()
            contact_phone = (request.form.get("contact_phone") or user.mobile_number or "").strip()
            district = (request.form.get("district") or user.district or "Mysuru").strip()
            taluk = (request.form.get("taluk") or "").strip()
            village = (request.form.get("village") or "").strip()
            phone_confirm = request.form.get("phone_verified") == "on"
            digits = "".join(ch for ch in contact_phone if ch.isdigit())

            try:
                lat_val = float(request.form.get("latitude")) if request.form.get("latitude") else None
                lng_val = float(request.form.get("longitude")) if request.form.get("longitude") else None
            except ValueError:
                lat_val, lng_val = None, None

            if not owner_name or not business_name or len(digits) < 10 or not phone_confirm:
                flash("Owner name, Business/CHC name, 10-digit mobile number, and phone verification confirmation are required.", "danger")
                return redirect(url_for("main.equipment_rental"))

            if my_provider:
                my_provider.owner_name = owner_name
                my_provider.business_name = business_name
                my_provider.contact_phone = contact_phone
                my_provider.phone_verified = True
                my_provider.is_verified = True
                my_provider.district = district
                my_provider.taluk = taluk or None
                my_provider.village = village or None
                my_provider.latitude = lat_val
                my_provider.longitude = lng_val
            else:
                my_provider = EquipmentProvider(
                    user_id=user.id,
                    owner_name=owner_name,
                    business_name=business_name,
                    contact_phone=contact_phone,
                    phone_verified=True,
                    is_verified=True,
                    district=district,
                    taluk=taluk or None,
                    village=village or None,
                    latitude=lat_val,
                    longitude=lng_val,
                )
                db.session.add(my_provider)
            db.session.commit()
            flash("Equipment provider profile verified and saved!", "success")
            return redirect(url_for("main.equipment_rental"))

        # Publish Equipment Listing
        if not my_provider or not my_provider.is_verified:
            flash("Please register and verify your Equipment Provider / CHC profile first.", "warning")
            return redirect(url_for("main.equipment_rental"))

        name = (request.form.get("equipment_name") or "").strip()
        category = (request.form.get("category") or "Tractor").strip()
        district = (request.form.get("district") or my_provider.district).strip()
        taluk = (request.form.get("taluk") or my_provider.taluk or "").strip()
        village = (request.form.get("village") or my_provider.village or "").strip()
        description = (request.form.get("description") or "").strip()
        avail = (request.form.get("availability_status") or "Available").strip()
        if avail not in ("Available", "Booked", "Temporarily Unavailable"):
            avail = "Available"

        try:
            daily_rate = float(request.form.get("daily_rate_inr") or 0)
            hourly_rate = float(request.form.get("hourly_rate_inr") or 0) or None
            lat_val = float(request.form.get("latitude")) if request.form.get("latitude") else my_provider.latitude
            lng_val = float(request.form.get("longitude")) if request.form.get("longitude") else my_provider.longitude
        except ValueError:
            daily_rate, hourly_rate, lat_val, lng_val = 0, None, None, None

        photo_filename = None
        photo_file = request.files.get("equipment_photo")
        if photo_file and photo_file.filename:
            ext = os.path.splitext(photo_file.filename)[1].lower().lstrip(".")
            if ext in current_app.config.get("ALLOWED_IMAGE_EXTENSIONS", {"jpg", "jpeg", "png", "webp"}):
                eq_dir = os.path.join(current_app.config["UPLOAD_FOLDER"], "equipment")
                os.makedirs(eq_dir, exist_ok=True)
                fname = f"{datetime.utcnow().strftime('%Y%m%d%H%M%S')}_{secure_filename(photo_file.filename)}"
                photo_file.save(os.path.join(eq_dir, fname))
                photo_filename = fname

        if not name or daily_rate <= 0:
            flash("Equipment name and valid daily rental rate are required.", "danger")
        else:
            db.session.add(
                EquipmentListing(
                    user_id=user.id,
                    provider_id=my_provider.id,
                    equipment_name=name,
                    category=category,
                    district=district,
                    taluk=taluk or None,
                    village=village or None,
                    hourly_rate_inr=hourly_rate,
                    daily_rate_inr=daily_rate,
                    owner_name=my_provider.owner_name,
                    business_name=my_provider.business_name,
                    contact_phone=my_provider.contact_phone,
                    availability_status=avail,
                    photo_filename=photo_filename,
                    latitude=lat_val,
                    longitude=lng_val,
                    description=description,
                    is_verified=True,
                    is_demo=False,
                )
            )
            db.session.commit()
            flash("Verified equipment listing published.", "success")
            return redirect(url_for("main.equipment_rental", district=district))

    selected_district = (request.args.get("district") or "").strip()
    selected_taluk = (request.args.get("taluk") or "").strip()
    selected_village = (request.args.get("village") or "").strip()
    selected_category = (request.args.get("category") or "").strip()
    search_q = (request.args.get("q") or "").strip()

    query = EquipmentListing.query.filter_by(is_demo=False, is_verified=True)
    if selected_district:
        query = query.filter(EquipmentListing.district == selected_district)
    if selected_taluk:
        query = query.filter(EquipmentListing.taluk.ilike(f"%{selected_taluk}%"))
    if selected_village:
        query = query.filter(EquipmentListing.village.ilike(f"%{selected_village}%"))
    if selected_category:
        query = query.filter(EquipmentListing.category == selected_category)
    if search_q:
        like_q = f"%{search_q}%"
        query = query.filter(
            EquipmentListing.equipment_name.ilike(like_q)
            | EquipmentListing.description.ilike(like_q)
            | EquipmentListing.business_name.ilike(like_q)
        )

    listings = query.order_by(EquipmentListing.created_at.desc()).all()
    my_listings = EquipmentListing.query.filter_by(user_id=user.id, is_demo=False).all() if user else []
    my_bookings = EquipmentBooking.query.filter_by(farmer_user_id=user.id).order_by(EquipmentBooking.created_at.desc()).all() if user else []
    incoming_bookings = []
    if user and my_listings:
        my_eq_ids = [e.id for e in my_listings]
        incoming_bookings = EquipmentBooking.query.filter(EquipmentBooking.equipment_id.in_(my_eq_ids)).order_by(EquipmentBooking.created_at.desc()).all()

    map_points = [
        {
            "id": item.id,
            "name": item.equipment_name,
            "business": item.business_name or item.owner_name,
            "district": item.district,
            "village": item.village or item.taluk or "",
            "daily_rate": item.daily_rate_inr,
            "status": item.availability_status,
            "lat": item.latitude,
            "lng": item.longitude,
        }
        for item in listings
        if item.latitude is not None and item.longitude is not None
    ]

    all_districts = [d["name"] for d in load_karnataka_districts()]
    return render_template(
        "equipment.html",
        listings=listings,
        my_provider=my_provider,
        my_listings=my_listings,
        my_bookings=my_bookings,
        incoming_bookings=incoming_bookings,
        map_points=map_points,
        all_districts=all_districts,
        selected_district=selected_district,
        selected_taluk=selected_taluk,
        selected_village=selected_village,
        selected_category=selected_category,
        search_q=search_q,
        categories=EQUIPMENT_CATEGORIES,
    )


@main_bp.route("/equipment/<int:eq_id>/availability", methods=["POST"])
@login_required
def equipment_update_availability(eq_id):
    from backend.models import EquipmentListing

    item = EquipmentListing.query.get_or_404(eq_id)
    if item.user_id != g.user.id and not g.user.is_admin:
        abort(403)
    new_status = (request.form.get("availability_status") or "").strip()
    if new_status in ("Available", "Booked", "Temporarily Unavailable"):
        item.availability_status = new_status
        db.session.commit()
        flash(f"Updated '{item.equipment_name}' availability to {new_status}.", "success")
    return redirect(url_for("main.equipment_rental"))


@main_bp.route("/equipment/<int:eq_id>/book", methods=["POST"])
@login_required
def equipment_book(eq_id):
    from backend.messaging import notify_user_on_event
    from backend.models import EquipmentBooking, EquipmentListing

    item = EquipmentListing.query.get_or_404(eq_id)
    if not item.is_verified or item.is_demo:
        flash("Only verified equipment can be booked.", "danger")
        return redirect(url_for("main.equipment_rental"))
    if item.availability_status == "Temporarily Unavailable":
        flash("This equipment is currently temporarily unavailable.", "warning")
        return redirect(url_for("main.equipment_rental"))

    try:
        s_dt = date.fromisoformat((request.form.get("start_date") or "")[:10])
        e_dt = date.fromisoformat((request.form.get("end_date") or "")[:10])
    except ValueError:
        flash("Please select valid start and end booking dates.", "danger")
        return redirect(url_for("main.equipment_rental"))

    if e_dt < s_dt:
        flash("End date cannot be earlier than start date.", "danger")
        return redirect(url_for("main.equipment_rental"))

    # Double-booking check against overlapping Accepted bookings
    overlap = EquipmentBooking.query.filter(
        EquipmentBooking.equipment_id == item.id,
        EquipmentBooking.status == "Accepted",
        EquipmentBooking.start_date <= e_dt,
        EquipmentBooking.end_date >= s_dt,
    ).first()
    if overlap:
        flash(
            f"Already booked from {overlap.start_date.isoformat()} to {overlap.end_date.isoformat()}. Please choose other dates.",
            "danger",
        )
        return redirect(url_for("main.equipment_rental"))

    booking = EquipmentBooking(
        equipment_id=item.id,
        farmer_user_id=g.user.id,
        farmer_name=g.user.full_name,
        farmer_phone=(request.form.get("farmer_phone") or g.user.mobile_number or "").strip() or "Not provided",
        district=(request.form.get("district") or g.user.district or item.district).strip(),
        taluk=(request.form.get("taluk") or getattr(g.user, "taluk", "") or "").strip() or None,
        village=(request.form.get("village") or g.user.village or "").strip() or None,
        start_date=s_dt,
        end_date=e_dt,
        status="Pending",
        notes=(request.form.get("notes") or "").strip() or None,
    )
    db.session.add(booking)
    db.session.commit()

    # Notify farmer & equipment owner if consented
    notify_user_on_event(g.user, "farming_reminder", details=f"Equipment booking #{booking.id} submitted for {item.equipment_name} ({s_dt} to {e_dt}).", event_uid=f"eqb:{booking.id}")
    if item.user_id:
        owner_u = User.query.get(item.user_id)
        if owner_u:
            notify_user_on_event(owner_u, "farming_reminder", details=f"New booking request #{booking.id} for {item.equipment_name} ({s_dt} to {e_dt}).", event_uid=f"eqo:{booking.id}")

    flash(f"Booking request #{booking.id} submitted for {item.equipment_name}.", "success")
    return redirect(url_for("main.equipment_rental"))


@main_bp.route("/equipment/bookings/<int:booking_id>/status", methods=["POST"])
@login_required
def equipment_booking_status(booking_id):
    from backend.messaging import notify_user_on_event
    from backend.models import EquipmentBooking

    booking = EquipmentBooking.query.get_or_404(booking_id)
    eq = booking.equipment
    new_status = (request.form.get("status") or "").strip()

    is_farmer = booking.farmer_user_id == g.user.id
    is_owner = eq.user_id == g.user.id or g.user.is_admin

    if new_status == "Cancelled" and is_farmer and booking.status == "Pending":
        booking.status = "Cancelled"
        db.session.commit()
        flash(f"Booking #{booking.id} cancelled.", "info")
        return redirect(url_for("main.equipment_rental"))

    if new_status in ("Accepted", "Rejected") and is_owner:
        if new_status == "Accepted":
            overlap = EquipmentBooking.query.filter(
                EquipmentBooking.equipment_id == eq.id,
                EquipmentBooking.id != booking.id,
                EquipmentBooking.status == "Accepted",
                EquipmentBooking.start_date <= booking.end_date,
                EquipmentBooking.end_date >= booking.start_date,
            ).first()
            if overlap:
                flash("Cannot accept: dates overlap with another accepted booking.", "danger")
                return redirect(url_for("main.equipment_rental"))
            eq.availability_status = "Booked"
        booking.status = new_status
        db.session.commit()

        farmer_u = User.query.get(booking.farmer_user_id)
        if farmer_u:
            notify_user_on_event(farmer_u, "farming_reminder", details=f"Your booking #{booking.id} for {eq.equipment_name} is now {new_status}.", event_uid=f"eqst:{booking.id}:{new_status}")
        flash(f"Booking #{booking.id} marked as {new_status}.", "success")
        return redirect(url_for("main.equipment_rental"))

    abort(403)


@main_bp.route("/admin/equipment", methods=["GET", "POST"])
@admin_required
def admin_equipment():
    from backend.models import EquipmentBooking, EquipmentListing, EquipmentProvider

    if request.method == "POST":
        pid = request.form.get("provider_id")
        action = request.form.get("action")
        if pid and action in ("verify", "unverify"):
            prov = EquipmentProvider.query.get_or_404(int(pid))
            prov.is_verified = action == "verify"
            EquipmentListing.query.filter_by(provider_id=prov.id).update({"is_verified": prov.is_verified})
            db.session.commit()
            flash(f"Provider '{prov.business_name}' verification updated.", "success")
            return redirect(url_for("main.admin_equipment"))

    providers = EquipmentProvider.query.order_by(EquipmentProvider.created_at.desc()).all()
    listings = EquipmentListing.query.filter_by(is_demo=False).order_by(EquipmentListing.created_at.desc()).all()
    bookings = EquipmentBooking.query.order_by(EquipmentBooking.created_at.desc()).limit(30).all()
    stats = {
        "total_providers": len(providers),
        "verified_providers": sum(1 for p in providers if p.is_verified),
        "total_equipment": len(listings),
        "available_equipment": sum(1 for e in listings if e.availability_status == "Available"),
        "active_bookings": EquipmentBooking.query.filter_by(status="Accepted").count(),
        "pending_requests": EquipmentBooking.query.filter_by(status="Pending").count(),
    }
    return render_template("admin_equipment.html", providers=providers, listings=listings, bookings=bookings, stats=stats)


@main_bp.route("/offline")
def offline_mode():
    return render_template("offline.html")


@main_bp.route("/api/offline/bundle")
def api_offline_bundle():
    user = getattr(g, "user", None)
    recs_out = []
    cal_out = []
    if user:
        recs = Recommendation.query.filter_by(user_id=user.id).order_by(Recommendation.created_at.desc()).limit(10).all()
        for r in recs:
            recs_out.append({
                "id": r.id,
                "district": r.district,
                "season": r.season,
                "soil_type": r.soil_type,
                "top_crop": r.top_crop_name,
                "top_score": r.top_score,
                "created_at": r.created_at.strftime("%Y-%m-%d %H:%M") if r.created_at else "",
            })
        cals = CropCalendarPlan.query.filter_by(user_id=user.id).order_by(CropCalendarPlan.created_at.desc()).limit(10).all()
        for c in cals:
            cal_out.append({
                "id": c.id,
                "crop_name": c.crop_name,
                "district": c.district,
                "sowing_date": c.start_date.isoformat() if c.start_date else "",
            })
    crops = Crop.query.order_by(Crop.crop_name).limit(20).all()
    return jsonify({
        "saved_at_utc": datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
        "authenticated": bool(user),
        "farmer_name": user.full_name if user else "Guest Farmer",
        "recommendations": recs_out,
        "calendar_plans": cal_out,
        "crops_reference": [
            {"crop_name": c.crop_name, "water_requirement": c.water_requirement, "duration_days": c.growing_duration_days}
            for c in crops
        ],
    })


@main_bp.route("/api/offline/sync", methods=["POST"])
def api_offline_sync():
    user = getattr(g, "user", None)
    if not user:
        return jsonify({"error": "Login required to synchronize offline actions."}), 401
    payload = request.get_json(silent=True) or {}
    queued = payload.get("queued_plans") or []
    synced = 0
    for item in queued:
        crop_name = (item.get("crop_name") or "").strip()
        sow_str = (item.get("sowing_date") or "").strip()
        if not crop_name or not sow_str:
            continue
        try:
            sow_dt = date.fromisoformat(sow_str[:10])
        except ValueError:
            continue
        db.session.add(
            CropCalendarPlan(
                user_id=user.id,
                crop_name=crop_name,
                district=(item.get("district") or user.district or "Mysuru").strip(),
                start_date=sow_dt,
            )
        )
        synced += 1
    db.session.commit()
    return jsonify({"ok": True, "synced_count": synced})


@main_bp.route("/live-location")
def live_location_page():
    user = getattr(g, "user", None)
    saved_locations = []
    if user:
        from backend.models import FarmLocation
        saved_locations = FarmLocation.query.filter_by(user_id=user.id).order_by(FarmLocation.updated_at.desc()).all()
    all_districts = [d["name"] for d in load_karnataka_districts()]
    return render_template("live_location.html", saved_locations=saved_locations, all_districts=all_districts)


@main_bp.route("/api/location/analyze", methods=["POST"])
def api_location_analyze():
    from backend.live_location import build_location_intelligence

    payload = request.get_json(silent=True) or {}
    try:
        lat = float(payload.get("latitude"))
        lng = float(payload.get("longitude"))
    except (TypeError, ValueError):
        return jsonify({"error": "Valid latitude and longitude are required."}), 400
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
        return jsonify({"error": "Coordinates out of valid WGS84 bounds."}), 400

    res = build_location_intelligence(
        lat=lat,
        lng=lng,
        datasets_folder=current_app.config["DATASETS_FOLDER"],
        allow_network=bool(current_app.config.get("ENABLE_LIVE_EXTERNAL_APIS", True)),
    )
    return jsonify({"ok": True, **res})


@main_bp.route("/api/location/farms")
def api_location_farms():
    from backend.models import FarmLocation

    user = getattr(g, "user", None)
    if not user:
        return jsonify({"error": "Login required to view saved private farm coordinates."}), 401
    rows = FarmLocation.query.filter_by(user_id=user.id).order_by(FarmLocation.updated_at.desc()).all()
    return jsonify({
        "locations": [
            {
                "id": r.id,
                "label": r.label,
                "district": r.district,
                "latitude": r.latitude,
                "longitude": r.longitude,
                "accuracy_m": r.accuracy_m,
                "updated_at": r.updated_at.strftime("%Y-%m-%d %H:%M UTC") if r.updated_at else None,
            }
            for r in rows
        ]
    })


@main_bp.route("/api/location/save", methods=["POST"])
def api_location_save():
    from backend.live_location import identify_nearest_district
    from backend.models import FarmLocation

    user = getattr(g, "user", None)
    if not user:
        return jsonify({"error": "Login required to save farm location."}), 401
    payload = request.get_json(silent=True) or {}
    if not payload.get("consent_granted"):
        return jsonify({"error": "Explicit location consent is required before saving coordinates."}), 400
    try:
        lat = float(payload.get("latitude"))
        lng = float(payload.get("longitude"))
    except (TypeError, ValueError):
        return jsonify({"error": "Valid latitude and longitude are required."}), 400
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
        return jsonify({"error": "Coordinates out of valid range."}), 400

    label = (payload.get("label") or "My Farm").strip()[:120] or "My Farm"
    acc = payload.get("accuracy_m")
    loc_id = payload.get("id")
    dist_name, _ = identify_nearest_district(lat, lng, current_app.config["DATASETS_FOLDER"])

    row = None
    if loc_id:
        row = FarmLocation.query.filter_by(id=int(loc_id), user_id=user.id).first()
    if row:
        row.label = label
        row.district = dist_name
        row.latitude = lat
        row.longitude = lng
        row.accuracy_m = float(acc) if acc is not None else None
        row.consent_granted = True
    else:
        row = FarmLocation(
            user_id=user.id,
            label=label,
            district=dist_name,
            latitude=lat,
            longitude=lng,
            accuracy_m=float(acc) if acc is not None else None,
            consent_granted=True,
        )
        db.session.add(row)
    db.session.commit()
    return jsonify({
        "ok": True,
        "location": {
            "id": row.id,
            "label": row.label,
            "district": row.district,
            "latitude": row.latitude,
            "longitude": row.longitude,
            "accuracy_m": row.accuracy_m,
        },
    })


@main_bp.route("/api/location/<int:loc_id>", methods=["DELETE"])
def api_location_delete(loc_id):
    from backend.models import FarmLocation

    user = getattr(g, "user", None)
    if not user:
        return jsonify({"error": "Login required."}), 401
    row = FarmLocation.query.filter_by(id=loc_id, user_id=user.id).first()
    if not row:
        return jsonify({"error": "Saved location not found."}), 404
    db.session.delete(row)
    db.session.commit()
    return jsonify({"ok": True, "deleted_id": loc_id})


@main_bp.route("/farm-monitoring")
def farm_monitoring_page():
    user = getattr(g, "user", None)
    saved_locations = []
    if user:
        from backend.models import FarmLocation
        saved_locations = FarmLocation.query.filter_by(user_id=user.id).order_by(FarmLocation.updated_at.desc()).all()
    return render_template("farm_monitoring.html", saved_locations=saved_locations)


@main_bp.route("/api/farm-monitoring", methods=["POST"])
def api_farm_monitoring():
    from backend.live_satellite import fetch_sentinel2_scenes, fetch_vegetation_indicators

    payload = request.get_json(silent=True) or {}
    try:
        lat = float(payload.get("latitude"))
        lng = float(payload.get("longitude"))
    except (TypeError, ValueError):
        return jsonify({"error": "Valid latitude and longitude are required."}), 400
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
        return jsonify({"error": "Coordinates out of bounds."}), 400

    allow_net = bool(current_app.config.get("ENABLE_LIVE_EXTERNAL_APIS", True))
    sat = fetch_sentinel2_scenes(lat, lng, limit=6, allow_network=allow_net)
    veg = fetch_vegetation_indicators(lat, lng, allow_network=allow_net)
    return jsonify({"ok": True, "latitude": lat, "longitude": lng, "satellite": sat, "vegetation": veg})


@main_bp.route("/api/central-status")
def api_central_status():
    """Unified Central Live Data System status across all external providers and database feeds."""
    from backend.models import SyncStatus

    feeds = SyncStatus.query.order_by(SyncStatus.feed_name).all()
    has_agmarknet_key = bool(current_app.config.get("DATA_GOV_IN_API_KEY"))
    has_openweather_key = bool(current_app.config.get("OPENWEATHER_API_KEY"))
    return jsonify({
        "providers": {
            "open_meteo_weather": {"configured": True, "requires_key": False, "status": "LIVE"},
            "open_meteo_archive_era5": {"configured": True, "requires_key": False, "status": "HISTORICAL / LIVE YTD"},
            "agmarknet_data_gov_in": {
                "configured": has_agmarknet_key,
                "requires_key": True,
                "env_var": "DATA_GOV_IN_API_KEY",
                "status": "READY" if has_agmarknet_key else "MISSING CREDENTIAL",
            },
            "openstreetmap_overpass": {"configured": True, "requires_key": False, "status": "LIVE ON-DEMAND"},
            "planetary_computer_sentinel2": {"configured": True, "requires_key": False, "status": "LATEST AVAILABLE / HISTORICAL"},
            "openweathermap_backup": {
                "configured": has_openweather_key,
                "requires_key": True,
                "env_var": "OPENWEATHER_API_KEY",
                "status": "READY" if has_openweather_key else "OPTIONAL",
            },
        },
        "sync_feeds": [
            {
                "feed_name": f.feed_name,
                "status_label": f.status_label,
                "source_name": f.source_name,
                "last_sync_at": f.last_sync_at.strftime("%Y-%m-%d %H:%M UTC") if f.last_sync_at else None,
                "last_success_at": f.last_success_at.strftime("%Y-%m-%d %H:%M UTC") if f.last_success_at else None,
                "latest_record_date": f.latest_record_date,
                "error_message": f.error_message,
            }
            for f in feeds
        ],
    })


@main_bp.route("/preferences", methods=["GET", "POST"])
@login_required
def farmer_preferences():
    from backend.messaging import (
        get_channel_categories,
        get_or_create_preference,
        get_preference_crops,
        get_provider_readiness,
        mask_mobile_number,
        record_consent,
        unsubscribe_user,
    )

    user = g.user
    pref = get_or_create_preference(user)

    if request.method == "POST":
        action = request.form.get("action", "save_preferences")
        if action == "unsubscribe_all":
            unsubscribe_user(user)
            flash("You have been opted out of all WhatsApp and SMS notifications.", "info")
            return redirect(url_for("main.farmer_preferences"))

        if action == "add_reminder":
            crop_name = (request.form.get("reminder_crop") or "").strip()
            rem_date_str = (request.form.get("reminder_date") or "").strip()
            rem_notes = (request.form.get("reminder_notes") or "").strip()
            if not crop_name or not rem_date_str:
                flash("Crop name and reminder date are required.", "danger")
            else:
                try:
                    rem_dt = date.fromisoformat(rem_date_str[:10])
                    db.session.add(
                        CropCalendarPlan(
                            user_id=user.id,
                            crop_name=crop_name,
                            district=user.district or "Mysuru",
                            start_date=rem_dt,
                            notes=rem_notes or None,
                        )
                    )
                    db.session.commit()
                    flash(f"Crop reminder scheduled for {crop_name} on {rem_dt.isoformat()}.", "success")
                except ValueError:
                    flash("Invalid reminder date format.", "danger")
            return redirect(url_for("main.farmer_preferences"))

        # Update Farmer Profile
        full_name = (request.form.get("full_name") or "").strip()
        mobile = (request.form.get("mobile_number") or "").strip()
        district = (request.form.get("district") or user.district or "Mysuru").strip()
        taluk = (request.form.get("taluk") or "").strip()
        village = (request.form.get("village") or "").strip()
        if full_name:
            user.full_name = full_name
        if mobile:
            user.mobile_number = mobile
        user.district = district
        user.taluk = taluk or None
        user.village = village or None

        # Preferred language (Kannada / English)
        pref_lang = "kn" if request.form.get("preferred_language") == "kn" else "en"
        user.preferred_language = pref_lang
        pref.preferred_language = pref_lang

        # Selected crops
        selected_crops = [c.strip() for c in request.form.getlist("preferred_crops") if c.strip()]
        pref.preferred_crops_json = json.dumps(selected_crops)

        # Independent WhatsApp & SMS category toggles
        wa_cats = []
        if request.form.get("wa_weather") == "on":
            wa_cats.extend(["weather_alert", "heavy_rainfall", "temperature_alert"])
        if request.form.get("wa_market") == "on":
            wa_cats.append("market_alert")
        if request.form.get("wa_crop") == "on":
            wa_cats.extend(["crop_sowing", "irrigation_reminder", "farming_reminder", "crop_recommendation"])

        sms_cats = []
        if request.form.get("sms_weather") == "on":
            sms_cats.extend(["weather_alert", "heavy_rainfall", "temperature_alert"])
        if request.form.get("sms_market") == "on":
            sms_cats.append("market_alert")
        if request.form.get("sms_crop") == "on":
            sms_cats.extend(["crop_sowing", "irrigation_reminder", "farming_reminder", "crop_recommendation"])

        pref.categories_json = json.dumps({"whatsapp": wa_cats, "sms": sms_cats})

        # Explicit WhatsApp & SMS consent + channel enablement
        wa_consent = request.form.get("whatsapp_consent") == "on"
        sms_consent = request.form.get("sms_consent") == "on"
        if wa_consent or sms_consent:
            pref.mobile_verified = True
        record_consent(user, "whatsapp", wa_consent, source="preferences_page")
        record_consent(user, "sms", sms_consent, source="preferences_page")
        db.session.commit()
        flash("Farmer alert preferences saved successfully.", "success")
        return redirect(url_for("main.farmer_preferences"))

    wa_cats_set = set(get_channel_categories(pref, "whatsapp"))
    sms_cats_set = set(get_channel_categories(pref, "sms"))
    selected_crops = get_preference_crops(pref)
    all_districts = [d["name"] for d in load_karnataka_districts()]
    all_crops = [c.crop_name for c in Crop.query.order_by(Crop.crop_name).all()]
    reminders = CropCalendarPlan.query.filter_by(user_id=user.id).order_by(CropCalendarPlan.start_date.asc()).all()
    logs = NotificationLog.query.filter_by(user_id=user.id).order_by(NotificationLog.created_at.desc()).limit(25).all()

    return render_template(
        "preferences.html",
        pref=pref,
        wa_cats=wa_cats_set,
        sms_cats=sms_cats_set,
        selected_crops=selected_crops,
        all_districts=all_districts,
        all_crops=all_crops,
        reminders=reminders,
        logs=logs,
        providers=get_provider_readiness(),
        mask_mobile=mask_mobile_number,
    )
