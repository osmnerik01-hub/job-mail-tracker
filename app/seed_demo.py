"""Realistic sample emails for development and demos.

Usage:
    python -m app.seed_demo          # load demo data
    python -m app.seed_demo --clear  # remove demo data
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from typing import Any

from . import db, processor

LINKEDIN = "PRIVATE_EMAIL"
LINKEDIN_LIST = "PRIVATE_EMAIL"


def _li_applied(company: str, position: str) -> tuple[str, str]:
    return (
        "Başvurunuz işverene gönderildi",
        f"Merhaba PUBLIC_AUTHOR,\n\n{company} şirketindeki {position} pozisyonuna "
        f"başvurunuz başarıyla gönderildi.\n\nBaşvurunuzu LinkedIn üzerinden takip edebilirsiniz.",
    )


def _li_viewed(company: str, position: str) -> tuple[str, str]:
    return (
        "Başvurunuz görüntülendi",
        f"Merhaba PUBLIC_AUTHOR,\n\n{company} şirketindeki {position} pozisyonu için "
        f"yaptığınız başvurunuz görüntülendi.\n\nİyi şanslar!",
    )


def _li_rejected(company: str, position: str) -> tuple[str, str]:
    return (
        "Başvurunuzla ilgili güncelleme",
        f"Merhaba PUBLIC_AUTHOR,\n\nMaalesef {company} şirketindeki {position} pozisyonu için "
        f"yaptığınız başvuru olumsuz sonuçlandı. Başka bir ilanda görüşmek üzere.",
    )


def _li_interview(company: str, position: str) -> tuple[str, str]:
    return (
        f"Görüşme daveti: {position}",
        f"Merhaba PUBLIC_AUTHOR,\n\n{company} şirketindeki {position} pozisyonu için "
        f"görüşmeye davet edildiniz. Takvim bağlantısı e-posta ekindedir.",
    )


def _email(days_ago: int, sender: str, subject: str, body: str) -> dict[str, Any]:
    return {"days_ago": days_ago, "sender": sender, "subject": subject, "body": body}


DEMO_EMAILS: list[dict[str, Any]] = [
    # 1) Acme Yazılım — viewed
    _email(32, LINKEDIN, *_li_applied("Acme Yazılım", "Kıdemli Python Geliştirici")),
    _email(31, LINKEDIN, *_li_viewed("Acme Yazılım", "Kıdemli Python Geliştirici")),
    # 2) TeknoSoft — rejected
    _email(28, LINKEDIN, *_li_applied("TeknoSoft", "Backend Developer")),
    _email(27, LINKEDIN, *_li_viewed("TeknoSoft", "Backend Developer")),
    _email(20, LINKEDIN, *_li_rejected("TeknoSoft", "Backend Developer")),
    # 3) Innovate Bilişim — interview
    _email(26, LINKEDIN, *_li_applied("Innovate Bilişim", "Ürün Müdürü")),
    _email(25, LINKEDIN, *_li_viewed("Innovate Bilişim", "Ürün Müdürü")),
    _email(18, LINKEDIN, *_li_interview("Innovate Bilişim", "Ürün Müdürü")),
    # 4) VeriPark — rejected
    _email(22, LINKEDIN, *_li_applied("VeriPark", "DevOps Mühendisi")),
    _email(21, LINKEDIN, *_li_viewed("VeriPark", "DevOps Mühendisi")),
    _email(15, LINKEDIN, *_li_rejected("VeriPark", "DevOps Mühendisi")),
    # 5) TechCorp — English, viewed
    _email(14, LINKEDIN, "Your application was sent",
           "Your application for Senior Data Engineer at TechCorp was sent to the employer."),
    _email(13, LINKEDIN, "Your application was viewed",
           "Your application for Senior Data Engineer at TechCorp was viewed by the hiring team."),
    # 6) Bulut Sistemleri — awaiting response
    _email(5, LINKEDIN, "Başvurunuz alındı",
           "Merhaba PUBLIC_AUTHOR,\n\nBulut Sistemleri şirketindeki Site Reliability Engineer "
           "pozisyonu için başvurunuz alındı."),
    # 7) StartUp X — English, awaiting response
    _email(1, LINKEDIN, "Your application was sent",
           "Your application for Frontend Developer at StartUp X was sent to the employer."),
    # 8) Deniz Teknoloji — interview
    _email(12, LINKEDIN, "Başvurunuz alındı",
           "Merhaba PUBLIC_AUTHOR,\n\nDeniz Teknoloji şirketindeki QA Mühendisi pozisyonu için "
           "başvurunuz alındı."),
    _email(11, LINKEDIN, *_li_viewed("Deniz Teknoloji", "QA Mühendisi")),
    _email(6, LINKEDIN, *_li_interview("Deniz Teknoloji", "QA Mühendisi")),
    # Alert / newsletter emails (not counted as applications)
    _email(17, LINKEDIN_LIST, "Sizin için 10 yeni iş ilanı",
           "Sana uygun yeni iş fırsatları seni bekliyor. Sizin için seçtiğimiz ilanlara göz at."),
    _email(4, LINKEDIN_LIST, "Haftalık iş özeti",
           "İlgini çekebilecek yeni ilanlar bu hafta seni bekliyor."),
]


def load_demo() -> int:
    db.init_db()
    now = datetime.now(timezone.utc)
    added = 0
    for index, item in enumerate(DEMO_EMAILS):
        received = (now - timedelta(days=item["days_ago"])).replace(
            hour=9 + (index % 8),
            minute=(index * 7) % 60,
            second=0,
            microsecond=0,
        )
        raw = {
            "id": f"demo-{index:03d}",
            "sender": item["sender"],
            "subject": item["subject"],
            "body": item["body"],
            "snippet": item["body"][:180],
            "received_at": received.isoformat(timespec="seconds"),
        }
        if processor.process_raw_email(raw, is_demo=True):
            added += 1
    processor.rebuild_applications()
    return added


def clear_demo() -> None:
    db.init_db()
    db.clear_demo()
    processor.rebuild_applications()


def main() -> None:
    parser = argparse.ArgumentParser(description="Başvuru Radar demo data")
    parser.add_argument("--clear", action="store_true", help="Remove demo data")
    args = parser.parse_args()

    if args.clear:
        clear_demo()
        print("Demo data cleared.")
    else:
        added = load_demo()
        apps = db.get_applications()
        print(f"{added} new demo emails added. Total applications: {len(apps)}")


if __name__ == "__main__":
    main()
