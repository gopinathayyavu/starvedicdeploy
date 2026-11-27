# Star Vedic Academy — focused homepage UI changes

Only the two requested homepage areas were changed:

1. Course showcase: replaced the homepage three-column course-card grid with a horizontal, snap-scrolling image-card carousel. Cards use each course's existing thumbnail/image, category/featured label, course title, and current calculated price. Courses without an uploaded image retain a branded Vedic-themed fallback. Existing course filters, API data, ownership routing, and the View all courses link remain.
2. Hero promotion width: adjusted the desktop hero grid from an even split to 44% copy / 56% promotion so the video/image card is slightly wider. The existing promo card height values and mobile stacking behavior are unchanged.

No backend, database, payment, authentication, or other homepage sections were changed in this pass.

Validation: source edits were inspected. A full Vite production build could not be run in this environment because `npm ci` timed out while fetching dependencies; no successful build is claimed.

## Automatic animated course carousel (27 Nov 2026)
- Replaced the visible horizontal scrollbar interaction with a clipped carousel viewport and animated track.
- Course cards advance automatically every 4.2 seconds, with a smooth easing transition and seamless wrap-around using a short duplicate sequence.
- Added previous/next controls and per-course pagination dots.
- Pauses autoplay while the pointer is over the carousel or keyboard focus is inside it; resumes when the user leaves.
- Responsive layout shows three cards on wide screens, two on medium screens, and a larger single-card preview on mobile. No visible scrollbar is used for the course carousel.
- Honors `prefers-reduced-motion` by disabling carousel transitions.
