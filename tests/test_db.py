"""src/db.py — SQLite kayıt katmanı testleri (geçici dosya, ağsız)."""
from __future__ import annotations

from datetime import date

from src import db
from src.schemas import IslemGirdisi


def test_ekle_getir_sil(db_dosyasi):
    i = db.islem_ekle(IslemGirdisi(tarih=date(2026, 2, 1), tur="gider", kategori="Market", tutar=99.9,
                                   aciklama="tel 0532 123 45 67"), db_dosyasi)
    df = db.islemleri_getir(db_dosyasi)
    assert len(df) == 1 and df.iloc[0]["tutar"] == 99.9 and "[TELEFON]" in df.iloc[0]["aciklama"]
    assert str(df["tarih"].dtype).startswith("datetime64")
    assert db.islem_sil(i, db_dosyasi) and db.kayit_sayisi(db_dosyasi) == 0


def test_sql_injection_metin_olarak_saklanir(db_dosyasi):
    zararli = "x'); DROP TABLE islemler; --"
    db.islem_ekle(IslemGirdisi(tarih=date(2026, 2, 1), tur="gider", kategori="Diğer", tutar=1, aciklama=zararli),
                  db_dosyasi)
    assert db.islemleri_getir(db_dosyasi).iloc[0]["aciklama"] == zararli


def test_demo_verisi_tekrarlanabilir_ve_kisisel_veri_icermez(db_dosyasi):
    a = db.demo_verisi_olustur(bitis=date(2026, 2, 20))
    b = db.demo_verisi_olustur(bitis=date(2026, 2, 20))
    assert [x.model_dump() for x in a] == [x.model_dump() for x in b]
    assert {x.tarih.strftime("%Y-%m") for x in a} == {"2025-12", "2026-01", "2026-02"}
    assert max(x.tarih for x in a) <= date(2026, 2, 20)
    assert db.demo_verisi_yukle(db_dosyasi, bitis=date(2026, 2, 20)) == len(a)
    db.tumunu_sil(db_dosyasi)
    assert db.islemleri_getir(db_dosyasi).empty
