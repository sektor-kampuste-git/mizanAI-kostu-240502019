"""Ortak test fikstürleri — hepsi ağsız, API anahtarı gerektirmez."""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import pytest

BUGUN = date(2026, 2, 20)
"""Testlerde sabit 'bugün': Şubat 2026 henüz bitmemiş ay, Ocak 2026 önceki ay."""


@pytest.fixture
def bugun() -> date:
    return BUGUN


@pytest.fixture
def kucuk_df() -> pd.DataFrame:
    """Elle hesaplanabilir küçük veri seti.

    Ocak 2026 gider: Market 100+200+300 (=600), Kira 1000 → 1600
    Şubat 2026 gider (20. güne kadar): Market 150+250+2000 (=2400), Kira 1000, Fatura 300 → 3700
    Şubat geliri: Maaş 5000
    Ocak'ın ilk 20 günü gideri: Market 100+200 + Kira 1000 = 1300 (Market 300 ayın 25'inde)
    """
    satirlar = [
        ("2026-01-01", "gider", "Kira", 1000.0, "Kira"),
        ("2026-01-05", "gider", "Market", 100.0, "Market"),
        ("2026-01-12", "gider", "Market", 200.0, "Market"),
        ("2026-01-25", "gider", "Market", 300.0, "Market"),
        ("2026-01-05", "gelir", "Maaş", 5000.0, "Maaş"),
        ("2026-02-01", "gider", "Kira", 1000.0, "Kira"),
        ("2026-02-03", "gider", "Market", 150.0, "Market"),
        ("2026-02-08", "gider", "Market", 250.0, "Market"),
        ("2026-02-10", "gider", "Fatura", 300.0, "Elektrik"),
        ("2026-02-15", "gider", "Market", 2000.0, "Toplu alışveriş"),
        ("2026-02-05", "gelir", "Maaş", 5000.0, "Maaş"),
    ]
    df = pd.DataFrame(satirlar, columns=["tarih", "tur", "kategori", "tutar", "aciklama"])
    df.insert(0, "id", range(1, len(df) + 1))
    df["tarih"] = pd.to_datetime(df["tarih"])
    return df


@pytest.fixture
def db_dosyasi(tmp_path: Path) -> Path:
    return tmp_path / "test.db"
