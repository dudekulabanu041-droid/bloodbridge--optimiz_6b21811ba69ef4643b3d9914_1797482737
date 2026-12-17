"""Modular notification service for in-app alerts (extensible to AWS SNS / SES)."""

from __future__ import annotations

from typing import Any

from services.dynamodb_service import BloodBridgeDB


class NotificationService:
    """Handles in-app notifications with clean extension hooks for email/SMS."""

    def __init__(self, db: BloodBridgeDB) -> None:
        self.db = db

    def notify_user(
        self,
        user_id: str,
        title: str,
        message: str,
        category: str = "system",
        related_id: str = "",
    ) -> dict[str, Any]:
        """Create an in-app notification for a specific user."""
        notif = self.db.create_notification(
            user_id=user_id,
            title=title,
            message=message,
            category=category,
            related_id=related_id,
        )
        # Extension point: integrate AWS SES (email) or AWS SNS (SMS) here later.
        return notif

    def notify_request_status_change(self, blood_request: dict[str, Any]) -> dict[str, Any]:
        """Notify a recipient when an admin updates their blood request status."""
        status = blood_request["status"]
        req_id = blood_request["request_id"]
        group = blood_request["blood_group"]
        units = blood_request["units_requested"]
        notes = blood_request.get("admin_notes", "")

        title = f"Blood Request {status}: {group} ({units} unit{'s' if units != 1 else ''})"
        message = f"Your blood request {req_id} for {units} unit(s) of {group} at {blood_request['hospital_name']} is now {status}."
        if notes:
            message += f" Admin note: {notes}"

        return self.notify_user(
            user_id=blood_request["recipient_id"],
            title=title,
            message=message,
            category="request_update",
            related_id=req_id,
        )

    def notify_admins_emergency_request(self, blood_request: dict[str, Any]) -> list[dict[str, Any]]:
        """Alert all active admin accounts when an emergency blood request arrives."""
        admins = self.db.list_users(role="admin")
        sent: list[dict[str, Any]] = []
        group = blood_request["blood_group"]
        units = blood_request["units_requested"]
        hospital = blood_request["hospital_name"]
        req_id = blood_request["request_id"]

        title = f"EMERGENCY REQUEST: {group} ({units} units)"
        message = (
            f"Urgent blood request {req_id} submitted by {blood_request['recipient_name']} "
            f"for {units} unit(s) of {group} at {hospital}. Contact: {blood_request['contact_phone']}."
        )

        for admin in admins:
            if admin.get("is_active", True):
                sent.append(
                    self.notify_user(
                        user_id=admin["user_id"],
                        title=title,
                        message=message,
                        category="emergency",
                        related_id=req_id,
                    )
                )
        return sent

    def notify_matching_donors_emergency(self, blood_request: dict[str, Any]) -> list[dict[str, Any]]:
        """Notify available donors whose blood group matches an emergency request."""
        donors = self.db.list_users(role="donor")
        sent: list[dict[str, Any]] = []
        target_group = blood_request["blood_group"]
        for donor in donors:
            if (
                donor.get("is_active", True)
                and donor.get("blood_group") == target_group
                and donor.get("availability_status") == "Available"
            ):
                sent.append(
                    self.notify_user(
                        user_id=donor["user_id"],
                        title=f"Urgent Need for {target_group} Blood",
                        message=(
                            f"Emergency request at {blood_request['hospital_name']} "
                            f"needs {blood_request['units_requested']} unit(s) of {target_group}."
                        ),
                        category="emergency",
                        related_id=blood_request["request_id"],
                    )
                )
        return sent
