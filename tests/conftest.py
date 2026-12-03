import os
import sys
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app import create_app
from backend.models import db, User


@pytest.fixture()
def app():
    app = create_app("testing")
    with app.app_context():
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def farmer_user(app):
    with app.app_context():
        u = User(
            full_name="Test Farmer",
            mobile_number="9845098450",
            email="farmer@test.local",
            district="Dakshina Kannada",
            village="Bantwal",
            preferred_language="en",
            role="farmer",
        )
        u.set_password("FarmerPass123")
        db.session.add(u)
        db.session.commit()
        return u.id


@pytest.fixture()
def admin_user(app):
    with app.app_context():
        u = User(
            full_name="Test Admin",
            mobile_number="9900099000",
            email="admin@test.local",
            district="Dakshina Kannada",
            role="admin",
        )
        u.set_password("AdminPass123")
        db.session.add(u)
        db.session.commit()
        return u.id
