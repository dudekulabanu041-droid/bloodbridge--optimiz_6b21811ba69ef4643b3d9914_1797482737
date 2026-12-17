"""Main Flask application factory and entry point for BloodBridge."""

from __future__ import annotations

import os

from flask import Flask, jsonify, render_template, render_template_string, session
from flask_wtf.csrf import CSRFProtect

from config import Config
from routes.admin import admin_bp
from routes.auth import auth_bp
from routes.donor import donor_bp
from routes.inventory import inventory_bp
from routes.recipient import recipient_bp
from routes.requests import requests_bp
from services.dynamodb_service import BloodBridgeDB
from services.notification_service import NotificationService

csrf = CSRFProtect()

ERROR_TEMPLATE = """
{% extends "base.html" %}
{% block title %}{{ title }} | BloodBridge{% endblock %}
{% block content %}
<div class="container py-5 text-center">
  <div class="card shadow-sm border-0 mx-auto" style="max-width: 540px;">
    <div class="card-body p-5">
      <h1 class="display-5 fw-bold text-danger">{{ code }}</h1>
      <h2 class="h4 mb-3">{{ title }}</h2>
      <p class="text-muted mb-4">{{ message }}</p>
      <a href="{{ url_for('index') }}" class="btn btn-danger px-4">Return Home</a>
    </div>
  </div>
</div>
{% endblock %}
"""


def create_app(config_class: type[Config] = Config) -> Flask:
    """Create and configure the BloodBridge Flask application."""
    app = Flask(__name__)
    app.config.from_object(config_class)

    csrf.init_app(app)

    db = BloodBridgeDB(
        db_mode=app.config.get("DB_MODE"),
        local_db_path=app.config.get("LOCAL_DB_PATH"),
        aws_region=app.config.get("AWS_REGION"),
        table_names=app.config.get("TABLE_NAMES"),
    )
    app.extensions["db"] = db
    app.extensions["notifications"] = NotificationService(db)

    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(donor_bp)
    app.register_blueprint(recipient_bp)
    app.register_blueprint(inventory_bp)
    app.register_blueprint(requests_bp)

    @app.after_request
    def apply_security_headers(response):
        """Attach baseline HTTP security headers to every response."""
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    @app.context_processor
    def inject_globals():
        """Expose user context, notifications, and domain constants to all templates."""
        user_id = session.get("user_id")
        notifications = db.list_notifications(user_id, limit=8) if user_id else []
        unread_count = sum(1 for n in notifications if not n.get("is_read"))
        return {
            "blood_groups": app.config["BLOOD_GROUPS"],
            "current_user_id": user_id,
            "current_user_role": session.get("user_role"),
            "current_user_name": session.get("user_name"),
            "nav_notifications": notifications,
            "unread_notifications_count": unread_count,
        }

    @app.route("/health")
    def health_check():
        """Health check endpoint for local verification and EC2 load balancers."""
        return jsonify(
            {
                "status": "ok",
                "app": app.config["APP_NAME"],
                "db_mode": app.config["DB_MODE"],
            }
        )

    @app.route("/")
    def index():
        """Public homepage displaying blood group availability and portals."""
        inventory_summary = db.get_inventory_summary()
        total_units = sum(item["units_available"] for item in inventory_summary)
        donors = db.list_users(role="donor")
        active_emergency = db.list_blood_requests(status="Pending", emergency_only=True)
        return render_template(
            "index.html",
            inventory_summary=inventory_summary,
            total_units=total_units,
            donor_count=len(donors),
            emergency_count=len(active_emergency),
        )

    @app.errorhandler(403)
    def forbidden(_err):
        return (
            render_template_string(
                ERROR_TEMPLATE,
                code=403,
                title="Access Forbidden",
                message="You do not have permission to view this resource.",
            ),
            403,
        )

    @app.errorhandler(404)
    def not_found(_err):
        return (
            render_template_string(
                ERROR_TEMPLATE,
                code=404,
                title="Page Not Found",
                message="The page you requested could not be found.",
            ),
            404,
        )

    @app.errorhandler(500)
    def server_error(_err):
        return (
            render_template_string(
                ERROR_TEMPLATE,
                code=500,
                title="Server Error",
                message="An unexpected error occurred. Please try again later.",
            ),
            500,
        )

    return app


app = create_app()


if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "5000"))
    app.run(host=host, port=port, debug=app.config["DEBUG"])
