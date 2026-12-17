from backend.models import CropCalendarPlan, EquipmentBooking, EquipmentListing, EquipmentProvider


def test_real_equipment_marketplace_provider_booking_and_double_book_guard(client, farmer_user):
    # 1. No demo data: empty marketplace must show honest unavailable message
    resp = client.get("/equipment")
    assert resp.status_code == 200
    assert b"No verified equipment currently available" in resp.data
    assert b"Demo CHC" not in resp.data

    with client.session_transaction() as sess:
        sess["user_id"] = farmer_user

    # 2. Register & verify equipment provider
    prov_resp = client.post(
        "/equipment",
        data={
            "action": "register_provider",
            "owner_name": "AKASH",
            "business_name": "Akash Agro Hiring Mysuru",
            "contact_phone": "9900112233",
            "district": "Mysuru",
            "taluk": "Hunsur",
            "village": "Bilikere",
            "latitude": "12.3100",
            "longitude": "76.4900",
            "phone_verified": "on",
        },
        follow_redirects=True,
    )
    assert prov_resp.status_code == 200
    assert EquipmentProvider.query.filter_by(user_id=farmer_user, is_verified=True).count() == 1

    # 3. Publish real equipment listing
    post = client.post(
        "/equipment",
        data={
            "action": "add_listing",
            "equipment_name": "Swaraj 744 FE Tractor",
            "category": "Tractor",
            "district": "Mysuru",
            "taluk": "Hunsur",
            "village": "Bilikere",
            "daily_rate_inr": "4200",
            "hourly_rate_inr": "700",
            "description": "Includes disc plough",
        },
        follow_redirects=True,
    )
    assert post.status_code == 200
    assert b"Swaraj 744 FE Tractor" in post.data
    eq = EquipmentListing.query.filter_by(equipment_name="Swaraj 744 FE Tractor").first()
    assert eq is not None
    assert eq.is_demo is False
    assert eq.is_verified is True

    # 4. Location filter
    filt = client.get("/equipment?district=Mysuru&taluk=Hunsur&category=Tractor")
    assert filt.status_code == 200
    assert b"Swaraj 744 FE Tractor" in filt.data

    # 5. Submit booking & accept it
    b1 = client.post(
        f"/equipment/{eq.id}/book",
        data={"start_date": "2026-07-10", "end_date": "2026-07-12", "farmer_phone": "9900112233", "village": "Bilikere"},
        follow_redirects=True,
    )
    assert b1.status_code == 200
    booking = EquipmentBooking.query.filter_by(equipment_id=eq.id).first()
    assert booking is not None
    assert booking.status == "Pending"

    acc = client.post(f"/equipment/bookings/{booking.id}/status", data={"status": "Accepted"}, follow_redirects=True)
    assert acc.status_code == 200
    assert EquipmentBooking.query.get(booking.id).status == "Accepted"

    # 6. Double-booking prevention for overlapping dates
    b2 = client.post(
        f"/equipment/{eq.id}/book",
        data={"start_date": "2026-07-11", "end_date": "2026-07-13", "farmer_phone": "9900112233"},
        follow_redirects=True,
    )
    assert b2.status_code == 200
    assert b"Already booked" in b2.data
    assert EquipmentBooking.query.filter_by(equipment_id=eq.id).count() == 1

    # 7. Update availability
    av = client.post(f"/equipment/{eq.id}/availability", data={"availability_status": "Available"}, follow_redirects=True)
    assert av.status_code == 200
    assert EquipmentListing.query.get(eq.id).availability_status == "Available"


def test_offline_mode_bundle_and_sync(client, farmer_user):
    page = client.get("/offline")
    assert page.status_code == 200
    assert b"Offline Farming Mode" in page.data

    with client.session_transaction() as sess:
        sess["user_id"] = farmer_user

    bundle = client.get("/api/offline/bundle")
    assert bundle.status_code == 200
    bdata = bundle.get_json()
    assert bdata["authenticated"] is True
    assert len(bdata["crops_reference"]) > 0

    sync_resp = client.post(
        "/api/offline/sync",
        json={"queued_plans": [{"crop_name": "Ragi", "district": "Mysuru", "sowing_date": "2026-06-15"}]},
    )
    assert sync_resp.status_code == 200
    assert sync_resp.get_json()["synced_count"] == 1
    assert CropCalendarPlan.query.filter_by(user_id=farmer_user, crop_name="Ragi").count() >= 1
