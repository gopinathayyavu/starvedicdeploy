# Homepage promotional banner refinement

- Promotional videos now appear in a compact split-layout banner at the top of the hero section. The main hero content remains below it and is not replaced or covered.
- Desktop banner height is approximately 190–260px; mobile uses a compact responsive split layout.
- Admin can independently choose the banner background, heading text, and supporting text colours. Existing saved promotions remain compatible: older `text_color` values are used as the fallback for both text fields.
- Carousel remains automatic and does not require click/maximize interaction.

Validation performed in this environment: source-level checks only. Frontend production build and Django tests were not run because frontend dependencies are not installed in this workspace. Run `npm ci && npm run build` in `frontend`, and `python manage.py check` plus the backend test suite in the activated backend virtual environment before deployment.
