# Star Vedic Academy — backend

Stack: Django 5.2, Django REST Framework, MySQL in production, SQLite for local development, JWT authentication, Razorpay server-side verification, and self-hosted LiveKit for classroom media.

## Local development (PowerShell)

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Frontend development:

```powershell
cd frontend
npm ci
npm run dev
```

## Production architecture

- GitHub Pages serves the React/Vite frontend.
- `api.starvedicacademy.com` serves Django through Nginx + Gunicorn.
- MySQL listens only on localhost/private network.
- `meet.starvedicacademy.com` serves the self-hosted LiveKit SFU.
- LiveKit media uses direct UDP/TCP media ports; Django is not in the audio/video data path.
- LiveKit API credentials remain in the backend/server configuration and are never placed in Vite variables.

See `../DEPLOYMENT_PRODUCTION.md` and `../infra/livekit/README.md`.

## API groups

Authentication, catalog, batches, sessions, enrollments, attendance, materials, assignments, submissions, certificates, reviews, wishlist, notifications, payments, gallery, meeting rooms and classroom messages are exposed under `/api/`. API schema and Swagger are available at `/api/schema/` and `/api/docs/` when enabled.

## Classroom behavior

- Camera and microphone default to OFF in the browser; users can explicitly enable them.
- LiveKit SFU carries teacher audio/video, screen sharing and any enabled student tracks.
- The client uses adaptive streaming/dynacast and selective camera subscriptions.
- Screen share and audio subscriptions remain enabled by policy; camera subscriptions are capped at eight remote video tracks in the current UI.
- Chat messages are persisted in Django and also broadcast over LiveKit data messages.
- The teacher's recording is composed and saved locally by the browser. It is not uploaded to the VPS.
- No P2P mesh is enabled. It is not assumed to be more efficient: a teacher sending separate copies to many students can increase teacher uplink and connection complexity.

## Important operational notes

- Apply migrations with `python manage.py migrate`; do not delete or recreate production databases.
- Back up MySQL and media before deployment.
- Never deploy the uploaded `.env`; create a fresh server-only `.env` and rotate credentials that have ever been included in archives.
- Production must use `DEBUG=false`, MySQL, explicit hosts/CORS origins, SMTP, HTTPS, and WSS LiveKit.
- `channels`/`daphne` were removed from dependencies because no Channels consumers or websocket routes are implemented; LiveKit provides meeting realtime media/data and HTTP APIs remain WSGI/Gunicorn.
