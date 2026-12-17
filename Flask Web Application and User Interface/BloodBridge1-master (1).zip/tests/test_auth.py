"""Automated tests for authentication, password hashing, and role-based access control."""

from __future__ import annotations

import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from config import TestingConfig


@pytest.fixture()
def client(tmp_path):
    """Create a Flask test client backed by an isolated temporary local DB."""
    class IsolatedTestConfig(TestingConfig):
        LOCAL_DB_PATH = str(tmp_path / "auth_test_db.json")

    app = create_app(IsolatedTestConfig)
    db = app.extensions["db"]
    db.create_user(
        {
            "full_name": "Test Admin",
            "email": "admin@test.local",
            "password_hash": generate_password_hash("AdminPass123"),
            "role": "admin",
            "phone": "+1-555-0001",
            "city": "TestCity",
        }
    )
    with app.test_client() as test_client:
        yield test_client, app


def test_donor_registration_and_login(client):
    test_client, app = client
    resp = test_client.post(
        "/register",
        data={
            "full_name": "Jane Donor",
            "email": "jane@test.local",
            "password": "Password123",
            "confirm_password": "Password123",
            "role": "donor",
            "blood_group": "O+",
            "phone": "+1-555-0111",
            "city": "Austin",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"Registration successful" in resp.data

    user = app.extensions["db"].get_user_by_email("jane@test.local")
    assert user is not None
    assert user["password_hash"] != "Password123"

    login_resp = test_client.post(
        "/login",
        data={"email": "jane@test.local", "password": "Password123"},
        follow_redirects=True,
    )
    assert login_resp.status_code == 200
    assert b"Donor Dashboard" in login_resp.data


def test_duplicate_email_rejected(client):
    test_client, _app = client
    payload = {
        "full_name": "Donor One",
        "email": "dup@test.local",
        "password": "Password123",
        "confirm_password": "Password123",
        "role": "donor",
        "blood_group": "A+",
        "phone": "+1-555-0112",
    }
    test_client.post("/register", data=payload, follow_redirects=True)
    resp = test_client.post("/register", data=payload, follow_redirects=True)
    assert b"already exists" in resp.data


def test_public_registration_blocks_admin_role(client):
    test_client, _app = client
    resp = test_client.post(
        "/register",
        data={
            "full_name": "Sneaky Admin",
            "email": "sneaky@test.local",
            "password": "Password123",
            "confirm_password": "Password123",
            "role": "admin",
            "phone": "+1-555-0113",
        },
        follow_redirects=True,
    )
    assert b"Please choose Donor or Recipient" in resp.data


def test_role_based_route_protection(client):
    test_client, _app = client

    # Unauthenticated access redirects to login
    anon_resp = test_client.get("/admin/dashboard", follow_redirects=True)
    assert b"Please log in to continue" in anon_resp.data

    # Register & login as recipient
    test_client.post(
        "/register",
        data={
            "full_name": "Care Hospital",
            "email": "care@test.local",
            "password": "Password123",
            "confirm_password": "Password123",
            "role": "recipient",
            "blood_group": "B+",
            "phone": "+1-555-0114",
        },
        follow_redirects=True,
    )
    test_client.post(
        "/login",
        data={"email": "care@test.local", "password": "Password123"},
        follow_redirects=True,
    )

    # Recipient cannot access admin or donor dashboards
    admin_resp = test_client.get("/admin/dashboard", follow_redirects=True)
    assert b"You do not have permission" in admin_resp.data
    assert b"Recipient Dashboard" in admin_resp.data

    donor_resp = test_client.get("/donor/dashboard", follow_redirects=True)
    assert b"You do not have permission" in donor_resp.data


def test_logout_clears_session(client):
    test_client, _app = client
    test_client.post(
        "/login",
        data={"email": "admin@test.local", "password": "AdminPass123"},
        follow_redirects=True,
    )
    logout_resp = test_client.post("/logout", follow_redirects=True)
    assert b"logged out safely" in logout_resp.data

    after_resp = test_client.get("/admin/dashboard", follow_redirects=True)
    assert b"Please log in to continue" in after_resp.data
