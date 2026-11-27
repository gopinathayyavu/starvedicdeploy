# Homepage promotion, course-card and classroom theme update

## Implemented
- Removed the 24-hour status strip/viewer from the public homepage.
- Removed the Academy Statuses tab and status upload/delete controls from the admin homepage-content screen.
- Replaced link-based YouTube/Vimeo homepage video management with an uploaded-video promotion carousel.
- Added administrator controls for promotion heading, supporting text, heading colour, panel colour, heading size, visibility, create/edit/delete.
- Added a split media/text presentation modelled on the supplied reference. Slides rotate automatically; the media and text are not clickable.
- Added a public promotions API backed by SiteSetting JSON and Django file storage. Replacing/deleting a promotion removes the old stored video.
- The homepage refreshes promotion data every 15 seconds so admin changes appear without a manual page refresh.
- Added price overlay and a View & buy action over the course image on the homepage course cards.
- Changed the LiveClassroom interface from near-black panels to a light sage/green theme.
- Kept date-based festival/event hero videos as a separate feature.

## New API
- GET/POST `/api/homepage/promotions/`
- PUT/DELETE `/api/homepage/promotions/<promo_id>/`

Only authenticated ADMIN users can create, edit or delete. Public users receive visible promotions only.

## Video upload constraints
- MP4, WebM or MOV
- Maximum 100 MB per promotion video

## Deployment notes
- The backend uses the existing Django default file storage and MEDIA_URL configuration. Production must have persistent media storage and a web server/CDN configured to serve MEDIA files.
- The existing `.env` and SQLite database were deliberately excluded from this update archive. Keep your local copies; do not overwrite them. Use `.env.example` as a reference only.
- Apply no database migration is required for this feature; promotions are stored in the existing SiteSetting JSON table.
