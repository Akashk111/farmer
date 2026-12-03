import os
from typing import Optional
import click
from flask import Flask, render_template
from flask_wtf.csrf import CSRFProtect
from werkzeug.middleware.proxy_fix import ProxyFix

from config import config_by_name
from backend.models import db, User
from backend.auth import load_logged_in_user
from backend.routes import main_bp
from backend.seed import seed_initial_data

csrf = CSRFProtect()


def create_app(config_name: Optional[str] = None) -> Flask:
    env_name = config_name or os.environ.get("FLASK_ENV", "development")
    cfg_cls = config_by_name.get(env_name, config_by_name["development"])

    app = Flask(
        __name__,
        template_folder=os.path.join("frontend", "templates"),
        static_folder=os.path.join("frontend", "static"),
    )
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)
    app.config.from_object(cfg_cls)

    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    os.makedirs(os.path.join(app.config["UPLOAD_FOLDER"], "disease"), exist_ok=True)
    os.makedirs(os.path.join(app.config["UPLOAD_FOLDER"], "community"), exist_ok=True)
    os.makedirs(os.path.join(os.path.dirname(__file__), "instance"), exist_ok=True)

    db.init_app(app)
    csrf.init_app(app)

    app.before_request(load_logged_in_user)
    app.register_blueprint(main_bp)

    @app.errorhandler(403)
    def forbidden(err):
        return render_template("error.html", code=403, title="Access Denied", message="You do not have permission to access this resource."), 403

    @app.errorhandler(404)
    def not_found(err):
        return render_template("error.html", code=404, title="Page Not Found", message="The requested page or record could not be found."), 404

    @app.errorhandler(413)
    def too_large(err):
        return render_template("error.html", code=413, title="File Too Large", message="Uploaded file exceeds the 5 MB limit."), 413

    @app.errorhandler(500)
    def server_error(err):
        return render_template("error.html", code=500, title="Server Error", message="An unexpected server error occurred."), 500

    with app.app_context():
        db.create_all()
        # Safe lightweight column migration for existing SQLite databases
        from sqlalchemy import inspect, text
        insp = inspect(db.engine)
        crop_cols = {c["name"] for c in insp.get_columns("crops")}
        if "estimated_cost_per_acre_inr" not in crop_cols:
            db.session.execute(text("ALTER TABLE crops ADD COLUMN estimated_cost_per_acre_inr FLOAT"))
            db.session.commit()
        rec_cols = {c["name"] for c in insp.get_columns("recommendations")}
        if "land_size" not in rec_cols:
            db.session.execute(text("ALTER TABLE recommendations ADD COLUMN land_size FLOAT"))
            db.session.execute(text("ALTER TABLE recommendations ADD COLUMN land_unit VARCHAR(20)"))
            db.session.commit()
        seed_initial_data(app.config["DATASETS_FOLDER"], app.config)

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

    return app


app = create_app()


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)), debug=app.config.get("DEBUG", False))
