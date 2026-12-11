"""Gmail API client: OAuth2 connection and message fetching."""

from __future__ import annotations

import base64
import html
import http.server
import logging
import threading
import time
import urllib.parse
import webbrowser
from datetime import datetime, timezone
from typing import Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from .config import (
    CREDENTIALS_PATH,
    GMAIL_SCOPES,
    TOKEN_PATH,
    TRACKED_DOMAINS,
)
from .parsers import html_to_text

log = logging.getLogger("jobtracker.gmail")

_lock = threading.Lock()
_service = None

_flow_lock = threading.Lock()
_cancel_event: threading.Event | None = None


class GmailAuthError(RuntimeError):
    """Authentication error that requires reconnecting."""


class OAuthCancelled(RuntimeError):
    """The user cancelled the OAuth flow."""


def token_exists() -> bool:
    return TOKEN_PATH.exists()


def _load_credentials() -> Credentials | None:
    if not TOKEN_PATH.exists():
        return None
    try:
        return Credentials.from_authorized_user_file(str(TOKEN_PATH), GMAIL_SCOPES)
    except Exception:
        return None


_CALLBACK_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{title}</title>
<style>
  body {{ margin: 0; min-height: 100vh; display: grid; place-items: center;
         background: #0b1020; color: #e2e8f0;
         font-family: "Segoe UI", system-ui, sans-serif; }}
  .card {{ max-width: 420px; padding: 36px 40px; text-align: center;
          background: #131a2e; border: 1px solid #26304a; border-radius: 18px; }}
  h1 {{ margin: 0 0 10px; font-size: 20px; }}
  p {{ margin: 0; color: #94a3b8; font-size: 14px; line-height: 1.6; }}
</style></head>
<body><div class="card"><h1>{title}</h1><p>{body}</p></div></body></html>"""


class _OAuthCallbackHandler(http.server.BaseHTTPRequestHandler):
    """One-shot server that captures Google's localhost redirect."""

    def do_GET(self) -> None:  # noqa: N802
        params = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        code = (params.get("code") or [None])[0]
        error = (params.get("error") or [None])[0]
        description = (params.get("error_description") or [None])[0]
        self.server.auth_code = code  # type: ignore[attr-defined]
        self.server.auth_error = description or error  # type: ignore[attr-defined]

        if error:
            title = "Connection failed"
            body = (
                "Google access was not granted. You can close this tab and "
                "try again from the dashboard."
            )
        else:
            title = "Connection complete"
            body = "You can close this tab and return to the dashboard."

        payload = _CALLBACK_PAGE.format(title=title, body=body).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        log.debug("OAuth callback: " + format, *args)


def request_cancel() -> None:
    """Cancel the pending OAuth flow, if any."""
    with _flow_lock:
        if _cancel_event is not None:
            _cancel_event.set()


def run_oauth_flow() -> None:
    """Open the Google consent screen in a browser and write the token to disk."""
    global _cancel_event
    cancel = threading.Event()
    with _flow_lock:
        if _cancel_event is not None:
            _cancel_event.set()
        _cancel_event = cancel

    server: http.server.HTTPServer | None = None
    try:
        if not CREDENTIALS_PATH.exists():
            raise FileNotFoundError(
                f"credentials.json not found: {CREDENTIALS_PATH}. "
                "Follow the Google Cloud setup steps in the README."
            )

        flow = InstalledAppFlow.from_client_secrets_file(
            str(CREDENTIALS_PATH), GMAIL_SCOPES
        )
        server = http.server.HTTPServer(("localhost", 0), _OAuthCallbackHandler)
        server.timeout = 0.4
        server.auth_code = None  # type: ignore[attr-defined]
        server.auth_error = None  # type: ignore[attr-defined]
        port = server.server_address[1]
        flow.redirect_uri = f"http://localhost:{port}/"

        auth_url, _ = flow.authorization_url(access_type="offline", prompt="consent")
        webbrowser.open(auth_url)
        log.info("Google consent screen opened (port %s).", port)

        deadline = time.monotonic() + 300
        while not server.auth_code and not server.auth_error:  # type: ignore[attr-defined]
            if cancel.is_set():
                raise OAuthCancelled("The user cancelled the connection.")
            if time.monotonic() >= deadline:
                raise TimeoutError(
                    "Timed out waiting for response from authorization server"
                )
            server.handle_request()

        if server.auth_error:  # type: ignore[attr-defined]
            raise GmailAuthError(
                f"Google authorization failed: {server.auth_error}"
            )

        flow.fetch_token(code=server.auth_code)  # type: ignore[attr-defined]
        creds = flow.credentials
        TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True)
        TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")
        reset_service()
        log.info("Gmail connection completed.")
    finally:
        if server is not None:
            server.server_close()
        with _flow_lock:
            if _cancel_event is cancel:
                _cancel_event = None


def reset_service() -> None:
    global _service
    with _lock:
        _service = None


def get_service():
    global _service
    with _lock:
        if _service is not None:
            return _service
        creds = _load_credentials()
        if creds is None:
            raise GmailAuthError("Gmail is not connected. Connect your Gmail account first.")
        try:
            if not creds.valid:
                if creds.expired and creds.refresh_token:
                    creds.refresh(Request())
                    TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")
                else:
                    raise GmailAuthError(
                        "Gmail session has expired. Please reconnect."
                    )
        except GmailAuthError:
            raise
        except Exception as exc:
            raise GmailAuthError(
                "Gmail session is invalid. Please reconnect."
            ) from exc
        try:
            _service = build(
                "gmail", "v1", credentials=creds, cache_discovery=False
            )
        except Exception as exc:
            raise GmailAuthError("Could not start the Gmail service.") from exc
        return _service


def _build_query(days: int) -> str:
    domain_query = " OR ".join(f"from:{domain}" for domain in TRACKED_DOMAINS)
    return f"({domain_query}) newer_than:{days}d -in:spam -in:trash"


def _decode_body(payload: dict[str, Any]) -> str:
    plain: list[str] = []
    html_parts: list[str] = []

    def walk(part: dict[str, Any], depth: int = 0) -> None:
        if depth > 12 or not part:
            return
        mime = (part.get("mimeType") or "").lower()
        data = part.get("body", {}).get("data")
        if data and mime in ("text/plain", "text/html"):
            try:
                decoded = base64.urlsafe_b64decode(data.encode("ascii")).decode(
                    "utf-8", "replace"
                )
            except Exception:
                decoded = ""
            if decoded:
                if mime == "text/plain":
                    plain.append(decoded)
                else:
                    html_parts.append(decoded)
        for child in part.get("parts") or []:
            walk(child, depth + 1)

    walk(payload)
    if plain:
        body = "\n".join(plain)
    elif html_parts:
        body = html_to_text("\n".join(html_parts))
    else:
        body = ""
    return body[:20000]


def _extract_message(message: dict[str, Any]) -> dict[str, Any]:
    payload = message.get("payload") or {}
    headers = {
        str(header.get("name", "")).lower(): header.get("value", "")
        for header in payload.get("headers", []) or []
    }
    internal_ms = int(message.get("internalDate") or 0)
    received_at = datetime.fromtimestamp(
        internal_ms / 1000.0, tz=timezone.utc
    ).isoformat(timespec="seconds")

    return {
        "id": message["id"],
        "subject": headers.get("subject", ""),
        "sender": headers.get("from", ""),
        "received_at": received_at,
        "body": _decode_body(payload),
        "snippet": message.get("snippet", ""),
    }


def fetch_messages(
    days: int, known_ids: set[str], limit: int = 100
) -> list[dict[str, Any]]:
    """Fetch the latest `limit` new emails, skipping known IDs."""
    service = get_service()
    query = _build_query(days)
    message_ids: list[str] = []
    page_token: str | None = None
    pages = 0

    while len(message_ids) < limit:
        response = (
            service.users()
            .messages()
            .list(
                userId="me",
                q=query,
                maxResults=min(200, limit),
                pageToken=page_token,
            )
            .execute()
        )
        for item in response.get("messages", []) or []:
            if item["id"] not in known_ids and item["id"] not in message_ids:
                message_ids.append(item["id"])
                if len(message_ids) >= limit:
                    break
        page_token = response.get("nextPageToken")
        pages += 1
        if not page_token or pages >= 10:
            break

    log.info(
        "Gmail: %s new messages found (limit: %s, window: %s days).",
        len(message_ids),
        limit,
        days,
    )

    results: list[dict[str, Any]] = []
    for index, message_id in enumerate(message_ids, start=1):
        try:
            message = (
                service.users()
                .messages()
                .get(userId="me", id=message_id, format="full")
                .execute()
            )
            results.append(_extract_message(message))
        except Exception as exc:
            log.warning("Failed to download message (%s): %s", message_id, exc)
        if index % 25 == 0:
            log.info("Gmail: %s/%s messages downloaded.", index, len(message_ids))

    return results
