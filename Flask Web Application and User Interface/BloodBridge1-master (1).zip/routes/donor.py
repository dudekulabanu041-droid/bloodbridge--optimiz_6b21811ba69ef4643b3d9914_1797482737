"""Donor dashboard and availability management routes."""

from __future__ import annotations

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from routes.auth import get_db, role_required
from services.dynamodb_service import DatabaseError, NotFoundError

donor_bp = Blueprint("donor", __name__, url_prefix="/donor")


@donor_bp.route("/dashboard")
@role_required("donor")
def dashboard():
    """Render the donor dashboard with donation history and matching blood requests."""
    db = get_db()
    donor = db.get_user_by_id(session["user_id"])
    donations = db.list_donations_for_donor(session["user_id"])
    all_pending = db.list_blood_requests(status="Pending")

    donor_group = donor.get("blood_group", "") if donor else ""
    relevant_requests = [
        r for r in all_pending if r.get("blood_group") == donor_group or r.get("is_emergency")
    ]
    notifications = db.list_notifications(session["user_id"], limit=10)
    total_units_donated = sum(int(d.get("units_donated", 0)) for d in donations)

    return render_template(
        "donor_dashboard.html",
        donor=donor,
        donations=donations,
        total_units_donated=total_units_donated,
        relevant_requests=relevant_requests,
        notifications=notifications,
    )


@donor_bp.route("/availability", methods=["POST"])
@role_required("donor")
def update_availability():
    """Update the donor's availability status (Available / Unavailable)."""
    status = (request.form.get("availability_status") or "").strip()
    if status not in {"Available", "Unavailable"}:
        flash("Invalid availability status selected.", "danger")
        return redirect(url_for("donor.dashboard"))

    try:
        get_db().update_user(session["user_id"], {"availability_status": status})
        flash(f"Your availability status is now '{status}'.", "success")
    except (NotFoundError, DatabaseError) as exc:
        flash(str(exc), "danger")

    return redirect(url_for("donor.dashboard"))
