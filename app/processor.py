"""Turn raw emails into events and applications."""

from __future__ import annotations

import re
from typing import Any

from . import db
from .parsers import APPLICATION_EVENTS, detect_platform, parse_email

STATUS_RANK = {
    "applied": 1,
    "viewed": 2,
    "interview": 3,
    "rejected": 4,
    "closed": 5,
}

APPLICATION_KEYS = APPLICATION_EVENTS


def _norm(value: str | None) -> str:
    if not value:
        return ""
    value = value.lower()
    value = re.sub(r"[^a-z0-9çğıöşü]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def make_application_key(
    platform: str, company: str | None, position: str | None, subject: str
) -> str:
    c = _norm(company)
    p = _norm(position)
    if c and p:
        return f"{platform}|{c}|{p}"
    if c:
        return f"{platform}|{c}|__pozisyon__"
    if p:
        return f"{platform}|__sirket__|{p}"
    topic = _norm(subject)[:90] or "bilinmeyen"
    return f"{platform}|__konu__|{topic}"


def _resolve_application_key(
    platform: str,
    company: str | None,
    position: str | None,
    subject: str,
    occurred_at: str,
) -> str:
    """Attach events without a position to the company's open application."""
    if company and not position:
        company_norm = _norm(company)
        candidates = [
            row
            for row in db.company_event_keys(platform)
            if _norm(row.get("company")) == company_norm
        ]
        if candidates:
            before = [row for row in candidates if row["last_at"] <= occurred_at]
            if before:
                return before[0]["app_key"]
    return make_application_key(platform, company, position, subject)


def process_raw_email(raw: dict[str, Any], is_demo: bool = False) -> bool:
    """Process one raw email. Return True if a new record was inserted."""
    platform = detect_platform(raw.get("sender", ""))
    parsed = parse_email(
        platform, raw.get("subject", ""), raw.get("body", ""), raw.get("sender", "")
    )

    app_key = None
    if parsed.event_type in APPLICATION_KEYS:
        app_key = _resolve_application_key(
            platform,
            parsed.company,
            parsed.position,
            raw.get("subject", ""),
            raw["received_at"],
        )

    return db.insert_email(
        email_id=raw["id"],
        platform=parsed.platform,
        event_type=parsed.event_type,
        company=parsed.company,
        position=parsed.position,
        subject=raw.get("subject", "")[:500],
        sender=raw.get("sender", "")[:300],
        received_at=raw["received_at"],
        snippet=raw.get("snippet", "")[:500],
        app_key=app_key,
        is_demo=is_demo,
    )


def rebuild_applications() -> None:
    """Rebuild the applications table from events (idempotent)."""
    events = db.load_all_events()
    grouped: dict[str, list[dict[str, Any]]] = {}
    for event in events:
        grouped.setdefault(event["app_key"], []).append(event)

    applications: list[dict[str, Any]] = []
    for key, items in grouped.items():
        items.sort(key=lambda item: item["occurred_at"])
        latest_status = max(
            items,
            key=lambda item: (STATUS_RANK.get(item["event_type"], 0), item["occurred_at"]),
        )["event_type"]

        applied_dates = [e["occurred_at"] for e in items if e["event_type"] == "applied"]
        viewed_dates = [e["occurred_at"] for e in items if e["event_type"] == "viewed"]
        interview_dates = [e["occurred_at"] for e in items if e["event_type"] == "interview"]
        rejected_dates = [e["occurred_at"] for e in items if e["event_type"] == "rejected"]
        closed_dates = [e["occurred_at"] for e in items if e["event_type"] == "closed"]

        company = next(
            (e["company"] for e in reversed(items) if e.get("company")), None
        )
        position = next(
            (e["position"] for e in reversed(items) if e.get("position")), None
        )

        applications.append(
            {
                "key": key,
                "platform": items[-1]["platform"],
                "company": company,
                "position": position,
                "status": latest_status,
                "applied_at": min(applied_dates) if applied_dates else items[0]["occurred_at"],
                "first_viewed_at": min(viewed_dates) if viewed_dates else None,
                "interview_at": min(interview_dates) if interview_dates else None,
                "rejected_at": min(rejected_dates) if rejected_dates else None,
                "closed_at": min(closed_dates) if closed_dates else None,
                "last_occurred_at": max(e["occurred_at"] for e in items),
                "event_count": len(items),
            }
        )

    db.replace_applications(applications)
