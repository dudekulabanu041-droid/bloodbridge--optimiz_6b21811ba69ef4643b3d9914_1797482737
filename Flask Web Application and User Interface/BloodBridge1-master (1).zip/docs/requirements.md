# Software Requirements Specification (SRS)

## 1. Functional Requirements

### FR-1: Authentication & Role-Based Access Control
- Users can register as `donor` or `recipient` with validated inputs and hashed passwords.
- Users can log in, view/update their profile, and log out securely.
- Routes enforce role-based access (`admin`, `donor`, `recipient`).

### FR-2: Admin Dashboard
- Displays total donors, available donors, total requests, pending/completed counts, and available blood units.
- Highlights active emergency requests alongside matching bank stock.
- Allows managing donor/recipient status, recording donations, and approving/fulfilling/rejecting requests.

### FR-3: Donor Dashboard
- Displays donor blood group, contact details, availability toggle (`Available` / `Unavailable`), donation history, and matching/emergency blood requests.

### FR-4: Recipient Dashboard
- Supports searching available blood by blood group, submitting standard or emergency requests, specifying hospital and contact details, and tracking request status history.

### FR-5: Blood Inventory Management
- Supports `A+`, `A-`, `B+`, `B-`, `AB+`, `AB-`, `O+`, `O-`.
- Supports adding units with expiry dates, updating/deducting units, preventing negative stock, and auditing transaction history.

### FR-6: Emergency Requests & Notifications
- Emergency requests are flagged prominently and trigger in-app notifications for admins and matching available donors.
- Status updates notify the requesting recipient.

## 2. Non-Functional Requirements
- **Security:** Password hashing, CSRF protection, `HttpOnly` sessions, no hardcoded secrets, least-privilege IAM.
- **Reliability:** Atomic conditional updates prevent negative blood inventory.
- **Usability:** Responsive mobile-friendly Bootstrap 5 UI with clear validation messages.
- **Portability:** Runs offline in `local` mode and on AWS EC2 + DynamoDB in `aws` mode.
