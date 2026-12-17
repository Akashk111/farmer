from backend.models import CropCalendarPlan, EquipmentListing


def test_equipment_rental_search_and_create(client, farmer_user):
    resp = client.get("/equipment")
    assert resp.status_code == 200
    assert b"Karnataka Farm Equipment Rental" in resp.data
    assert b"Mahindra 575 DI Tractor" in resp.data

    # Filter by district
    filt = client.get("/equipment?district=Mandya&category=Harvester")
    assert filt.status_code == 200
    assert b"Kubota Paddy Combine Harvester" in filt.data

    # Login and publish a new equipment listing
    with client.session_transaction() as sess:
        sess["user_id"] = farmer_user
    post = client.post(
        "/equipment",
        data={
            "equipment_name": "Swaraj 744 FE Tractor",
            "category": "Tractor",
            "district": "Mysuru",
            "taluk": "Hunsur",
            "daily_rate_inr": "4200",
            "hourly_rate_inr": "700",
            "contact_phone": "9900112233",
            "description": "Includes disc plough",
        },
        follow_redirects=True,
    )
    assert post.status_code == 200
    assert b"Swaraj 744 FE Tractor" in post.data
    assert EquipmentListing.query.filter_by(equipment_name="Swaraj 744 FE Tractor").count() == 1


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
