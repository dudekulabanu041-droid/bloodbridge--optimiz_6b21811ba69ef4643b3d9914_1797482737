# Testing Report — BloodBridge

## 1. Test Environment
- **Operating System:** Windows (Python 3.12.10)
- **Framework & Test Runner:** Flask 3.1.0, pytest 8.3.4
- **Database Mode Tested:** Local JSON Mock Mode (`DB_MODE=local`, isolated temporary files via `pytest`'s `tmp_path` and `TestingConfig`)
- **AWS Cloud Mode:** Code uses `boto3.resource("dynamodb")` via IAM role; live AWS EC2/DynamoDB deployment was not executed in this local verification environment.

## 2. Automated Test Suite Results (`pytest -v`)

Executed `.\venv\Scripts\python.exe -m pytest -v` inside `BloodBridge/`:
**Result:** **12 passed in 8.38s** (`0` failed, `0` skipped).

| Test File | Test Case | Status | Scope Verified |
|---|---|---|---|
| `tests/test_auth.py` | `test_donor_registration_and_login` | PASSED | Donor registration, password hashing (`!=` plaintext), login redirect to Donor Dashboard |
| `tests/test_auth.py` | `test_duplicate_email_rejected` | PASSED | Duplicate email registration blocked |
| `tests/test_auth.py` | `test_public_registration_blocks_admin_role` | PASSED | Public registration rejects `admin` role elevation |
| `tests/test_auth.py` | `test_role_based_route_protection` | PASSED | Anonymous users redirected to login; recipient blocked from `/admin/dashboard` and `/donor/dashboard` |
| `tests/test_auth.py` | `test_logout_clears_session` | PASSED | `POST /logout` clears session and revokes dashboard access |
| `tests/test_inventory.py` | `test_all_eight_blood_groups_initialized` | PASSED | All 8 groups (`A+`, `A-`, `B+`, `B-`, `AB+`, `AB-`, `O+`, `O-`) initialized to `0` |
| `tests/test_inventory.py` | `test_add_and_deduct_blood_units_with_transactions` | PASSED | Adding units, deducting units, balance accuracy, and transaction order (`DEDUCT`, `ADD`) |
| `tests/test_inventory.py` | `test_prevent_negative_inventory` | PASSED | Over-deduction raises `InsufficientInventoryError`; direct negative stock raises `ValidationError` |
| `tests/test_inventory.py` | `test_reject_expired_blood_batch` | PASSED | Past expiry date rejected on add |
| `tests/test_requests.py` | `test_emergency_request_notifies_admin_and_matching_donor` | PASSED | Emergency request triggers notifications for admins and matching available donors |
| `tests/test_requests.py` | `test_fulfill_request_deducts_inventory_and_notifies_recipient` | PASSED | Fulfilling request deducts stock and notifies recipient |
| `tests/test_requests.py` | `test_fulfill_fails_when_inventory_insufficient` | PASSED | Insufficient stock aborts fulfillment without changing stock or request status |

## 3. Defect Found & Fixed During Testing
- **Issue:** On initial run, `test_add_and_deduct_blood_units_with_transactions` failed because `_utc_now_iso()` used 1-second resolution (`%Y-%m-%dT%H:%M:%SZ`), causing `ADD` and `DEDUCT` transactions created within the same second to tie on `created_at`.
- **Fix:** Updated `_utc_now_iso()` in `services/dynamodb_service.py` to microsecond precision (`%Y-%m-%dT%H:%M:%S.%fZ`). Re-ran `pytest -v` and all 12 tests passed.

## 4. End-to-End Route Smoke Test (Seeded Sample Data)
- Executed `scripts/seed_data.py` to populate synthetic users, 8 blood group batches, donations, requests, and notifications.
- Verified HTTP `200` rendering across `/`, `/health`, `/login`, `/register`, `/admin/dashboard`, `/admin/donors`, `/donor/dashboard`, `/recipient/dashboard`, `/inventory/`, `/requests/`, and `/profile` (`SMOKE_TEST_OK`).
