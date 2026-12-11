"""Parsing engine for LinkedIn job application emails.

Strategy:
1. Scan the subject first, then the body (subjects are usually explicit).
2. Match statuses against keyword patterns in priority order.
3. Extract company/position details from Turkish and English templates.
"""

from __future__ import annotations

import html as html_lib
import re
from dataclasses import dataclass

APPLICATION_EVENTS = {"applied", "viewed", "interview", "rejected", "closed"}
EVENT_TYPES = APPLICATION_EVENTS | {"alert", "other"}


@dataclass
class ParsedEmail:
    platform: str
    event_type: str
    company: str | None = None
    position: str | None = None


def fold(text: str) -> str:
    """Normalize Turkish characters and lowercase text for matching."""
    if not text:
        return ""
    text = text.replace("İ", "i").replace("I", "i")
    text = text.lower().replace("\u0307", "")
    for src, dst in (("ı", "i"), ("ç", "c"), ("ğ", "g"), ("ö", "o"), ("ş", "s"), ("ü", "u")):
        text = text.replace(src, dst)
    return re.sub(r"\s+", " ", text).strip()


def html_to_text(raw: str) -> str:
    """Convert an HTML body into readable plain text."""
    if not raw:
        return ""
    text = re.sub(r"(?is)<(script|style|head)[^>]*>.*?</\1>", " ", raw)
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</(p|div|tr|li|h[1-6]|table|td)>", "\n", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = html_lib.unescape(text).replace("\xa0", " ")
    text = re.sub(r"https?://\S+", " ", text)
    lines = []
    for line in text.splitlines():
        line = re.sub(r"[ \t]+", " ", line).strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Status detection
# ---------------------------------------------------------------------------

_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "rejected",
        (
            "reddedildi", "reddedilmis", "olumsuz sonucland", "olumsuz",
            "maalesef", "artik degerlendirilmiyor", "degerlendirmeye alinmadi",
            "sizi secmedik", "baska adaylarla devam", "not selected",
            "not moving forward", "unfortunately", "rejected",
            "was not successful", "application was unsuccessful",
        ),
    ),
    (
        "interview",
        (
            "mulakat", "gorusme daveti", "gorusmeye davet", "gorusmeye bekliyoruz",
            "sizi tanimak", "tanismak icin", "telefon gorusmesi", "video gorusme",
            "case study", "degerlendirme gorusmesi", "interview", "schedule a call",
        ),
    ),
    (
        "viewed",
        (
            "goruntulendi", "goruntulenmis", "goruntulenmistir", "incelendi",
            "incelenmis", "degerlendirildi", "degerlendiriliyor", "viewed",
            "has viewed", "application was viewed", "profiliniz incelendi",
            "basvurunuz incelendi", "is reviewing your application",
        ),
    ),
    (
        "closed",
        (
            "ilan kapatildi", "ilan kapatilmistir", "kapatilmistir",
            "basvuru suresi doldu", "artik kabul etmiyor", "ilan sona erdi",
            "basvurular kapatildi", "no longer accepting", "position is closed",
            "position has been closed",
        ),
    ),
    (
        "applied",
        (
            "basvurunuz alindi", "basvurunuz alinmis", "basvurunuz iletildi",
            "basvurunuz gonderildi", "basvurum gonderildi", "isverene gonderildi",
            "isverene iletildi", "basariyla gonderildi", "sirketine gonderildi",
            "sirketine iletildi", "basvurunuz basariyla", "basvurunuz kaydedildi",
            "basvuru yaptiniz", "basvurunuz iletilmistir", "basvurunuz alinmistir",
            "basvuru alindi", "iletildi", "you applied", "you have applied",
            "application sent", "application received", "application has been submitted",
            "application was sent", "your application was sent", "applied to",
        ),
    ),
    (
        "alert",
        (
            "is ilani", "yeni ilan", "job alert", "sizin icin", "sana uygun",
            "size uygun", "is firsati", "is firsatlari", "onerdigimiz",
            "ilgini cekebilecek", "yeni is ozeti", "sectigimiz ilanlar",
            "ise alim yapiyor", "ise alacak", "is ariyor", "is mi ariyorsunuz",
            "new jobs", "jobs for you", "recommended jobs",
        ),
    ),
)


def _match_rules(text: str) -> tuple[str, str] | None:
    folded = fold(text)
    if not folded:
        return None
    for event_type, patterns in _RULES:
        for pattern in patterns:
            if pattern in folded:
                return event_type, pattern
    return None


def _email_address(sender: str) -> str:
    match = re.search(r"<([^>]+)>", sender or "")
    return (match.group(1) if match else (sender or "")).strip().lower()


_APPLICATION_HINTS = (
    "basvurunuz", "basvuru alindi", "basvurunuz alindi", "basvurunuz iletildi",
    "mulakat daveti", "application",
)


def detect_event_type(subject: str, body: str, sender: str = "") -> str:
    address = _email_address(sender)
    folded_subject = fold(subject or "")

    # LinkedIn job alerts are always classified as "alert".
    if "PRIVATE_EMAIL" in address:
        return "alert"

    matched = _match_rules(subject or "")
    if matched:
        return matched[0]

    transactional = (
        address == "PRIVATE_EMAIL"
        or any(hint in folded_subject for hint in _APPLICATION_HINTS)
    )
    if transactional:
        matched = _match_rules(body or "")
        if matched:
            return matched[0]
    return "other"


# ---------------------------------------------------------------------------
# Company / position extraction
# ---------------------------------------------------------------------------

_COMPANY_PATTERNS = (
    # "Başvurunuz Acme Yazılım şirketine gönderildi" /
    # "Başvurunuz Anopra tarafından görüntülendi"
    r"(?:başvurunuz|başvurun|application)\s+(?P<company>[^\n,;]{2,70}?)\s+"
    r"(?:şirketine|şirketi tarafından|şirketinden)\s+"
    r"(?:gönderildi|iletildi|görüntülendi|incelendi)",
    r"(?:başvurunuz|başvurun)\s+(?P<company>[^\n,;]{2,70}?)\s+"
    r"tarafından\s+(?:görüntülendi|incelendi)",
    # "Acme Yazılım şirketindeki ..." / "ABC Teknoloji firmasına ..."
    r"(?:^|[\n,;:]\s*)(?P<company>[^\n,;]{2,70}?)\s+"
    r"(?:şirketindeki|şirketinde|şirketinin|şirketine|şirketinden|"
    r"şirketi tarafından|firmasındaki|firmasında|firmasına|firmasının|"
    r"firması tarafından)",
    # "Şirket: Acme"
    r"(?:^|\n)\s*(?:Şirket|Firma|Company)\s*[:\-]\s*(?P<company>[^\n]{2,80})",
    # "Your application ... at TechCorp was viewed"
    r"(?i)\bat\s+(?P<company>[A-ZÇĞİÖŞÜ][^\n,.;]{1,60}?)(?=\s+(?:was|has|is|for|by)\b|[.,!\n])",
)

_POSITION_PATTERNS = (
    # "... şirketindeki Kıdemli Python Geliştirici pozisyonu" /
    # "... şirketindeki Devops Mühendisi başvurunuz"
    r"(?:şirketindeki|şirketinde|şirketinin|firmasındaki|firmasında|firmasına|firmasının)"
    r"\s+(?:yapmış olduğunuz\s+|yaptığınız\s+)?"
    r"(?P<position>[^\n,;]{2,80}?)\s+"
    r"(?:pozisyonu|pozisyonuna|pozisyonunda|pozisyonunuz|ilanı|ilanına|ilanında|"
    r"ilanı için|görevi|görevine|rolü|rolüne|başvurunuz|başvurusu)\b",
    # LinkedIn confirmation body: "Başvurunuz Acme şirketine gönderildi\n\nPozisyon\nAcme"
    r"(?i)başvurunuz[^\n]{2,100}?şirketine gönderildi\s*\n+\s*"
    r"(?P<position>[^\n]{2,80})\s*\n",
    # "for Senior Data Engineer at TechCorp"
    r"(?i)\bfor\s+(?:the\s+)?(?P<position>[A-ZÇĞİÖŞÜ][^\n,.;]{1,60}?)\s+at\s+",
    # "for the X position/role"
    r"(?i)\bfor\s+(?:the\s+)?(?P<position>[A-ZÇĞİÖŞÜ][^\n,.;]{1,60}?)\s+(?:position|role)\b",
    # "Pozisyon: X"
    r"(?:^|\n)\s*(?:Pozisyon|İş|Rol|Position|Role)\s*[:\-]\s*(?P<position>[^\n]{2,80})",
    # "X pozisyonu / ilanı" at the start of a line or sentence
    r"(?:^|[\n.!?]\s+)(?P<position>[^\n,;.]{2,60}?)\s+(?:pozisyonu|pozisyonuna|ilanı|ilanına)\b",
)

_STOP_ENTITIES = {
    "bu", "su", "ilgili", "sayin", "merhaba", "linkedin",
    "isveren", "sirket", "firma", "pozisyon", "ilan",
    "application", "your application",
}


def _clean_entity(value: str | None, kind: str = "company") -> str | None:
    if not value:
        return None
    v = html_lib.unescape(value)
    v = v.strip().strip("\"'“”‘’.,;:!?-—–*• ")
    v = re.sub(r"\s+", " ", v)
    v = re.sub(r"^(?:için|the|for|at|ile|your)\s+", "", v, flags=re.IGNORECASE)
    v = re.sub(
        r"^(?:maalesef ki|maalesef|ne yazık ki|üzgünüz|üzülerek|unfortunately|sorry|hello|hi|merhaba|sayın)\s+",
        "",
        v,
        flags=re.IGNORECASE,
    )
    if not v or not (2 <= len(v) <= 80):
        return None
    low = fold(v)
    if low in _STOP_ENTITIES:
        return None
    if kind == "company":
        if (
            low.startswith(("basvuru", "application", "your application"))
            or "linkedin" in low
        ):
            return None
    elif low in {"basvuru", "basvuru yaptiniz", "application", "your application", "ilan", "is ilani"}:
        return None
    if not re.search(r"[A-Za-zÇĞİÖŞÜçğıöşü]", v):
        return None
    return v


def extract_company(text: str) -> str | None:
    if not text:
        return None
    for pattern in _COMPANY_PATTERNS:
        match = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
        if match:
            cleaned = _clean_entity(match.group("company"), "company")
            if cleaned:
                return cleaned
    return None


def extract_position(text: str) -> str | None:
    if not text:
        return None
    for pattern in _POSITION_PATTERNS:
        match = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
        if match:
            cleaned = _clean_entity(match.group("position"), "position")
            if cleaned:
                return cleaned
    return None


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------

def detect_platform(sender: str) -> str:
    value = (sender or "").lower()
    if "linkedin.com" in value:
        return "linkedin"
    return "diger"


def parse_email(
    platform: str, subject: str, body: str, sender: str = ""
) -> ParsedEmail:
    subject = subject or ""
    body = body or ""
    event_type = detect_event_type(subject, body, sender)

    company = position = None
    if event_type in APPLICATION_EVENTS:
        company = extract_company(body) or extract_company(subject)
        position = extract_position(body) or extract_position(subject)

    return ParsedEmail(
        platform=platform,
        event_type=event_type,
        company=company,
        position=position,
    )
