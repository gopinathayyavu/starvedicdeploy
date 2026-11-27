# Star Vedic Academy — self-hosted LiveKit

LiveKit is the SFU media server. It is separate from Django: Django authenticates users and signs short-lived LiveKit tokens; browsers send/receive audio, video and screen-share tracks directly through LiveKit.

## Development

The `livekit.yaml` file is a local-only example using a non-production credential. Run an installed LiveKit binary with `livekit-server --config livekit.yaml`; bind it to localhost only. Never expose the development credential to the public internet.

## Production on the existing SSD Nodes VPS (native service, no Docker)

1. Create DNS `A` record `meet` pointing to the VPS public IPv4 address.
2. Install the LiveKit server binary from the official LiveKit release for the VPS architecture. Verify the release checksum/signature before installation.
3. Create a dedicated unprivileged `livekit` Linux user.
4. Copy `livekit.production.yaml.example` to `/etc/livekit/livekit.yaml`; generate a unique API key and secret and configure exactly the same pair in the backend `.env`.
5. Obtain a TLS certificate for `meet.starvedicacademy.com`.
6. Install `livekit-server.service.example` as `/etc/systemd/system/livekit-server.service`; create `/var/log/livekit`, set ownership, then enable/start the service.
7. Configure Nginx to proxy HTTPS/WSS to `127.0.0.1:7880` using `nginx-meet.conf.example`.
8. Open only the required ports in both the VPS provider firewall and UFW:
   - TCP 443 (Nginx HTTPS/WSS)
   - TCP 7881 (WebRTC TCP fallback)
   - UDP 7882 (configured RTC UDP port)
   - UDP 50000–60000 (RTC media range)
   - UDP 3478 and TCP 5349 (embedded TURN, if enabled and configured)
   - TCP 22 only from trusted admin IPs where practical
9. Do not expose MySQL 3306 or Django/Gunicorn port publicly. Keep Gunicorn and MySQL bound to localhost.
10. Set backend `LIVEKIT_URL=wss://meet.starvedicacademy.com`, and matching `LIVEKIT_API_KEY`/`LIVEKIT_API_SECRET`.
11. Run connectivity tests from networks outside the VPS. Verify UDP media, TCP fallback and TURN separately.

The production template uses a large UDP range. Before opening it, confirm the exact configured range and any SSD Nodes provider firewall restrictions. Do not assume that opening UFW alone opens provider-level firewall ports.

## Capacity and bandwidth

Do not claim a fixed participant capacity from CPU/RAM alone. Capacity depends on the VPS's actual CPU allocation, NIC/port speed, packet rate, codec, screen-share bitrate, participant topology, enabled student cameras, TURN relay usage and simultaneous rooms.

One teacher screen stream sent to N viewers still produces approximately N copies of that stream at the SFU egress. A 1 Mbps stream to 300 viewers is roughly 300 Mbps egress before overhead. A 4 TB monthly transfer allowance is a monthly volume cap, not a port-speed guarantee.

Use progressive load tests from external client machines. Measure sustained egress, packet loss, RTT, CPU, memory, retransmits, and connection stability. Test 10, 20, 30, 50, then larger view-only audiences. Do not run load generators on the media VPS itself.

## Recording

The browser-based teacher recording remains local. Test long recording duration, browser memory and participant consent. No server-side recording worker is included in this deployment.
