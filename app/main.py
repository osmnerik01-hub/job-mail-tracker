"""FastAPI application: dashboard, API and background email polling."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import analytics, db, gmail_client, processor, sync_service
from .config import (
    CREDENTIALS_PATH,
    MAX_EMAILS,
    POLL_INTERVAL,
    PORT,
    SCAN_LIMIT,
    SYNC_DAYS,
    TOKEN_PATH,
    WEB_DIR,
)
from .seed_demo import clear_demo, load_demo

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
)
log = logging.getLogger("jobtracker")


class Runtime:
    def __init__(self) -> None:
        self.auth_state = "disconnected"  # disconnected | running | connected | error
        self.auth_error: str | None = None
        self.syncing = False
        self.last_error: str | None = None
        self.subscribers: set[asyncio.Queue] = set()
        self.sync_lock = asyncio.Lock()
        self.loop: asyncio.AbstractEventLoop | None = None


rt = Runtime()


def _auth_problem(message: str) -> bool:
    lowered = (message or "").lower()
    if "accessnotconfigured" in lowered or "has not been used in project" in lowered:
        return False
    return any(
        token in lowered
        for token in (
            "not connected",
            "expired",
            "invalid",
            "invalid_grant",
            "refresherror",
            "insufficient",
            "invalid_scope",
            "401",
        )
    )


def _friendly_sync_error(message: str) -> str:
    """Convert low-level API errors into user-facing messages."""
    lowered = (message or "").lower()
    if "accessnotconfigured" in lowered or "has not been used in project" in lowered:
        match = re.search(r"project\s+(\d+)", message or "", re.IGNORECASE)
        project = f"?project={match.group(1)}" if match else ""
        return (
            "The Gmail API is not enabled in this Google Cloud project. "
            "Click Enable at the link below, wait a few minutes, then try again "
            "with 'Refresh': "
            f"https://console.cloud.google.com/apis/library/gmail.googleapis.com{project}"
        )
    if "quota" in lowered or "rate limit" in lowered:
        return "Gmail quota exceeded. Try again in a few minutes."
    return message


def _friendly_auth_error(message: str) -> str:
    lowered = (message or "").lower()
    if "timed out" in lowered:
        return "The Google consent screen timed out. Please try again."
    if "access_denied" in lowered:
        return "Google access was denied. You need to grant permission to connect."
    if "invalid_client" in lowered or "client_secret" in lowered:
        return "credentials.json looks invalid. Download a new Desktop OAuth client from Google Cloud."
    if "redirect_uri_mismatch" in lowered:
        return "The OAuth client type must be 'Desktop app'. Please create a new client."
    return message


async def broadcast(payload: dict) -> None:
    for queue in list(rt.subscribers):
        try:
            queue.put_nowait(payload)
        except asyncio.QueueFull:
            pass


async def safe_sync(trigger: str) -> None:
    if rt.sync_lock.locked():
        return
    async with rt.sync_lock:
        rt.syncing = True
        try:
            result = await asyncio.to_thread(sync_service.sync_now, SYNC_DAYS)
            rt.last_error = None
            db.set_state("last_error", "")
            await broadcast(
                {
                    "type": "sync",
                    "trigger": trigger,
                    "new": result["new"],
                    "last_sync": result["last_sync"],
                }
            )
            log.info(
                "Sync (%s): %s emails fetched, %s new.",
                trigger,
                result["fetched"],
                result["new"],
            )
        except Exception as exc:  # noqa: BLE001
            message = str(exc)
            friendly = _friendly_sync_error(message)
            rt.last_error = friendly
            db.set_state("last_error", friendly)
            if _auth_problem(message):
                rt.auth_state = "disconnected"
            log.warning("Sync error (%s): %s", trigger, message)
            await broadcast({"type": "sync_error", "error": friendly})
        finally:
            rt.syncing = False


async def poller_loop() -> None:
    await asyncio.sleep(5)
    while True:
        try:
            if rt.auth_state == "connected":
                await safe_sync("auto")
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.exception("Poller loop error")
        await asyncio.sleep(POLL_INTERVAL)


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    db.prune_emails(MAX_EMAILS)
    processor.rebuild_applications()
    rt.loop = asyncio.get_running_loop()
    rt.auth_state = "connected" if gmail_client.token_exists() else "disconnected"
    task = asyncio.create_task(poller_loop())
    if rt.auth_state == "connected":
        asyncio.create_task(safe_sync("startup"))
    log.info("Application tracker ready. http://127.0.0.1:%s", PORT)
    yield
    task.cancel()


app = FastAPI(title="Başvuru Radar", version="1.0.0", lifespan=lifespan)


def _status_payload() -> dict:
    raw_error = rt.last_error or db.get_state("last_error") or ""
    return {
        "auth_state": rt.auth_state,
        "auth_error": rt.auth_error,
        "syncing": rt.syncing,
        "last_sync": db.get_state("last_sync"),
        "last_error": _friendly_sync_error(raw_error) or None,
        "emails_total": db.count_emails(),
        "demo_total": db.count_demo_emails(),
        "credentials_present": CREDENTIALS_PATH.exists(),
        "credentials_path": str(CREDENTIALS_PATH),
        "token_present": TOKEN_PATH.exists(),
        "poll_interval": POLL_INTERVAL,
        "sync_days": SYNC_DAYS,
        "scan_limit": SCAN_LIMIT,
        "max_emails": MAX_EMAILS,
    }


@app.get("/api/status")
def api_status() -> dict:
    return _status_payload()


@app.get("/api/summary")
def api_summary() -> dict:
    data = analytics.build_summary()
    data["status"] = _status_payload()
    return data


@app.post("/api/sync")
async def api_sync() -> dict:
    if rt.auth_state != "connected":
        raise HTTPException(
            status_code=409,
            detail="Gmail is not connected. Connect your Gmail account first.",
        )
    asyncio.create_task(safe_sync("manual"))
    return {"started": True}


@app.post("/api/auth/connect")
async def api_auth_connect() -> dict:
    if rt.auth_state == "connected":
        return {"state": "connected"}
    if rt.auth_state == "running":
        return {"state": "running"}
    if not CREDENTIALS_PATH.exists():
        return {
            "state": "missing_credentials",
            "credentials_path": str(CREDENTIALS_PATH),
        }

    rt.auth_state = "running"
    rt.auth_error = None
    loop = asyncio.get_running_loop()

    def worker() -> None:
        try:
            gmail_client.run_oauth_flow()
            rt.auth_state = "connected"
            rt.auth_error = None
            loop.call_soon_threadsafe(
                lambda: asyncio.create_task(safe_sync("auth"))
            )
        except gmail_client.OAuthCancelled:
            rt.auth_state = "disconnected"
            rt.auth_error = None
            log.info("OAuth connection cancelled by the user.")
        except Exception as exc:  # noqa: BLE001
            rt.auth_state = "error"
            rt.auth_error = _friendly_auth_error(str(exc))
            log.warning("OAuth error: %s", exc)

    threading.Thread(target=worker, name="gmail-oauth", daemon=True).start()
    return {"state": "running"}


@app.post("/api/auth/cancel")
async def api_auth_cancel() -> dict:
    gmail_client.request_cancel()
    if rt.auth_state in ("running", "error"):
        rt.auth_state = "disconnected"
    rt.auth_error = None
    await broadcast({"type": "auth", "state": rt.auth_state})
    return {"state": rt.auth_state}


@app.post("/api/demo/load")
def api_demo_load() -> dict:
    added = load_demo()
    return {"added": added}


@app.post("/api/demo/clear")
def api_demo_clear() -> dict:
    clear_demo()
    return {"cleared": True}


@app.get("/api/stream")
async def api_stream() -> StreamingResponse:
    queue: asyncio.Queue = asyncio.Queue(maxsize=20)
    rt.subscribers.add(queue)

    async def generator():
        try:
            yield "retry: 3000\n\n"
            while True:
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=25)
                    yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
        finally:
            rt.subscribers.discard(queue)

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")
