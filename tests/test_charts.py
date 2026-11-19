"""src/charts.py — grafiklerin araç sonuçlarından deterministik üretildiğini doğrular (ağsız)."""
from __future__ import annotations

from src import tools
from src.charts import grafikleri_olustur


def test_karsilastirma_grafigi_arac_sayilarini_kullanir(kucuk_df, bugun):
    s = tools.get_month_comparison(kucuk_df, bugun=bugun)
    toplam, kategori = grafikleri_olustur(s)
    assert list(toplam.data[0].x) == [1600.0, 1300.0, 3700.0]          # tam ay · aynı dönem · bu ay
    assert "2.400 ₺ fazla" in toplam.layout.title.text
    assert {tr.name for tr in kategori.data} == {"Ocak 2026", "Şubat 2026"}


def test_her_arac_turu_icin_grafik_ve_hata_durumu(kucuk_df, bugun):
    for fn in (tools.get_spending_breakdown, tools.get_cashflow_summary, tools.get_top_anomalies):
        assert len(grafikleri_olustur(fn(kucuk_df, "bu_ay", bugun=bugun))) == 1
    assert grafikleri_olustur({"hata": "x"}) == [] and grafikleri_olustur(None) == []
