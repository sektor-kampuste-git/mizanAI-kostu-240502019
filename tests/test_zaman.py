"""Saat kaynağı: bulut sunucusu UTC'de çalışsa da saat ve "bugün" Türkiye saatine göre olmalı."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from src import zaman


def test_varsayilan_dilim_istanbul_utc_artı_uc(monkeypatch):
    """Streamlit Cloud'da başlık saati UTC (3 saat geri) gösteriyordu."""
    monkeypatch.delenv("MIZAN_SAAT_DILIMI", raising=False)
    utc = datetime.now(timezone.utc).replace(tzinfo=None)
    fark = zaman.simdi() - utc
    assert abs(fark - timedelta(hours=3)) < timedelta(seconds=5)


def test_dilim_ortam_degiskeniyle_degisir(monkeypatch):
    monkeypatch.setenv("MIZAN_SAAT_DILIMI", "UTC")
    utc = datetime.now(timezone.utc).replace(tzinfo=None)
    assert abs(zaman.simdi() - utc) < timedelta(seconds=5)
    assert zaman.bugun() == zaman.simdi().date()


def test_gecersiz_dilim_yerel_saate_duser(monkeypatch):
    monkeypatch.setenv("MIZAN_SAAT_DILIMI", "Mars/Olympus")
    assert abs(zaman.simdi() - datetime.now()) < timedelta(seconds=5)
