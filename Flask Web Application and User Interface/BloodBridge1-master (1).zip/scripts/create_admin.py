import sys
from pathlib import Path
from getpass import getpass

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app import app
from werkzeug.security import generate_password_hash


def main():
    db = app.extensions["db"]

    if db.db_mode != "local":
        print("This script only supports local database mode.")
        return

    print("\n--- BloodBridge Admin Account Setup ---")

    full_name = input("Admin full name: ").strip()
    email = input("Admin email: ").strip().lower()

    if not full_name or not email or "@" not in email:
        print("Enter a valid name and email.")
        return

    existing_user = db.get_user_by_email(email)

    if existing_user:
        print("\nAccount already exists!")
        print("Name:", existing_user.get("full_name"))
        print("Email:", existing_user.get("email"))
        print("Role:", existing_user.get("role"))
        return

    password = getpass("Create admin password (minimum 12 characters): ")
    confirm_password = getpass("Confirm admin password: ")

    if len(password) < 12:
        print("Password must contain at least 12 characters.")
        return

    if password != confirm_password:
        print("Passwords do not match.")
        return

    try:
        user = db.create_user({
            "full_name": full_name,
            "email": email,
            "password_hash": generate_password_hash(password),
            "role": "admin",
            "blood_group": "",
            "phone": "",
            "city": "",
            "hospital_name": "",
            "is_active": True,
        })

        print("\nAdmin account created successfully!")
        print("Name:", user["full_name"])
        print("Email:", user["email"])
        print("Role:", user["role"])

    except Exception as error:
        print("Could not create admin account:", error)


if __name__ == "__main__":
    main()