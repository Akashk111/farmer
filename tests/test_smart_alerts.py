from datetime import date, timedelta

from backend.messaging import record_consent, run_automatic_alert_engine
from backend.models import CropCalendarPlan, MarketPrice, NotificationLog, User, db


def test_bilingual_alert_previews_all_categories(client):
    for key in (
        "weather_alert",
        "heavy_rainfall",
        "temperature_alert",
        "market_alert",
        "crop_sowing",
        "irrigation_reminder",
        "pest_disease",
        "govt_scheme",
    ):
        resp = client.get(f"/api/notifications/preview?template_key={key}")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["en"]
        assert data["kn"]


def test_automatic_alert_engine_market_change_and_sowing_dedup(app, farmer_user):
    with app.app_context():
        user = User.query.get(farmer_user)
        user.district = "Mysuru"
        db.session.commit()
        from backend.messaging import get_or_create_preference
        pref = get_or_create_preference(user)
        pref.mobile_verified = True
        db.session.commit()
        record_consent(user, "sms", True, source="web_test")
        record_consent(user, "whatsapp", True, source="web_test")

        # Two verified market records with >= 5% price jump in Mysuru
        db.session.add_all([
            MarketPrice(
                crop_name="Ragi",
                market_name="Mysuru APMC",
                district="Mysuru",
                state="Karnataka",
                recorded_date=date.today() - timedelta(days=2),
                min_price_inr_qtl=3700,
                max_price_inr_qtl=3950,
                modal_price_inr_qtl=3800,
                data_source="AGMARKNET Live (data.gov.in)",
                is_live=True,
            ),
            MarketPrice(
                crop_name="Ragi",
                market_name="Mysuru APMC",
                district="Mysuru",
                state="Karnataka",
                recorded_date=date.today(),
                min_price_inr_qtl=4000,
                max_price_inr_qtl=4300,
                modal_price_inr_qtl=4200,
                data_source="AGMARKNET Live (data.gov.in)",
                is_live=True,
            ),
            CropCalendarPlan(
                user_id=user.id,
                crop_name="Ragi",
                district="Mysuru",
                start_date=date.today() + timedelta(days=1),
            ),
        ])
        db.session.commit()

        res1 = run_automatic_alert_engine(app.config["DATASETS_FOLDER"], allow_network=False)
        assert res1["checked_farmers"] >= 1
        assert res1["alerts_triggered"] >= 2  # market_alert + crop_sowing across enabled channels

        count_after_first = NotificationLog.query.filter_by(user_id=user.id).count()
        # Second run on same day must be deduplicated
        run_automatic_alert_engine(app.config["DATASETS_FOLDER"], allow_network=False)
        count_after_second = NotificationLog.query.filter_by(user_id=user.id).count()
        assert count_after_second == count_after_first
