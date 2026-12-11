"""Email parsers."""

from .base import (
    APPLICATION_EVENTS,
    EVENT_TYPES,
    ParsedEmail,
    detect_event_type,
    detect_platform,
    extract_company,
    extract_position,
    fold,
    html_to_text,
    parse_email,
)

__all__ = [
    "APPLICATION_EVENTS",
    "EVENT_TYPES",
    "ParsedEmail",
    "detect_event_type",
    "detect_platform",
    "extract_company",
    "extract_position",
    "fold",
    "html_to_text",
    "parse_email",
]
