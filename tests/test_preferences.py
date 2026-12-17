from backend.messaging import get_channel_categories
from backend.models import CropCalendarPlan, NotificationPreference, User


def test_farmer_preferences_defaults_toggles_and_persistence(client, farmer_user):
    with client.session_transaction() as sess:
        sess["user_id"] = farmer_user

    # 1. Load defaults
    resp = client.get("/preferences")
    assert resp.status_code == 200
    assert b"Farmer Alert Preferences" in resp.data

    pref = NotificationPreference.query.filter_by(user_id=farmer_user).first()
    assert pref is not None
    assert pref.preferred_language == "kn"
    assert pref.whatsapp_enabled is True
    assert pref.sms_enabled is True
    assert "weather_alert" in get_channel_categories(pref, "whatsapp")
    assert "market_alert" in get_channel_categories(pref, "sms")

    # 2. Save custom profile + independent toggles (WhatsApp Weather ON, SMS Market OFF, English)
    post = client.post(
        "/preferences",
        data={
            "action": "save_preferences",
            "full_name": "Ramesh Gowda",
            "mobile_number": "9845098450",
            "district": "Mysuru",
            "taluk": "Nanjangud",
            "village": "Hullahalli",
            "preferred_language": "en",
            "preferred_crops": ["Ragi", "Paddy"],
            "whatsapp_consent": "on",
            "wa_weather": "on",
            "wa_crop": "on",
            "sms_consent": "on",
            "sms_weather": "on",
        },
        follow_redirects=True,
    )
    assert post.status_code == 200
    assert b"Farmer alert preferences saved successfully." in post.data

    # 3. Verify persistence on refresh
    refresh = client.get("/preferences")
    assert refresh.status_code == 200
    assert b"Ramesh Gowda" in refresh.data
    user = User.query.get(farmer_user)
    assert user.taluk == "Nanjangud"
    assert user.village == "Hullahalli"
    pref = NotificationPreference.query.filter_by(user_id=farmer_user).first()
    assert pref.preferred_language == "en"
    assert pref.mobile_verified is True
    assert "market_alert" not in get_channel_categories(pref, "whatsapp")
    assert "market_alert" not in get_channel_categories(pref, "sms")
    assert "weather_alert" in get_channel_categories(pref, "whatsapp")

    # 4. Schedule custom crop reminder
    rem = client.post(
        "/preferences",
        data={
            "action": "add_reminder",
            "reminder_crop": "Ragi",
            "reminder_date": "2026-07-01",
            "reminder_notes": "Top dressing urea",
        },
        follow_redirects=True,
    )
    assert rem.status_code == 200
    assert CropCalendarPlan.query.filter_by(user_id=farmer_user, crop_name="Ragi").count() >= 1

    # 5. Opt-out all
    optout = client.post("/preferences", data={"action": "unsubscribe_all"}, follow_redirects=True)
    assert optout.status_code == 200
    pref = NotificationPreference.query.filter_by(user_id=farmer_user).first()
    assert pref.whatsapp_enabled is False
    assert pref.sms_enabled is False
