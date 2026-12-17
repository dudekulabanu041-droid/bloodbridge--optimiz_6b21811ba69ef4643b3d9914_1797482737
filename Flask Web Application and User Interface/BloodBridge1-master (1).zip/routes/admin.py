"""Admin dashboard and donor/recipient management routes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from routes.auth import get_db, get_notifier, role_required
from services.dynamodb_service import DatabaseError, NotFoundError, ValidationError

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.route("/dashboard")
@role_required("admin")
def dashboard():
    """Render the administrator overview dashboard."""
    db = get_db()
    donors = db.list_users(role="donor")
    recipients = db.list_users(role="recipient")
    inventory_summary = db.get_inventory_summary()
    all_requests = db.list_blood_requests()

    stock_map = {item["blood_group"]: item["units_available"] for item in inventory_summary}
    total_units = sum(item["units_available"] for item in inventory_summary)

    pending_requests = [r for r in all_requests if r["status"] == "Pending"]
    completed_requests = [r for r in all_requests if r["status"] in {"Approved", "Fulfilled"}]
    emergency_requests = [r for r in all_requests if r.get("is_emergency") and r["status"] == "Pending"]
    notifications = db.list_notifications(session["user_id"], limit=8)

    stats = {
        "total_donors": len(donors),
        "available_donors": sum(1 for d in donors if d.get("availability_status") == "Available" and d.get("is_active", True)),
        "total_recipients": len(recipients),
        "total_units": total_units,
        "total_requests": len(all_requests),
        "pending_requests": len(pending_requests),
        "completed_requests": len(completed_requests),
        "emergency_pending": len(emergency_requests),
    }

    return render_template(
        "admin_dashboard.html",
        stats=stats,
        inventory_summary=inventory_summary,
        stock_map=stock_map,
        emergency_requests=emergency_requests,
        recent_requests=all_requests[:10],
        notifications=notifications,
    )


@admin_bp.route("/donors")
@role_required("admin")
def manage_donors():
    """View, filter, and manage donors and recipients."""
    db = get_db()
    role_filter = (request.args.get("role") or "all").strip().lower()
    blood_filter = (request.args.get("blood_group") or "").strip().upper()
    query = (request.args.get("q") or "").strip().lower()

    donors = db.list_users(role="donor")
    recipients = db.list_users(role="recipient")

    if role_filter == "donor":
        users = donors
    elif role_filter == "recipient":
        users = recipients
    else:
        users = donors + recipients

    if blood_filter:
        users = [u for u in users if u.get("blood_group") == blood_filter]

    if query:
        users = [
            u
            for u in users
            if query in u.get("full_name", "").lower()
            or query in u.get("email", "").lower()
            or query in u.get("city", "").lower()
            or query in u.get("hospital_name", "").lower()
        ]

    default_expiry = (datetime.now(timezone.utc).date() + timedelta(days=35)).strftime("%Y-%m-%d")
    today_str = datetime.now(timezone.utc).date().strftime("%Y-%m-%d")

    return render_template(
        "manage_donors.html",
        users=users,
        role_filter=role_filter,
        blood_filter=blood_filter,
        query=query,
        donor_count=len(donors),
        recipient_count=len(recipients),
        default_expiry=default_expiry,
        today_str=today_str,
    )


@admin_bp.route("/users/<user_id>/toggle-status", methods=["POST"])
@role_required("admin")
def toggle_user_status(user_id: str):
    """Activate or deactivate a donor or recipient account."""
    if user_id == session.get("user_id"):
        flash("You cannot deactivate your own admin account.", "warning")
        return redirect(url_for("admin.manage_donors"))

    db = get_db()
    try:
        target = db.get_user_by_id(user_id)
        if not target:
            raise NotFoundError("User not found.")
        new_state = not bool(target.get("is_active", True))
        db.update_user(user_id, {"is_active": new_state})
        status_label = "activated" if new_state else "deactivated"
        flash(f"Account for {target['full_name']} has been {status_label}.", "success")
    except (NotFoundError, DatabaseError) as exc:
        flash(str(exc), "danger")

    return redirect(url_for("admin.manage_donors"))


@admin_bp.route("/donors/<donor_id>/record-donation", methods=["POST"])
@role_required("admin")
def record_donation(donor_id: str):
    """Record a completed blood donation and add units to inventory."""
    db = get_db()
    notifier = get_notifier()

    try:
        donor = db.get_user_by_id(donor_id)
        if not donor or donor.get("role") != "donor":
            raise NotFoundError("Donor account not found.")

        units = int(request.form.get("units_donated", "1"))
        donation_date = (request.form.get("donation_date") or datetime.now(timezone.utc).strftime("%Y-%m-%d")).strip()
        expiry_date = (request.form.get("expiry_date") or "").strip()
        center_name = (request.form.get("center_name") or "BloodBridge Main Center").strip()
        notes = (request.form.get("notes") or "").strip()

        donation = db.record_donation(
            {
                "donor_id": donor["user_id"],
                "donor_name": donor["full_name"],
                "blood_group": donor["blood_group"],
                "units_donated": units,
                "donation_date": donation_date,
                "center_name": center_name,
                "notes": notes,
                "recorded_by": session["user_name"],
            }
        )
        db.add_blood_units(
            blood_group=donor["blood_group"],
            units=units,
            expiry_date=expiry_date,
            performed_by=session["user_name"],
            source=f"Donation by {donor['full_name']}",
            notes=f"Donation ID {donation['donation_id']}",
        )
        db.update_user(donor["user_id"], {"last_donation_date": donation_date})
        notifier.notify_user(
            user_id=donor["user_id"],
            title="Thank You for Donating Blood!",
            message=(
                f"Your donation of {units} unit(s) of {donor['blood_group']} at {center_name} "
                f"on {donation_date} has been recorded."
            ),
            category="system",
            related_id=donation["donation_id"],
        )
        flash(
            f"Recorded {units} unit(s) of {donor['blood_group']} from {donor['full_name']} and updated inventory.",
            "success",
        )
    except (ValueError, ValidationError, NotFoundError, DatabaseError) as exc:
        flash(str(exc), "danger")

    return redirect(url_for("admin.manage_donors"))
