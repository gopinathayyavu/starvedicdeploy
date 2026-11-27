# Star Vedic Academy production deployment runbook

Target: existing Ubuntu VPS, GitHub Pages frontend, Django/MySQL API, native self-hosted LiveKit. This runbook does not resize the VPS and does not deploy Docker.

## Domains / DNS

- Frontend: keep the current GitHub Pages domain configuration unchanged.
- `api.starvedicacademy.com` A record -> VPS public IP.
- `meet.starvedicacademy.com` A record -> VPS public IP.

Do not replace existing frontend DNS records while adding the API/meeting subdomains.

## Before changing the server

1. Take a full VPS snapshot if supported.
2. Back up the current MySQL database and media directory.
3. Rotate every credential that has appeared in a ZIP, chat, repository or shared `.env` (Django secret, MySQL password, Razorpay secret, SMTP password and LiveKit secret).
4. Confirm VPS CPU count, RAM, public IP, network port speed and provider firewall policy.
5. Do not upload `backend/.env` or `db.sqlite3` to GitHub.

## Backend environment

Create `/opt/starvedic/backend/.env` with:
- `DB_ENGINE=mysql`
- `DJANGO_DEBUG=false`
- `DJANGO_SECRET_KEY` (random, 50+ characters)
- `DJANGO_ALLOWED_HOSTS=api.starvedicacademy.com`
- `CORS_ALLOWED_ORIGINS=https://YOUR-FRONTEND-DOMAIN`
- `FRONTEND_URL=https://YOUR-FRONTEND-DOMAIN`
- MySQL credentials for a database bound to localhost
- real SMTP credentials
- Razorpay production key ID and secret
- `LIVEKIT_URL=wss://meet.starvedicacademy.com`
- the exact LiveKit API key and secret configured in the LiveKit server

Use file permissions `chmod 600` and ownership by the backend service user.

## Backend install

```bash
sudo apt update
sudo apt install -y python3-venv python3-dev build-essential pkg-config default-libmysqlclient-dev nginx certbot python3-certbot-nginx mysql-server
sudo adduser --system --group --home /opt/starvedic starvedic
sudo mkdir -p /opt/starvedic/backend
sudo chown -R starvedic:starvedic /opt/starvedic
```

Copy the backend source to `/opt/starvedic/backend`, create a virtual environment and install:

```bash
sudo -u starvedic python3 -m venv /opt/starvedic/venv
sudo -u starvedic /opt/starvedic/venv/bin/pip install --upgrade pip
sudo -u starvedic /opt/starvedic/venv/bin/pip install -r /opt/starvedic/backend/requirements.txt
```

Create the MySQL database and least-privilege user. Bind MySQL to `127.0.0.1`; never expose port 3306 publicly. Restore/migrate data deliberately—do not reset the database.

```bash
cd /opt/starvedic/backend
sudo -u starvedic /opt/starvedic/venv/bin/python manage.py check --deploy
sudo -u starvedic /opt/starvedic/venv/bin/python manage.py migrate
sudo -u starvedic /opt/starvedic/venv/bin/python manage.py collectstatic --noinput
```

## Gunicorn / Nginx

Run Gunicorn bound to `127.0.0.1:8000` under systemd with a small worker count appropriate for 2 vCPU (start with 2 workers; measure before increasing). Do not run the Django development server in production.

Nginx should terminate HTTPS for `api.starvedicacademy.com` and proxy to Gunicorn. Serve uploaded media from persistent storage with appropriate size limits; do not allow executable uploads. Enable TLS using Certbot after DNS resolves.

## LiveKit

Follow `infra/livekit/README.md` to install LiveKit natively, configure the production YAML, TLS/WSS, UDP media ports, TURN (if required), and systemd. Keep API key/secret synchronized with Django.

## Frontend

Build the frontend with a production API URL:

```bash
cd frontend
npm ci
# Set VITE_API_BASE_URL=https://api.starvedicacademy.com/api in the GitHub Actions/build environment.
npm run lint
npm test
npm run build
```

Publish the resulting `dist/` through the existing GitHub Pages workflow. Do not replace the existing GitHub Pages deployment mechanism until its current custom-domain/base-path configuration has been verified.

## Smoke tests

- public course catalogue
- signup, email verification, login, refresh, logout
- admin and teacher authorization
- course create/edit/archive and gallery uploads
- cart, multi-course Razorpay order, signature verification, webhook/replay handling
- batch selection and automatic enrollment/batch assignment
- teacher schedule/start/end and student join permissions
- LiveKit WSS token, audio, screen share, optional camera, reconnect, chat and local recording
- backups and restore test

## Capacity test

First verify the actual network port speed and provider firewall. Run test clients on separate external machines. Ramp 10 -> 20 -> 30 -> 50 viewers, then add simultaneous rooms. Record p50/p95 join time, packet loss, RTT, CPU, RAM, NIC throughput and monthly transfer. A 300-user audience cannot be certified without a sustained test; the same SFU egresses one copy of the published stream to each subscriber.

## Rollback

Keep the previous source release and database backup. Roll back application code without dropping tables. Only reverse migrations after reviewing whether data loss is involved.
