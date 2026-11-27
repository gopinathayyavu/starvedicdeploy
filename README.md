# Star Vedic Academy

React + Vite frontend, Django REST backend, MySQL production database and self-hosted LiveKit SFU.

## Start here
- `ENGINEERING_AUDIT.md` — reviewed changes, findings and validation limits.
- `DEPLOYMENT_PRODUCTION.md` — production deployment runbook for the existing Ubuntu VPS.
- `backend/README.md` — backend setup, API and application workflow notes.
- `infra/livekit/README.md` — native LiveKit installation, networking and capacity guidance.

## Local development
1. Copy `backend/.env.example` to `backend/.env`.
2. Install backend dependencies from `backend/requirements.txt`.
3. Run `python manage.py migrate` and `python manage.py runserver` from `backend/`.
4. Copy `frontend/.env.example` to `frontend/.env`.
5. Run `npm ci`, `npm test`, `npm run lint`, and `npm run dev` from `frontend/`.

Do not commit `.env` files. Use a newly generated production secret set; rotate any credentials previously shared in archives.

## Classroom media defaults
Student microphone and all cameras default OFF; teacher microphone defaults ON. Participants can explicitly enable their devices. LiveKit adaptive streaming, dynacast and selective subscriptions are retained. The app does not implement P2P mesh.
