# Star Vedic Academy — source audit and fix report

## Scope reviewed
- Backend Django project: configuration, URL routing, models, serializers, viewsets, upload handling, migrations and existing tests.
- Frontend React/Vite source: course administration, course cards, wishlist context/service/page, notification client, API adapters and authentication request handling.
- Infrastructure configuration and dependency lockfile metadata.

This is a source-level review of the uploaded archive. It is not a claim that every runtime path or production integration has been exercised.

## Changes made

### Course media
- Replaced the separate course thumbnail and preview-video inputs with one common **Add media** picker.
- Each selection can add an image or video; repeated selections build one mixed media list.
- Existing media can be removed from an edited course.
- Upload validation is applied client-side for supported image/video MIME types and size limits.
- The first image in the list is used as the course thumbnail.
- Course-card media type values are normalized; images rotate automatically and videos advance when playback ends (or fails).

### Wishlist
- Fixed the confirmed wishlist page bug: wishlist IDs are normalized to strings, while course IDs returned by DRF may be numbers. The previous strict comparison caused saved courses not to render even though the heart and navbar count updated.

### Notifications and API coverage
- Added backend regression tests for notification recipient isolation, mark-read, mark-all-read and student restrictions on sending notifications.
- Added wishlist regression tests for duplicate prevention and per-user read/delete isolation.

### Performance
- Course catalogue loading previously made two paginated API requests (`/courses/` and `/users/?role=TEACHER`) and joined teacher names in the browser.
- Added read-only `teacher_details` to the course serializer, using the already-prefetched teacher relation.
- Updated the frontend course adapter to use that payload, reducing catalogue loading to one paginated request.

### Upload and deployment security
- Course media uploads now validate actual image content with Pillow and check video container signatures instead of trusting the filename extension or browser MIME type alone.
- Image uploads are limited to 12 MB; video uploads to 100 MB.
- Production settings now require explicit non-wildcard allowed hosts, explicit CORS origins, MySQL, a non-default Django secret, and SMTP.
- Development retains the console email backend by default when no explicit SMTP backend is configured; an explicit `.env` SMTP configuration continues to take precedence.
- Removed unreferenced legacy Firebase SDK source files from the frontend. Active API access uses the DRF adapters/services.
- Replaced credential-looking sample values in `.env.example` with placeholders.

## Validation performed

| Check | Result |
|---|---|
| Existing frontend Node test suite | PASS — 14/14 |
| Python source compilation (`compileall`) | PASS |
| Node syntax checks for selected non-JSX API/service modules | PASS |
| Django `manage.py check` and backend test suite | NOT RUN — Django dependencies are not installed in this execution environment |
| Frontend ESLint | NOT RUN — dependency installation did not complete |
| Vite production build | NOT RUN — dependency installation did not complete |
| Browser end-to-end / real payment / SMTP / LiveKit tests | NOT RUN — require a running configured environment |

The uploaded lockfile contains versions beyond the affected ranges listed in the bundled older `npm-audit.json` snapshot for the named packages. That snapshot is not a fresh registry audit. Re-run `npm audit` after installing dependencies.

## Required validation on the development machine

Use Node.js 22.22 or newer, then:

```powershell
cd frontend
npm ci
npm run lint
npm test
npm run build

cd ..\backend
.\.venv\Scripts\Activate.ps1
python manage.py check
python manage.py test
```

Then run manual browser checks for registration/email verification, wishlist add/remove and refresh, notification read/unread, course media upload/edit/reorder behavior, checkout/payment verification, and student/teacher/admin permissions.

## Security incident: uploaded environment file

The supplied ZIP contained `backend/.env` with live-looking credentials and private keys. That file has been deliberately excluded from the returned ZIP. Treat every credential in that uploaded file as exposed and rotate:
- Django `DJANGO_SECRET_KEY`
- Gmail SMTP App Password
- Razorpay secret (and verify whether the key is live; rotate/revoke it in Razorpay)
- LiveKit API secret

Keep the replacement `.env` only on your server/development machine and never include it in ZIPs or source control. The returned archive includes `.env.example` only.
