# Star Vedic Academy – fixes in this review

## Changes

1. Public course catalogue access: anonymous visitors can now read published courses. Previously `CourseViewSet.get_queryset()` returned `qs.none()` for every unauthenticated visitor even though safe methods were allowed by the permission class. This caused the homepage and public catalogue to receive HTTP 200 with no course rows.
2. Course archiving: added `Course.archived` and migration `0008_course_archived.py`. Course DELETE now archives and unpublishes instead of physically deleting rows protected by Batch, Enrollment and Payment foreign keys.
3. Archive recovery: administrators can list archived courses with `GET /api/courses/?archived=true` and restore one with `POST /api/courses/<id>/restore/`. Restored courses remain unpublished drafts until explicitly republished.
4. Cart synchronization: only normalized student accounts synchronize to `/api/cart/`. Other roles keep local cart state and no longer issue requests that the backend correctly rejects with 403.
5. Regression tests: added backend tests for anonymous published-course visibility and course archive/restore behavior while preserving related batch, enrollment and payment rows.

## Required migration

Back up the database first, then run from the backend directory:

```powershell
.venv\Scripts\Activate
python manage.py migrate
python manage.py test core
```

The `0008_course_archived` migration must be applied before running the updated backend because the Course model now has an `archived` column.

## Frontend verification

From the frontend directory:

```powershell
npm ci
npm test
npm run lint
npm run build
```

## Verification performed in this review environment

- Existing frontend Node test suite: 14 passed, 0 failed.
- JavaScript `.js` syntax checks: passed.
- Backend Python source compilation (`compileall`): passed.
- Relative frontend import target scan: no unresolved relative imports found.
- Full Django test run, ESLint and Vite production build could not be completed here: the uploaded environment did not include an installed backend virtualenv or a complete frontend `node_modules`, and package installation could not reach the package registry. The new Django regression tests are added but still need to be executed on the development machine after dependencies are available.

## Environment file

The uploaded archive contained `backend/.env`. It is intentionally not copied into this patched archive because it may contain credentials. Copy your existing local `.env` into the patched backend folder yourself; `backend/.env.example` is included as a reference.

## Homepage promotion video

The existing homepage promotional-video layout and controls were left unchanged. The request to make the video “a little bit length” is ambiguous between changing the visual section height and changing playback duration; confirm which one is intended before changing the existing design.
