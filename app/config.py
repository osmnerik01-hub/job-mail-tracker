"""Application configuration (.env and environment variables)."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DATA_DIR = Path(os.getenv("JMT_DATA_DIR", BASE_DIR / "data")).expanduser()
DATA_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = DATA_DIR / "tracker.db"
TOKEN_PATH = Path(os.getenv("JMT_TOKEN_PATH", DATA_DIR / "token.json")).expanduser()
CREDENTIALS_PATH = Path(
    os.getenv("JMT_CREDENTIALS", BASE_DIR / "credentials.json")
).expanduser()

WEB_DIR = BASE_DIR / "web"

HOST = os.getenv("JMT_HOST", "127.0.0.1")
PORT = int(os.getenv("JMT_PORT", "8000"))
POLL_INTERVAL = max(15, int(os.getenv("JMT_POLL_INTERVAL", "60")))
SYNC_DAYS = max(1, int(os.getenv("JMT_SYNC_DAYS", "90")))
SCAN_LIMIT = max(1, int(os.getenv("JMT_SCAN_LIMIT", "100")))
MAX_EMAILS = max(100, int(os.getenv("JMT_MAX_EMAILS", "1000")))

GMAIL_SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]

# Sender domains to track
TRACKED_DOMAINS = ("linkedin.com",)
