"""src/db.py · düzenli (tekrarlayan) kayıtlar — otomatik işleme testleri (geçici dosya, ağsız)."""
from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from src import db
from src.schemas import DuzenliKayit


def _maas(**d) -> DuzenliKayit:
    temel = dict(ad="Maaş", tur="gelir", kategori="Maaş", tutar=45000.0, ayin_gunu=5, baslangic="2026-01")
    temel.update(d)
    return DuzenliKayit(**temel)


def _taksit(**d) -> DuzenliKayit:
    temel = dict(ad="Araba kredisi taksiti", tur="gider", kategori="Diğer", tutar=4500.0, ayin_gunu=31,
                 baslangic="2026-01", bitis="2026-06")
    temel.update(d)
    return DuzenliKayit(**temel)


# ----------------------------------------------------------------- şema
def test_taksit_sayisi_hesaplanir():
    assert _taksit().taksit_sayisi == 6                       # Ocak–Haziran dahil
    assert _taksit(baslangic="2025-11", bitis="2026-02").taksit_sayisi == 4   # yıl atlayarak
    assert _maas().taksit_sayisi is None                      # süresiz


@pytest.mark.parametrize("alan,deger", [("baslangic", "2026-13"), ("baslangic", "Ocak 2026"),
                                        ("bitis", "26-01"), ("ayin_gunu", 0), ("ayin_gunu", 32),
                                        ("tutar", 0), ("tutar", -100)])
def test_gecersiz_alanlar_reddedilir(alan, deger):
    with pytest.raises(ValidationError):
        _maas(**{alan: deger})


def test_bitis_baslangictan_once_olamaz():
    with pytest.raises(ValidationError, match="önce olamaz"):
        _taksit(baslangic="2026-06", bitis="2026-01")


def test_sablon_adindaki_kisisel_veri_maskelenir():
    """KVKK: 'maaş IBAN TR...' gibi bir şablon adı veritabanına maskelenmiş girer."""
    k = _maas(ad="Maaş TR330006100519786457841326")
    assert "[IBAN]" in k.ad and "TR33" not in k.ad


# ----------------------------------------------------------------- otomatik işleme
def test_gecmise_donuk_aylar_tek_seferde_uretilir(db_dosyasi):
    db.duzenli_ekle(_maas(), db_dosyasi)
    eklenen = db.duzenli_kayitlari_isle(db_dosyasi, bugun=date(2026, 4, 10))
    assert [e["tarih"] for e in eklenen] == ["2026-01-05", "2026-02-05", "2026-03-05", "2026-04-05"]
    assert all(e["tur"] == "gelir" for e in eklenen)


def test_ayin_31i_kisa_aylarda_son_gune_cekilir(db_dosyasi):
    """Her ayın 31'i ödenen taksit, Şubat'ta 28'ine düşmeli — yoksa o ay hiç işlenmezdi."""
    db.duzenli_ekle(_taksit(), db_dosyasi)
    eklenen = db.duzenli_kayitlari_isle(db_dosyasi, bugun=date(2026, 3, 31))
    assert [e["tarih"] for e in eklenen] == ["2026-01-31", "2026-02-28", "2026-03-31"]


def test_vadesi_gelmemis_ay_islenmez(db_dosyasi):
    db.duzenli_ekle(_maas(ayin_gunu=25), db_dosyasi)
    eklenen = db.duzenli_kayitlari_isle(db_dosyasi, bugun=date(2026, 2, 10))
    assert [e["tarih"] for e in eklenen] == ["2026-01-25"]     # Şubat'ın 25'i henüz gelmedi


def test_islem_tekrar_calistirilinca_kopya_uretmez(db_dosyasi):
    """Uygulama her açılışta işleme çağırır; aynı ay ikinci kez yazılmamalı."""
    db.duzenli_ekle(_maas(), db_dosyasi)
    ilk = db.duzenli_kayitlari_isle(db_dosyasi, bugun=date(2026, 3, 10))
    assert len(ilk) == 3
    assert db.duzenli_kayitlari_isle(db_dosyasi, bugun=date(2026, 3, 10)) == []
    assert db.kayit_sayisi(db_dosyasi) == 3


def test_bitis_ayindan_sonra_kayit_uretilmez(db_dosyasi):
    """Taksit bittikten sonra uygulama gidere yazmaya devam etmemeli."""
    db.duzenli_ekle(_taksit(ayin_gunu=15), db_dosyasi)
    eklenen = db.duzenli_kayitlari_isle(db_dosyasi, bugun=date(2026, 12, 31))
    assert len(eklenen) == 6 and eklenen[-1]["tarih"] == "2026-06-15"


def test_duraklatilmis_sablon_islenmez(db_dosyasi):
    i = db.duzenli_ekle(_maas(), db_dosyasi)
    assert db.duzenli_durdur(i, False, db_dosyasi)
    assert db.duzenli_kayitlari_isle(db_dosyasi, bugun=date(2026, 4, 10)) == []
    db.duzenli_durdur(i, True, db_dosyasi)
    assert len(db.duzenli_kayitlari_isle(db_dosyasi, bugun=date(2026, 4, 10))) == 4


def test_uretilen_islemler_analiz_araclarina_dahil(db_dosyasi):
    """Otomatik üretilen kayıtlar normal işlem tablosuna gider; araçlar onları da görür."""
    from src import tools
    db.duzenli_ekle(_maas(), db_dosyasi)
    db.duzenli_ekle(_taksit(ayin_gunu=15), db_dosyasi)
    db.duzenli_kayitlari_isle(db_dosyasi, bugun=date(2026, 3, 20))
    df = db.islemleri_getir(db_dosyasi)
    nakit = tools.get_cashflow_summary(df, "2026-03", bugun=date(2026, 3, 20))
    assert (nakit["gelir_tl"], nakit["gider_tl"], nakit["net_tl"]) == (45000.0, 4500.0, 40500.0)


# ----------------------------------------------------------------- yönetim
def test_silince_gecmis_islemler_korunur(db_dosyasi):
    """Şablon silinse de geçmişte yapılmış ödemeler kayıtta kalmalı (gerçekten olmuş işlemler)."""
    i = db.duzenli_ekle(_maas(), db_dosyasi)
    db.duzenli_kayitlari_isle(db_dosyasi, bugun=date(2026, 3, 10))
    assert db.duzenli_sil(i, db_dosyasi)
    assert db.kayit_sayisi(db_dosyasi) == 3 and db.duzenli_getir(db_dosyasi) == []


def test_islemleriyle_birlikte_silme(db_dosyasi):
    """Yanlış girilmiş bir şablon, ürettikleriyle birlikte temizlenebilmeli."""
    i = db.duzenli_ekle(_maas(), db_dosyasi)
    db.duzenli_kayitlari_isle(db_dosyasi, bugun=date(2026, 3, 10))
    db.duzenli_sil(i, db_dosyasi, islemleri_de_sil=True)
    assert db.kayit_sayisi(db_dosyasi) == 0


def test_ilerleme_taksit_takibi(db_dosyasi):
    i = db.duzenli_ekle(_taksit(ayin_gunu=15), db_dosyasi)
    db.duzenli_kayitlari_isle(db_dosyasi, bugun=date(2026, 3, 20))
    kayit = next(k for k in db.duzenli_getir(db_dosyasi) if k.id == i)
    assert db.duzenli_ilerleme(kayit, db_dosyasi) == (3, 6)   # 6 taksidin 3'ü ödendi


def test_eski_veritabani_gecisi(tmp_path):
    """Düzenli kayıt özelliğinden önce oluşturulmuş bir dosya, veri kaybı olmadan yükseltilmeli."""
    import sqlite3
    yol = tmp_path / "eski.db"
    con = sqlite3.connect(yol)
    con.executescript("CREATE TABLE islemler (id INTEGER PRIMARY KEY AUTOINCREMENT, tarih TEXT NOT NULL, "
                      "tur TEXT NOT NULL, kategori TEXT NOT NULL, tutar REAL NOT NULL, "
                      "aciklama TEXT NOT NULL DEFAULT '', olusturma TEXT NOT NULL);")
    con.execute("INSERT INTO islemler (tarih, tur, kategori, tutar, aciklama, olusturma) "
                "VALUES ('2026-01-02','gider','Market',250.0,'eski kayıt','2026-01-02')")
    con.commit()
    con.close()
    df = db.islemleri_getir(yol)                               # geçiş burada uygulanır
    assert len(df) == 1 and df.iloc[0]["aciklama"] == "eski kayıt"
    db.duzenli_ekle(_maas(), yol)
    assert len(db.duzenli_kayitlari_isle(yol, bugun=date(2026, 2, 10))) == 2


def test_elle_girilen_kayit_duzenli_sayilmaz(db_dosyasi):
    """Regresyon: bool(NaN) True döndüğü için elle girilen kayıtlar da 'Düzenli' görünüyordu.

    Arayüzdeki "Kaynak" sütunu bu ayrıma dayanıyor; pandas boş kolonu NaN olarak okuduğu için
    doğruluk testi burada yapılır.
    """
    import pandas as pd
    from datetime import date as _date
    from src.schemas import IslemGirdisi
    db.islem_ekle(IslemGirdisi(tarih=_date(2026, 1, 3), tur="gider", kategori="Market", tutar=250.0),
                  db_dosyasi)
    db.duzenli_ekle(_maas(), db_dosyasi)
    db.duzenli_kayitlari_isle(db_dosyasi, bugun=_date(2026, 1, 20))
    df = db.islemleri_getir(db_dosyasi)
    kaynak = df["duzenli_id"].map(lambda x: "düzenli" if pd.notna(x) else "elle").tolist()
    assert sorted(kaynak) == ["düzenli", "elle"]


def test_sablon_adi_html_olarak_calismaz():
    """Güvenlik: kartlar unsafe_allow_html ile çizildiği için serbest metin kaçışlanmalı.

    Uygulamada kullanıcı ayrımı yok — herkes aynı veritabanını görür — dolayısıyla bir ziyaretçinin
    yazdığı `<img src=x onerror=...>` diğerlerinin tarayıcısında çalışırdı (kalıcı XSS).
    """
    from src import arayuz
    zararli = '<img src=x onerror="alert(1)">'
    k = _maas(ad=zararli)
    assert k.ad == zararli                       # veri olduğu gibi saklanır
    guvenli = arayuz.kacis(k.ad)
    assert "<img" not in guvenli and "&lt;img" in guvenli
    assert '"' not in guvenli.replace("&quot;", "")


def test_kacis_normal_metni_bozmaz():
    """Türkçe karakterler ve noktalama kaçıştan etkilenmemeli."""
    from src import arayuz
    assert arayuz.kacis("Araba kredisi taksiti · 12/24") == "Araba kredisi taksiti · 12/24"
