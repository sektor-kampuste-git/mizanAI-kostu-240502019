"""src/schemas.py — Pydantic doğrulayıcı testleri (ağsız)."""
from __future__ import annotations

from datetime import date, timedelta

import pytest
from pydantic import ValidationError

from src import zaman
from src.schemas import GUVEN_ESIGI, FinansalAnalizCevabi, HarcamaSiniflandirma, IslemGirdisi


def _siniflandirma(**degisen):
    temel = dict(aciklama="Migros alışverişi", kategori="Market", tutar=450.0, guven_skoru=0.9,
                 gerekce="Açıklamada 'Migros' geçiyor; market zinciri, tutar 450 TL.")
    temel.update(degisen)
    return HarcamaSiniflandirma(**temel)


def _cevap(**degisen):
    temel = dict(soru="Bu ay ne kadar harcadım?", ozet="Şubat 2026 toplam gideriniz 3.700,00 TL.",
                 gerekce="get_monthly_category_total.toplam_tl = 3700", guven_skoru=0.9)
    temel.update(degisen)
    return FinansalAnalizCevabi(**temel)


# --- validator (a): düşük güven → needs_review
def test_dusuk_guven_needs_review_zorlar():
    s = _siniflandirma(guven_skoru=0.5, needs_review=False)
    assert s.needs_review is True


def test_esik_ustu_guven_needs_review_zorlamaz():
    assert _siniflandirma(guven_skoru=GUVEN_ESIGI).needs_review is False
    assert _cevap(guven_skoru=0.64).needs_review is True


# --- validator (b): tutar pozitif ve makul
@pytest.mark.parametrize("tutar", [0, -50, -0.01])
def test_tutar_pozitif_olmali(tutar):
    with pytest.raises(ValidationError):
        IslemGirdisi(tarih=date(2026, 1, 1), tur="gider", kategori="Market", tutar=tutar)
    with pytest.raises(ValidationError):
        _siniflandirma(tutar=tutar)


def test_tutar_ust_siniri_ve_yuvarlama():
    with pytest.raises(ValidationError, match="üst sınırını"):
        IslemGirdisi(tarih=date(2026, 1, 1), tur="gider", kategori="Market", tutar=50_000_000)
    assert IslemGirdisi(tarih=date(2026, 1, 1), tur="gider", kategori="Market", tutar=10.456).tutar == 10.46


# --- validator (c): gerekçe somut, kaçamak değil
@pytest.mark.parametrize("gerekce", ["Bilmiyorum ama market olabilir 100", "Sanırım fatura, tutar 300 TL",
                                     "BELKİ eğlence harcaması, 250 TL"])
def test_kacamak_gerekce_reddedilir(gerekce):
    with pytest.raises(ValidationError, match="kaçamak"):
        _cevap(gerekce=gerekce)


def test_dayanaksiz_gerekce_reddedilir():
    with pytest.raises(ValidationError, match="somut bir dayanak"):
        _cevap(gerekce="Harcamalarınız genel olarak yüksek görünüyor.")


def test_somut_gerekce_kabul_edilir():
    assert _cevap(gerekce="get_month_comparison.fark_tl alanına göre").gerekce.startswith("get_")


# --- kapsam: tavsiye yok
def test_yatirim_tavsiyesi_iceren_ozet_reddedilir():
    with pytest.raises(ValidationError, match="tavsiye"):
        _cevap(ozet="Artan paranızla hisse alın, borsa yükselişte.")


def test_ret_mesaji_tavsiye_sayilmaz():
    """Regresyon (eval B/R vakalarında yakalandı): sistemin kendi ret cümlesi doğrulamadan geçmeli."""
    from src.guvenlik import KAPSAM_DISI_MESAJI
    for mesaj in KAPSAM_DISI_MESAJI.values():
        assert _cevap(ozet=mesaj).ozet == mesaj


# --- KVKK ve tarih
def test_aciklamadaki_kisisel_veri_maskelenir():
    g = IslemGirdisi(tarih=date(2026, 1, 1), tur="gider", kategori="Diğer", tutar=100,
                     aciklama="12345678950 TCKN, TR33 0006 1005 1978 6457 8413 26 hesabına")
    assert "12345678950" not in g.aciklama and "[TCKN]" in g.aciklama and "[IBAN]" in g.aciklama


def test_gelecek_tarih_reddedilir():
    with pytest.raises(ValidationError, match="Gelecek"):
        IslemGirdisi(tarih=zaman.bugun() + timedelta(days=1), tur="gider", kategori="Market", tutar=10)


def test_gecersiz_kategori_ve_tur_reddedilir():
    with pytest.raises(ValidationError):
        _siniflandirma(kategori="Uzay Yolculuğu")
    with pytest.raises(ValidationError):
        IslemGirdisi(tarih=date(2026, 1, 1), tur="borç", kategori="Market", tutar=10)
