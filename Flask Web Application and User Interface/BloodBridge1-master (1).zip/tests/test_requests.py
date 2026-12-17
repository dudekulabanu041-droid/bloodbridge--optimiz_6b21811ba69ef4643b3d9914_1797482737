"""Automated tests for blood requests, emergency alerts, notifications, and fulfillment."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from config import TestingConfig


@pytest.fixture()
def env(tmp_path):
    """Create app with admin, matching donor, and recipient users."""
    class IsolatedTestConfig(TestingConfig):
        LOCAL_DB_PATH = str(tmp_path / "requests_test_db.json")

    app = create_app(IsolatedTestConfig)
    db = app.extensions["db"]

    admin = db.create_user(
        {
            "full_name": "Chief Admin",
            "email": "admin@req.local",
            "password_hash": generate_password_hash("AdminPass123"),
            "role": "admin",
            "phone": "+1-555-0010",
        }
    )
    donor = db.create_user(
        {
            "full_name": "Matching Donor",
            "email": "donor@req.local",
            "password_hash": generate_password_hash("DonorPass123"),
            "role": "donor",
            "blood_group": "O-",
            "phone": "+1-555-0011",
            "availability_status": "Available",
        }
    )
    recipient = db.create_user(
        {
            "full_name": "City Clinic",
            "email": "recipient@req.local",
            "password_hash": generate_password_hash("RecipPass123"),
            "role": "recipient",
            "blood_group": "O-",
            "phone": "+1-555-0012",
            "hospital_name": "City Clinic",
        }
    )

    future_date = (datetime.now(timezone.utc).date() + timedelta(days=25)).strftime("%Y-%m-%d")
    db.add_blood_units("O-", 4, future_date, admin["full_name"])

    with app.test_client() as test_client:
        yield test_client, db, admin, donor, recipient


def test_emergency_request_notifies_admin_and_matching_donor(env):
    test_client, db, admin, donor, _recipient = env

    test_client.post("/login", data={"email": "recipient@req.local", "password": "RecipPass123"})
    resp = test_client.post(
        "/requests/create",
        data={
            "blood_group": "O-",
            "units_requested": "2",
            "hospital_name": "City Clinic ER",
            "contact_phone": "+1-555-0012",
            "city": "Metro",
            "reason": "Trauma emergency",
            "is_emergency": "on",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"EMERGENCY blood request" in resp.data

    admin_notifs = db.list_notifications(admin["user_id"])
    assert any(n["category"] == "emergency" and "O-" in n["title"] for n in admin_notifs)

    donor_notifs = db.list_notifications(donor["user_id"])
    assert any(n["category"] == "emergency" and "O-" in n["title"] for n in donor_notifs)


def test_fulfill_request_deducts_inventory_and_notifies_recipient(env):
    test_client, db, _admin, _donor, recipient = env

    req = db.create_blood_request(
        {
            "recipient_id": recipient["user_id"],
            "recipient_name": recipient["full_name"],
            "blood_group": "O-",
            "units_requested": 3,
            "hospital_name": "City Clinic",
            "contact_phone": "+1-555-0012",
            "is_emergency": False,
        }
    )

    test_client.post("/login", data={"email": "admin@req.local", "password": "AdminPass123"})
    resp = test_client.post(
        f"/requests/{req['request_id']}/status",
        data={"status": "Fulfilled", "admin_notes": "Dispatched promptly."},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"updated to Fulfilled" in resp.data

    assert db.get_blood_group_stock("O-")["units_available"] == 1
    rec_notifs = db.list_notifications(recipient["user_id"])
    assert any("Fulfilled" in n["title"] for n in rec_notifs)


def test_fulfill_fails_when_inventory_insufficient(env):
    test_client, db, _admin, _donor, recipient = env

    req = db.create_blood_request(
        {
            "recipient_id": recipient["user_id"],
            "recipient_name": recipient["full_name"],
            "blood_group": "O-",
            "units_requested": 10,
            "hospital_name": "City Clinic",
            "contact_phone": "+1-555-0012",
            "is_emergency": True,
        }
    )

    test_client.post("/login", data={"email": "admin@req.local", "password": "AdminPass123"})
    resp = test_client.post(
        f"/requests/{req['request_id']}/status",
        data={"status": "Fulfilled"},
        follow_redirects=True,
    )
    assert b"Insufficient O- stock" in resp.data
    assert db.get_blood_request(req["request_id"])["status"] == "Pending"
    assert db.get_blood_group_stock("O-")["units_available"] == 4
