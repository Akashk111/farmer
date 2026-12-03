from backend.models import User


def test_farmer_registration_and_duplicate_prevention(client, app):
    """Scenario 1: Farmer registration succeeds and blocks duplicate email/mobile."""
    resp = client.post(
        "/register",
        data={
            "full_name": "Kavitha Rao",
            "mobile_number": "9845112233",
            "email": "kavitha@farm.in",
            "district": "Dakshina Kannada",
            "village": "Puttur",
            "preferred_language": "kn",
            "password": "Password123",
            "confirm_password": "Password123",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"Registration successful" in resp.data

    with app.app_context():
        u = User.query.filter_by(email="kavitha@farm.in").first()
        assert u is not None
        assert u.role == "farmer"
        assert u.password_hash != "Password123"

    # Duplicate email attempt
    dup = client.post(
        "/register",
        data={
            "full_name": "Kavitha Duplicate",
            "mobile_number": "9845112299",
            "email": "kavitha@farm.in",
            "district": "Dakshina Kannada",
            "password": "Password123",
            "confirm_password": "Password123",
        },
    )
    assert dup.status_code == 400


def test_farmer_login_valid_and_invalid(client, farmer_user):
    """Scenarios 2 & 3: Valid email/mobile login works; invalid password fails with 401."""
    bad = client.post(
        "/login",
        data={"identifier": "farmer@test.local", "password": "WrongPassword"},
    )
    assert bad.status_code == 401
    assert b"Invalid email/mobile number or password" in bad.data

    # Login with mobile number
    good = client.post(
        "/login",
        data={"identifier": "9845098450", "password": "FarmerPass123", "remember_me": "on"},
        follow_redirects=True,
    )
    assert good.status_code == 200
    assert b"Test Farmer" in good.data


def test_unauthorized_admin_access_blocked(client, farmer_user, admin_user):
    """Scenario 16: Farmers and anonymous visitors cannot access admin endpoints."""
    anon = client.get("/admin")
    assert anon.status_code == 302
    assert "/login" in anon.location

    client.post("/login", data={"identifier": "farmer@test.local", "password": "FarmerPass123"})
    for path in ["/admin", "/admin/crops", "/admin/data"]:
        resp = client.get(path)
        assert resp.status_code == 403

    client.get("/logout")
    client.post("/login", data={"identifier": "admin@test.local", "password": "AdminPass123"})
    ok = client.get("/admin")
    assert ok.status_code == 200
    assert b"Administrator Dashboard" in ok.data


def test_csrf_protection_enforced_when_enabled():
    """Verify Flask-WTF rejects POST requests missing a CSRF token when enabled."""
    from app import create_app
    prod_like = create_app("testing")
    prod_like.config["WTF_CSRF_ENABLED"] = True
    c = prod_like.test_client()
    resp = c.post("/login", data={"identifier": "x", "password": "y"})
    assert resp.status_code == 400
