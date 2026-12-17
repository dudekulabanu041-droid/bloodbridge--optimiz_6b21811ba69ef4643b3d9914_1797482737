# 🩸 BloodBridge – Blood Donation Management System

## About the Project
BloodBridge is a web-based blood donation management system developed using Python Flask. It aims to connect blood donors with people searching for blood and make the blood donation process easier.

## Features
- User Registration and Login
- Blood Donor Registration
- Blood Group Search
- Donor Information Management
- User-Friendly Interface

## Technologies Used
- Python
- Flask
- HTML
- CSS
- JavaScript
- Git and GitHub
- Render (Cloud Deployment)

## Live Website
Add your Render website URL here.

## GitHub Repository
https://github.com/dudekulabanu041-droid/BloodBridge1

## Installation

1. Clone the repository.
2. Install dependencies:

   `pip install -r requirements.txt`

3. Run the application:

   `python app.py`

4. Open `http://127.0.0.1:5000` in your browser.

## Project Purpose
To simplify blood donor discovery and help connect donors with people in need of blood.
# BloodBridge: Optimizing Blood Resources Using AWS EC2, DynamoDB, and IAM Integration

BloodBridge is a web-based Blood Bank Management System built with **Python Flask**, **Bootstrap 5**, and **AWS Boto3** to connect **Admins**, **Blood Donors**, and **Blood Recipients** in real time.

## Features

- **Role-Based Authentication & Security:** Secure password hashing (`werkzeug.security`), CSRF protection (`Flask-WTF`), HTTP security headers, environment-based configuration, and role-protected dashboards (`admin`, `donor`, `recipient`).
- **Admin Control Center:** View donor/recipient totals, inventory summary, pending and emergency requests, approve/fulfill/reject requests, manage accounts, and record donations.
- **Donor Dashboard:** Manage donor profile, toggle availability (`Available` / `Unavailable`), track donation history, and view matching or emergency blood requests.
- **Recipient Dashboard:** Search live availability across all 8 blood groups (`A+`, `A-`, `B+`, `B-`, `AB+`, `AB-`, `O+`, `O-`), submit standard or emergency blood requests, and track request statuses.
- **Blood Inventory Management:** Add units with expiry date tracking, atomically deduct stock while preventing negative inventory, and inspect batch expiry and transaction history logs.
- **Emergency Alerts & In-App Notifications:** Prominent emergency banners, instant notifications to admins and matching donors, and recipient status-change updates.
- **Dual Database Mode:** Supports **local JSON mock mode** (`DB_MODE=local`) for offline development/testing and **AWS DynamoDB** (`DB_MODE=aws`) via EC2 IAM Role in production.

## Quick Start (Local Development on Windows PowerShell)

```powershell
cd BloodBridge
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
python scripts\seed_data.py
python app.py
```

Open `http://127.0.0.1:5000` in your browser.

### Demo Accounts (Synthetic Seed Data)

- **Admin:** `admin@bloodbridge.local` / `Admin@1234`
- **Donor:** `donor.opos@bloodbridge.local` / `Demo@1234`
- **Recipient:** `recipient1@bloodbridge.local` / `Demo@1234`

## Running Automated Tests

```powershell
pytest -v
```

## AWS EC2, DynamoDB & IAM Deployment

1. Review [aws/dynamodb_tables.md](aws/dynamodb_tables.md) and [aws/iam_policy.json](aws/iam_policy.json).
2. Follow [aws/ec2_setup.md](aws/ec2_setup.md) to attach the least-privilege `BloodBridgeEC2Role` to your Ubuntu EC2 instance.
3. Follow [aws/deployment.md](aws/deployment.md) to configure Gunicorn, [aws/nginx.conf](aws/nginx.conf), and HTTPS via Let's Encrypt.
