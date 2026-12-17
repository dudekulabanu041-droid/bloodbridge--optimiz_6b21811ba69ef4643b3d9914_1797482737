# BloodBridge Production Deployment Guide (Gunicorn + Nginx + HTTPS)

Complete `aws/ec2_setup.md` first so your Ubuntu EC2 instance has `BloodBridgeEC2Role` attached and system packages installed.

## 1. Clone Project & Configure Environment

```bash
sudo mkdir -p /var/www/bloodbridge
sudo chown -R ubuntu:ubuntu /var/www/bloodbridge
cd /var/www/bloodbridge
# Copy or git clone your BloodBridge project files into /var/www/bloodbridge
```

Create a virtual environment and install dependencies:

```bash
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

Create `.env` from `.env.example`:

```bash
cp .env.example .env
```

Generate a strong `SECRET_KEY` and edit `.env`:

```bash
python3 -c "import secrets; print(secrets.token_hex(32))"
```

Update `/var/www/bloodbridge/.env` with production values:

```env
FLASK_ENV=production
FLASK_DEBUG=false
SECRET_KEY=<paste-generated-64-char-hex-key>
SESSION_COOKIE_SECURE=true
DB_MODE=aws
AWS_REGION=us-east-1
DYNAMODB_TABLE_PREFIX=BloodBridge_
```

## 2. Create DynamoDB Tables & Seed Sample Data

*(Note: To allow `scripts/create_tables.py` to create tables from EC2, temporarily run it with an admin AWS CLI session or create the 5 tables via AWS Console/CloudFormation, then run `seed_data.py` using the EC2 IAM role.)*

```bash
python3 scripts/create_tables.py
python3 scripts/seed_data.py
```

Verify Boto3 connectivity from Python:

```bash
python3 -c "from services.dynamodb_service import BloodBridgeDB; db = BloodBridgeDB(db_mode='aws'); print(len(db.get_inventory_summary()))"
```

## 3. Configure Gunicorn as a Systemd Service

Create `/etc/systemd/system/bloodbridge.service`:

```ini
[Unit]
Description=Gunicorn daemon for BloodBridge Flask application
After=network.target

[Service]
User=ubuntu
Group=www-data
WorkingDirectory=/var/www/bloodbridge
EnvironmentFile=/var/www/bloodbridge/.env
ExecStart=/var/www/bloodbridge/venv/bin/gunicorn --workers 3 --bind 127.0.0.1:8000 app:app
Restart=always

[Install]
WantedBy=multi-user.target
```

Enable and start Gunicorn:

```bash
sudo systemctl daemon-reload
sudo systemctl start bloodbridge
sudo systemctl enable bloodbridge
sudo systemctl status bloodbridge
```

## 4. Configure Nginx Reverse Proxy & HTTPS

Copy `aws/nginx.conf` to Nginx:

```bash
sudo cp /var/www/bloodbridge/aws/nginx.conf /etc/nginx/sites-available/bloodbridge
sudo sed -i 's/your-domain.example.com/YOUR_ACTUAL_DOMAIN_OR_EC2_PUBLIC_IP/g' /etc/nginx/sites-available/bloodbridge
sudo ln -sf /etc/nginx/sites-available/bloodbridge /etc/nginx/sites-enabled/bloodbridge
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t
sudo systemctl restart nginx
```

### Enable HTTPS with Let's Encrypt (when using a domain name)

```bash
sudo certbot --nginx -d your-domain.example.com
```

Certbot automatically configures TLS certificates on port `443` and sets up HTTP -> HTTPS redirection and automatic renewal.
