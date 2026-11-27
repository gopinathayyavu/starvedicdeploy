# Windows verification steps

1. Keep your existing `backend/.env` and `backend/db.sqlite3` unchanged. Extract this archive to a new folder first and copy only the changed source files into your working tree after backing it up.
2. Backend:

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
python manage.py check
python manage.py test core.tests
python manage.py runserver
```

3. Frontend (use Node >=22.22):

```powershell
cd frontend
npm ci
npm run build
npm run lint
npm run dev
```

4. Admin validation:
- Open Admin > Homepage Video.
- Add a promotion with an MP4/WebM/MOV file, heading and supporting text.
- Change heading colour, panel colour and heading size; save and verify preview on the public homepage.
- Add a second promotion and verify automatic carousel rotation.
- Edit a promotion, replace its video, then delete it. Confirm the old media file is removed from the configured Django storage.
- Verify the former status tab and public status strip are absent.
- Schedule a festival event and verify its date-based hero still appears on the selected date.

5. Student validation:
- Open homepage courses and verify the full cover image, price overlay and View & buy navigation.
- Complete a test purchase in the payment provider's test mode before using live payments.

6. Meeting validation:
- Join from teacher and student browsers/devices.
- Check camera, microphone, participant controls, screen share, chat, pin/expand, attendance and local recording.
- Confirm the new light-sage background is readable on desktop and mobile.
