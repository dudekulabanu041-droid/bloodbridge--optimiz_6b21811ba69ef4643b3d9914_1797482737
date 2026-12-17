"""Seed BloodBridge with synthetic sample users, inventory, donations, and requests."""

from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from werkzeug.security import generate_password_hash

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config import Config  # noqa: E402
from services.dynamodb_service import BloodBridgeDB  # noqa: E402
from services.notification_service import NotificationService  # noqa: E402


def seed_database(db: BloodBridgeDB | None = None) -> dict[str, int]:
    """Populate synthetic sample data if the seed admin user does not already exist."""
    db = db or BloodBridgeDB()
    notifier = NotificationService(db)

    if db.get_user_by_email("admin@bloodbridge.local") is not None:
        print("[SKIP] Sample data already exists (admin@bloodbridge.local found).")
        return {"users": 0, "inventory_batches": 0, "requests": 0}

    admin_pwd = os.environ.get("SEED_ADMIN_PASSWORD", "Admin@1234")
    demo_pwd = os.environ.get("SEED_USER_PASSWORD", "Demo@1234")

    admin = db.create_user(
        {
            "full_name": "Dr. Priya Nair (Admin)",
            "email": "admin@bloodbridge.local",
            "password_hash": generate_password_hash(admin_pwd),
            "role": "admin",
            "phone": "+1-555-0100",
            "city": "Metro City",
        }
    )

    donors_spec = [
        ("Aarav Sharma", "donor.opos@bloodbridge.local", "O+", "+1-555-0101", "Metro City", "Available", "2026-10-12"),
        ("Maya Lin", "donor.apos@bloodbridge.local", "A+", "+1-555-0102", "Northside", "Available", "2026-09-05"),
        ("Daniel Brooks", "donor.bneg@bloodbridge.local", "B-", "+1-555-0103", "Eastview", "Available", "2026-11-01"),
        ("Sofia Patel", "donor.abpos@bloodbridge.local", "AB+", "+1-555-0104", "Metro City", "Unavailable", "2026-11-28"),
    ]
    donor_records = []
    for name, email, bg, phone, city, avail, last_date in donors_spec:
        donor = db.create_user(
            {
                "full_name": name,
                "email": email,
                "password_hash": generate_password_hash(demo_pwd),
                "role": "donor",
                "blood_group": bg,
                "phone": phone,
                "city": city,
                "availability_status": avail,
                "last_donation_date": last_date,
            }
        )
        donor_records.append(donor)

    rec1 = db.create_user(
        {
            "full_name": "Metro General Hospital",
            "email": "recipient1@bloodbridge.local",
            "password_hash": generate_password_hash(demo_pwd),
            "role": "recipient",
            "blood_group": "O+",
            "phone": "+1-555-0201",
            "city": "Metro City",
            "hospital_name": "Metro General Hospital",
        }
    )
    rec2 = db.create_user(
        {
            "full_name": "Sunrise Trauma Care",
            "email": "recipient2@bloodbridge.local",
            "password_hash": generate_password_hash(demo_pwd),
            "role": "recipient",
            "blood_group": "A-",
            "phone": "+1-555-0202",
            "city": "Northside",
            "hospital_name": "Sunrise Trauma Care",
        }
    )

    today = datetime.now(timezone.utc).date()
    initial_stock = [
        ("A+", 10, 30, "Voluntary Camp - Northside"),
        ("A-", 4, 25, "Regional Blood Drive"),
        ("B+", 8, 28, "Metro Campus Drive"),
        ("B-", 3, 5, "Emergency Reserve Unit"),
        ("AB+", 5, 32, "Central Bank Collection"),
        ("AB-", 2, 20, "Regional Blood Drive"),
        ("O+", 14, 34, "Community Donor Drive"),
        ("O-", 6, 18, "Universal Donor Reserve"),
    ]
    for group, units, days_out, source in initial_stock:
        expiry = (today + timedelta(days=days_out)).strftime("%Y-%m-%d")
        db.add_blood_units(
            blood_group=group,
            units=units,
            expiry_date=expiry,
            performed_by=admin["full_name"],
            source=source,
            notes="Initial seeded stock",
        )

    for donor in donor_records[:3]:
        db.record_donation(
            {
                "donor_id": donor["user_id"],
                "donor_name": donor["full_name"],
                "blood_group": donor["blood_group"],
                "units_donated": 1,
                "donation_date": donor["last_donation_date"],
                "center_name": "BloodBridge Main Center",
                "notes": "Synthetic sample donation record",
                "recorded_by": admin["full_name"],
            }
        )

    req_emergency = db.create_blood_request(
        {
            "recipient_id": rec2["user_id"],
            "recipient_name": rec2["full_name"],
            "blood_group": "O-",
            "units_requested": 2,
            "hospital_name": "Sunrise Trauma Care",
            "contact_phone": "+1-555-0202",
            "city": "Northside",
            "reason": "Emergency trauma surgery",
            "is_emergency": True,
        }
    )
    notifier.notify_admins_emergency_request(req_emergency)

    db.create_blood_request(
        {
            "recipient_id": rec1["user_id"],
            "recipient_name": rec1["full_name"],
            "blood_group": "A+",
            "units_requested": 2,
            "hospital_name": "Metro General Hospital",
            "contact_phone": "+1-555-0201",
            "city": "Metro City",
            "reason": "Scheduled orthopedic procedure",
            "is_emergency": False,
        }
    )

    fulfilled_req = db.create_blood_request(
        {
            "recipient_id": rec1["user_id"],
            "recipient_name": rec1["full_name"],
            "blood_group": "O+",
            "units_requested": 2,
            "hospital_name": "Metro General Hospital",
            "contact_phone": "+1-555-0201",
            "city": "Metro City",
            "reason": "Post-operative support",
            "is_emergency": False,
        }
    )
    db.deduct_blood_units("O+", 2, admin["full_name"], f"Fulfilled {fulfilled_req['request_id']}")
    fulfilled_req = db.update_blood_request_status(
        fulfilled_req["request_id"],
        "Fulfilled",
        "Units dispatched via hospital courier.",
    )
    notifier.notify_request_status_change(fulfilled_req)

    print("[OK] Synthetic sample data seeded successfully.")
    print("     Demo accounts (password for non-admin users: Demo@1234):")
    print(f"     - Admin:     admin@bloodbridge.local (password: {admin_pwd})")
    print("     - Donor:     donor.opos@bloodbridge.local")
    print("     - Recipient: recipient1@bloodbridge.local")
    return {"users": 7, "inventory_batches": len(initial_stock), "requests": 3}


if __name__ == "__main__":
    seed_database()
