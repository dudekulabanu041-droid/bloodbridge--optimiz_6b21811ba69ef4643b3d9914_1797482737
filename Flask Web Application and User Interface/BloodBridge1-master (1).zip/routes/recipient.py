"""Recipient dashboard and blood search routes."""

from __future__ import annotations

from flask import Blueprint, render_template, request, session

from routes.auth import get_db, role_required

recipient_bp = Blueprint("recipient", __name__, url_prefix="/recipient")


@recipient_bp.route("/dashboard")
@role_required("recipient")
def dashboard():
    """Render the recipient dashboard with blood search and request tracking."""
    db = get_db()
    selected_group = (request.args.get("blood_group") or "").strip().upper()

    inventory_summary = db.get_inventory_summary()
    if selected_group:
        filtered_inventory = [i for i in inventory_summary if i["blood_group"] == selected_group]
    else:
        filtered_inventory = inventory_summary

    my_requests = db.list_blood_requests(recipient_id=session["user_id"])
    notifications = db.list_notifications(session["user_id"], limit=10)
    user = db.get_user_by_id(session["user_id"])

    counts = {
        "total": len(my_requests),
        "pending": sum(1 for r in my_requests if r["status"] == "Pending"),
        "approved": sum(1 for r in my_requests if r["status"] == "Approved"),
        "fulfilled": sum(1 for r in my_requests if r["status"] == "Fulfilled"),
        "emergency": sum(1 for r in my_requests if r.get("is_emergency")),
    }

    return render_template(
        "recipient_dashboard.html",
        user=user,
        selected_group=selected_group,
        inventory_summary=inventory_summary,
        filtered_inventory=filtered_inventory,
        my_requests=my_requests,
        counts=counts,
        notifications=notifications,
    )
