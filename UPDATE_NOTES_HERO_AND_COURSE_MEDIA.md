# Star Vedic Academy – Hero & Course Media Update

## What changed

### Homepage hero promotions
- Promotion content is now rendered inside the existing hero grid, in the right-hand hero column.
- Inside that promotion panel, media is on the left and editable heading/message text is on the right.
- Supports uploaded image and video slides.
- Image slides automatically advance after 30 seconds.
- Video slides advance when playback ends (videos are muted for reliable autoplay).
- Previous, pause/play, and next controls are provided.
- Admin can edit panel background, heading colour, message colour, and heading size.
- Existing promotion records using `video_url` remain readable as video slides.

### Course media
- Course admin form accepts multiple image and video files.
- Uploaded media URLs are saved in the existing Course.metadata JSON field; no database migration is needed.
- Course cards use full-bleed media with a bottom readability gradient.
- Multiple course images rotate automatically; previous/next controls are shown.
- Uploaded course videos can play in the card.
- Existing course thumbnail remains the fallback when no media gallery is configured.

### Backend
- Homepage promotion upload endpoint validates image/video extensions and sizes.
- Homepage promotions save media type and a common media URL while retaining legacy video_url compatibility.
- General course asset upload accepts MOV/M4V in addition to existing image/video formats.

## Files changed
- backend/core/views.py
- frontend/src/pages/Home.jsx
- frontend/src/pages/Home.css
- frontend/src/admin/Settings.jsx
- frontend/src/admin/Courses.jsx
- frontend/src/components/admin/CourseModal.jsx
- frontend/src/components/course/CourseCard.jsx
- frontend/src/apiAdapters/courses.js
- frontend/src/pages/CourseExperience.css

## Verification performed
- Parsed all 145 frontend JS/JSX source files with the installed TypeScript parser: passed.
- Compiled all 28 backend Python files: passed.
- Full Vite production build and Django runtime tests were not completed in this environment because frontend dependency installation did not complete and Django dependencies are not installed here.

## Apply safely on Windows
1. Keep your existing `.env`, SQLite database, and uploaded `media` directory.
2. Extract this source over a separate copy of your project first; do not delete your working project.
3. Backend: activate the virtual environment, run `python manage.py check`, then `python manage.py test core.tests`.
4. Frontend: run `npm ci`, `npm run build`, then `npm run lint`.
5. Test admin create/edit/delete for both homepage image and video promotions.
6. Test that image slides wait 30 seconds, videos advance at `ended`, and pause/previous/next work.
7. Create a course with multiple images and at least one video; verify its card carousel, course detail link, cart, and wishlist.
8. Confirm uploaded media is served from persistent storage in production.

No migrations are required for these changes because course media uses the existing JSON metadata field and homepage promotions use the existing SiteSetting JSON value.
