# BloodBridge System Architecture

## 1. Architectural Pattern

BloodBridge follows a **modular layered web architecture**:

1. **Presentation Layer (`templates/`, `static/`):**
   - Responsive Bootstrap 5 templates inheriting from `templates/base.html`.
   - Custom blood-donation theme in `static/css/style.css` and client-side validation/filtering in `static/js/script.js`.
2. **Routing & Access Control Layer (`routes/`):**
   - Flask Blueprints organized by domain: `auth`, `admin`, `donor`, `recipient`, `inventory`, and `requests`.
   - Enforces authentication (`login_required`), role authorization (`role_required`), CSRF validation, and input validation.
3. **Service Layer (`services/`):**
   - `services/dynamodb_service.py` (`BloodBridgeDB`): Abstracts persistence behind one unified API supporting `local` JSON file storage (thread-safe) and `aws` DynamoDB via `boto3`.
   - `services/notification_service.py` (`NotificationService`): Generates in-app notifications with clean extension points for AWS SNS (SMS) or AWS SES (Email).
4. **Cloud & Infrastructure Layer (`aws/`, `scripts/`):**
   - **Amazon DynamoDB:** 5 serverless NoSQL tables (`Users`, `BloodInventory`, `BloodRequests`, `Donations`, `Notifications`).
   - **AWS IAM:** Least-privilege EC2 instance role (`aws/iam_policy.json`) granting access only to the 5 project tables without storing static credentials.
   - **AWS EC2 + Gunicorn + Nginx:** Nginx terminates HTTPS and proxies requests to Gunicorn running `app:app`.

## 2. Security Controls

- **Password Hashing:** `werkzeug.security.generate_password_hash` and `check_password_hash`.
- **Session Protection:** `HttpOnly`, `SameSite=Lax`, and configurable `Secure` cookies; session cleared on login/logout to prevent session fixation.
- **CSRF Protection:** `Flask-WTF` `CSRFProtect` enforced on every state-changing `POST` form.
- **Atomic Inventory Guards:** DynamoDB `ConditionExpression` (`units_available >= :qty`) prevents negative stock during concurrent fulfillment.
- **Least Privilege IAM:** Zero hardcoded AWS keys; scoped strictly to `BloodBridge_*` tables.
