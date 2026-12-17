# BloodBridge Architecture Diagrams

## 1. Cloud & Application Architecture

```mermaid
flowchart LR
    User["Users (Admin / Donor / Recipient)"] -->|HTTPS 443| Nginx["Nginx Reverse Proxy"]
    Nginx -->|HTTP 127.0.0.1:8000| Gunicorn["Gunicorn WSGI Server"]
    Gunicorn --> Flask["Flask App (app.py + routes/)"]
    Flask --> Services["Services (dynamodb_service.py, notification_service.py)"]
    Services -->|Local Mode| LocalJSON["data/local_db.json"]
    Services -->|AWS Mode via EC2 IAM Role| DynamoDB["Amazon DynamoDB (5 Tables)"]
```

## 2. Emergency Blood Request & Fulfillment Flow

```mermaid
sequenceDiagram
    participant R as Recipient
    participant F as Flask Backend
    participant DB as DynamoDB Service
    participant A as Admin
    participant D as Matching Donors

    R->>F: POST /requests/create (is_emergency=on)
    F->>DB: create_blood_request()
    F->>DB: notify_admins_emergency_request()
    F->>DB: notify_matching_donors_emergency()
    Note over A,D: Emergency alerts appear in Admin & Donor dashboards
    A->>F: POST /requests/<id>/status (Fulfilled)
    F->>DB: deduct_blood_units() [Condition: stock >= qty]
    F->>DB: update_blood_request_status(Fulfilled)
    F->>DB: notify_request_status_change()
    Note over R: Recipient sees Fulfilled status & notification
```
