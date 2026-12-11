"""Dashboard summary and statistics."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from . import db

STATUS_META: tuple[tuple[str, str, str], ...] = (
    ("applied", "Sent", "#94a3b8"),
    ("viewed", "Viewed", "#38bdf8"),
    ("interview", "Interview", "#a78bfa"),
    ("rejected", "Rejected", "#f87171"),
    ("closed", "Closed", "#64748b"),
)

EVENT_LABELS = {
    "applied": "Application sent",
    "viewed": "Application viewed",
    "interview": "Interview invite",
    "rejected": "Application rejected",
    "closed": "Position closed",
}

PLATFORM_LABELS = {"linkedin": "LinkedIn", "diger": "Other"}


def _local_date(iso: str | None):
    if not iso:
        return None
    try:
        return datetime.fromisoformat(iso).astimezone().date()
    except ValueError:
        return None


def _app_events(events: list[dict[str, Any]], limit: int = 20) -> list[dict[str, Any]]:
    ordered = sorted(events, key=lambda e: e["occurred_at"], reverse=True)[:limit]
    return [
        {
            "type": event["event_type"],
            "label": EVENT_LABELS.get(event["event_type"], event["event_type"]),
            "occurred_at": event["occurred_at"],
            "subject": event.get("subject") or "",
        }
        for event in ordered
    ]


def build_summary() -> dict[str, Any]:
    apps = db.get_applications()
    events = db.load_all_events()

    events_by_key: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for event in events:
        events_by_key[event["app_key"]].append(event)

    applications = []
    for app in apps:
        app_events = events_by_key.get(app["key"], [])
        applications.append(
            {
                "key": app["key"],
                "platform": app["platform"],
                "platform_label": PLATFORM_LABELS.get(app["platform"], app["platform"]),
                "company": app["company"] or "Unknown",
                "position": app["position"] or "Not specified",
                "status": app["status"],
                "status_label": next(
                    (label for key, label, _ in STATUS_META if key == app["status"]),
                    app["status"],
                ),
                "applied_at": app["applied_at"],
                "first_viewed_at": app["first_viewed_at"],
                "interview_at": app["interview_at"],
                "rejected_at": app["rejected_at"],
                "closed_at": app["closed_at"],
                "last_occurred_at": app["last_occurred_at"],
                "event_count": app["event_count"],
                "events": _app_events(app_events),
            }
        )

    total = len(apps)
    viewed_ever = sum(1 for a in apps if a["first_viewed_at"])
    interview_ever = sum(1 for a in apps if a["interview_at"])
    status_counts = Counter(a["status"] for a in apps)
    responded = sum(
        1
        for a in apps
        if a["first_viewed_at"] or a["interview_at"] or a["rejected_at"] or a["closed_at"]
    )
    response_rate = round(responded / total * 100) if total else 0

    kpis = {
        "total": total,
        "pending": status_counts.get("applied", 0),
        "viewed": viewed_ever,
        "interview": interview_ever,
        "rejected": status_counts.get("rejected", 0),
        "closed": status_counts.get("closed", 0),
        "response_rate": response_rate,
    }

    status_distribution = [
        {
            "status": key,
            "label": label,
            "color": color,
            "count": status_counts.get(key, 0),
        }
        for key, label, color in STATUS_META
    ]

    platform_counts = Counter(a["platform"] for a in apps)
    platform_distribution = [
        {
            "platform": platform,
            "label": PLATFORM_LABELS.get(platform, platform),
            "count": platform_counts.get(platform, 0),
        }
        for platform in ("linkedin",)
    ]

    # Last 30 days: daily new applications and views
    today = datetime.now().astimezone().date()
    start = today - timedelta(days=29)
    days = [start + timedelta(days=i) for i in range(30)]
    applied_per_day: Counter = Counter()
    viewed_per_day: Counter = Counter()

    for app in apps:
        date = _local_date(app["applied_at"])
        if date and start <= date <= today:
            applied_per_day[date] += 1

    seen_views: set[tuple[str, Any]] = set()
    for event in events:
        if event["event_type"] != "viewed":
            continue
        date = _local_date(event["occurred_at"])
        if date and start <= date <= today:
            marker = (event["app_key"], date)
            if marker not in seen_views:
                seen_views.add(marker)
                viewed_per_day[date] += 1

    daily = [
        {
            "date": day.isoformat(),
            "applied": applied_per_day.get(day, 0),
            "viewed": viewed_per_day.get(day, 0),
        }
        for day in days
    ]

    recent_events = []
    for event in sorted(events, key=lambda e: e["occurred_at"], reverse=True)[:15]:
        recent_events.append(
            {
                "type": event["event_type"],
                "label": EVENT_LABELS.get(event["event_type"], event["event_type"]),
                "occurred_at": event["occurred_at"],
                "company": event.get("company") or "Unknown",
                "position": event.get("position") or "Not specified",
                "platform": event["platform"],
                "platform_label": PLATFORM_LABELS.get(event["platform"], event["platform"]),
                "subject": event.get("subject") or "",
            }
        )

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "kpis": kpis,
        "status_distribution": status_distribution,
        "platform_distribution": platform_distribution,
        "daily": daily,
        "applications": applications,
        "recent_events": recent_events,
        "emails_total": db.count_emails(),
        "last_sync": db.get_state("last_sync"),
        "last_error": db.get_state("last_error") or None,
    }
