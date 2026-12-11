"""A single synchronization cycle."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from . import db, gmail_client, processor
from .config import MAX_EMAILS, SCAN_LIMIT

log = logging.getLogger("jobtracker.sync")


def sync_now(
    days: int, scan_limit: int = SCAN_LIMIT, max_emails: int = MAX_EMAILS
) -> dict[str, int | str]:
    """Fetch new emails, process them and refresh statistics."""
    known = db.known_email_ids()
    messages = gmail_client.fetch_messages(days, known, limit=scan_limit)

    new_count = 0
    # Process oldest to newest so "applied" precedes "viewed".
    for raw in sorted(messages, key=lambda item: item.get("received_at", "")):
        if processor.process_raw_email(raw):
            new_count += 1

    pruned = db.prune_emails(max_emails)

    if new_count or pruned:
        processor.rebuild_applications()
        log.info("Sync: %s new emails processed.", new_count)
    if pruned:
        log.info("Database limit: %s old emails removed (max %s).", pruned, max_emails)

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    db.set_state("last_sync", now)
    db.set_state("last_error", "")

    return {
        "fetched": len(messages),
        "new": new_count,
        "last_sync": now,
    }
