"""
MizanAI · zaman.py — uygulamanın tek saat kaynağı.

Bulut sunucuları (Streamlit Cloud dahil) UTC'de çalışır; `datetime.now()` orada Türkiye saatinden
3 saat geride kalır. Bu da hem başlıktaki saati hem "bugün"ü bozar: Türkiye'de 00:00–03:00 arası girilen
bir kayıt sunucuya göre "yarın" olur ve gelecek tarih doğrulayıcısına takılır. Bu yüzden saat ve tarih
her yerde buradan alınır. Dilim `MIZAN_SAAT_DILIMI` ile değiştirilebilir (varsayılan Europe/Istanbul).
"""
from __future__ import annotations

import os
from datetime import date, datetime, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

VARSAYILAN_DILIM = "Europe/Istanbul"


def saat_dilimi() -> tzinfo | None:
    """Ayarlı saat dilimi; dilim veritabanı yoksa (tzdata kurulmamış Windows) None → yerel saat."""
    try:
        return ZoneInfo(os.getenv("MIZAN_SAAT_DILIMI", VARSAYILAN_DILIM).strip() or VARSAYILAN_DILIM)
    except (ZoneInfoNotFoundError, ValueError):
        return None


def simdi() -> datetime:
    """Ayarlı dilimde şimdiki zaman (saniye hassasiyetinde, dilim bilgisi atılmış)."""
    dilim = saat_dilimi()
    an = datetime.now(dilim) if dilim else datetime.now()
    return an.replace(tzinfo=None, microsecond=0)


def bugun() -> date:
    """Ayarlı dilimde bugünün tarihi."""
    return simdi().date()
