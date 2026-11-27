"""Verify backend/.env credentials match infra/livekit/livekit.yaml.

Run from the backend directory:
    python check_livekit_config.py
The script deliberately never prints API secrets.
"""
from pathlib import Path
import re
import sys
from dotenv import dotenv_values

BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BACKEND_DIR.parent
ENV_PATH = BACKEND_DIR / ".env"
LIVEKIT_CONFIG = PROJECT_DIR / "infra" / "livekit" / "livekit.yaml"

def fail(message: str) -> None:
    print(f"FAIL: {message}")
    raise SystemExit(1)

if not ENV_PATH.exists():
    fail(f"{ENV_PATH} does not exist. Copy .env.example to .env and configure it.")
if not LIVEKIT_CONFIG.exists():
    fail(f"{LIVEKIT_CONFIG} does not exist.")

env = dotenv_values(ENV_PATH)
config_text = LIVEKIT_CONFIG.read_text(encoding="utf-8")
match = re.search(r"(?m)^\s{2}([^:#\s]+):\s*['\"]?([^'\"#\r\n]+)['\"]?\s*$", config_text)
if not match:
    fail("Could not find the API key/secret entry under the LiveKit 'keys:' section.")

server_key, server_secret = match.group(1).strip(), match.group(2).strip()
backend_key = (env.get("LIVEKIT_API_KEY") or "").strip()
backend_secret = (env.get("LIVEKIT_API_SECRET") or "").strip()
backend_url = (env.get("LIVEKIT_URL") or "").strip()

if not backend_key or not backend_secret or not backend_url:
    fail("LIVEKIT_URL, LIVEKIT_API_KEY and LIVEKIT_API_SECRET must all be set in backend/.env.")
if backend_key != server_key:
    fail("LIVEKIT_API_KEY does not match the key configured in infra/livekit/livekit.yaml.")
if backend_secret != server_secret:
    fail("LIVEKIT_API_SECRET does not match the secret configured in infra/livekit/livekit.yaml.")

print("OK: backend and LiveKit API key match.")
print("OK: backend and LiveKit API secret match.")
print(f"OK: backend LiveKit URL is configured as {backend_url}.")
print("If these values were just changed, recreate the LiveKit container and restart Django.")
