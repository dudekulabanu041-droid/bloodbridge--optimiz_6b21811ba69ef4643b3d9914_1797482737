# Project Overview

## Title
**BloodBridge: Optimizing Blood Resources Using AWS EC2, DynamoDB, and IAM Integration**

## Problem Statement
Traditional blood bank workflows frequently rely on disconnected spreadsheets or manual registers, making it difficult for hospitals and patients to verify real-time blood group availability, track bag expiration dates, or alert matching donors during emergencies.

## Solution
BloodBridge provides a centralized, cloud-ready web portal where:
- **Administrators** oversee blood unit stocks across all 8 ABO/Rh blood groups, monitor approaching expiry dates, record donations, and approve or fulfill requests.
- **Donors** register their blood group and availability status, track past donations, and see urgent blood needs matching their group.
- **Recipients** search real-time inventory, submit standard or emergency blood requests, and receive instant status updates.

## Key Academic Objectives
1. Demonstrate clean MVC/Layered backend engineering using Python Flask Blueprints and Services.
2. Design single-digit-millisecond NoSQL access patterns in AWS DynamoDB with Partition Keys, Sort Keys, and Global Secondary Indexes.
3. Apply cloud security best practices using least-privilege AWS IAM Roles attached to EC2, HTTPS reverse proxying with Nginx, and Gunicorn WSGI hosting.
