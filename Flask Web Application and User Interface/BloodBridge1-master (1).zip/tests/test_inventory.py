"""Automated tests for blood inventory management, expiry tracking, and non-negative guards."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from config import Config, TestingConfig
from services.dynamodb_service import InsufficientInventoryError, ValidationError


@pytest.fixture()
def env(tmp_path):
    """Set up app, test client, and seeded admin user."""
    class IsolatedTestConfig(TestingConfig):
        LOCAL_DB_PATH = str(tmp_path / "inventory_test_db.json")

    app = create_app(IsolatedTestConfig)
    db = app.extensions["db"]
    db.create_user(
        {
            "full_name": "Inventory Admin",
            "email": "admin@inv.local",
            "password_hash": generate_password_hash("AdminPass123"),
            "role": "admin",
            "phone": "+1-555-0002",
        }
    )
    with app.test_client() as test_client:
        test_client.post("/login", data={"email": "admin@inv.local", "password": "AdminPass123"})
        yield test_client, db


def test_all_eight_blood_groups_initialized(env):
    _client, db = env
    summary = db.get_inventory_summary()
    groups = [item["blood_group"] for item in summary]
    assert groups == Config.BLOOD_GROUPS
    assert all(item["units_available"] == 0 for item in summary)


def test_add_and_deduct_blood_units_with_transactions(env):
    test_client, db = env
    future_date = (datetime.now(timezone.utc).date() + timedelta(days=20)).strftime("%Y-%m-%d")

    resp = test_client.post(
        "/inventory/add",
        data={
            "blood_group": "O+",
            "units": "5",
            "expiry_date": future_date,
            "source": "Campus Drive",
            "notes": "Batch #1",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"New balance: 5 unit(s)" in resp.data

    deduct_resp = test_client.post(
        "/inventory/update",
        data={
            "blood_group": "O+",
            "action": "deduct",
            "units": "2",
            "notes": "Issued to Ward A",
        },
        follow_redirects=True,
    )
    assert deduct_resp.status_code == 200
    assert b"Remaining balance: 3 unit(s)" in deduct_resp.data

    stock = db.get_blood_group_stock("O+")
    assert stock["units_available"] == 3

    txs = db.list_inventory_transactions("O+")
    assert len(txs) == 2
    assert txs[0]["action"] == "DEDUCT"
    assert txs[1]["action"] == "ADD"


def test_prevent_negative_inventory(env):
    test_client, db = env
    future_date = (datetime.now(timezone.utc).date() + timedelta(days=15)).strftime("%Y-%m-%d")
    db.add_blood_units("A-", 2, future_date, "Inventory Admin")

    with pytest.raises(InsufficientInventoryError):
        db.deduct_blood_units("A-", 5, "Inventory Admin")

    resp = test_client.post(
        "/inventory/update",
        data={"blood_group": "A-", "action": "deduct", "units": "4"},
        follow_redirects=True,
    )
    assert b"Insufficient A- stock" in resp.data
    assert db.get_blood_group_stock("A-")["units_available"] == 2

    with pytest.raises(ValidationError):
        db.set_blood_units_direct("A-", -1, future_date, "Inventory Admin")


def test_reject_expired_blood_batch(env):
    _client, db = env
    yesterday = (datetime.now(timezone.utc).date() - timedelta(days=1)).strftime("%Y-%m-%d")
    with pytest.raises(ValidationError):
        db.add_blood_units("B+", 3, yesterday, "Inventory Admin")
