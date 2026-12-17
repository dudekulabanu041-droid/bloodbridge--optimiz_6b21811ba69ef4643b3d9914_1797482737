"""Create all required AWS DynamoDB tables and GSIs for BloodBridge."""

from __future__ import annotations

import sys
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config import Config  # noqa: E402


def create_all_tables(region_name: str | None = None) -> None:
    """Create the five DynamoDB tables used by BloodBridge if they do not exist."""
    region = region_name or Config.AWS_REGION
    client = boto3.client("dynamodb", region_name=region)
    existing = set(client.list_tables().get("TableNames", []))
    tables = Config.TABLE_NAMES

    definitions = [
        {
            "TableName": tables["users"],
            "KeySchema": [{"AttributeName": "user_id", "KeyType": "HASH"}],
            "AttributeDefinitions": [
                {"AttributeName": "user_id", "AttributeType": "S"},
                {"AttributeName": "email", "AttributeType": "S"},
            ],
            "GlobalSecondaryIndexes": [
                {
                    "IndexName": "email-index",
                    "KeySchema": [{"AttributeName": "email", "KeyType": "HASH"}],
                    "Projection": {"ProjectionType": "ALL"},
                }
            ],
            "BillingMode": "PAY_PER_REQUEST",
        },
        {
            "TableName": tables["inventory"],
            "KeySchema": [
                {"AttributeName": "blood_group", "KeyType": "HASH"},
                {"AttributeName": "record_id", "KeyType": "RANGE"},
            ],
            "AttributeDefinitions": [
                {"AttributeName": "blood_group", "AttributeType": "S"},
                {"AttributeName": "record_id", "AttributeType": "S"},
            ],
            "BillingMode": "PAY_PER_REQUEST",
        },
        {
            "TableName": tables["requests"],
            "KeySchema": [{"AttributeName": "request_id", "KeyType": "HASH"}],
            "AttributeDefinitions": [
                {"AttributeName": "request_id", "AttributeType": "S"},
                {"AttributeName": "recipient_id", "AttributeType": "S"},
                {"AttributeName": "created_at", "AttributeType": "S"},
            ],
            "GlobalSecondaryIndexes": [
                {
                    "IndexName": "recipient-index",
                    "KeySchema": [
                        {"AttributeName": "recipient_id", "KeyType": "HASH"},
                        {"AttributeName": "created_at", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                }
            ],
            "BillingMode": "PAY_PER_REQUEST",
        },
        {
            "TableName": tables["donations"],
            "KeySchema": [
                {"AttributeName": "donor_id", "KeyType": "HASH"},
                {"AttributeName": "donation_id", "KeyType": "RANGE"},
            ],
            "AttributeDefinitions": [
                {"AttributeName": "donor_id", "AttributeType": "S"},
                {"AttributeName": "donation_id", "AttributeType": "S"},
            ],
            "BillingMode": "PAY_PER_REQUEST",
        },
        {
            "TableName": tables["notifications"],
            "KeySchema": [
                {"AttributeName": "user_id", "KeyType": "HASH"},
                {"AttributeName": "notification_id", "KeyType": "RANGE"},
            ],
            "AttributeDefinitions": [
                {"AttributeName": "user_id", "AttributeType": "S"},
                {"AttributeName": "notification_id", "AttributeType": "S"},
            ],
            "BillingMode": "PAY_PER_REQUEST",
        },
    ]

    for spec in definitions:
        name = spec["TableName"]
        if name in existing:
            print(f"[SKIP] Table '{name}' already exists.")
            continue
        try:
            client.create_table(**spec)
            waiter = client.get_waiter("table_exists")
            waiter.wait(TableName=name)
            print(f"[OK] Created DynamoDB table '{name}' in {region}.")
        except ClientError as exc:
            print(f"[ERROR] Failed creating '{name}': {exc.response['Error']['Message']}")
            raise


if __name__ == "__main__":
    create_all_tables()
