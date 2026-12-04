"""src/charts.py — grafiklerin araç sonuçlarından deterministik üretildiğini doğrular (ağsız)."""
from __future__ import annotations

from src import tools
from src.charts import grafikleri_olustur


def test_karsilastirma_grafigi_arac_sayilarini_kullanir(kucuk_df, bugun):
    s = tools.get_month_comparison(kucuk_df, bugun=bugun)
    toplam, kategori = grafikleri_olustur(s)
    assert list(toplam.data[0].x) == [1600.0, 1300.0, 3700.0]          # tam ay · aynı dönem · bu ay
    assert "2.400 ₺ fazla" in toplam.layout.title.text
    assert {tr.name for tr in kategori.data} == {"Ocak 2026 (ilk 20 gün)", "Şubat 2026 (ilk 20 gün)"}


def test_bitmemis_ayda_kategori_grafigi_ayni_donemi_cizer(kucuk_df, bugun):
    """Grafikteki gri çubuk geçen ayın TAMAMI değil, aynı gün aralığı olmalı (Market: 600 değil 300)."""
    s = tools.get_month_comparison(kucuk_df, bugun=bugun)
    kategori = grafikleri_olustur(s)[1]
    gecen = next(tr for tr in kategori.data if "Ocak" in tr.name)
    market = dict(zip(kategori.data[0].y, gecen.x))["Market"]
    assert market == 300.0
    assert "ilk 20 gün" in kategori.layout.title.text


def test_tamamlanmis_ayda_kategori_grafigi_tam_aylari_cizer(kucuk_df, bugun):
    """Ay bitmişse etiketlerde gün kısıtı olmaz, tam ay toplamları çizilir."""
    s = tools.get_month_comparison(kucuk_df, "2026-01", bugun=bugun)
    kategori = grafikleri_olustur(s)[1]
    assert {tr.name for tr in kategori.data} == {"Aralık 2025", "Ocak 2026"}
    assert "ilk" not in kategori.layout.title.text


def test_her_arac_turu_icin_grafik_ve_hata_durumu(kucuk_df, bugun):
    for fn in (tools.get_spending_breakdown, tools.get_cashflow_summary, tools.get_top_anomalies):
        assert len(grafikleri_olustur(fn(kucuk_df, "bu_ay", bugun=bugun))) == 1
    assert grafikleri_olustur({"hata": "x"}) == [] and grafikleri_olustur(None) == []


def test_negatif_tasarruf_orani_isaretini_korur():
    """Regresyon: gelirden fazla harcanan ayda oran pozitif gibi görünüyordu (abs() işareti yutuyordu)."""
    from src.agent import deterministik_ozet, yuzde_isaretli
    assert yuzde_isaretli(-190.4) == "-%190,4"
    metin = deterministik_ozet("get_cashflow_summary", {
        "ay_etiketi": "Aralık 2026", "gelir_tl": 10033.0, "gider_tl": 29150.0, "net_tl": -19117.0,
        "tasarruf_orani_yuzde": -190.5})
    assert "-%190,5" in metin and "gelirinizden fazla harcadığınız" in metin


def test_dagilim_grafiginde_etiketler_tasmaz(kucuk_df, bugun):
    """En uzun çubuğun ucundaki '15.000 ₺ · %52' etiketi grafik alanının dışına çıkmamalı."""
    from src import tools
    from src.charts import dagilim_grafigi
    s = tools.get_spending_breakdown(kucuk_df, "bu_ay", bugun=bugun)
    fig = dagilim_grafigi(s)
    en_buyuk = max(k["toplam_tl"] for k in s["kategoriler"])
    assert fig.layout.xaxis.range[1] > en_buyuk * 1.2


def test_nakit_akisi_ekseni_turkce(kucuk_df, bugun):
    """Plotly varsayılanı 'Dec 1' basıyordu; eksen Türkçe olmalı."""
    from src import tools
    from src.charts import nakit_akisi_grafigi
    fig = nakit_akisi_grafigi(tools.get_cashflow_summary(kucuk_df, "bu_ay", bugun=bugun))
    assert list(fig.data[0].x)[0].endswith("Şub")


def test_tema_renkleri_currentcolor_uzerinden_turer():
    """Regresyon: tema iki ayrı yerden (CSS medya sorgusu / Streamlit ayarı) seçilince ayrışıyor ve
    koyu kart üzerinde koyu yazı kalıyordu.

    Artık yüzey, kenarlık ve soluk metin renkleri o anki yazı renginden türetiliyor; ana metin rengi
    hiç verilmiyor, miras alınıyor. Böylece hangi tema çizilirse çizilsin bileşenler uyuyor.
    """
    from src import arayuz
    css = arayuz.CSS
    assert "prefers-color-scheme" not in css          # OS tercihine bakan kural kalmamalı
    for degisken in ("--mz-yuzey:", "--mz-kenar:", "--mz-soluk:"):
        satir = css[css.index(degisken):css.index(degisken) + 90]
        assert "currentColor" in satir, f"{degisken} mutlak renk kullanıyor"
    # Kart değerine sabit bir renk verilmemeli; Streamlit'in metin rengini miras almalı
    kart = css[css.index(".mz-kart-deger"):css.index(".mz-kart-alt")]
    assert "color:" not in kart
