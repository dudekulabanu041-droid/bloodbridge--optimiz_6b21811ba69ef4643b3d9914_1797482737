"""Application configuration for BloodBridge."""

import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _as_bool(value: str | None, default: bool = False) -> bool:
    """Convert an environment variable string into a boolean."""
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


class Config:
    """Base configuration loaded from environment variables."""

    APP_NAME = "BloodBridge"
    FLASK_ENV = os.environ.get("FLASK_ENV", "development")
    DEBUG = _as_bool(os.environ.get("FLASK_DEBUG"), default=(FLASK_ENV != "production"))

    # Never hardcode a production secret key; require it in production
    _env_secret = os.environ.get("SECRET_KEY")
    if not _env_secret:
        if FLASK_ENV == "production":
            raise RuntimeError("SECRET_KEY environment variable must be set in production.")
        _env_secret = secrets.token_hex(32)
    SECRET_KEY = _env_secret

    # Session & CSRF security
    WTF_CSRF_ENABLED = True
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _as_bool(
        os.environ.get("SESSION_COOKIE_SECURE"),
        default=(FLASK_ENV == "production"),
    )
    PERMANENT_SESSION_LIFETIME = 3600  # 1 hour

    # Database mode: "local" (JSON store) or "aws" (DynamoDB via Boto3 + IAM Role)
    DB_MODE = os.environ.get("DB_MODE", "local").strip().lower()
    LOCAL_DB_PATH = str(
        (BASE_DIR / os.environ.get("LOCAL_DB_PATH", "data/local_db.json")).resolve()
        if not os.path.isabs(os.environ.get("LOCAL_DB_PATH", "data/local_db.json"))
        else Path(os.environ["LOCAL_DB_PATH"])
    )

    # AWS DynamoDB settings (credentials come from EC2 IAM role or local AWS profile)
    AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")
    DYNAMODB_TABLE_PREFIX = os.environ.get("DYNAMODB_TABLE_PREFIX", "BloodBridge_")

    TABLE_NAMES = {
        "users": f"{DYNAMODB_TABLE_PREFIX}Users",
        "inventory": f"{DYNAMODB_TABLE_PREFIX}BloodInventory",
        "requests": f"{DYNAMODB_TABLE_PREFIX}BloodRequests",
        "donations": f"{DYNAMODB_TABLE_PREFIX}Donations",
        "notifications": f"{DYNAMODB_TABLE_PREFIX}Notifications",
    }

    # Domain constants
    BLOOD_GROUPS = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]
    USER_ROLES = ["admin", "donor", "recipient"]
    REQUEST_STATUSES = ["Pending", "Approved", "Fulfilled", "Rejected"]


class TestingConfig(Config):
    """Configuration for automated pytest runs."""

    TESTING = True
    DEBUG = False
    WTF_CSRF_ENABLED = False
    DB_MODE = "local"
    SESSION_COOKIE_SECURE = False
