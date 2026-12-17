from datetime import datetime, date
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(120), nullable=False)
    mobile_number = db.Column(db.String(20), unique=True, nullable=False, index=True)
    email = db.Column(db.String(150), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    district = db.Column(db.String(80), nullable=False, default="Dakshina Kannada")
    village = db.Column(db.String(120), nullable=True)
    preferred_language = db.Column(db.String(10), nullable=False, default="en")
    role = db.Column(db.String(20), nullable=False, default="farmer")  # 'farmer' or 'admin'
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    farms = db.relationship("Farm", backref="owner", lazy=True, cascade="all, delete-orphan")
    recommendations = db.relationship(
        "Recommendation", backref="user", lazy=True, cascade="all, delete-orphan"
    )
    notifications = db.relationship(
        "Notification", backref="user", lazy=True, cascade="all, delete-orphan"
    )

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password, method="pbkdf2:sha256")

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


class Farm(db.Model):
    __tablename__ = "farms"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    farm_name = db.Column(db.String(120), nullable=False)
    state = db.Column(db.String(80), nullable=False, default="Karnataka")
    district = db.Column(db.String(80), nullable=False, index=True)
    taluk = db.Column(db.String(80), nullable=True)
    village = db.Column(db.String(120), nullable=True)
    land_area = db.Column(db.Float, nullable=False)
    land_area_unit = db.Column(db.String(20), nullable=False, default="Acre")

    # Soil & Water fields kept nullable so missing data stays NULL, never 0
    soil_type = db.Column(db.String(60), nullable=True)
    soil_ph = db.Column(db.Float, nullable=True)
    soil_fertility = db.Column(db.String(30), nullable=True)  # Low / Medium / High
    nitrogen = db.Column(db.Float, nullable=True)  # kg/ha
    phosphorus = db.Column(db.Float, nullable=True)  # kg/ha
    potassium = db.Column(db.Float, nullable=True)  # kg/ha
    irrigation_availability = db.Column(db.String(20), nullable=True)  # Low / Medium / High
    water_source = db.Column(db.String(60), nullable=True)
    previous_crop = db.Column(db.String(80), nullable=True)

    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    recommendations = db.relationship("Recommendation", backref="farm", lazy=True)

    @property
    def area_in_acres(self) -> float:
        unit = (self.land_area_unit or "Acre").lower()
        if unit == "hectare":
            return round(self.land_area * 2.47105, 2)
        if unit == "gunta":
            return round(self.land_area / 40.0, 2)
        if unit == "cent":
            return round(self.land_area / 100.0, 2)
        return round(self.land_area, 2)


class Crop(db.Model):
    __tablename__ = "crops"

    id = db.Column(db.Integer, primary_key=True)
    crop_code = db.Column(db.String(30), unique=True, nullable=False)
    crop_name = db.Column(db.String(100), unique=True, nullable=False, index=True)
    crop_name_kn = db.Column(db.String(100), nullable=True)
    scientific_name = db.Column(db.String(120), nullable=False)
    category = db.Column(db.String(60), nullable=False)
    suitable_soil_types = db.Column(db.String(255), nullable=False)  # pipe-delimited
    min_ph = db.Column(db.Float, nullable=False)
    max_ph = db.Column(db.Float, nullable=False)
    suitable_seasons = db.Column(db.String(120), nullable=False)  # pipe-delimited
    min_rainfall_mm = db.Column(db.Float, nullable=False)
    max_rainfall_mm = db.Column(db.Float, nullable=False)
    water_requirement = db.Column(db.String(20), nullable=False)  # Low / Medium / High
    growing_duration_days = db.Column(db.Integer, nullable=False)
    min_temp_c = db.Column(db.Float, nullable=True)
    max_temp_c = db.Column(db.Float, nullable=True)
    n_req_kg_ha = db.Column(db.Float, nullable=True)
    p_req_kg_ha = db.Column(db.Float, nullable=True)
    k_req_kg_ha = db.Column(db.Float, nullable=True)
    suitable_districts = db.Column(db.String(255), nullable=False)  # pipe-delimited
    production_risk = db.Column(db.Float, nullable=False, default=0.3)  # 0.0 to 1.0 (higher = riskier)
    market_risk = db.Column(db.Float, nullable=False, default=0.3)  # 0.0 to 1.0 (higher = riskier)
    estimated_cost_per_acre_inr = db.Column(db.Float, nullable=True)  # Indicative demo cost in INR/acre
    description = db.Column(db.Text, nullable=False)
    description_kn = db.Column(db.Text, nullable=True)
    image_filename = db.Column(db.String(120), nullable=True)
    data_source = db.Column(db.String(200), nullable=False)
    last_updated = db.Column(db.Date, nullable=False, default=date.today)

    def soil_list(self) -> list[str]:
        return [s.strip() for s in (self.suitable_soil_types or "").split("|") if s.strip()]

    def season_list(self) -> list[str]:
        return [s.strip() for s in (self.suitable_seasons or "").split("|") if s.strip()]

    def district_list(self) -> list[str]:
        return [d.strip() for d in (self.suitable_districts or "").split("|") if d.strip()]


class SoilData(db.Model):
    __tablename__ = "soil_data"

    id = db.Column(db.Integer, primary_key=True)
    district = db.Column(db.String(80), nullable=False, index=True)
    taluk = db.Column(db.String(80), nullable=True, index=True)
    dominant_soil_type = db.Column(db.String(60), nullable=False)
    soil_ph = db.Column(db.Float, nullable=True)
    nitrogen_kg_ha = db.Column(db.Float, nullable=True)
    phosphorus_kg_ha = db.Column(db.Float, nullable=True)
    potassium_kg_ha = db.Column(db.Float, nullable=True)
    organic_carbon_pct = db.Column(db.Float, nullable=True)
    fertility_level = db.Column(db.String(30), nullable=True)
    data_source = db.Column(db.String(200), nullable=False)
    collection_date = db.Column(db.Date, nullable=True)
    last_updated = db.Column(db.Date, nullable=False, default=date.today)


class RainfallData(db.Model):
    __tablename__ = "rainfall_data"

    id = db.Column(db.Integer, primary_key=True)
    district = db.Column(db.String(80), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False)
    month = db.Column(db.Integer, nullable=False)
    season = db.Column(db.String(30), nullable=False)
    rainfall_mm = db.Column(db.Float, nullable=True)
    normal_rainfall_mm = db.Column(db.Float, nullable=True)
    rainy_days = db.Column(db.Integer, nullable=True)
    avg_temp_c = db.Column(db.Float, nullable=True)
    data_source = db.Column(db.String(200), nullable=False)
    last_updated = db.Column(db.Date, nullable=False, default=date.today)


class MarketPrice(db.Model):
    __tablename__ = "market_prices"

    id = db.Column(db.Integer, primary_key=True)
    crop_name = db.Column(db.String(100), nullable=False, index=True)
    variety = db.Column(db.String(80), nullable=True)
    grade = db.Column(db.String(60), nullable=True)
    market_name = db.Column(db.String(120), nullable=False, index=True)
    district = db.Column(db.String(80), nullable=False, index=True)
    state = db.Column(db.String(80), nullable=False, default="Karnataka", index=True)
    recorded_date = db.Column(db.Date, nullable=False, index=True)
    min_price_inr_qtl = db.Column(db.Float, nullable=True)
    max_price_inr_qtl = db.Column(db.Float, nullable=True)
    modal_price_inr_qtl = db.Column(db.Float, nullable=True)
    unit = db.Column(db.String(40), nullable=False, default="INR/Quintal")
    data_source = db.Column(db.String(200), nullable=False)
    is_live = db.Column(db.Boolean, nullable=False, default=False)


class Recommendation(db.Model):
    __tablename__ = "recommendations"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    farm_id = db.Column(db.Integer, db.ForeignKey("farms.id", ondelete="SET NULL"), nullable=True)
    state = db.Column(db.String(80), nullable=False, default="Karnataka")
    district = db.Column(db.String(80), nullable=False)
    taluk = db.Column(db.String(80), nullable=True)
    season = db.Column(db.String(30), nullable=False)
    water_availability = db.Column(db.String(20), nullable=True)
    land_size = db.Column(db.Float, nullable=True)
    land_unit = db.Column(db.String(20), nullable=True)
    expected_rainfall_mm = db.Column(db.Float, nullable=True)
    historical_rainfall_mm = db.Column(db.Float, nullable=True)

    # Snapshot of soil inputs (kept NULL if missing)
    soil_type = db.Column(db.String(60), nullable=True)
    soil_ph = db.Column(db.Float, nullable=True)
    nitrogen = db.Column(db.Float, nullable=True)
    phosphorus = db.Column(db.Float, nullable=True)
    potassium = db.Column(db.Float, nullable=True)

    data_completeness_pct = db.Column(db.Float, nullable=False)
    missing_fields_json = db.Column(db.Text, nullable=False, default="[]")
    is_provisional = db.Column(db.Boolean, nullable=False, default=False)
    weights_snapshot_json = db.Column(db.Text, nullable=False, default="{}")
    top_crop_name = db.Column(db.String(100), nullable=True)
    top_score = db.Column(db.Float, nullable=True)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    details = db.relationship(
        "RecommendationDetail",
        backref="recommendation",
        lazy=True,
        cascade="all, delete-orphan",
        order_by="RecommendationDetail.rank_position",
    )


class RecommendationDetail(db.Model):
    __tablename__ = "recommendation_details"

    id = db.Column(db.Integer, primary_key=True)
    recommendation_id = db.Column(
        db.Integer, db.ForeignKey("recommendations.id", ondelete="CASCADE"), nullable=False
    )
    crop_id = db.Column(db.Integer, db.ForeignKey("crops.id", ondelete="CASCADE"), nullable=False)
    rank_position = db.Column(db.Integer, nullable=False)
    final_score = db.Column(db.Float, nullable=False)
    soil_score = db.Column(db.Float, nullable=True)
    season_score = db.Column(db.Float, nullable=True)
    water_score = db.Column(db.Float, nullable=True)
    risk_score = db.Column(db.Float, nullable=True)
    suitability_label = db.Column(db.String(40), nullable=False)
    risk_category = db.Column(db.String(30), nullable=False)
    data_completeness_pct = db.Column(db.Float, nullable=False)
    reasons_json = db.Column(db.Text, nullable=False, default="[]")
    limitations_json = db.Column(db.Text, nullable=False, default="[]")
    explanation_en = db.Column(db.Text, nullable=False)
    explanation_kn = db.Column(db.Text, nullable=False)

    crop = db.relationship("Crop")


class DataSource(db.Model):
    __tablename__ = "data_sources"

    id = db.Column(db.Integer, primary_key=True)
    dataset_name = db.Column(db.String(150), unique=True, nullable=False)
    source_organization = db.Column(db.String(180), nullable=False)
    source_url = db.Column(db.String(255), nullable=False)
    collection_date = db.Column(db.Date, nullable=False)
    last_updated = db.Column(db.Date, nullable=False)
    measurement_unit = db.Column(db.String(120), nullable=False)
    geographic_coverage = db.Column(db.String(150), nullable=False)
    quality_status = db.Column(db.String(100), nullable=False)
    notes = db.Column(db.Text, nullable=True)


class DatasetUpload(db.Model):
    __tablename__ = "dataset_uploads"

    id = db.Column(db.Integer, primary_key=True)
    dataset_type = db.Column(db.String(40), nullable=False)  # crops, soil, rainfall, market
    filename = db.Column(db.String(200), nullable=False)
    uploaded_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    rows_processed = db.Column(db.Integer, nullable=False, default=0)
    validation_status = db.Column(db.String(30), nullable=False)  # Valid / Rejected
    validation_message = db.Column(db.Text, nullable=True)
    uploaded_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    uploaded_by = db.relationship("User")


class ScoringWeight(db.Model):
    __tablename__ = "scoring_weights"

    id = db.Column(db.Integer, primary_key=True)
    soil_weight = db.Column(db.Float, nullable=False, default=0.30)
    season_weight = db.Column(db.Float, nullable=False, default=0.25)
    water_weight = db.Column(db.Float, nullable=False, default=0.25)
    risk_weight = db.Column(db.Float, nullable=False, default=0.20)
    updated_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class Notification(db.Model):
    __tablename__ = "notifications"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=True)
    title = db.Column(db.String(150), nullable=False)
    title_kn = db.Column(db.String(150), nullable=True)
    message = db.Column(db.Text, nullable=False)
    message_kn = db.Column(db.Text, nullable=True)
    category = db.Column(db.String(40), nullable=False, default="advisory")  # advisory / warning / system
    is_read = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class FarmCultivationLog(db.Model):
    __tablename__ = "farm_cultivation_logs"

    id = db.Column(db.Integer, primary_key=True)
    farm_id = db.Column(db.Integer, db.ForeignKey("farms.id", ondelete="CASCADE"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    crop_name = db.Column(db.String(100), nullable=False)
    season = db.Column(db.String(30), nullable=False, default="Kharif")
    area_acres = db.Column(db.Float, nullable=True)
    planting_date = db.Column(db.Date, nullable=True)
    harvest_date = db.Column(db.Date, nullable=True)
    expenses_inr = db.Column(db.Float, nullable=True)
    harvest_qty_qtl = db.Column(db.Float, nullable=True)
    status = db.Column(db.String(30), nullable=False, default="Active")
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    farm = db.relationship("Farm", backref=db.backref("cultivation_logs", lazy=True, cascade="all, delete-orphan"))


class FarmIrrigationLog(db.Model):
    __tablename__ = "farm_irrigation_logs"

    id = db.Column(db.Integer, primary_key=True)
    farm_id = db.Column(db.Integer, db.ForeignKey("farms.id", ondelete="CASCADE"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    crop_name = db.Column(db.String(100), nullable=False)
    irrigation_date = db.Column(db.Date, nullable=False, default=date.today)
    method = db.Column(db.String(60), nullable=False, default="Drip")
    duration_hours = db.Column(db.Float, nullable=True)
    water_mm = db.Column(db.Float, nullable=True)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    farm = db.relationship("Farm", backref=db.backref("irrigation_logs", lazy=True, cascade="all, delete-orphan"))


class CropCalendarPlan(db.Model):
    __tablename__ = "crop_calendar_plans"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    crop_name = db.Column(db.String(100), nullable=False)
    district = db.Column(db.String(80), nullable=False)
    start_date = db.Column(db.Date, nullable=False)
    duration_days = db.Column(db.Integer, nullable=False, default=115)
    stages_json = db.Column(db.Text, nullable=False, default="[]")
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class CommunityPost(db.Model):
    __tablename__ = "community_posts"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title = db.Column(db.String(180), nullable=False)
    category = db.Column(db.String(50), nullable=False, default="Question")
    district = db.Column(db.String(80), nullable=True)
    body = db.Column(db.Text, nullable=False)
    photo_filename = db.Column(db.String(200), nullable=True)
    is_hidden = db.Column(db.Boolean, nullable=False, default=False)
    report_count = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    author = db.relationship("User")
    comments = db.relationship(
        "CommunityComment",
        backref="post",
        lazy=True,
        cascade="all, delete-orphan",
        order_by="CommunityComment.created_at.asc()",
    )


class CommunityComment(db.Model):
    __tablename__ = "community_comments"

    id = db.Column(db.Integer, primary_key=True)
    post_id = db.Column(db.Integer, db.ForeignKey("community_posts.id", ondelete="CASCADE"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    body = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    author = db.relationship("User")


class CommunityReport(db.Model):
    __tablename__ = "community_reports"

    id = db.Column(db.Integer, primary_key=True)
    post_id = db.Column(db.Integer, db.ForeignKey("community_posts.id", ondelete="CASCADE"), nullable=False)
    reporter_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reason = db.Column(db.String(200), nullable=False)
    status = db.Column(db.String(30), nullable=False, default="Open")
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    post = db.relationship("CommunityPost")


class NotificationPreference(db.Model):
    __tablename__ = "notification_preferences"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    sms_enabled = db.Column(db.Boolean, nullable=False, default=False)
    whatsapp_enabled = db.Column(db.Boolean, nullable=False, default=False)
    preferred_language = db.Column(db.String(10), nullable=False, default="en")
    categories_json = db.Column(db.Text, nullable=False, default='["crop_recommendation","weather_alert","market_alert","farming_reminder","announcement"]')
    preferred_crops_json = db.Column(db.Text, nullable=False, default="[]")
    mobile_verified = db.Column(db.Boolean, nullable=False, default=False)
    verified_at = db.Column(db.DateTime, nullable=True)
    unsubscribed_at = db.Column(db.DateTime, nullable=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = db.relationship("User", backref=db.backref("notification_preference", uselist=False, cascade="all, delete-orphan"))


class NotificationTemplate(db.Model):
    __tablename__ = "notification_templates"

    id = db.Column(db.Integer, primary_key=True)
    template_key = db.Column(db.String(80), unique=True, nullable=False, index=True)
    category = db.Column(db.String(50), nullable=False, default="announcement")
    channel = db.Column(db.String(20), nullable=False, default="both")  # sms / whatsapp / both
    dlt_template_id = db.Column(db.String(80), nullable=True)
    meta_template_name = db.Column(db.String(100), nullable=True)
    body_en = db.Column(db.Text, nullable=False)
    body_kn = db.Column(db.Text, nullable=False)
    is_approved = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class NotificationConsent(db.Model):
    __tablename__ = "notification_consents"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    channel = db.Column(db.String(20), nullable=False)  # sms / whatsapp
    consented = db.Column(db.Boolean, nullable=False, default=False)
    consent_source = db.Column(db.String(80), nullable=False, default="dashboard_settings")
    ip_address = db.Column(db.String(64), nullable=True)
    recorded_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    withdrawn_at = db.Column(db.DateTime, nullable=True)

    user = db.relationship("User")


class NotificationLog(db.Model):
    __tablename__ = "notification_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    message_id = db.Column(db.String(120), nullable=False, index=True)
    idempotency_key = db.Column(db.String(160), unique=True, nullable=True, index=True)
    channel = db.Column(db.String(20), nullable=False, index=True)  # sms / whatsapp
    language = db.Column(db.String(10), nullable=False, default="en")
    category = db.Column(db.String(50), nullable=False, default="advisory")
    template_id = db.Column(db.Integer, db.ForeignKey("notification_templates.id", ondelete="SET NULL"), nullable=True)
    recipient_masked = db.Column(db.String(30), nullable=False)
    message_body = db.Column(db.Text, nullable=False)
    delivery_status = db.Column(db.String(30), nullable=False, default="pending", index=True)  # pending/queued/sent/delivered/read/failed
    provider_name = db.Column(db.String(50), nullable=False, default="unconfigured")
    provider_response = db.Column(db.Text, nullable=True)
    retry_count = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)
    delivered_at = db.Column(db.DateTime, nullable=True)

    user = db.relationship("User")
    template = db.relationship("NotificationTemplate")


class NotificationQueue(db.Model):
    __tablename__ = "notification_queue"

    id = db.Column(db.Integer, primary_key=True)
    log_id = db.Column(db.Integer, db.ForeignKey("notification_logs.id", ondelete="CASCADE"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    channel = db.Column(db.String(20), nullable=False)
    payload_json = db.Column(db.Text, nullable=False, default="{}")
    status = db.Column(db.String(30), nullable=False, default="pending", index=True)  # pending/processing/completed/failed
    attempts = db.Column(db.Integer, nullable=False, default=0)
    max_attempts = db.Column(db.Integer, nullable=False, default=3)
    scheduled_for = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    next_retry_at = db.Column(db.DateTime, nullable=True)
    last_error = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    log = db.relationship("NotificationLog")


class ProviderWebhookEvent(db.Model):
    __tablename__ = "provider_webhook_events"

    id = db.Column(db.Integer, primary_key=True)
    provider = db.Column(db.String(40), nullable=False)
    event_type = db.Column(db.String(60), nullable=False)
    external_message_id = db.Column(db.String(120), nullable=True, index=True)
    signature_valid = db.Column(db.Boolean, nullable=False, default=False)
    payload_json = db.Column(db.Text, nullable=False, default="{}")
    received_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class SyncStatus(db.Model):
    __tablename__ = "sync_status"

    id = db.Column(db.Integer, primary_key=True)
    feed_name = db.Column(db.String(100), unique=True, nullable=False, index=True)
    status_label = db.Column(db.String(20), nullable=False, default="UNAVAILABLE")  # LIVE/DELAYED/HISTORICAL/FORECAST/UNAVAILABLE
    source_name = db.Column(db.String(160), nullable=False, default="")
    last_sync_at = db.Column(db.DateTime, nullable=True)
    last_success_at = db.Column(db.DateTime, nullable=True)
    records_synced = db.Column(db.Integer, nullable=False, default=0)
    latest_record_date = db.Column(db.String(40), nullable=True)
    error_message = db.Column(db.Text, nullable=True)
    payload_json = db.Column(db.Text, nullable=False, default="{}")


class EquipmentProvider(db.Model):
    __tablename__ = "equipment_providers"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    owner_name = db.Column(db.String(100), nullable=False)
    business_name = db.Column(db.String(140), nullable=False)
    contact_phone = db.Column(db.String(20), nullable=False)
    phone_verified = db.Column(db.Boolean, nullable=False, default=False)
    is_verified = db.Column(db.Boolean, nullable=False, default=False)
    district = db.Column(db.String(80), nullable=False, index=True)
    taluk = db.Column(db.String(80), nullable=True)
    village = db.Column(db.String(120), nullable=True)
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class EquipmentListing(db.Model):
    __tablename__ = "equipment_listings"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    provider_id = db.Column(db.Integer, db.ForeignKey("equipment_providers.id", ondelete="SET NULL"), nullable=True)
    equipment_name = db.Column(db.String(120), nullable=False)
    category = db.Column(db.String(60), nullable=False, default="Tractor")
    district = db.Column(db.String(80), nullable=False, index=True)
    taluk = db.Column(db.String(80), nullable=True)
    village = db.Column(db.String(120), nullable=True)
    hourly_rate_inr = db.Column(db.Float, nullable=True)
    daily_rate_inr = db.Column(db.Float, nullable=False)
    owner_name = db.Column(db.String(100), nullable=False)
    business_name = db.Column(db.String(140), nullable=True)
    contact_phone = db.Column(db.String(20), nullable=False)
    availability_status = db.Column(db.String(30), nullable=False, default="Available")  # Available / Booked / Temporarily Unavailable
    photo_filename = db.Column(db.String(240), nullable=True)
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    description = db.Column(db.Text, nullable=True)
    is_verified = db.Column(db.Boolean, nullable=False, default=False)
    is_demo = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class EquipmentBooking(db.Model):
    __tablename__ = "equipment_bookings"

    id = db.Column(db.Integer, primary_key=True)
    equipment_id = db.Column(db.Integer, db.ForeignKey("equipment_listings.id", ondelete="CASCADE"), nullable=False, index=True)
    farmer_user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    farmer_name = db.Column(db.String(100), nullable=False)
    farmer_phone = db.Column(db.String(20), nullable=False)
    district = db.Column(db.String(80), nullable=False)
    taluk = db.Column(db.String(80), nullable=True)
    village = db.Column(db.String(120), nullable=True)
    start_date = db.Column(db.Date, nullable=False, index=True)
    end_date = db.Column(db.Date, nullable=False, index=True)
    status = db.Column(db.String(20), nullable=False, default="Pending")  # Pending / Accepted / Rejected / Cancelled / Completed
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    equipment = db.relationship("EquipmentListing", backref=db.backref("bookings", lazy=True, cascade="all, delete-orphan"))


class FarmLocation(db.Model):
    __tablename__ = "farm_locations"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    farm_id = db.Column(db.Integer, db.ForeignKey("farms.id", ondelete="SET NULL"), nullable=True)
    label = db.Column(db.String(120), nullable=False, default="My Farm")
    district = db.Column(db.String(80), nullable=True)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    accuracy_m = db.Column(db.Float, nullable=True)
    consent_granted = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
