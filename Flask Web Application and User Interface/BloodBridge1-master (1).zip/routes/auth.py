"""Authentication, profile, and role-based access control routes."""

from __future__ import annotations

from functools import wraps

from flask import (
    Blueprint,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from config import Config
from services.dynamodb_service import (
    BloodBridgeDB,
    ConflictError,
    DatabaseError,
    NotFoundError,
    ValidationError,
)
from services.notification_service import NotificationService

auth_bp = Blueprint("auth", __name__)


def get_db() -> BloodBridgeDB:
    """Return the active database service from Flask extensions."""
    return current_app.extensions["db"]


def get_notifier() -> NotificationService:
    """Return the active notification service from Flask extensions."""
    return current_app.extensions["notifications"]


def get_dashboard_endpoint(role: str) -> str:
    """Map a user role to its default dashboard endpoint."""
    mapping = {
        "admin": "admin.dashboard",
        "donor": "donor.dashboard",
        "recipient": "recipient.dashboard",
    }
    return mapping.get(role, "index")


def login_required(view):
    """Ensure a user is authenticated before accessing a route."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        user_id = session.get("user_id")
        if not user_id:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("auth.login", next=request.path))
        user = get_db().get_user_by_id(user_id)
        if not user or not user.get("is_active", True):
            session.clear()
            flash("Your session is invalid or inactive. Please log in again.", "danger")
            return redirect(url_for("auth.login"))
        return view(*args, **kwargs)

    return wrapped


def role_required(*allowed_roles: str):
    """Restrict access to users whose role is in allowed_roles."""

    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            user_role = session.get("user_role")
            if user_role not in allowed_roles:
                flash("You do not have permission to access that page.", "danger")
                return redirect(url_for(get_dashboard_endpoint(user_role or "")))
            return view(*args, **kwargs)

        return wrapped

    return decorator


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    """Register a new donor or recipient account."""
    if session.get("user_id"):
        return redirect(url_for(get_dashboard_endpoint(session.get("user_role", ""))))

    if request.method == "POST":
        full_name = (request.form.get("full_name") or "").strip()
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        confirm_password = request.form.get("confirm_password") or ""
        role = (request.form.get("role") or "").strip().lower()
        blood_group = (request.form.get("blood_group") or "").strip().upper()
        phone = (request.form.get("phone") or "").strip()
        city = (request.form.get("city") or "").strip()
        hospital_name = (request.form.get("hospital_name") or "").strip()

        if len(full_name) < 2:
            flash("Full name must be at least 2 characters.", "danger")
            return render_template("register.html", form_data=request.form)

        if len(password) < 6:
            flash("Password must be at least 6 characters long.", "danger")
            return render_template("register.html", form_data=request.form)

        if password != confirm_password:
            flash("Passwords do not match.", "danger")
            return render_template("register.html", form_data=request.form)

        # Public registration only permits donor and recipient roles
        if role not in {"donor", "recipient"}:
            flash("Please choose Donor or Recipient as your account role.", "danger")
            return render_template("register.html", form_data=request.form)

        if not phone:
            flash("Contact phone number is required.", "danger")
            return render_template("register.html", form_data=request.form)

        if role == "donor" and blood_group not in Config.BLOOD_GROUPS:
            flash("Donors must select a valid blood group.", "danger")
            return render_template("register.html", form_data=request.form)

        try:
            user = get_db().create_user(
                {
                    "full_name": full_name,
                    "email": email,
                    "password_hash": generate_password_hash(password),
                    "role": role,
                    "blood_group": blood_group,
                    "phone": phone,
                    "city": city,
                    "hospital_name": hospital_name,
                    "availability_status": "Available" if role == "donor" else "",
                }
            )
            get_notifier().notify_user(
                user_id=user["user_id"],
                title="Welcome to BloodBridge",
                message=f"Your {role} account has been created successfully.",
                category="system",
            )
            flash("Registration successful! Please log in with your credentials.", "success")
            return redirect(url_for("auth.login"))
        except (ValidationError, ConflictError) as exc:
            flash(str(exc), "danger")
        except DatabaseError as exc:
            flash(f"Registration failed due to a database error: {exc}", "danger")

    return render_template("register.html", form_data=request.form)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Authenticate an existing user and start a secure session."""
    if session.get("user_id"):
        return redirect(url_for(get_dashboard_endpoint(session.get("user_role", ""))))

    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""

        if not email or not password:
            flash("Email and password are required.", "danger")
            return render_template("login.html")

        try:
            user = get_db().get_user_by_email(email)
        except DatabaseError as exc:
            flash(f"Unable to sign in right now: {exc}", "danger")
            return render_template("login.html")

        if not user or not check_password_hash(user["password_hash"], password):
            flash("Invalid email or password.", "danger")
            return render_template("login.html")

        if not user.get("is_active", True):
            flash("This account has been deactivated. Please contact an administrator.", "danger")
            return render_template("login.html")

        session.clear()
        session.permanent = True
        session["user_id"] = user["user_id"]
        session["user_role"] = user["role"]
        session["user_name"] = user["full_name"]
        session["user_email"] = user["email"]

        flash(f"Welcome back, {user['full_name']}!", "success")
        next_url = request.args.get("next")
        if next_url and next_url.startswith("/") and not next_url.startswith("//"):
            return redirect(next_url)
        return redirect(url_for(get_dashboard_endpoint(user["role"])))

    return render_template("login.html")


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    """Clear the current user session."""
    session.clear()
    flash("You have been logged out safely.", "info")
    return redirect(url_for("index"))


@auth_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    """View and update the logged-in user's profile."""
    db = get_db()
    user = db.get_user_by_id(session["user_id"])
    if not user:
        session.clear()
        flash("Account not found.", "danger")
        return redirect(url_for("auth.login"))

    if request.method == "POST":
        full_name = (request.form.get("full_name") or "").strip()
        phone = (request.form.get("phone") or "").strip()
        city = (request.form.get("city") or "").strip()
        blood_group = (request.form.get("blood_group") or "").strip().upper()
        hospital_name = (request.form.get("hospital_name") or "").strip()
        availability_status = (request.form.get("availability_status") or user.get("availability_status", "")).strip()
        new_password = request.form.get("new_password") or ""

        if len(full_name) < 2:
            flash("Full name must be at least 2 characters.", "danger")
            return render_template("profile.html", user=user)

        updates = {
            "full_name": full_name,
            "phone": phone,
            "city": city,
            "hospital_name": hospital_name,
        }
        if user["role"] == "donor":
            if blood_group not in Config.BLOOD_GROUPS:
                flash("Please select a valid blood group.", "danger")
                return render_template("profile.html", user=user)
            updates["blood_group"] = blood_group
            if availability_status in {"Available", "Unavailable"}:
                updates["availability_status"] = availability_status
        elif blood_group:
            updates["blood_group"] = blood_group

        if new_password:
            if len(new_password) < 6:
                flash("New password must be at least 6 characters.", "danger")
                return render_template("profile.html", user=user)
            updates["password_hash"] = generate_password_hash(new_password)

        try:
            updated = db.update_user(user["user_id"], updates)
            session["user_name"] = updated["full_name"]
            flash("Profile updated successfully.", "success")
            return redirect(url_for("auth.profile"))
        except (ValidationError, NotFoundError, DatabaseError) as exc:
            flash(str(exc), "danger")

    return render_template("profile.html", user=user)


@auth_bp.route("/notifications/mark-read", methods=["POST"])
@login_required
def mark_notifications_read():
    """Mark all notifications as read for the current user."""
    try:
        get_db().mark_all_notifications_read(session["user_id"])
        flash("All notifications marked as read.", "info")
    except DatabaseError as exc:
        flash(f"Could not update notifications: {exc}", "danger")
    return redirect(request.referrer or url_for(get_dashboard_endpoint(session.get("user_role", ""))))
