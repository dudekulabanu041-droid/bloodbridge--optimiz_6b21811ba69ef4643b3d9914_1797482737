# AWS EC2 & IAM Setup Guide (Ubuntu 22.04 / 24.04 LTS)

## 1. Create the Least-Privilege IAM Policy

1. Sign in to the **AWS Management Console** and open **IAM -> Policies -> Create policy**.
2. Choose the **JSON** editor and paste the contents of `aws/iam_policy.json` (replace `us-east-1` if you deploy in a different AWS region).
3. Name the policy `BloodBridgeDynamoDBPolicy` and save it.

## 2. Create the IAM Role for EC2

1. Go to **IAM -> Roles -> Create role**.
2. Select **AWS service** as the trusted entity type and choose **EC2** as the use case.
3. Attach `BloodBridgeDynamoDBPolicy` (do **not** attach `AdministratorAccess` or `AmazonDynamoDBFullAccess`).
4. Name the role `BloodBridgeEC2Role` and create it.

## 3. Launch & Attach Role to EC2 Ubuntu Instance

1. Open **EC2 -> Instances -> Launch instances**.
2. Choose **Ubuntu Server 22.04 LTS** or **24.04 LTS** (`t2.micro` or `t3.micro`).
3. Configure Security Group inbound rules:
   - SSH (`22`): Your IP only
   - HTTP (`80`): `0.0.0.0/0`
   - HTTPS (`443`): `0.0.0.0/0`
4. Under **Advanced details -> IAM instance profile**, select `BloodBridgeEC2Role` (or attach it afterward via **Actions -> Security -> Modify IAM role**).

## 4. Prepare the Ubuntu Server

SSH into your EC2 instance and install system packages:

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y python3 python3-venv python3-pip nginx git certbot python3-certbot-nginx awscli
```

## 5. Verify IAM & DynamoDB Connectivity

Run the following command on the EC2 instance (without running `aws configure` or storing keys):

```bash
aws sts get-caller-identity
aws dynamodb list-tables --region us-east-1
```

If `get-caller-identity` returns an ARN containing `assumed-role/BloodBridgeEC2Role/...` and `list-tables` succeeds without `AccessDenied`, your IAM role is properly configured.
