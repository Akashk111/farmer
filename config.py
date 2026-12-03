import os
import secrets
from datetime import timedelta
from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

_raw_db_url = os.environ.get("DATABASE_URL", "").strip()
if _raw_db_url.startswith("postgres://"):
    _raw_db_url = _raw_db_url.replace("postgres://", "postgresql://", 1)


class Config:
    """Base application configuration."""

    SECRET_KEY = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
    SQLALCHEMY_DATABASE_URI = _raw_db_url or f"sqlite:///{os.path.join(BASE_DIR, 'instance', 'crop_planner.db')}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Session & Cookie Security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "false").lower() == "true"
    PERMANENT_SESSION_LIFETIME = timedelta(days=14)

    # CSRF & Forms
    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = 3600

    # File Upload Constraints
    UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
    DATASETS_FOLDER = os.path.join(BASE_DIR, "datasets")
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5 MB max upload
    ALLOWED_UPLOAD_EXTENSIONS = {"csv"}

    # External APIs (optional — falls back to local datasets with clear labelling)
    OPENWEATHER_API_KEY = os.environ.get("OPENWEATHER_API_KEY", "")
    DATA_GOV_IN_API_KEY = os.environ.get("DATA_GOV_IN_API_KEY", "")
    PLANT_ID_API_KEY = os.environ.get("PLANT_ID_API_KEY", "")
    ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}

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
    SESSION_COOKIE_SECURE = True


config_by_name = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}
