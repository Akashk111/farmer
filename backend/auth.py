from functools import wraps
from flask import session, redirect, url_for, flash, request, jsonify, g, abort
from sqlalchemy.exc import SQLAlchemyError
from backend.models import db, User


def get_current_user():
    uid = session.get("user_id")
    if not uid:
        return None
    try:
        return db.session.get(User, uid)
    except SQLAlchemyError:
        db.session.rollback()
        return None


def load_logged_in_user():
    g.user = get_current_user()
    if g.user and not session.get("lang"):
        session["lang"] = g.user.preferred_language or "en"


def login_user_session(user: User, remember: bool = False) -> None:
    session.clear()
    session["user_id"] = user.id
    session["user_role"] = user.role
    session["lang"] = user.preferred_language or "en"
    session.permanent = bool(remember)


def logout_user_session() -> None:
    lang = session.get("lang", "en")
    session.clear()
    session["lang"] = lang


def login_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if getattr(g, "user", None) is None:
            if request.path.startswith("/api/"):
                return jsonify({"error": "Authentication required."}), 401
            flash("Please log in to access this page.", "warning")
            return redirect(url_for("main.login", next=request.path))
        return view(*args, **kwargs)

    return wrapped_view


def admin_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if getattr(g, "user", None) is None:
            if request.path.startswith("/api/"):
                return jsonify({"error": "Authentication required."}), 401
            flash("Please log in as an administrator.", "warning")
            return redirect(url_for("main.login", next=request.path))
        if not g.user.is_admin:
            if request.path.startswith("/api/"):
                return jsonify({"error": "Administrator privileges required."}), 403
            abort(403)
        return view(*args, **kwargs)

    return wrapped_view
