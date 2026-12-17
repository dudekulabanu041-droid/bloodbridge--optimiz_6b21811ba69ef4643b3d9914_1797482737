"""Blood request and emergency alert routes."""

from __future__ import annotations

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from routes.auth import get_db, get_notifier, login_required, role_required
from services.dynamodb_service import (
    DatabaseError,
    InsufficientInventoryError,
    NotFoundError,
    ValidationError,
)

requests_bp = Blueprint("requests", __name__, url_prefix="/requests")


@requests_bp.route("/", methods=["GET"])
@login_required
def list_or_create_page():
    """Render the blood request submission and management view."""
    db = get_db()
    role = session.get("user_role")
    status_filter = (request.args.get("status") or "").strip()
    blood_filter = (request.args.get("blood_group") or "").strip().upper()
    emergency_only = request.args.get("emergency") == "1"

    inventory_summary = db.get_inventory_summary()
    stock_map = {item["blood_group"]: item["units_available"] for item in inventory_summary}

    if role == "recipient":
        requests_list = db.list_blood_requests(
            recipient_id=session["user_id"],
            status=status_filter or None,
            blood_group=blood_filter or None,
            emergency_only=emergency_only,
        )
    else:
        requests_list = db.list_blood_requests(
            status=status_filter or None,
            blood_group=blood_filter or None,
            emergency_only=emergency_only,
        )

    emergency_requests = [r for r in requests_list if r.get("is_emergency") and r.get("status") == "Pending"]
    user = db.get_user_by_id(session["user_id"])

    return render_template(
        "blood_request.html",
        user=user,
        requests_list=requests_list,
        emergency_requests=emergency_requests,
        inventory_summary=inventory_summary,
        stock_map=stock_map,
        status_filter=status_filter,
        blood_filter=blood_filter,
        emergency_only=emergency_only,
    )


@requests_bp.route("/create", methods=["POST"])
@role_required("recipient", "admin")
def create_request():
    """Submit a standard or emergency blood request."""
    db = get_db()
    notifier = get_notifier()
    user = db.get_user_by_id(session["user_id"])

    blood_group = (request.form.get("blood_group") or "").strip().upper()
    units_requested = request.form.get("units_requested", "1")
    hospital_name = (request.form.get("hospital_name") or "").strip()
    contact_phone = (request.form.get("contact_phone") or "").strip()
    city = (request.form.get("city") or (user.get("city", "") if user else "")).strip()
    reason = (request.form.get("reason") or "").strip()
    is_emergency = request.form.get("is_emergency") == "on"

    try:
        blood_req = db.create_blood_request(
            {
                "recipient_id": session["user_id"],
                "recipient_name": session["user_name"],
                "blood_group": blood_group,
                "units_requested": units_requested,
                "hospital_name": hospital_name,
                "contact_phone": contact_phone,
                "city": city,
                "reason": reason,
                "is_emergency": is_emergency,
            }
        )

        if is_emergency:
            notifier.notify_admins_emergency_request(blood_req)
            notifier.notify_matching_donors_emergency(blood_req)
            flash(
                f"EMERGENCY blood request {blood_req['request_id']} submitted! Admins and matching donors have been alerted.",
                "warning",
            )
        else:
            flash(f"Blood request {blood_req['request_id']} submitted successfully.", "success")
    except (ValidationError, DatabaseError) as exc:
        flash(str(exc), "danger")

    if session.get("user_role") == "recipient":
        return redirect(url_for("requests.list_or_create_page"))
    return redirect(url_for("requests.list_or_create_page"))


@requests_bp.route("/<request_id>/status", methods=["POST"])
@role_required("admin")
def update_status(request_id: str):
    """Approve, fulfill (deducting inventory), or reject a blood request."""
    new_status = (request.form.get("status") or "").strip()
    admin_notes = (request.form.get("admin_notes") or "").strip()

    db = get_db()
    notifier = get_notifier()

    try:
        existing = db.get_blood_request(request_id)
        if not existing:
            raise NotFoundError("Blood request not found.")

        if existing["status"] == "Fulfilled" and new_status != "Fulfilled":
            raise ValidationError("A fulfilled blood request cannot be reverted.")

        if new_status == "Fulfilled" and existing["status"] != "Fulfilled":
            db.deduct_blood_units(
                blood_group=existing["blood_group"],
                units=existing["units_requested"],
                performed_by=session["user_name"],
                notes=f"Fulfilled request {request_id} for {existing['hospital_name']}",
            )

        updated = db.update_blood_request_status(request_id, new_status, admin_notes)
        notifier.notify_request_status_change(updated)
        flash(f"Request {request_id} updated to {new_status}.", "success")
    except (ValidationError, NotFoundError, InsufficientInventoryError, DatabaseError) as exc:
        flash(str(exc), "danger")

    return redirect(request.referrer or url_for("admin.dashboard"))
