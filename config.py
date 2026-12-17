import hashlib
import os
import secrets
from datetime import timedelta
from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

IS_VERCEL = bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"))

_raw_db_url = os.environ.get("DATABASE_URL", "").strip()
if _raw_db_url.startswith("postgres://"):
    _raw_db_url = _raw_db_url.replace("postgres://", "postgresql://", 1)

if IS_VERCEL and (
    not _raw_db_url
    or (_raw_db_url.startswith("sqlite:///") and not _raw_db_url.startswith("sqlite:////tmp"))
):
    _default_db_uri = "sqlite:////tmp/crop_planner.db"
else:
    _default_db_uri = _raw_db_url or f"sqlite:///{os.path.join(BASE_DIR, 'instance', 'crop_planner.db')}"


def _resolve_secret_key() -> str:
    env_key = os.environ.get("SECRET_KEY", "").strip()
    if env_key:
        return env_key
    if IS_VERCEL:
        # Stable fallback across serverless cold starts when SECRET_KEY is not yet configured in Vercel
        seed_material = "|".join([
            os.environ.get("VERCEL_PROJECT_ID", ""),
            os.environ.get("VERCEL_URL", ""),
            os.environ.get("VERCEL_GIT_COMMIT_SHA", "crop-choice-planner"),
        ])
        return hashlib.sha256(seed_material.encode("utf-8")).hexdigest()
    return secrets.token_hex(32)


class Config:
    """Base application configuration."""

    IS_VERCEL = IS_VERCEL
    SECRET_KEY = _resolve_secret_key()
    SQLALCHEMY_DATABASE_URI = _default_db_uri
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = (
        {"pool_pre_ping": True, "pool_recycle": 300}
        if _default_db_uri.startswith("postgresql")
        else {}
    )

    # Session & Cookie Security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "false").lower() == "true"
    PERMANENT_SESSION_LIFETIME = timedelta(days=14)

    # CSRF & Forms
    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = 3600

    # File Upload Constraints (Vercel only allows writes in /tmp)
    UPLOAD_FOLDER = "/tmp/uploads" if IS_VERCEL else os.path.join(BASE_DIR, "uploads")
    DATASETS_FOLDER = os.path.join(BASE_DIR, "datasets")
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5 MB max upload
    ALLOWED_UPLOAD_EXTENSIONS = {"csv"}

    # External APIs (optional — falls back to local datasets with clear labelling)
    OPENWEATHER_API_KEY = os.environ.get("OPENWEATHER_API_KEY", "")
    DATA_GOV_IN_API_KEY = os.environ.get("DATA_GOV_IN_API_KEY", "")
    PLANT_ID_API_KEY = os.environ.get("PLANT_ID_API_KEY", "")
    ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}

    # SMS & WhatsApp Messaging Configuration (server-side secrets only)
    MESSAGING_TEST_MODE = os.environ.get("MESSAGING_TEST_MODE", "false").lower() == "true"
    MSG91_AUTH_KEY = os.environ.get("MSG91_AUTH_KEY", "")
    MSG91_SENDER_ID = os.environ.get("MSG91_SENDER_ID", "CRPPLN")
    MSG91_DLT_ENTITY_ID = os.environ.get("MSG91_DLT_ENTITY_ID", "")
    TWILIO_ACCOUNT_SID = os.environ.get("TWILIO_ACCOUNT_SID", "")
    TWILIO_AUTH_TOKEN = os.environ.get("TWILIO_AUTH_TOKEN", "")
    TWILIO_SMS_FROM = os.environ.get("TWILIO_SMS_FROM", "")
    WHATSAPP_ACCESS_TOKEN = os.environ.get("WHATSAPP_ACCESS_TOKEN", "")
    WHATSAPP_PHONE_NUMBER_ID = os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "")
    WHATSAPP_WEBHOOK_VERIFY_TOKEN = os.environ.get("WHATSAPP_WEBHOOK_VERIFY_TOKEN", "")
    WHATSAPP_APP_SECRET = os.environ.get("WHATSAPP_APP_SECRET", "")
    SMS_WEBHOOK_SECRET = os.environ.get("SMS_WEBHOOK_SECRET", "")

    # Admin Bootstrap (only created if explicitly provided via environment or CLI seed)
    ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "")
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")

    # Pagination
    ITEMS_PER_PAGE = 10

    # Data freshness threshold (days) before warning user that dataset may be outdated
    DATA_STALE_DAYS = int(os.environ.get("DATA_STALE_DAYS", "365"))


class DevelopmentConfig(Config):
    DEBUG = True


class TestingConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    WTF_CSRF_ENABLED = False
    SESSION_COOKIE_SECURE = False


class ProductionConfig(Config):
    DEBUG = False
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "true").lower() == "true"


config_by_name = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}
