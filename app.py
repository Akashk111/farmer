import os
from typing import Optional
import click
from flask import Flask, jsonify, render_template, request
from flask_wtf.csrf import CSRFProtect
from sqlalchemy import inspect, text
from werkzeug.middleware.proxy_fix import ProxyFix

from config import config_by_name
from backend.models import db, User
from backend.auth import load_logged_in_user
from backend.routes import main_bp
from backend.seed import seed_initial_data

csrf = CSRFProtect()
BASE_DIR = os.path.abspath(os.path.dirname(__file__))


def _ensure_writable_dirs(app: Flask) -> None:
    """Create upload and local SQLite directories without crashing on read-only serverless filesystems."""
    upload_dir = app.config["UPLOAD_FOLDER"]
    try:
        os.makedirs(upload_dir, exist_ok=True)
        os.makedirs(os.path.join(upload_dir, "disease"), exist_ok=True)
        os.makedirs(os.path.join(upload_dir, "community"), exist_ok=True)
    except OSError:
        fallback_upload = "/tmp/uploads"
        app.config["UPLOAD_FOLDER"] = fallback_upload
        os.makedirs(fallback_upload, exist_ok=True)
        os.makedirs(os.path.join(fallback_upload, "disease"), exist_ok=True)
        os.makedirs(os.path.join(fallback_upload, "community"), exist_ok=True)

    db_uri = app.config.get("SQLALCHEMY_DATABASE_URI", "")
    if "instance" in db_uri and not app.config.get("IS_VERCEL"):
        try:
            os.makedirs(os.path.join(BASE_DIR, "instance"), exist_ok=True)
        except OSError:
            app.logger.warning("Could not create local instance directory; continuing with configured DB URI.")


def ensure_db_initialized(app: Flask) -> None:
    """Idempotently create tables, apply lightweight migrations, and seed reference datasets."""
    if app.extensions.get("db_initialized"):
        return
    with app.app_context():
        db.create_all()
        # Safe lightweight column migration for existing SQLite/Postgres databases
        insp = inspect(db.engine)
        if insp.has_table("crops"):
            crop_cols = {c["name"] for c in insp.get_columns("crops")}
            if "estimated_cost_per_acre_inr" not in crop_cols:
                db.session.execute(text("ALTER TABLE crops ADD COLUMN estimated_cost_per_acre_inr FLOAT"))
                db.session.commit()
        if insp.has_table("recommendations"):
            rec_cols = {c["name"] for c in insp.get_columns("recommendations")}
            if "land_size" not in rec_cols:
                db.session.execute(text("ALTER TABLE recommendations ADD COLUMN land_size FLOAT"))
                db.session.execute(text("ALTER TABLE recommendations ADD COLUMN land_unit VARCHAR(20)"))
                db.session.commit()
        if insp.has_table("market_prices"):
            mkt_cols = {c["name"] for c in insp.get_columns("market_prices")}
            if "state" not in mkt_cols:
                db.session.execute(text("ALTER TABLE market_prices ADD COLUMN state VARCHAR(80) NOT NULL DEFAULT 'Karnataka'"))
                db.session.commit()
            if "variety" not in mkt_cols:
                db.session.execute(text("ALTER TABLE market_prices ADD COLUMN variety VARCHAR(80)"))
                db.session.commit()
            if "grade" not in mkt_cols:
                db.session.execute(text("ALTER TABLE market_prices ADD COLUMN grade VARCHAR(60)"))
                db.session.commit()
            if "is_live" not in mkt_cols:
                db.session.execute(text("ALTER TABLE market_prices ADD COLUMN is_live BOOLEAN NOT NULL DEFAULT 0"))
                db.session.commit()
        if insp.has_table("equipment_listings"):
            eq_cols = {c["name"] for c in insp.get_columns("equipment_listings")}
            for col_name, col_def in (
                ("provider_id", "INTEGER"),
                ("village", "VARCHAR(120)"),
                ("business_name", "VARCHAR(140)"),
                ("photo_filename", "VARCHAR(240)"),
                ("latitude", "FLOAT"),
                ("longitude", "FLOAT"),
                ("is_verified", "BOOLEAN NOT NULL DEFAULT 0"),
            ):
                if col_name not in eq_cols:
                    db.session.execute(text(f"ALTER TABLE equipment_listings ADD COLUMN {col_name} {col_def}"))
            db.session.execute(text("DELETE FROM equipment_listings WHERE is_demo = 1"))
            db.session.commit()
        seed_initial_data(app.config["DATASETS_FOLDER"], app.config)
        app.extensions["db_initialized"] = True


def _render_error_response(app: Flask, code: int, title: str, message: str):
    if request.path.startswith("/api/"):
        return jsonify({"error": message, "code": code}), code
    try:
        return render_template("error.html", code=code, title=title, message=message), code
    except Exception:
        app.logger.exception("Error while rendering error.html for status %s", code)
        return (
            f"<html><body><h1>{code} - {title}</h1><p>{message}</p></body></html>",
            code,
            {"Content-Type": "text/html; charset=utf-8"},
        )


def create_app(config_name: Optional[str] = None, app: Optional[Flask] = None) -> Flask:
    env_name = (
        config_name
        or os.environ.get("FLASK_ENV")
        or ("production" if os.environ.get("VERCEL_ENV") == "production" else "development")
    )
    cfg_cls = config_by_name.get(env_name, config_by_name["development"])

    if app is None:
        app = Flask(
            __name__,
            template_folder=os.path.join(BASE_DIR, "frontend", "templates"),
            static_folder=os.path.join(BASE_DIR, "frontend", "static"),
        )
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)
    app.config.from_object(cfg_cls)

    _ensure_writable_dirs(app)

    db.init_app(app)
    csrf.init_app(app)

    @app.before_request
    def _ensure_ready():
        if not app.extensions.get("db_initialized"):
            ensure_db_initialized(app)

    app.before_request(load_logged_in_user)
    app.register_blueprint(main_bp)
    for webhook_ep in ("main.api_webhook_sms", "main.api_webhook_whatsapp", "main.api_cron_sync", "main.api_voice_query"):
        if webhook_ep in app.view_functions:
            csrf.exempt(app.view_functions[webhook_ep])

    @app.errorhandler(403)
    def forbidden(err):
        return _render_error_response(app, 403, "Access Denied", "You do not have permission to access this resource.")

    @app.errorhandler(404)
    def not_found(err):
        return _render_error_response(app, 404, "Page Not Found", "The requested page or record could not be found.")

    @app.errorhandler(413)
    def too_large(err):
        return _render_error_response(app, 413, "File Too Large", "Uploaded file exceeds the 5 MB limit.")

    @app.errorhandler(500)
    def server_error(err):
        app.logger.exception("Unhandled server error on %s", request.path)
        try:
            db.session.rollback()
        except Exception:
            pass
        return _render_error_response(app, 500, "Server Error", "An unexpected server error occurred.")

    try:
        ensure_db_initialized(app)
    except Exception:
        app.logger.exception("Deferred DB initialization failed during app startup; will retry on first request.")
        try:
            with app.app_context():
                db.session.rollback()
        except Exception:
            pass

    @app.cli.command("init-db")
    def init_db_cmd():
        """Initialize database tables and seed reference datasets."""
        db.create_all()
        seed_initial_data(app.config["DATASETS_FOLDER"], app.config)
        click.echo("Database initialized and reference datasets seeded.")

    @app.cli.command("create-admin")
    @click.option("--name", prompt="Admin full name")
    @click.option("--email", prompt="Admin email")
    @click.option("--mobile", prompt="Admin mobile (10 digits)")
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
    def create_admin_cmd(name, email, mobile, password):
        """Create an administrator account securely without hardcoded credentials."""
        email_clean = email.strip().lower()
        if User.query.filter_by(email=email_clean).first():
            click.echo("A user with this email already exists.")
            return
        admin = User(
            full_name=name.strip(),
            email=email_clean,
            mobile_number=mobile.strip(),
            district="Dakshina Kannada",
            role="admin",
        )
        admin.set_password(password)
        db.session.add(admin)
        db.session.commit()
        click.echo(f"Administrator '{admin.email}' created successfully.")

    if not app.config.get("TESTING") and not app.config.get("IS_VERCEL"):
        try:
            from backend.live_sync import start_background_sync_scheduler
            start_background_sync_scheduler(app)
        except Exception:
            app.logger.warning("Could not start background live sync scheduler.")

    return app


app = Flask(
    __name__,
    template_folder=os.path.join(BASE_DIR, "frontend", "templates"),
    static_folder=os.path.join(BASE_DIR, "frontend", "static"),
)
create_app(app=app)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)), debug=app.config.get("DEBUG", False))
