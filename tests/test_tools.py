"""src/tools.py — deterministik araç testleri (ağsız). Beklenen değerler conftest'teki elle hesaplanmış veriden."""
from __future__ import annotations


import pandas as pd
import pytest

from src import tools


def test_ay_karsilastirma_tam_degerler(kucuk_df, bugun):
    s = tools.get_month_comparison(kucuk_df, "bu_ay", bugun=bugun)
    assert (s["ay"], s["onceki_ay"]) == ("2026-02", "2026-01")
    assert s["bu_ay_toplam_tl"] == 3700.0 and s["onceki_ay_toplam_tl"] == 1600.0
    assert s["fark_tl"] == 2100.0 and s["fark_yuzde"] == 131.2 and s["yon"] == "artış"
    assert s["en_cok_artan_kategori"] == "Market"
    assert s["kategori_farklari"][0] == {"kategori": "Market", "bu_ay_tl": 2400.0, "onceki_ay_tl": 600.0,
                                         "fark_tl": 1800.0, "fark_yuzde": 300.0}


def test_bitmemis_ay_ayni_donem_karsilastirmasi(kucuk_df, bugun):
    s = tools.get_month_comparison(kucuk_df, "bu_ay", bugun=bugun)
    d = s["ayni_donem"]
    assert s["ay_tamamlandi"] is False
    assert {k: d[k] for k in ("gun_sayisi", "bu_ay_tl", "onceki_ay_ayni_donem_tl", "fark_tl", "fark_mutlak_tl",
                              "fark_yuzde")} == {
        "gun_sayisi": 20, "bu_ay_tl": 3700.0, "onceki_ay_ayni_donem_tl": 1300.0,
        "fark_tl": 2400.0, "fark_mutlak_tl": 2400.0, "fark_yuzde": 184.6}
    gecmis = tools.get_month_comparison(kucuk_df, "2026-01", bugun=bugun)
    assert gecmis["ay_tamamlandi"] is True and "ayni_donem" not in gecmis


def test_bitmemis_ayda_kategori_farklari_da_ayni_donemle_hesaplanir(kucuk_df, bugun):
    """Yarım ayı geçen ayın tamamıyla kıyaslamak kategori bazında yanıltıcıdır.

    Ocak Market: 5'inde 100, 12'sinde 200, 25'inde 300 → tam ay 600, ilk 20 gün 300.
    Şubat Market (20. güne kadar): 150 + 250 + 2000 = 2400.
    Tam ay karşılaştırmasında fark 1.800; aynı dönemde 2.100 olmalı.
    """
    s = tools.get_month_comparison(kucuk_df, "bu_ay", bugun=bugun)
    tam = next(r for r in s["kategori_farklari"] if r["kategori"] == "Market")
    ayni = next(r for r in s["ayni_donem"]["kategori_farklari"] if r["kategori"] == "Market")
    assert (tam["onceki_ay_tl"], tam["fark_tl"]) == (600.0, 1800.0)
    assert (ayni["onceki_ay_tl"], ayni["fark_tl"]) == (300.0, 2100.0)
    assert s["ayni_donem"]["en_cok_artan_kategori"] == "Market"
    # Ay tamamlanmışsa aynı dönem bölümü hiç üretilmez
    assert "ayni_donem" not in tools.get_month_comparison(kucuk_df, "2026-01", bugun=bugun)


def test_onceki_ay_bos_ise_yuzde_tanimsiz(kucuk_df, bugun):
    s = tools.get_month_comparison(kucuk_df, "2026-01", bugun=bugun)
    assert s["onceki_ay_toplam_tl"] == 0.0 and s["fark_yuzde"] is None and "uyari" in s


@pytest.mark.parametrize("ifade,beklenen", [
    ("bu_ay", "2026-02"), ("geçen ay", "2026-01"), ("GEÇEN_AY", "2026-01"), ("2025-12", "2025-12"),
    ("ocak", "2026-01"), ("Aralık", "2025-12"), ("şubat 2025", "2025-02"), (None, "2026-02"),
])
def test_ay_coz(ifade, beklenen, bugun):
    assert tools.ay_coz(ifade, bugun) == beklenen
    assert tools.onceki_ay("2026-01") == "2025-12"


def test_gecersiz_ay_hata_dict_doner(kucuk_df, bugun):
    assert "hata" in tools.get_monthly_category_total(kucuk_df, "2026-13", bugun=bugun)
    assert "hata" in tools.get_spending_breakdown(kucuk_df, "yarın", bugun=bugun)


def test_kategori_toplami_ve_bilinmeyen_kategori(kucuk_df, bugun):
    s = tools.get_monthly_category_total(kucuk_df, "bu_ay", "market", bugun=bugun)
    assert s["toplam_tl"] == 2400.0 and s["islem_sayisi"] == 3
    yok = tools.get_monthly_category_total(kucuk_df, "bu_ay", "Kripto", bugun=bugun)
    assert yok["toplam_tl"] == 0.0 and "Market" in yok["mevcut_kategoriler"]


def test_dagilim_paylari(kucuk_df, bugun):
    s = tools.get_spending_breakdown(kucuk_df, "bu_ay", bugun=bugun)
    assert s["toplam_tl"] == 3700.0
    assert [k["kategori"] for k in s["kategoriler"]] == ["Market", "Kira", "Fatura"]
    assert s["kategoriler"][0]["pay_yuzde"] == 64.9


def test_anomali_esigi(kucuk_df, bugun):
    s = tools.get_top_anomalies(kucuk_df, "bu_ay", bugun=bugun)
    # Market: [100,200,300,150,250,2000] medyan 225, MAD 75 → eşik 225 + 3×1.4826×75 = 558.585
    assert s["anomali_sayisi"] == 1
    a = s["anomaliler"][0]
    assert (a["kategori"], a["tutar_tl"], a["esik_tl"]) == ("Market", 2000.0, 558.59)
    assert "Kira" not in s["kategori_esikleri_tl"]  # 2 işlem < en az 4


def test_nakit_akisi(kucuk_df, bugun):
    s = tools.get_cashflow_summary(kucuk_df, "bu_ay", bugun=bugun)
    assert (s["gelir_tl"], s["gider_tl"], s["net_tl"]) == (5000.0, 3700.0, 1300.0)
    assert s["tasarruf_orani_yuzde"] == 26.0 and s["gunluk"][-1]["kumulatif_net_tl"] == 1300.0


def test_bos_veri_cokmez(bugun):
    bos = pd.DataFrame(columns=["id", "tarih", "tur", "kategori", "tutar", "aciklama"])
    bos["tarih"] = pd.to_datetime(bos["tarih"])
    assert tools.get_month_comparison(bos, bugun=bugun)["fark_tl"] == 0.0
    assert tools.get_top_anomalies(bos, bugun=bugun)["anomali_sayisi"] == 0


def test_arac_calistir_bilinmeyen_arac_ve_fazla_arguman(kucuk_df, bugun):
    assert "hata" in tools.arac_calistir("sil_her_seyi", {}, kucuk_df, bugun)
    s = tools.arac_calistir("get_spending_breakdown", {"ay": "bu_ay", "kotu": "x", "df": None}, kucuk_df, bugun)
    assert s["toplam_tl"] == 3700.0


def test_sayi_dogrulama_uydurmayi_yakalar_yuvarlamaya_izin_verir(kucuk_df, bugun):
    s = tools.get_month_comparison(kucuk_df, bugun=bugun)
    assert tools.sayilari_dogrula("Bu ay 3.700,00 TL harcadınız, %131 artış, fark 2.100 TL.", [s]) == []
    assert tools.sayilari_dogrula("Bu ay 4.250 TL harcadınız.", [s]) == [4250.0]


@pytest.mark.parametrize("metin", [
    "ilk 4 gününde geçen ayın aynı dönemine göre 14,167.95 TL (%54.8) daha fazla",   # İngilizce biçim
    "ilk 4 gününde geçen ayın aynı dönemine göre 14.167,95 TL (%54,8) daha fazla",   # Türkçe biçim
    "fark 14167.95 TL, oran %54.8",                                                   # ayraçsız
])
def test_sayi_dogrulama_her_iki_biçimi_kabul_eder(metin):
    """Regresyon: model İngilizce sayı biçimi yazınca doğru cevaplar 'uydurma' diye işaretleniyordu.

    '14,167.95' eskiden 14.167 ve 95 diye iki ayrı sayıya bölünüyor, araç sonucunda bulunamıyor ve
    needs_review=True tetikliyordu.
    """
    arac = [{"fark_tl": 14167.95, "fark_yuzde": 54.8}]
    assert tools.sayilari_dogrula(metin, arac) == []


def test_tarihler_sayi_sanilmaz():
    """'01.12.2026' tarihi 1,12 diye okunup uydurma sayı sayılmamalı."""
    assert tools.sayilari_dogrula("01.12.2026 tarihli 4.850,00 TL harcama", [{"tutar_tl": 4850.0}]) == []


def test_uydurma_sayi_hala_yakalanir():
    """Biçim esnekliği, gerçek halüsinasyonu gizlememeli."""
    assert tools.sayilari_dogrula("bu ay 98.765,43 TL harcadınız", [{"toplam_tl": 4850.0}]) == [98765.43]
