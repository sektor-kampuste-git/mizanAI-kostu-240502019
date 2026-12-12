"""
MizanAI · src/db.py — Günlük gelir/gider kayıtları için SQLite katmanı.

Neden SQLite? Python ile birlikte gelir (ek bağımlılık yok), tek dosyadır, ücretsizdir ve testlerde
`:memory:` ya da geçici dosyayla ağsız çalışır. Dosya yolu `MIZAN_DB_PATH` ortam değişkeninden okunur.

Not (Sınırlar): Streamlit Community Cloud'un dosya sistemi kalıcı değildir; uygulama yeniden başlayınca
SQLite dosyası sıfırlanır. Kalıcı canlı ortam için aynı şema bir Postgres'e (ör. Supabase ücretsiz katmanı)
taşınabilir; bu modülün dışındaki kod `pandas.DataFrame` ile çalıştığı için değişmez.
"""
from __future__ import annotations

import calendar
import os
import random
import sqlite3
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterator

import pandas as pd

from src.schemas import DuzenliKayit, IslemGirdisi

VARSAYILAN_DB = Path(__file__).resolve().parent.parent / "data" / "mizan.db"

SEMA = """
CREATE TABLE IF NOT EXISTS islemler (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    tarih       TEXT    NOT NULL,                         -- ISO: YYYY-MM-DD
    tur         TEXT    NOT NULL CHECK (tur IN ('gelir', 'gider')),
    kategori    TEXT    NOT NULL,
    tutar       REAL    NOT NULL CHECK (tutar > 0),
    aciklama    TEXT    NOT NULL DEFAULT '',
    olusturma   TEXT    NOT NULL,
    duzenli_id  INTEGER,                                  -- hangi düzenli kayıttan üretildi (elle girilenlerde NULL)
    donem       TEXT                                      -- üretildiği ay 'YYYY-MM' (elle girilenlerde NULL)
);
CREATE INDEX IF NOT EXISTS ix_islemler_tarih ON islemler (tarih);

-- Aynı düzenli kayıt aynı ay için iki kez işlenemez: otomatik işleme bu sayede tekrar tekrar
-- çalıştırılabilir (idempotent) ve kopya satır üretmez.
CREATE UNIQUE INDEX IF NOT EXISTS ux_islemler_duzenli
    ON islemler (duzenli_id, donem) WHERE duzenli_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS duzenli_kayitlar (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ad          TEXT    NOT NULL,
    tur         TEXT    NOT NULL CHECK (tur IN ('gelir', 'gider')),
    kategori    TEXT    NOT NULL,
    tutar       REAL    NOT NULL CHECK (tutar > 0),
    ayin_gunu   INTEGER NOT NULL CHECK (ayin_gunu BETWEEN 1 AND 31),
    baslangic   TEXT    NOT NULL,                         -- 'YYYY-MM'
    bitis       TEXT,                                     -- 'YYYY-MM' ya da NULL (süresiz)
    aktif       INTEGER NOT NULL DEFAULT 1,
    olusturma   TEXT    NOT NULL
);
"""

KOLONLAR: list[str] = ["id", "tarih", "tur", "kategori", "tutar", "aciklama"]
DUZENLI_KOLONLAR: list[str] = ["id", "ad", "tur", "kategori", "tutar", "ayin_gunu", "baslangic", "bitis", "aktif"]


# Herkese açık demoda her tarayıcı oturumu kendi dosyasını kullanır (app.py ayarlar). ContextVar,
# Streamlit'in her oturumu ayrı iş parçacığında çalıştırmasıyla uyumludur: bir oturumun yolu
# diğerine sızmaz. Ayarlanmamışsa (yerel kullanım, testler) eski davranış geçerlidir.
_OTURUM_YOLU: ContextVar[Path | None] = ContextVar("mizan_oturum_db", default=None)


def oturum_yolu_ayarla(yol: Path | str | None) -> None:
    """Bu oturum/iş parçacığı için veritabanı dosyasını sabitler (None → ortam değişkeni)."""
    _OTURUM_YOLU.set(Path(yol) if yol else None)


def db_yolu() -> Path:
    """Veritabanı yolu: önce oturuma özel yol, yoksa `MIZAN_DB_PATH`, yoksa varsayılan."""
    oturum = _OTURUM_YOLU.get()
    if oturum is not None:
        return oturum
    return Path(os.getenv("MIZAN_DB_PATH", str(VARSAYILAN_DB)))


@contextmanager
def baglan(yol: Path | str | None = None) -> Iterator[sqlite3.Connection]:
    """Şeması hazır bir SQLite bağlantısı açar; blok sonunda commit edip kapatır."""
    yol = Path(yol) if yol else db_yolu()
    yol.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(yol)
    try:
        _gecis_uygula(con)
        con.executescript(SEMA)
        yield con
        con.commit()
    finally:
        con.close()


def _gecis_uygula(con: sqlite3.Connection) -> None:
    """Eski veritabanlarına yeni kolonları ekler (düzenli kayıt özelliği öncesi oluşturulmuş dosyalar için).

    `CREATE TABLE IF NOT EXISTS` mevcut tabloyu değiştirmediği için eksik kolonlar elle eklenir.
    """
    var = {s[1] for s in con.execute("PRAGMA table_info(islemler)")}
    if not var:
        return                                    # tablo henüz yok; SEMA onu zaten doğru kuracak
    for kolon, tanim in (("duzenli_id", "INTEGER"), ("donem", "TEXT")):
        if kolon not in var:
            con.execute(f"ALTER TABLE islemler ADD COLUMN {kolon} {tanim}")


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
    """Tüm kayıtları `tarih` kolonu datetime olan bir DataFrame olarak döndürür (boşsa boş DataFrame).

    `duzenli_id` kolonu, satırın elle mi girildiğini (NULL) yoksa bir düzenli kayıttan mı üretildiğini
    gösterir; analiz araçları bu kolonu kullanmaz, arayüz "kaynak" sütununda gösterir.
    """
    with baglan(yol) as con:
        df = pd.read_sql_query(
            f"SELECT {', '.join(KOLONLAR)}, duzenli_id FROM islemler ORDER BY tarih, id", con)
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


# ----------------------------------------------------------------- düzenli (tekrarlayan) kayıtlar
def _ay_listesi(baslangic: str, bitis: str) -> list[str]:
    """'2026-01' → '2026-04' arasındaki ayları (uçlar dahil) sırayla döndürür."""
    by, bm = map(int, baslangic.split("-"))
    sy, sm = map(int, bitis.split("-"))
    aylar = []
    while (by, bm) <= (sy, sm):
        aylar.append(f"{by:04d}-{bm:02d}")
        by, bm = (by, bm + 1) if bm < 12 else (by + 1, 1)
    return aylar


def _donem_tarihi(donem: str, ayin_gunu: int) -> date:
    """Ayın istenen gününü, o ayda yoksa son güne çekerek tarihe çevirir.

    Örn. her ayın 31'i → Şubat'ta 28 (artık yılda 29), Nisan'da 30. Aksi hâlde kısa aylarda kayıt hiç
    üretilmezdi.
    """
    yil, ay = map(int, donem.split("-"))
    return date(yil, ay, min(ayin_gunu, calendar.monthrange(yil, ay)[1]))


def duzenli_ekle(kayit: DuzenliKayit, yol: Path | str | None = None) -> int:
    """Düzenli kayıt şablonu ekler ve id'sini döndürür."""
    with baglan(yol) as con:
        imlec = con.execute(
            "INSERT INTO duzenli_kayitlar (ad, tur, kategori, tutar, ayin_gunu, baslangic, bitis, aktif, "
            "olusturma) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (kayit.ad, kayit.tur, kayit.kategori, kayit.tutar, kayit.ayin_gunu, kayit.baslangic, kayit.bitis,
             int(kayit.aktif), datetime.now().isoformat(timespec="seconds")),
        )
        return int(imlec.lastrowid or 0)


def duzenli_getir(yol: Path | str | None = None, yalnizca_aktif: bool = False) -> list[DuzenliKayit]:
    """Kayıtlı şablonları döndürür."""
    sorgu = f"SELECT {', '.join(DUZENLI_KOLONLAR)} FROM duzenli_kayitlar"
    if yalnizca_aktif:
        sorgu += " WHERE aktif = 1"
    with baglan(yol) as con:
        satirlar = con.execute(sorgu + " ORDER BY tur DESC, id").fetchall()
    return [DuzenliKayit(**dict(zip(DUZENLI_KOLONLAR, r))) for r in satirlar]


def duzenli_sil(duzenli_id: int, yol: Path | str | None = None, islemleri_de_sil: bool = False) -> bool:
    """Şablonu siler. Varsayılan olarak geçmişte üretilmiş işlemler korunur (o ödemeler gerçekten yapıldı).

    `islemleri_de_sil=True` ise bu şablondan üretilmiş tüm işlemler de silinir.
    """
    with baglan(yol) as con:
        if islemleri_de_sil:
            con.execute("DELETE FROM islemler WHERE duzenli_id = ?", (int(duzenli_id),))
        return con.execute("DELETE FROM duzenli_kayitlar WHERE id = ?", (int(duzenli_id),)).rowcount > 0


def duzenli_durdur(duzenli_id: int, aktif: bool, yol: Path | str | None = None) -> bool:
    """Şablonu duraklatır veya yeniden başlatır (silmeden)."""
    with baglan(yol) as con:
        return con.execute("UPDATE duzenli_kayitlar SET aktif = ? WHERE id = ?",
                           (int(aktif), int(duzenli_id))).rowcount > 0


def duzenli_kayitlari_isle(yol: Path | str | None = None, bugun: date | None = None) -> list[dict[str, Any]]:
    """Vadesi gelmiş düzenli kayıtları `islemler` tablosuna yazar ve yeni eklenenleri döndürür.

    Idempotenttir: (duzenli_id, donem) üzerindeki tekil indeks sayesinde aynı ay ikinci kez işlenmez,
    dolayısıyla uygulama her açıldığında güvenle çağrılabilir. Geçmişe dönük de çalışır — başlangıcı eski
    bir tarih olan şablon, aradaki tüm ayları tek seferde üretir.
    """
    bugun = bugun or date.today()
    bu_ay = f"{bugun.year:04d}-{bugun.month:02d}"
    eklenenler: list[dict[str, Any]] = []
    simdi = datetime.now().isoformat(timespec="seconds")

    with baglan(yol) as con:
        sablonlar = con.execute(
            f"SELECT {', '.join(DUZENLI_KOLONLAR)} FROM duzenli_kayitlar WHERE aktif = 1").fetchall()
        for satir in sablonlar:
            k = dict(zip(DUZENLI_KOLONLAR, satir))
            son_ay = min(k["bitis"], bu_ay) if k["bitis"] else bu_ay
            if son_ay < k["baslangic"]:
                continue
            for donem in _ay_listesi(k["baslangic"], son_ay):
                tarih = _donem_tarihi(donem, int(k["ayin_gunu"]))
                if tarih > bugun:
                    continue                      # ayın günü henüz gelmedi
                imlec = con.execute(
                    "INSERT OR IGNORE INTO islemler (tarih, tur, kategori, tutar, aciklama, olusturma, "
                    "duzenli_id, donem) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (tarih.isoformat(), k["tur"], k["kategori"], float(k["tutar"]), k["ad"], simdi,
                     int(k["id"]), donem),
                )
                if imlec.rowcount:
                    eklenenler.append({"ad": k["ad"], "tarih": tarih.isoformat(), "tutar": float(k["tutar"]),
                                       "tur": k["tur"], "donem": donem})
    return eklenenler


def duzenli_ilerleme(kayit: DuzenliKayit, yol: Path | str | None = None) -> tuple[int, int | None]:
    """Şablondan şu ana dek kaç kayıt üretildiğini ve toplam kaç üretileceğini döndürür (taksit takibi)."""
    with baglan(yol) as con:
        üretilen = int(con.execute("SELECT COUNT(*) FROM islemler WHERE duzenli_id = ?",
                                   (int(kayit.id or 0),)).fetchone()[0])
    return üretilen, kayit.taksit_sayisi


# ----------------------------------------------------------------- KVKK: veri sahibi hakları
def verileri_disa_aktar(yol: Path | str | None = None) -> dict[str, Any]:
    """Saklanan tüm verinin makine okunur kopyasını döndürür (KVKK md. 11/b-d: bilgi talep etme ve taşıma).

    Arayüzde JSON olarak indirilir. Uygulama kişi bazlı hesap tutmadığı için dosyadaki her şey döner;
    açıklamalar zaten yazılırken maskelendiği için çıktıda da maskelidir.
    """
    with baglan(yol) as con:
        islemler = [dict(zip(KOLONLAR + ["duzenli_id", "donem"], r)) for r in con.execute(
            f"SELECT {', '.join(KOLONLAR)}, duzenli_id, donem FROM islemler ORDER BY tarih, id")]
        duzenli = [dict(zip(DUZENLI_KOLONLAR, r)) for r in con.execute(
            f"SELECT {', '.join(DUZENLI_KOLONLAR)} FROM duzenli_kayitlar ORDER BY id")]
    return {
        "disa_aktarma_tarihi": datetime.now().isoformat(timespec="seconds"),
        "aciklama": "MizanAI'da saklanan tüm verileriniz. Serbest metin alanları KVKK gereği kayıt anında "
                    "maskelenmiştir.",
        "islem_sayisi": len(islemler), "duzenli_kayit_sayisi": len(duzenli),
        "islemler": islemler, "duzenli_kayitlar": duzenli,
    }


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
