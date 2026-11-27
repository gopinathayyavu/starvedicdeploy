# Engineering audit — current revision

## Scope reviewed
- Frontend route entry, API service/adapters, meeting component, dependency manifest, tests and legacy Firebase references.
- Django settings, URL configuration, models, migrations, serializers, permissions, major viewsets, meeting/token/message paths and dependency manifest.
- LiveKit local/production configuration and proposed native service deployment.

This is a focused source-level engineering review of the supplied archive, not a claim that every line has been manually proven correct or that all browser/server integration tests have passed.

## Changes made
1. Removed the unused legacy `frontend/src/firebase` implementation and `firebaseFunctions` config after confirming there were no imports from the active frontend source tree.
2. Removed unused frontend dependencies `@fortawesome/fontawesome-free` and `react-select`; retained dependencies found in active imports/styles/configuration.
3. Removed unused Django `channels` and `daphne` dependencies and the in-memory Channels layer; no Channels consumers or websocket routes exist. Added Gunicorn for the WSGI HTTP API.
4. Fixed Django production settings validation ordering so email settings are not referenced before initialization.
5. Changed the default `DJANGO_DEBUG` fallback to false (local `.env.example` explicitly sets true).
6. Added production checks for explicit hosts/CORS, SMTP, strong Django secret, WSS LiveKit URL and server-side LiveKit credentials.
7. Added database connection health checks and upload/request memory limits.
8. Changed classroom media defaults: teacher microphone on by default, student microphone off by default, all cameras off by default. Users can turn devices on from the existing pre-join controls.
9. Preserved LiveKit adaptive stream, dynacast, manual subscription policy and current eight-camera subscription cap.
10. Reduced fallback chat-history polling from every 5 seconds to every 15 seconds and only poll when the tab is visible. LiveKit data messages continue to carry immediate chat updates.
11. Changed the chat-history date filter to an index-friendly timestamp range and added a composite `(room, created_at)` database index/migration.
12. Added native systemd/Nginx deployment examples and production runbooks for Django and LiveKit.
13. Removed the uploaded private backend `.env` from the delivery. A safe `.env.example` remains. The SQLite development database and uploaded media are preserved from the supplied archive.

## Important findings / unresolved risks
- The project still requires a full feature regression pass for course CRUD, enrollment, batch assignment, Razorpay order/verification/webhook behavior, uploads, certificates and admin/teacher workflows.
- The current frontend uses a LiveKit SFU; P2P mesh was not added because it can increase teacher uplink, client CPU and NAT/TURN complexity. A selective P2P experiment should be benchmarked separately, not mixed into production without evidence.
- A 300-viewer classroom still multiplies SFU egress by the number of viewers. Example: a 1 Mbps screen-share stream to 300 viewers is approximately 300 Mbps egress before protocol overhead. A 4 TB monthly allowance is volume, not network port speed.
- The existing VPS's real NIC speed, provider firewall behavior, CPU steal, sustained throughput and packet loss have not been measured.
- No LiveKit load test was run. Do not advertise 300 concurrent viewers or any fixed classroom capacity from this code audit.
- Production LiveKit on the same 2-vCPU VPS remains a capacity risk. The code is prepared for native deployment, but actual use must ramp gradually and be monitored.
- Credentials that were present in the uploaded `.env` should be considered exposed and rotated before deployment. The removed file is not a substitute for rotating them.
- Uploaded user media and the SQLite database are retained as user data; move production records to MySQL and persistent media storage with backups before deployment.

## Validation performed
- 17 frontend Node tests pass, including new classroom default and polling tests.
- All 30 backend Python source files compile.
- Django runtime tests/checks could not run because Django dependencies were unavailable and package registry DNS was unavailable.
- Vite build and ESLint could not run because `npm ci` could not complete and the Vite/ESLint binaries were not installed.
- No real browser, MySQL, Razorpay, LiveKit connectivity, load, penetration or restore test was performed.
