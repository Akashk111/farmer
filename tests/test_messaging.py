from unittest.mock import patch
from backend.messaging import retry_failed_notifications
from backend.models import NotificationLog
from tests.test_routes import login_as_admin, login_as_farmer


def test_consent_and_unverified_mobile_blocks_send(client, farmer_user):
    """Scenario 5: Unverified/unconsented farmer cannot receive SMS or WhatsApp."""
    login_as_farmer(client)
    r = client.post("/api/notifications/test", json={"channel": "sms", "language": "en"})
    assert r.status_code == 400
    assert r.get_json()["skipped"] is True

    # Grant SMS + WhatsApp consent and verify mobile ownership
    c_sms = client.post(
        "/api/notifications/consent",
        json={"channel": "sms", "consented": True, "verify_mobile": True},
    )
    assert c_sms.status_code == 200
    assert c_sms.get_json()["mobile_verified"] is True
    assert c_sms.get_json()["sms_enabled"] is True

    c_wa = client.post(
        "/api/notifications/consent",
        json={"channel": "whatsapp", "consented": True, "verify_mobile": True},
    )
    assert c_wa.status_code == 200
    assert c_wa.get_json()["whatsapp_enabled"] is True


def test_sms_and_whatsapp_bilingual_en_kn_and_history_and_dedup(client, farmer_user):
    """Scenarios 1, 2, 3, 4, 9, 10: SMS & WhatsApp in EN + KN, duplicate prevention, masked history."""
    login_as_farmer(client)
    client.put(
        "/api/notifications/preferences",
        json={"sms_enabled": True, "whatsapp_enabled": True, "verify_mobile": True, "preferred_language": "kn"},
    )

    # 1. SMS English
    r1 = client.post("/api/notifications/test", json={"channel": "sms", "language": "en", "template_key": "crop_recommendation"})
    assert r1.status_code == 201
    assert "Your crop recommendation is ready" in r1.get_json()["log"]["message_body"]

    # 2. SMS Kannada
    r2 = client.post("/api/notifications/test", json={"channel": "sms", "language": "kn", "template_key": "weather_alert"})
    assert r2.status_code == 201
    assert "ಹವಾಮಾನ ಮಾಹಿತಿ" in r2.get_json()["log"]["message_body"]

    # 3. WhatsApp English
    r3 = client.post("/api/notifications/test", json={"channel": "whatsapp", "language": "en", "template_key": "market_alert"})
    assert r3.status_code == 201
    assert "Market price update" in r3.get_json()["log"]["message_body"]

    # 4. WhatsApp Kannada
    r4 = client.post("/api/notifications/test", json={"channel": "whatsapp", "language": "kn", "template_key": "crop_recommendation"})
    assert r4.status_code == 201
    assert "ನಿಮ್ಮ ಬೆಳೆ ಶಿಫಾರಸು" in r4.get_json()["log"]["message_body"]

    # 9. Duplicate prevention via idempotency_key
    d1 = client.post("/api/notifications/test", json={"channel": "sms", "language": "en", "idempotency_key": "dup-key-1"})
    assert d1.status_code == 201
    d2 = client.post("/api/notifications/test", json={"channel": "sms", "language": "en", "idempotency_key": "dup-key-1"})
    assert d2.status_code == 400
    assert d2.get_json()["reason"] == "duplicate_prevented"

    # 10. Overview & History with masked mobile
    ov = client.get("/api/notifications").get_json()
    assert ov["overview"]["total_sent"] == 5
    assert ov["overview"]["sms_sent"] == 3
    assert ov["overview"]["whatsapp_sent"] == 2

    hist = client.get("/api/notifications/history").get_json()
    assert hist["count"] == 5
    assert all("*" in h["recipient_masked"] and "9845098450" not in h["recipient_masked"] for h in hist["history"])


def test_unsubscribe_and_webhooks_and_failed_retry(client, app, farmer_user):
    """Scenarios 6, 7, 8: Unsubscribe, SMS/WhatsApp webhooks, and failed message retry."""
    login_as_farmer(client)
    client.put(
        "/api/notifications/preferences",
        json={"sms_enabled": True, "whatsapp_enabled": True, "verify_mobile": True},
    )

    wa_resp = client.post("/api/notifications/test", json={"channel": "whatsapp", "language": "en"})
    msg_id = wa_resp.get_json()["log"]["message_id"]

    # 7. WhatsApp webhook updates delivery -> read
    wh = client.post("/api/webhooks/whatsapp", json={"message_id": msg_id, "status": "read"})
    assert wh.status_code == 200
    assert wh.get_json()["matched"] is True

    sms_resp = client.post("/api/notifications/test", json={"channel": "sms", "language": "en"})
    sms_id = sms_resp.get_json()["log"]["message_id"]
    wh_sms = client.post("/api/webhooks/sms", json={"message_id": sms_id, "status": "delivered"})
    assert wh_sms.status_code == 200
    assert wh_sms.get_json()["matched"] is True

    with app.app_context():
        assert NotificationLog.query.filter_by(message_id=msg_id).first().delivery_status == "read"
        assert NotificationLog.query.filter_by(message_id=sms_id).first().delivery_status == "delivered"

    # 8. Failed message handling & retry
    with patch("backend.messaging._dispatch_sms_provider", return_value={
        "ok": False, "status": "failed", "provider": "MSG91", "message_id": "fail_1", "response": "Timeout"
    }):
        fail_r = client.post("/api/notifications/test", json={"channel": "sms", "language": "en"})
        assert fail_r.status_code == 502

    with app.app_context():
        res = retry_failed_notifications()
        assert res["retried"] == 1
        assert res["succeeded"] == 1

    # 6. Unsubscribe withdraws consent immediately
    unsub = client.post("/api/notifications/unsubscribe", json={})
    assert unsub.status_code == 200
    assert unsub.get_json()["sms_enabled"] is False
    assert unsub.get_json()["whatsapp_enabled"] is False

    blocked = client.post("/api/notifications/test", json={"channel": "sms", "language": "en"})
    assert blocked.status_code == 400


def test_admin_notifications_and_recommendation_auto_trigger(client, farmer_user, admin_user):
    """Scenarios 11 & 12: Admin bulk confirmation, CSV export, dashboard UI, and auto-trigger."""
    login_as_farmer(client)
    client.put(
        "/api/notifications/preferences",
        json={"sms_enabled": True, "whatsapp_enabled": True, "verify_mobile": True, "preferred_language": "kn"},
    )
    # Trigger automatic notification via /api/recommendations
    rec_resp = client.post(
        "/api/recommendations",
        json={"district": "Udupi", "season": "Kharif", "soil_type": "Lateritic", "soil_ph": 5.5},
    )
    assert rec_resp.status_code == 201
    hist = client.get("/api/notifications/history").get_json()
    assert hist["count"] >= 2  # both SMS and WhatsApp auto-triggered

    dash = client.get("/dashboard")
    assert dash.status_code == 200
    assert b"SMS &amp; WhatsApp Notification Centre" in dash.data

    # Admin bulk send requires confirm_bulk=true
    client.get("/logout")
    login_as_admin(client)
    no_confirm = client.post("/api/notifications/send", json={"channel": "sms", "language": "en"})
    assert no_confirm.status_code == 400

    ok_bulk = client.post("/api/notifications/send", json={"channel": "sms", "language": "kn", "confirm_bulk": True})
    assert ok_bulk.status_code == 200
    assert ok_bulk.get_json()["sent"] >= 1

    adm_page = client.get("/admin/notifications")
    assert adm_page.status_code == 200
    assert b"SMS &amp; WhatsApp Notification Manager" in adm_page.data

    csv_resp = client.get("/admin/notifications/export.csv")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.mimetype
