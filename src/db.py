"""
MizanAI · src/db.py — Günlük gelir/gider kayıtları için SQLite katmanı.

Neden SQLite? Python ile birlikte gelir (ek bağımlılık yok), tek dosyadır, ücretsizdir ve testlerde
`:memory:` ya da geçici dosyayla ağsız çalışır. Dosya yolu `MIZAN_DB_PATH` ortam değişkeninden okunur.

Not (Sınırlar): Streamlit Community Cloud'un dosya sistemi kalıcı değildir; uygulama yeniden başlayınca
SQLite dosyası sıfırlanır. Kalıcı canlı ortam için aynı şema bir Postgres'e (ör. Supabase ücretsiz katmanı)
taşınabilir; bu modülün dışındaki kod `pandas.DataFrame` ile çalıştığı için değişmez.
"""
from __future__ import annotations

import os
import random
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Iterator

import pandas as pd

from src.schemas import IslemGirdisi

VARSAYILAN_DB = Path(__file__).resolve().parent.parent / "data" / "mizan.db"

SEMA = """
CREATE TABLE IF NOT EXISTS islemler (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    tarih       TEXT    NOT NULL,                         -- ISO: YYYY-MM-DD
    tur         TEXT    NOT NULL CHECK (tur IN ('gelir', 'gider')),
    kategori    TEXT    NOT NULL,
    tutar       REAL    NOT NULL CHECK (tutar > 0),
    aciklama    TEXT    NOT NULL DEFAULT '',
    olusturma   TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_islemler_tarih ON islemler (tarih);
"""

KOLONLAR: list[str] = ["id", "tarih", "tur", "kategori", "tutar", "aciklama"]


def db_yolu() -> Path:
    """Veritabanı dosyasının yolunu ortam değişkeninden (yoksa varsayılandan) döndürür."""
    return Path(os.getenv("MIZAN_DB_PATH", str(VARSAYILAN_DB)))


@contextmanager
def baglan(yol: Path | str | None = None) -> Iterator[sqlite3.Connection]:
    """Şeması hazır bir SQLite bağlantısı açar; blok sonunda commit edip kapatır."""
    yol = Path(yol) if yol else db_yolu()
    yol.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(yol)
    try:
        con.executescript(SEMA)
        yield con
        con.commit()
    finally:
        con.close()


def islem_ekle(girdi: IslemGirdisi, yol: Path | str | None = None) -> int:
    """Doğrulanmış bir kaydı ekler ve yeni satırın id'sini döndürür. Parametreli sorgu → SQL injection yok."""
    with baglan(yol) as con:
        imlec = con.execute(
            "INSERT INTO islemler (tarih, tur, kategori, tutar, aciklama, olusturma) VALUES (?, ?, ?, ?, ?, ?)",
            (girdi.tarih.isoformat(), girdi.tur, girdi.kategori, girdi.tutar, girdi.aciklama,
             datetime.now().isoformat(timespec="seconds")),
        )
        return int(imlec.lastrowid or 0)


def islem_sil(islem_id: int, yol: Path | str | None = None) -> bool:
    """Verilen id'li kaydı siler; silindiyse True döndürür."""
    with baglan(yol) as con:
        return con.execute("DELETE FROM islemler WHERE id = ?", (int(islem_id),)).rowcount > 0


def islemleri_getir(yol: Path | str | None = None) -> pd.DataFrame:
    """Tüm kayıtları `tarih` kolonu datetime olan bir DataFrame olarak döndürür (boşsa boş DataFrame)."""
    with baglan(yol) as con:
        df = pd.read_sql_query(f"SELECT {', '.join(KOLONLAR)} FROM islemler ORDER BY tarih, id", con)
    df["tarih"] = pd.to_datetime(df["tarih"])
    df["tutar"] = df["tutar"].astype(float)
    return df


def kayit_sayisi(yol: Path | str | None = None) -> int:
    """Tablodaki kayıt sayısı."""
    with baglan(yol) as con:
        return int(con.execute("SELECT COUNT(*) FROM islemler").fetchone()[0])


def tumunu_sil(yol: Path | str | None = None) -> None:
    """Tüm kayıtları siler (arayüzdeki 'verileri sıfırla' düğmesi)."""
    with baglan(yol) as con:
        con.execute("DELETE FROM islemler")


# ----------------------------------------------------------------- sentetik demo verisi
_DEMO_GIDER: list[tuple[str, float, float, int, str]] = [
    # kategori, ortalama, sapma, ayda kaç kez, açıklama
    ("Market", 650.0, 180.0, 8, "Haftalık market"),
    ("Yeme-İçme", 320.0, 90.0, 6, "Dışarıda yemek"),
    ("Ulaşım", 180.0, 40.0, 6, "Akaryakıt / toplu taşıma"),
    ("Fatura", 950.0, 120.0, 3, "Elektrik / su / internet"),
    ("Eğlence", 400.0, 120.0, 2, "Sinema / konser"),
    ("Giyim", 900.0, 250.0, 1, "Giyim alışverişi"),
    ("Tedarik", 4200.0, 600.0, 2, "Hammadde alımı"),
]


def demo_verisi_olustur(bitis: date | None = None, ay_sayisi: int = 3, tohum: int = 42) -> list[IslemGirdisi]:
    """`bitis` tarihinde biten `ay_sayisi` aylık, tekrarlanabilir (seed'li) sentetik kayıt listesi üretir.

    Son ayda bilerek bir anomali (çok yüksek market harcaması) ve kira dışında daha yüksek harcama bulunur;
    böylece demo'da "bu ay geçen aydan fazla mı harcadım?" ve anomali soruları anlamlı sonuç verir.
    Kişisel veri içermez (KVKK).
    """
    rnd = random.Random(tohum)
    bitis = bitis or date.today()
    kayitlar: list[IslemGirdisi] = []
    yil, ay = bitis.year, bitis.month
    aylar: list[tuple[int, int]] = []
    for _ in range(ay_sayisi):
        aylar.append((yil, ay))
        yil, ay = (yil, ay - 1) if ay > 1 else (yil - 1, 12)
    aylar.reverse()

    for sira, (y, a) in enumerate(aylar):
        ay_gun = (date(y + (a == 12), a % 12 + 1, 1) - timedelta(days=1)).day
        son_gun = bitis.day if (y, a) == (bitis.year, bitis.month) else ay_gun
        oran = son_gun / ay_gun                 # yarım ayda işlem sayısı da orantılı olsun
        carpan = 1.0 + 0.08 * sira          # aydan aya hafif artış
        kayitlar.append(IslemGirdisi(tarih=date(y, a, 1), tur="gider", kategori="Kira", tutar=15000.0,
                                     aciklama="Aylık kira"))
        if son_gun >= 5:
            kayitlar.append(IslemGirdisi(tarih=date(y, a, min(5, son_gun)), tur="gelir", kategori="Maaş",
                                         tutar=45000.0, aciklama="Maaş"))
        for kategori, ort, sapma, adet, aciklama in _DEMO_GIDER:
            for _ in range(max(1, round(adet * oran))):
                gun = rnd.randint(1, son_gun)
                tutar = max(25.0, rnd.gauss(ort * carpan, sapma))
                kayitlar.append(IslemGirdisi(tarih=date(y, a, gun), tur="gider", kategori=kategori,
                                             tutar=round(tutar, 2), aciklama=aciklama))
        for _ in range(max(1, round(2 * oran))):
            kayitlar.append(IslemGirdisi(tarih=date(y, a, rnd.randint(1, son_gun)), tur="gelir", kategori="Satış",
                                         tutar=round(rnd.gauss(9000, 1500), 2), aciklama="Ürün satışı"))
    # Son ayda bilinçli anomali
    kayitlar.append(IslemGirdisi(tarih=date(bitis.year, bitis.month, max(1, bitis.day - 1)), tur="gider",
                                 kategori="Market", tutar=4850.0, aciklama="Toplu market alışverişi"))
    return kayitlar


def demo_verisi_yukle(yol: Path | str | None = None, bitis: date | None = None) -> int:
    """Demo kayıtlarını veritabanına ekler ve eklenen kayıt sayısını döndürür."""
    kayitlar = demo_verisi_olustur(bitis=bitis)
    with baglan(yol) as con:
        simdi = datetime.now().isoformat(timespec="seconds")
        con.executemany(
            "INSERT INTO islemler (tarih, tur, kategori, tutar, aciklama, olusturma) VALUES (?, ?, ?, ?, ?, ?)",
            [(k.tarih.isoformat(), k.tur, k.kategori, k.tutar, k.aciklama, simdi) for k in kayitlar],
        )
    return len(kayitlar)
