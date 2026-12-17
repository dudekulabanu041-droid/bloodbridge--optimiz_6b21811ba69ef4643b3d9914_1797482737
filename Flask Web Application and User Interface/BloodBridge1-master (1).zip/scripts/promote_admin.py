import sys
import shutil
from pathlib import Path
from datetime import datetime

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app import app


def main():
    db = app.extensions["db"]

    if db.db_mode != "local":
        print("This script only supports local database mode.")
        return

    email = input("Enter the existing recipient email: ").strip().lower()

    user = db.get_user_by_email(email)

    if not user:
        print("Account not found.")
        return

    print("\nAccount found:")
    print("Name:", user.get("full_name"))
    print("Email:", user.get("email"))
    print("Current role:", user.get("role"))

    if user.get("role") != "recipient":
        print("Only a recipient account can be promoted by this script.")
        return

    confirmation = input(
        "\nType PROMOTE to convert this account into Admin: "
    ).strip()

    if confirmation != "PROMOTE":
        print("Operation cancelled.")
        return

    backup_path = db.local_db_path.with_name(
        f"local_db_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    )

    shutil.copy2(db.local_db_path, backup_path)

    try:
        with db._lock:
            store = db._read_local()
            stored_user = store["users"].get(user["user_id"])

            if not stored_user or stored_user.get("role") != "recipient":
                print("Account changed. No update was made.")
                return

            stored_user["role"] = "admin"
            stored_user["updated_at"] = datetime.utcnow().isoformat() + "Z"

            db._write_local(store)

        print("\nSUCCESS! Account converted to Admin.")
        print("Email:", email)
        print("New role: admin")
        print("Backup saved at:", backup_path)

    except Exception as error:
        print("Update failed:", error)
        print("Your backup is available at:", backup_path)


if __name__ == "__main__":
    main()