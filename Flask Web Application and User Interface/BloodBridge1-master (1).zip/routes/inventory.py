"""Blood inventory management routes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from routes.auth import get_db, login_required, role_required
from services.dynamodb_service import (
    DatabaseError,
    InsufficientInventoryError,
    ValidationError,
)

inventory_bp = Blueprint("inventory", __name__, url_prefix="/inventory")


def _annotate_expiry(batches: list[dict]) -> list[dict]:
    """Attach days_remaining and expiry_state metadata to inventory batches."""
    today = datetime.now(timezone.utc).date()
    annotated = []
    for batch in batches:
        item = dict(batch)
        expiry_str = item.get("expiry_date", "")
        state = "valid"
        days_left = None
        if expiry_str:
            try:
                exp_date = datetime.strptime(expiry_str, "%Y-%m-%d").date()
                days_left = (exp_date - today).days
                if days_left < 0:
                    state = "expired"
                elif days_left <= 7:
                    state = "expiring_soon"
            except ValueError:
                pass
        item["days_left"] = days_left
        item["expiry_state"] = state
        annotated.append(item)
    return annotated


@inventory_bp.route("/")
@login_required
def view_inventory():
    """Display blood stock summary, expiry batches, and transaction history."""
    db = get_db()
    blood_filter = (request.args.get("blood_group") or "").strip().upper()

    summary = db.get_inventory_summary()
    if blood_filter:
        filtered_summary = [s for s in summary if s["blood_group"] == blood_filter]
        batches = _annotate_expiry(db.list_inventory_batches(blood_group=blood_filter))
        transactions = db.list_inventory_transactions(blood_group=blood_filter, limit=40)
    else:
        filtered_summary = summary
        batches = _annotate_expiry(db.list_inventory_batches())
        transactions = db.list_inventory_transactions(limit=40)

    total_units = sum(item["units_available"] for item in summary)
    low_stock_groups = [item["blood_group"] for item in summary if item["units_available"] <= 3]
    default_expiry = (datetime.now(timezone.utc).date() + timedelta(days=35)).strftime("%Y-%m-%d")

    return render_template(
        "inventory.html",
        summary=summary,
        filtered_summary=filtered_summary,
        batches=batches,
        transactions=transactions,
        blood_filter=blood_filter,
        total_units=total_units,
        low_stock_groups=low_stock_groups,
        default_expiry=default_expiry,
    )


@inventory_bp.route("/add", methods=["POST"])
@role_required("admin")
def add_units():
    """Add new blood units with expiry tracking (admin only)."""
    blood_group = (request.form.get("blood_group") or "").strip().upper()
    units = request.form.get("units", "0")
    expiry_date = (request.form.get("expiry_date") or "").strip()
    source = (request.form.get("source") or "Blood Bank Collection").strip()
    notes = (request.form.get("notes") or "").strip()

    try:
        updated = get_db().add_blood_units(
            blood_group=blood_group,
            units=units,
            expiry_date=expiry_date,
            performed_by=session["user_name"],
            source=source,
            notes=notes,
        )
        flash(
            f"Added {units} unit(s) to {blood_group}. New balance: {updated['units_available']} unit(s).",
            "success",
        )
    except (ValidationError, DatabaseError) as exc:
        flash(str(exc), "danger")

    return redirect(url_for("inventory.view_inventory"))


@inventory_bp.route("/update", methods=["POST"])
@role_required("admin")
def update_units():
    """Deduct or adjust blood inventory while preventing negative values (admin only)."""
    blood_group = (request.form.get("blood_group") or "").strip().upper()
    action = (request.form.get("action") or "deduct").strip().lower()
    units = request.form.get("units", "0")
    expiry_date = (request.form.get("expiry_date") or "").strip()
    notes = (request.form.get("notes") or "").strip()

    db = get_db()
    try:
        if action == "deduct":
            updated = db.deduct_blood_units(
                blood_group=blood_group,
                units=units,
                performed_by=session["user_name"],
                notes=notes or "Manual unit issue",
            )
            flash(
                f"Issued {units} unit(s) of {blood_group}. Remaining balance: {updated['units_available']} unit(s).",
                "success",
            )
        elif action == "set":
            updated = db.set_blood_units_direct(
                blood_group=blood_group,
                new_units=units,
                expiry_date=expiry_date,
                performed_by=session["user_name"],
                notes=notes or "Manual stock adjustment",
            )
            flash(
                f"Adjusted {blood_group} inventory to {updated['units_available']} unit(s).",
                "success",
            )
        else:
            flash("Invalid inventory update action.", "danger")
    except (ValidationError, InsufficientInventoryError, DatabaseError) as exc:
        flash(str(exc), "danger")

    return redirect(url_for("inventory.view_inventory"))
