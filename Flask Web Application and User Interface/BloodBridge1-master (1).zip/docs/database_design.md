# Database Design (AWS DynamoDB & Local Mode)

BloodBridge uses 5 logical tables stored identically in local JSON mode (for development/testing) and Amazon DynamoDB (for cloud deployment).

## 1. `BloodBridge_Users`
- **Partition Key:** `user_id` (String, UUID)
- **GSI (`email-index`):** `email` (String) — enables fast `Query` during login and registration checks.
- **Attributes:** `full_name`, `password_hash`, `role` (`admin` | `donor` | `recipient`), `blood_group`, `phone`, `city`, `hospital_name`, `availability_status`, `last_donation_date`, `is_active`, `created_at`, `updated_at`.

## 2. `BloodBridge_BloodInventory`
- **Partition Key:** `blood_group` (String: `A+` .. `O-`)
- **Sort Key:** `record_id` (String)
  - `STOCK`: Aggregate item holding `units_available`, `nearest_expiry`, `updated_at`, `updated_by`.
  - `BATCH#<expiry_date>#<id>`: Individual blood bag batch with `units`, `expiry_date`, `source`, `added_by`.
  - `TX#<timestamp>#<id>`: Immutable audit entry (`ADD`, `DEDUCT`, `ADJUST`), `units_change`, `balance_after`, `notes`, `performed_by`.
- **Why this design?** Partitioning by `blood_group` with composite `record_id` sort keys lets us fetch live stock with `GetItem`, list expiry batches with `Query(begins_with("BATCH#"))`, and retrieve audit logs with `Query(begins_with("TX#"))`.

## 3. `BloodBridge_BloodRequests`
- **Partition Key:** `request_id` (String, e.g. `REQ-A1B2C3D4`)
- **GSI (`recipient-index`):** `recipient_id` (PK), `created_at` (SK)
- **Attributes:** `recipient_name`, `blood_group`, `units_requested`, `hospital_name`, `contact_phone`, `city`, `urgency`, `is_emergency`, `reason`, `status` (`Pending` | `Approved` | `Fulfilled` | `Rejected`), `admin_notes`, `created_at`, `updated_at`.

## 4. `BloodBridge_Donations`
- **Partition Key:** `donor_id` (String)
- **Sort Key:** `donation_id` (String, `DON#<date>#<id>`)
- **Attributes:** `donor_name`, `blood_group`, `units_donated`, `donation_date`, `center_name`, `notes`, `recorded_by`, `created_at`.

## 5. `BloodBridge_Notifications`
- **Partition Key:** `user_id` (String)
- **Sort Key:** `notification_id` (String, `NOTIF#<timestamp>#<id>`)
- **Attributes:** `title`, `message`, `category` (`emergency` | `request_update` | `inventory` | `system`), `is_read`, `related_id`, `created_at`.
