"""Database service layer supporting local JSON mock mode and AWS DynamoDB."""

from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import boto3
from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import BotoCoreError, ClientError

from config import Config


class DatabaseError(Exception):
    """Base exception for database operations."""


class ValidationError(DatabaseError):
    """Raised when input data fails validation."""


class NotFoundError(DatabaseError):
    """Raised when a requested item does not exist."""


class ConflictError(DatabaseError):
    """Raised when a unique constraint or state conflict occurs."""


class InsufficientInventoryError(DatabaseError):
    """Raised when attempting to deduct more blood units than available."""


def _utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format with microsecond precision."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _to_dynamo(value: Any) -> Any:
    """Convert Python ints/floats inside nested structures for DynamoDB."""
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {k: _to_dynamo(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_to_dynamo(v) for v in value]
    return value


def _from_dynamo(value: Any) -> Any:
    """Convert DynamoDB Decimal values back to Python int/float."""
    if isinstance(value, Decimal):
        return int(value) if value % 1 == 0 else float(value)
    if isinstance(value, dict):
        return {k: _from_dynamo(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_from_dynamo(v) for v in value]
    return value


class BloodBridgeDB:
    """Unified repository abstracting local JSON storage and AWS DynamoDB."""

    def __init__(
        self,
        db_mode: str | None = None,
        local_db_path: str | None = None,
        aws_region: str | None = None,
        table_names: dict[str, str] | None = None,
    ) -> None:
        self.db_mode = (db_mode or Config.DB_MODE).lower()
        if self.db_mode not in {"local", "aws"}:
            raise ValidationError(f"Unsupported DB_MODE: {self.db_mode}")

        self.local_db_path = Path(local_db_path or Config.LOCAL_DB_PATH)
        self.aws_region = aws_region or Config.AWS_REGION
        self.table_names = table_names or Config.TABLE_NAMES
        self._lock = threading.Lock()
        self._dynamodb = None

        if self.db_mode == "local":
            self._init_local_store()
        else:
            # Uses IAM Role on EC2 or default AWS credential chain; never hardcode keys
            self._dynamodb = boto3.resource("dynamodb", region_name=self.aws_region)

    # ------------------------------------------------------------------
    # Local JSON Storage Helpers
    # ------------------------------------------------------------------
    def _empty_store(self) -> dict[str, Any]:
        return {
            "users": {},
            "inventory": {},
            "requests": {},
            "donations": {},
            "notifications": {},
        }

    def _init_local_store(self) -> None:
        self.local_db_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.local_db_path.exists():
            data = self._empty_store()
            for group in Config.BLOOD_GROUPS:
                data["inventory"][f"{group}|STOCK"] = {
                    "blood_group": group,
                    "record_id": "STOCK",
                    "units_available": 0,
                    "nearest_expiry": "",
                    "updated_at": _utc_now_iso(),
                    "updated_by": "system",
                }
            self._write_local(data)

    def _read_local(self) -> dict[str, Any]:
        if not self.local_db_path.exists():
            self._init_local_store()
        with open(self.local_db_path, "r", encoding="utf-8") as fh:
            return json.load(fh)

    def _write_local(self, data: dict[str, Any]) -> None:
        tmp_path = self.local_db_path.with_suffix(".tmp")
        with open(tmp_path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
        os.replace(tmp_path, self.local_db_path)

    def _table(self, key: str):
        if self._dynamodb is None:
            raise DatabaseError("DynamoDB resource is not initialized.")
        return self._dynamodb.Table(self.table_names[key])

    # ------------------------------------------------------------------
    # Validation Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def validate_blood_group(blood_group: str) -> str:
        group = (blood_group or "").strip().upper()
        if group not in Config.BLOOD_GROUPS:
            raise ValidationError(
                f"Invalid blood group '{blood_group}'. Must be one of {', '.join(Config.BLOOD_GROUPS)}."
            )
        return group

    @staticmethod
    def validate_positive_int(value: Any, field_name: str = "units") -> int:
        try:
            num = int(value)
        except (TypeError, ValueError) as exc:
            raise ValidationError(f"{field_name} must be a whole number.") from exc
        if num <= 0:
            raise ValidationError(f"{field_name} must be greater than zero.")
        return num

    # ------------------------------------------------------------------
    # Users CRUD
    # ------------------------------------------------------------------
    def create_user(self, user_data: dict[str, Any]) -> dict[str, Any]:
        email = (user_data.get("email") or "").strip().lower()
        if not email or "@" not in email:
            raise ValidationError("A valid email address is required.")

        role = (user_data.get("role") or "").strip().lower()
        if role not in Config.USER_ROLES:
            raise ValidationError("Role must be admin, donor, or recipient.")

        blood_group = user_data.get("blood_group", "")
        if role == "donor" or blood_group:
            blood_group = self.validate_blood_group(blood_group)

        if self.get_user_by_email(email) is not None:
            raise ConflictError("An account with this email already exists.")

        now = _utc_now_iso()
        record = {
            "user_id": user_data.get("user_id") or str(uuid.uuid4()),
            "email": email,
            "full_name": (user_data.get("full_name") or "").strip(),
            "password_hash": user_data["password_hash"],
            "role": role,
            "blood_group": blood_group,
            "phone": (user_data.get("phone") or "").strip(),
            "city": (user_data.get("city") or "").strip(),
            "hospital_name": (user_data.get("hospital_name") or "").strip(),
            "availability_status": user_data.get("availability_status", "Available" if role == "donor" else ""),
            "last_donation_date": user_data.get("last_donation_date", ""),
            "is_active": bool(user_data.get("is_active", True)),
            "created_at": now,
            "updated_at": now,
        }

        if self.db_mode == "local":
            with self._lock:
                store = self._read_local()
                store["users"][record["user_id"]] = record
                self._write_local(store)
            return record

        try:
            self._table("users").put_item(
                Item=_to_dynamo(record),
                ConditionExpression="attribute_not_exists(user_id)",
            )
            return record
        except ClientError as exc:
            raise DatabaseError(f"Failed to create user in DynamoDB: {exc.response['Error']['Message']}") from exc
        except BotoCoreError as exc:
            raise DatabaseError(f"AWS connectivity error while creating user: {exc}") from exc

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        if not user_id:
            return None
        if self.db_mode == "local":
            with self._lock:
                store = self._read_local()
                return store["users"].get(user_id)
        try:
            resp = self._table("users").get_item(Key={"user_id": user_id})
            item = resp.get("Item")
            return _from_dynamo(item) if item else None
        except (ClientError, BotoCoreError) as exc:
            raise DatabaseError(f"Failed to fetch user: {exc}") from exc

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        normalized = (email or "").strip().lower()
        if not normalized:
            return None
        if self.db_mode == "local":
            with self._lock:
                store = self._read_local()
                for user in store["users"].values():
                    if user.get("email") == normalized:
                        return user
                return None
        try:
            resp = self._table("users").query(
                IndexName="email-index",
                KeyConditionExpression=Key("email").eq(normalized),
                Limit=1,
            )
            items = resp.get("Items", [])
            return _from_dynamo(items[0]) if items else None
        except ClientError as exc:
            # Fallback to filtered scan only if GSI does not exist yet
            if exc.response["Error"]["Code"] == "ValidationException":
                resp = self._table("users").scan(FilterExpression=Attr("email").eq(normalized))
                items = resp.get("Items", [])
                return _from_dynamo(items[0]) if items else None
            raise DatabaseError(f"Failed to query user by email: {exc}") from exc
        except BotoCoreError as exc:
            raise DatabaseError(f"AWS error querying user by email: {exc}") from exc

    def list_users(self, role: str | None = None) -> list[dict[str, Any]]:
        if self.db_mode == "local":
            with self._lock:
                store = self._read_local()
                users = list(store["users"].values())
        else:
            try:
                table = self._table("users")
                scan_kwargs: dict[str, Any] = {}
                if role:
                    scan_kwargs["FilterExpression"] = Attr("role").eq(role)
                resp = table.scan(**scan_kwargs)
                users = [_from_dynamo(item) for item in resp.get("Items", [])]
                while "LastEvaluatedKey" in resp:
                    scan_kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
                    resp = table.scan(**scan_kwargs)
                    users.extend(_from_dynamo(item) for item in resp.get("Items", []))
            except (ClientError, BotoCoreError) as exc:
                raise DatabaseError(f"Failed to list users: {exc}") from exc

        if role:
            users = [u for u in users if u.get("role") == role]
        return sorted(users, key=lambda u: u.get("created_at", ""), reverse=True)

    def update_user(self, user_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        allowed_fields = {
            "full_name",
            "blood_group",
            "phone",
            "city",
            "hospital_name",
            "availability_status",
            "last_donation_date",
            "is_active",
            "password_hash",
        }
        clean_updates = {k: v for k, v in updates.items() if k in allowed_fields}
        if "blood_group" in clean_updates and clean_updates["blood_group"]:
            clean_updates["blood_group"] = self.validate_blood_group(clean_updates["blood_group"])
        clean_updates["updated_at"] = _utc_now_iso()

        if self.db_mode == "local":
            with self._lock:
                store = self._read_local()
                user = store["users"].get(user_id)
                if not user:
                    raise NotFoundError("User not found.")
                user.update(clean_updates)
                store["users"][user_id] = user
                self._write_local(store)
                return user

        expr_parts = []
        expr_names = {}
        expr_values = {}
        for idx, (key, val) in enumerate(clean_updates.items()):
            name_token = f"#k{idx}"
            val_token = f":v{idx}"
            expr_parts.append(f"{name_token} = {val_token}")
            expr_names[name_token] = key
            expr_values[val_token] = _to_dynamo(val)

        try:
            resp = self._table("users").update_item(
                Key={"user_id": user_id},
                UpdateExpression="SET " + ", ".join(expr_parts),
                ExpressionAttributeNames=expr_names,
                ExpressionAttributeValues=expr_values,
                ConditionExpression="attribute_exists(user_id)",
                ReturnValues="ALL_NEW",
            )
            return _from_dynamo(resp["Attributes"])
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise NotFoundError("User not found.") from exc
            raise DatabaseError(f"Failed to update user: {exc}") from exc
        except BotoCoreError as exc:
            raise DatabaseError(f"AWS error updating user: {exc}") from exc

    def delete_user(self, user_id: str) -> None:
        if self.db_mode == "local":
            with self._lock:
                store = self._read_local()
                if user_id not in store["users"]:
                    raise NotFoundError("User not found.")
                del store["users"][user_id]
                self._write_local(store)
            return
        try:
            self._table("users").delete_item(
                Key={"user_id": user_id},
                ConditionExpression="attribute_exists(user_id)",
            )
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise NotFoundError("User not found.") from exc
            raise DatabaseError(f"Failed to delete user: {exc}") from exc

    # ------------------------------------------------------------------
    # Blood Inventory Operations (Atomic non-negative stock + Batch & TX logs)
    # ------------------------------------------------------------------
    def _ensure_stock_record_aws(self, blood_group: str) -> dict[str, Any]:
        table = self._table("inventory")
        resp = table.get_item(Key={"blood_group": blood_group, "record_id": "STOCK"})
        if "Item" in resp:
            return _from_dynamo(resp["Item"])
        item = {
            "blood_group": blood_group,
            "record_id": "STOCK",
            "units_available": 0,
            "nearest_expiry": "",
            "updated_at": _utc_now_iso(),
            "updated_by": "system",
        }
        try:
            table.put_item(
                Item=_to_dynamo(item),
                ConditionExpression="attribute_not_exists(blood_group) AND attribute_not_exists(record_id)",
            )
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise
            resp = table.get_item(Key={"blood_group": blood_group, "record_id": "STOCK"})
            return _from_dynamo(resp["Item"])
        return item

    def get_inventory_summary(self) -> list[dict[str, Any]]:
        summary: list[dict[str, Any]] = []
        if self.db_mode == "local":
            with self._lock:
                store = self._read_local()
                for group in Config.BLOOD_GROUPS:
                    key = f"{group}|STOCK"
                    item = store["inventory"].get(
                        key,
                        {
                            "blood_group": group,
                            "record_id": "STOCK",
                            "units_available": 0,
                            "nearest_expiry": "",
                            "updated_at": "",
                            "updated_by": "system",
                        },
                    )
                    summary.append(item)
            return summary

        try:
            for group in Config.BLOOD_GROUPS:
                summary.append(self._ensure_stock_record_aws(group))
            return summary
        except (ClientError, BotoCoreError) as exc:
            raise DatabaseError(f"Failed to load blood inventory: {exc}") from exc

    def get_blood_group_stock(self, blood_group: str) -> dict[str, Any]:
        group = self.validate_blood_group(blood_group)
        if self.db_mode == "local":
            with self._lock:
                store = self._read_local()
                return store["inventory"].get(
                    f"{group}|STOCK",
                    {
                        "blood_group": group,
                        "record_id": "STOCK",
                        "units_available": 0,
                        "nearest_expiry": "",
                        "updated_at": "",
                        "updated_by": "system",
                    },
                )
        try:
            return self._ensure_stock_record_aws(group)
        except (ClientError, BotoCoreError) as exc:
            raise DatabaseError(f"Failed to load stock for {group}: {exc}") from exc

    def add_blood_units(
        self,
        blood_group: str,
        units: int,
        expiry_date: str,
        performed_by: str,
        source: str = "Blood Bank Collection",
        notes: str = "",
    ) -> dict[str, Any]:
        group = self.validate_blood_group(blood_group)
        qty = self.validate_positive_int(units, "Units")
        expiry = (expiry_date or "").strip()
        if not expiry:
            raise ValidationError("Expiry date is required (YYYY-MM-DD).")
        try:
            parsed_expiry = datetime.strptime(expiry, "%Y-%m-%d").date()
        except ValueError as exc:
            raise ValidationError("Expiry date must use YYYY-MM-DD format.") from exc
        if parsed_expiry < datetime.now(timezone.utc).date():
            raise ValidationError("Cannot add blood units that are already expired.")

        now = _utc_now_iso()
        tx_id = f"TX#{now}#{uuid.uuid4().hex[:8]}"
        batch_id = f"BATCH#{expiry}#{uuid.uuid4().hex[:8]}"

        if self.db_mode == "local":
            with self._lock:
                store = self._read_local()
                stock_key = f"{group}|STOCK"
                stock = store["inventory"].get(
                    stock_key,
                    {
                        "blood_group": group,
                        "record_id": "STOCK",
                        "units_available": 0,
                        "nearest_expiry": "",
                        "updated_at": now,
                        "updated_by": performed_by,
                    },
                )
                new_balance = int(stock.get("units_available", 0)) + qty
                current_expiry = stock.get("nearest_expiry", "")
                nearest = expiry if not current_expiry or expiry < current_expiry else current_expiry

                stock.update(
                    {
                        "units_available": new_balance,
                        "nearest_expiry": nearest,
                        "updated_at": now,
                        "updated_by": performed_by,
                    }
                )
                store["inventory"][stock_key] = stock
                store["inventory"][f"{group}|{batch_id}"] = {
                    "blood_group": group,
                    "record_id": batch_id,
                    "units": qty,
                    "expiry_date": expiry,
                    "source": source.strip() or "Blood Bank Collection",
                    "added_by": performed_by,
                    "created_at": now,
                }
                store["inventory"][f"{group}|{tx_id}"] = {
                    "blood_group": group,
                    "record_id": tx_id,
                    "action": "ADD",
                    "units_change": qty,
                    "balance_after": new_balance,
                    "expiry_date": expiry,
                    "notes": notes.strip() or f"Added {qty} unit(s) from {source}",
                    "performed_by": performed_by,
                    "created_at": now,
                }
                self._write_local(store)
                return stock

        try:
            table = self._table("inventory")
            stock = self._ensure_stock_record_aws(group)
            current_expiry = stock.get("nearest_expiry", "")
            nearest = expiry if not current_expiry or expiry < current_expiry else current_expiry
            resp = table.update_item(
                Key={"blood_group": group, "record_id": "STOCK"},
                UpdateExpression=(
                    "SET units_available = if_not_exists(units_available, :zero) + :qty, "
                    "nearest_expiry = :exp, updated_at = :now, updated_by = :by"
                ),
                ExpressionAttributeValues=_to_dynamo(
                    {
                        ":zero": 0,
                        ":qty": qty,
                        ":exp": nearest,
                        ":now": now,
                        ":by": performed_by,
                    }
                ),
                ReturnValues="ALL_NEW",
            )
            updated_stock = _from_dynamo(resp["Attributes"])
            table.put_item(
                Item=_to_dynamo(
                    {
                        "blood_group": group,
                        "record_id": batch_id,
                        "units": qty,
                        "expiry_date": expiry,
                        "source": source.strip() or "Blood Bank Collection",
                        "added_by": performed_by,
                        "created_at": now,
                    }
                )
            )
            table.put_item(
                Item=_to_dynamo(
                    {
                        "blood_group": group,
                        "record_id": tx_id,
                        "action": "ADD",
                        "units_change": qty,
                        "balance_after": updated_stock["units_available"],
                        "expiry_date": expiry,
                        "notes": notes.strip() or f"Added {qty} unit(s) from {source}",
                        "performed_by": performed_by,
                        "created_at": now,
                    }
                )
            )
            return updated_stock
        except (ClientError, BotoCoreError) as exc:
            raise DatabaseError(f"Failed to add blood units: {exc}") from exc

    def deduct_blood_units(
        self,
        blood_group: str,
        units: int,
        performed_by: str,
        notes: str = "",
    ) -> dict[str, Any]:
        group = self.validate_blood_group(blood_group)
        qty = self.validate_positive_int(units, "Units")
        now = _utc_now_iso()
        tx_id = f"TX#{now}#{uuid.uuid4().hex[:8]}"

        if self.db_mode == "local":
            with self._lock:
                store = self._read_local()
                stock_key = f"{group}|STOCK"
                stock = store["inventory"].get(stock_key)
                current = int(stock.get("units_available", 0)) if stock else 0
                if current < qty:
                    raise InsufficientInventoryError(
                        f"Insufficient {group} stock: requested {qty} unit(s), only {current} available."
                    )
                new_balance = current - qty
                stock["units_available"] = new_balance
                stock["updated_at"] = now
                stock["updated_by"] = performed_by
                store["inventory"][stock_key] = stock
                store["inventory"][f"{group}|{tx_id}"] = {
                    "blood_group": group,
                    "record_id": tx_id,
                    "action": "DEDUCT",
                    "units_change": -qty,
                    "balance_after": new_balance,
                    "expiry_date": stock.get("nearest_expiry", ""),
                    "notes": notes.strip() or f"Issued {qty} unit(s)",
                    "performed_by": performed_by,
                    "created_at": now,
                }
                self._write_local(store)
                return stock

        try:
            table = self._table("inventory")
            self._ensure_stock_record_aws(group)
            resp = table.update_item(
                Key={"blood_group": group, "record_id": "STOCK"},
                UpdateExpression="SET units_available = units_available - :qty, updated_at = :now, updated_by = :by",
                ConditionExpression="units_available >= :qty",
                ExpressionAttributeValues=_to_dynamo(
                    {
                        ":qty": qty,
                        ":now": now,
                        ":by": performed_by,
                    }
                ),
                ReturnValues="ALL_NEW",
            )
            updated_stock = _from_dynamo(resp["Attributes"])
            table.put_item(
                Item=_to_dynamo(
                    {
                        "blood_group": group,
                        "record_id": tx_id,
                        "action": "DEDUCT",
                        "units_change": -qty,
                        "balance_after": updated_stock["units_available"],
                        "expiry_date": updated_stock.get("nearest_expiry", ""),
                        "notes": notes.strip() or f"Issued {qty} unit(s)",
                        "performed_by": performed_by,
                        "created_at": now,
                    }
                )
            )
            return updated_stock
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                stock = self.get_blood_group_stock(group)
                avail = stock.get("units_available", 0)
                raise InsufficientInventoryError(
                    f"Insufficient {group} stock: requested {qty} unit(s), only {avail} available."
                ) from exc
            raise DatabaseError(f"Failed to deduct blood units: {exc}") from exc
        except BotoCoreError as exc:
            raise DatabaseError(f"AWS error deducting blood units: {exc}") from exc

    def set_blood_units_direct(
        self,
        blood_group: str,
        new_units: int,
        expiry_date: str,
        performed_by: str,
        notes: str = "Manual inventory adjustment",
    ) -> dict[str, Any]:
        group = self.validate_blood_group(blood_group)
        try:
            qty = int(new_units)
        except (TypeError, ValueError) as exc:
            raise ValidationError("Units must be a whole number.") from exc
        if qty < 0:
            raise ValidationError("Inventory cannot be negative.")
        expiry = (expiry_date or "").strip()
        if expiry:
            try:
                datetime.strptime(expiry, "%Y-%m-%d")
            except ValueError as exc:
                raise ValidationError("Expiry date must use YYYY-MM-DD format.") from exc

        now = _utc_now_iso()
        tx_id = f"TX#{now}#{uuid.uuid4().hex[:8]}"

        if self.db_mode == "local":
            with self._lock:
                store = self._read_local()
                stock_key = f"{group}|STOCK"
                old_units = int(store["inventory"].get(stock_key, {}).get("units_available", 0))
                stock = {
                    "blood_group": group,
                    "record_id": "STOCK",
                    "units_available": qty,
                    "nearest_expiry": expiry,
                    "updated_at": now,
                    "updated_by": performed_by,
                }
                store["inventory"][stock_key] = stock
                store["inventory"][f"{group}|{tx_id}"] = {
                    "blood_group": group,
                    "record_id": tx_id,
                    "action": "ADJUST",
                    "units_change": qty - old_units,
                    "balance_after": qty,
                    "expiry_date": expiry,
                    "notes": notes.strip() or "Manual inventory adjustment",
                    "performed_by": performed_by,
                    "created_at": now,
                }
                self._write_local(store)
                return stock

        try:
            table = self._table("inventory")
            old_stock = self._ensure_stock_record_aws(group)
            old_units = int(old_stock.get("units_available", 0))
            resp = table.update_item(
                Key={"blood_group": group, "record_id": "STOCK"},
                UpdateExpression="SET units_available = :qty, nearest_expiry = :exp, updated_at = :now, updated_by = :by",
                ExpressionAttributeValues=_to_dynamo(
                    {
                        ":qty": qty,
                        ":exp": expiry,
                        ":now": now,
                        ":by": performed_by,
                    }
                ),
                ReturnValues="ALL_NEW",
            )
            updated_stock = _from_dynamo(resp["Attributes"])
            table.put_item(
                Item=_to_dynamo(
                    {
                        "blood_group": group,
                        "record_id": tx_id,
                        "action": "ADJUST",
                        "units_change": qty - old_units,
                        "balance_after": qty,
                        "expiry_date": expiry,
                        "notes": notes.strip() or "Manual inventory adjustment",
                        "performed_by": performed_by,
                        "created_at": now,
                    }
                )
            )
            return updated_stock
        except (ClientError, BotoCoreError) as exc:
            raise DatabaseError(f"Failed to adjust blood inventory: {exc}") from exc

    def list_inventory_batches(self, blood_group: str | None = None) -> list[dict[str, Any]]:
        groups = [self.validate_blood_group(blood_group)] if blood_group else Config.BLOOD_GROUPS
        batches: list[dict[str, Any]] = []
        if self.db_mode == "local":
            with self._lock:
                store = self._read_local()
                for item in store["inventory"].values():
                    if item.get("blood_group") in groups and str(item.get("record_id", "")).startswith("BATCH#"):
                        batches.append(item)
        else:
            try:
                table = self._table("inventory")
                for group in groups:
                    resp = table.query(
                        KeyConditionExpression=Key("blood_group").eq(group) & Key("record_id").begins_with("BATCH#")
                    )
                    batches.extend(_from_dynamo(item) for item in resp.get("Items", []))
            except (ClientError, BotoCoreError) as exc:
                raise DatabaseError(f"Failed to load inventory batches: {exc}") from exc
        return sorted(batches, key=lambda b: b.get("expiry_date", "9999-12-31"))

    def list_inventory_transactions(self, blood_group: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        groups = [self.validate_blood_group(blood_group)] if blood_group else Config.BLOOD_GROUPS
        txs: list[dict[str, Any]] = []
        if self.db_mode == "local":
            with self._lock:
                store = self._read_local()
                for item in store["inventory"].values():
                    if item.get("blood_group") in groups and str(item.get("record_id", "")).startswith("TX#"):
                        txs.append(item)
        else:
            try:
                table = self._table("inventory")
                for group in groups:
                    resp = table.query(
                        KeyConditionExpression=Key("blood_group").eq(group) & Key("record_id").begins_with("TX#"),
                        ScanIndexForward=False,
                        Limit=limit,
                    )
                    txs.extend(_from_dynamo(item) for item in resp.get("Items", []))
            except (ClientError, BotoCoreError) as exc:
                raise DatabaseError(f"Failed to load inventory history: {exc}") from exc
        txs.sort(key=lambda t: t.get("created_at", ""), reverse=True)
        return txs[:limit]

    # ------------------------------------------------------------------
    # Blood Requests CRUD
    # ------------------------------------------------------------------
    def create_blood_request(self, req_data: dict[str, Any]) -> dict[str, Any]:
        group = self.validate_blood_group(req_data.get("blood_group", ""))
        units = self.validate_positive_int(req_data.get("units_requested"), "Units requested")
        hospital = (req_data.get("hospital_name") or "").strip()
        phone = (req_data.get("contact_phone") or "").strip()
        if not hospital:
            raise ValidationError("Hospital name is required.")
        if not phone:
            raise ValidationError("Contact phone number is required.")

        is_emergency = bool(req_data.get("is_emergency", False))
        now = _utc_now_iso()
        record = {
            "request_id": req_data.get("request_id") or f"REQ-{uuid.uuid4().hex[:8].upper()}",
            "recipient_id": req_data["recipient_id"],
            "recipient_name": (req_data.get("recipient_name") or "").strip(),
            "blood_group": group,
            "units_requested": units,
            "hospital_name": hospital,
            "contact_phone": phone,
            "city": (req_data.get("city") or "").strip(),
            "urgency": "Emergency" if is_emergency else "Normal",
            "is_emergency": is_emergency,
            "reason": (req_data.get("reason") or "").strip(),
            "status": "Pending",
            "admin_notes": "",
            "created_at": now,
            "updated_at": now,
        }

        if self.db_mode == "local":
            with self._lock:
                store = self._read_local()
                store["requests"][record["request_id"]] = record
                self._write_local(store)
            return record

        try:
            self._table("requests").put_item(Item=_to_dynamo(record))
            return record
        except (ClientError, BotoCoreError) as exc:
            raise DatabaseError(f"Failed to create blood request: {exc}") from exc

    def get_blood_request(self, request_id: str) -> dict[str, Any] | None:
        if not request_id:
            return None
        if self.db_mode == "local":
            with self._lock:
                store = self._read_local()
                return store["requests"].get(request_id)
        try:
            resp = self._table("requests").get_item(Key={"request_id": request_id})
            item = resp.get("Item")
            return _from_dynamo(item) if item else None
        except (ClientError, BotoCoreError) as exc:
            raise DatabaseError(f"Failed to fetch blood request: {exc}") from exc

    def list_blood_requests(
        self,
        recipient_id: str | None = None,
        status: str | None = None,
        blood_group: str | None = None,
        emergency_only: bool = False,
    ) -> list[dict[str, Any]]:
        if self.db_mode == "local":
            with self._lock:
                store = self._read_local()
                items = list(store["requests"].values())
        else:
            try:
                table = self._table("requests")
                if recipient_id:
                    try:
                        resp = table.query(
                            IndexName="recipient-index",
                            KeyConditionExpression=Key("recipient_id").eq(recipient_id),
                        )
                        items = [_from_dynamo(i) for i in resp.get("Items", [])]
                    except ClientError as exc:
                        if exc.response["Error"]["Code"] == "ValidationException":
                            resp = table.scan(FilterExpression=Attr("recipient_id").eq(recipient_id))
                            items = [_from_dynamo(i) for i in resp.get("Items", [])]
                        else:
                            raise
                else:
                    resp = table.scan()
                    items = [_from_dynamo(i) for i in resp.get("Items", [])]
                    while "LastEvaluatedKey" in resp:
                        resp = table.scan(ExclusiveStartKey=resp["LastEvaluatedKey"])
                        items.extend(_from_dynamo(i) for i in resp.get("Items", []))
            except (ClientError, BotoCoreError) as exc:
                raise DatabaseError(f"Failed to list blood requests: {exc}") from exc

        if recipient_id:
            items = [r for r in items if r.get("recipient_id") == recipient_id]
        if status:
            items = [r for r in items if r.get("status") == status]
        if blood_group:
            items = [r for r in items if r.get("blood_group") == blood_group]
        if emergency_only:
            items = [r for r in items if r.get("is_emergency")]

        # Sort emergencies first, then newest first
        return sorted(
            items,
            key=lambda r: (1 if r.get("is_emergency") else 0, r.get("created_at", "")),
            reverse=True,
        )

    def add_donor_interest(self, request_id: str, donor_id: str) -> dict[str, Any]:
        """Record a matching donor's interest in an approved blood request."""
        if self.db_mode == "local":
            with self._lock:
                store = self._read_local()
                blood_request = store["requests"].get(request_id)
                donor = store["users"].get(donor_id)

                if not blood_request:
                    raise NotFoundError("Blood request not found.")

                if blood_request.get("status") != "Approved":
                    raise ValidationError("You can respond only to approved requests.")

                if not donor or donor.get("role") != "donor":
                    raise ValidationError("Only registered donors can respond.")

                if not donor.get("is_active", True):
                    raise ValidationError("Your donor account is inactive.")

                if donor.get("availability_status") != "Available":
                    raise ValidationError("You must be available to donate.")

                if donor.get("blood_group") != blood_request.get("blood_group"):
                    raise ValidationError("This request does not match your blood group.")

                interested = blood_request.setdefault("interested_donors", [])

                if donor_id in interested:
                    raise ConflictError("You have already responded to this request.")

                interested.append(donor_id)
                blood_request["updated_at"] = _utc_now_iso()
                store["requests"][request_id] = blood_request
                self._write_local(store)
                return blood_request

        # AWS DynamoDB mode
        blood_request = self.get_blood_request(request_id)
        donor = self.get_user_by_id(donor_id)

        if not blood_request:
            raise NotFoundError("Blood request not found.")

        if blood_request.get("status") != "Approved":
            raise ValidationError("You can respond only to approved requests.")

        if not donor or donor.get("role") != "donor":
            raise ValidationError("Only registered donors can respond.")

        if not donor.get("is_active", True):
            raise ValidationError("Your donor account is inactive.")

        if donor.get("availability_status") != "Available":
            raise ValidationError("You must be available to donate.")

        if donor.get("blood_group") != blood_request.get("blood_group"):
            raise ValidationError("This request does not match your blood group.")

        try:
            resp = self._table("requests").update_item(
                Key={"request_id": request_id},
                UpdateExpression=(
                    "SET interested_donors = "
                    "list_append(if_not_exists(interested_donors, :empty), :donor)"
                ),
                ExpressionAttributeValues={
                    ":empty": [],
                    ":donor": [donor_id],
                },
                ConditionExpression=(
                    Attr("status").eq("Approved")
                    & (
                        Attr("interested_donors").not_exists()
                        | ~Attr("interested_donors").contains(donor_id)
                    )
                ),
                ReturnValues="ALL_NEW",
            )
            return _from_dynamo(resp["Attributes"])

        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                latest = self.get_blood_request(request_id)
                if not latest:
                    raise NotFoundError("Blood request not found.") from exc
                if latest.get("status") != "Approved":
                    raise ValidationError("This request is no longer approved.") from exc
                raise ConflictError("You have already responded to this request.") from exc

            raise DatabaseError(f"Failed to save donor response: {exc}") from exc

        except BotoCoreError as exc:
            raise DatabaseError(f"AWS error saving donor response: {exc}") from exc

    def list_interested_donors(
        self,
        request_id: str,
        recipient_id: str,
    ) -> list[dict[str, Any]]:
        """Return contact details only to the owner of an approved request."""
        blood_request = self.get_blood_request(request_id)

        if not blood_request or blood_request.get("recipient_id") != recipient_id:
            raise NotFoundError("Blood request not found.")

        if blood_request.get("status") not in {"Approved", "Fulfilled"}:
            return []

        result = []

        for donor_id in blood_request.get("interested_donors", []):
            donor = self.get_user_by_id(donor_id)

            if donor and donor.get("role") == "donor":
                result.append({
                    "user_id": donor.get("user_id"),
                    "full_name": donor.get("full_name"),
                    "phone": donor.get("phone"),
                    "blood_group": donor.get("blood_group"),
                    "city": donor.get("city"),
                })

        return result
        
    def update_blood_request_status(
        self,
        request_id: str,
        new_status: str,
        admin_notes: str = "",
    ) -> dict[str, Any]:
        if new_status not in Config.REQUEST_STATUSES:
            raise ValidationError(f"Invalid request status: {new_status}")
        now = _utc_now_iso()

        if self.db_mode == "local":
            with self._lock:
                store = self._read_local()
                req = store["requests"].get(request_id)
                if not req:
                    raise NotFoundError("Blood request not found.")
                req["status"] = new_status
                req["admin_notes"] = admin_notes.strip()
                req["updated_at"] = now
                store["requests"][request_id] = req
                self._write_local(store)
                return req

        try:
            resp = self._table("requests").update_item(
                Key={"request_id": request_id},
                UpdateExpression="SET #st = :st, admin_notes = :notes, updated_at = :now",
                ExpressionAttributeNames={"#st": "status"},
                ExpressionAttributeValues=_to_dynamo(
                    {
                        ":st": new_status,
                        ":notes": admin_notes.strip(),
                        ":now": now,
                    }
                ),
                ConditionExpression="attribute_exists(request_id)",
                ReturnValues="ALL_NEW",
            )
            return _from_dynamo(resp["Attributes"])
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise NotFoundError("Blood request not found.") from exc
            raise DatabaseError(f"Failed to update request status: {exc}") from exc
        except BotoCoreError as exc:
            raise DatabaseError(f"AWS error updating request status: {exc}") from exc

    # ------------------------------------------------------------------
    # Donations CRUD
    # ------------------------------------------------------------------
    def record_donation(self, donation_data: dict[str, Any]) -> dict[str, Any]:
        donor_id = donation_data["donor_id"]
        group = self.validate_blood_group(donation_data.get("blood_group", ""))
        units = self.validate_positive_int(donation_data.get("units_donated", 1), "Units donated")
        donation_date = (donation_data.get("donation_date") or datetime.now(timezone.utc).strftime("%Y-%m-%d")).strip()
        now = _utc_now_iso()
        donation_id = f"DON#{donation_date}#{uuid.uuid4().hex[:8]}"

        record = {
            "donor_id": donor_id,
            "donation_id": donation_id,
            "donor_name": (donation_data.get("donor_name") or "").strip(),
            "blood_group": group,
            "units_donated": units,
            "donation_date": donation_date,
            "center_name": (donation_data.get("center_name") or "BloodBridge Main Center").strip(),
            "notes": (donation_data.get("notes") or "").strip(),
            "recorded_by": donation_data.get("recorded_by", "admin"),
            "created_at": now,
        }

        if self.db_mode == "local":
            with self._lock:
                store = self._read_local()
                store["donations"][f"{donor_id}|{donation_id}"] = record
                self._write_local(store)
            return record

        try:
            self._table("donations").put_item(Item=_to_dynamo(record))
            return record
        except (ClientError, BotoCoreError) as exc:
            raise DatabaseError(f"Failed to record donation: {exc}") from exc

    def list_donations_for_donor(self, donor_id: str) -> list[dict[str, Any]]:
        if self.db_mode == "local":
            with self._lock:
                store = self._read_local()
                items = [d for d in store["donations"].values() if d.get("donor_id") == donor_id]
        else:
            try:
                resp = self._table("donations").query(
                    KeyConditionExpression=Key("donor_id").eq(donor_id),
                    ScanIndexForward=False,
                )
                items = [_from_dynamo(i) for i in resp.get("Items", [])]
            except (ClientError, BotoCoreError) as exc:
                raise DatabaseError(f"Failed to query donations: {exc}") from exc
        return sorted(items, key=lambda d: d.get("donation_date", ""), reverse=True)

    # ------------------------------------------------------------------
    # Notifications CRUD
    # ------------------------------------------------------------------
    def create_notification(
        self,
        user_id: str,
        title: str,
        message: str,
        category: str = "system",
        related_id: str = "",
    ) -> dict[str, Any]:
        now = _utc_now_iso()
        notif_id = f"NOTIF#{now}#{uuid.uuid4().hex[:8]}"
        record = {
            "user_id": user_id,
            "notification_id": notif_id,
            "title": title.strip(),
            "message": message.strip(),
            "category": category,
            "is_read": False,
            "related_id": related_id,
            "created_at": now,
        }

        if self.db_mode == "local":
            with self._lock:
                store = self._read_local()
                store["notifications"][f"{user_id}|{notif_id}"] = record
                self._write_local(store)
            return record

        try:
            self._table("notifications").put_item(Item=_to_dynamo(record))
            return record
        except (ClientError, BotoCoreError) as exc:
            raise DatabaseError(f"Failed to create notification: {exc}") from exc

    def list_notifications(self, user_id: str, limit: int = 20) -> list[dict[str, Any]]:
        if not user_id:
            return []
        if self.db_mode == "local":
            with self._lock:
                store = self._read_local()
                items = [n for n in store["notifications"].values() if n.get("user_id") == user_id]
        else:
            try:
                resp = self._table("notifications").query(
                    KeyConditionExpression=Key("user_id").eq(user_id),
                    ScanIndexForward=False,
                    Limit=limit,
                )
                items = [_from_dynamo(i) for i in resp.get("Items", [])]
            except (ClientError, BotoCoreError) as exc:
                raise DatabaseError(f"Failed to list notifications: {exc}") from exc
        items.sort(key=lambda n: n.get("created_at", ""), reverse=True)
        return items[:limit]

    def mark_notification_read(self, user_id: str, notification_id: str) -> None:
        if self.db_mode == "local":
            with self._lock:
                store = self._read_local()
                key = f"{user_id}|{notification_id}"
                if key in store["notifications"]:
                    store["notifications"][key]["is_read"] = True
                    self._write_local(store)
            return
        try:
            self._table("notifications").update_item(
                Key={"user_id": user_id, "notification_id": notification_id},
                UpdateExpression="SET is_read = :true",
                ExpressionAttributeValues={":true": True},
            )
        except (ClientError, BotoCoreError) as exc:
            raise DatabaseError(f"Failed to mark notification read: {exc}") from exc

    def mark_all_notifications_read(self, user_id: str) -> None:
        items = self.list_notifications(user_id, limit=100)
        for item in items:
            if not item.get("is_read"):
                self.mark_notification_read(user_id, item["notification_id"])


_db_instance: BloodBridgeDB | None = None


def get_db(app=None) -> BloodBridgeDB:
    """Return a configured BloodBridgeDB instance for the current Flask app."""
    global _db_instance
    if app is not None:
        return BloodBridgeDB(
            db_mode=app.config.get("DB_MODE"),
            local_db_path=app.config.get("LOCAL_DB_PATH"),
            aws_region=app.config.get("AWS_REGION"),
            table_names=app.config.get("TABLE_NAMES"),
        )
    if _db_instance is None:
        _db_instance = BloodBridgeDB()
    return _db_instance
