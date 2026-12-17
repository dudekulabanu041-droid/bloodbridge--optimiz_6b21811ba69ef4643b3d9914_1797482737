# AWS DynamoDB Table Specifications

BloodBridge uses 5 Amazon DynamoDB tables (created automatically by `scripts/create_tables.py` using `PAY_PER_REQUEST` billing).

| # | Table Name | Partition Key (PK) | Sort Key (SK) | Global Secondary Index (GSI) | Purpose |
|---|---|---|---|---|---|
| 1 | `BloodBridge_Users` | `user_id` (`S`) | — | `email-index` (`email` `S`) | Stores admins, donors, and recipients with hashed passwords and role attributes |
| 2 | `BloodBridge_BloodInventory` | `blood_group` (`S`) | `record_id` (`S`) | — | Stores `STOCK` summary, `BATCH#<expiry>#<id>` records, and `TX#<ts>#<id>` audit logs |
| 3 | `BloodBridge_BloodRequests` | `request_id` (`S`) | — | `recipient-index` (`recipient_id` PK, `created_at` SK) | Stores standard and emergency blood requests and their approval statuses |
| 4 | `BloodBridge_Donations` | `donor_id` (`S`) | `donation_id` (`S`) | — | Stores per-donor donation history (`DON#<date>#<id>`) |
| 5 | `BloodBridge_Notifications` | `user_id` (`S`) | `notification_id` (`S`) | — | Stores per-user in-app notifications (`NOTIF#<ts>#<id>`) |

## Key Design Notes

- **Atomic Non-Negative Stock:** Deducting blood units uses a DynamoDB `ConditionExpression`: `units_available >= :qty`, guaranteeing inventory never goes negative even under concurrent fulfillment requests.
- **No Hardcoded Keys:** `BloodBridgeDB` initializes `boto3.resource("dynamodb", region_name=...)` without access keys so AWS SDK resolves credentials from the EC2 instance IAM Role.
- **Query over Scan:** User lookups by email, donor donation history, user notifications, inventory batches, and recipient requests all use primary key or GSI `Query` operations.
