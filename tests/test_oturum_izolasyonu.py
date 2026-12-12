"""Herkese açık demo: her oturumun kendi veritabanını kullandığını ve verinin oturumlar arasında sızmadığını doğrular."""
from __future__ import annotations

import threading
from datetime import date

from src import db
from src.schemas import IslemGirdisi


def _islem(aciklama: str) -> IslemGirdisi:
    return IslemGirdisi(tarih=date(2026, 2, 3), tur="gider", kategori="Market", tutar=100.0, aciklama=aciklama)


def test_oturum_yolu_ortam_degiskenini_ezer(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_DB_PATH", str(tmp_path / "ortak.db"))
    db.oturum_yolu_ayarla(tmp_path / "oturum.db")
    try:
        assert db.db_yolu() == tmp_path / "oturum.db"
    finally:
        db.oturum_yolu_ayarla(None)
    assert db.db_yolu() == tmp_path / "ortak.db"


def test_iki_oturum_birbirinin_kaydini_gormez(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_DB_PATH", str(tmp_path / "ortak.db"))
    sonuc: dict[str, list[str]] = {}
    hazir = threading.Barrier(2)

    def oturum(ad: str) -> None:
        db.oturum_yolu_ayarla(tmp_path / f"{ad}.db")
        hazir.wait()                      # iki iş parçacığı aynı anda yazsın
        db.islem_ekle(_islem(f"{ad} kaydı"))
        hazir.wait()
        sonuc[ad] = db.islemleri_getir()["aciklama"].tolist()

    is_parcaciklari = [threading.Thread(target=oturum, args=(ad,)) for ad in ("ayse", "mehmet")]
    for t in is_parcaciklari:
        t.start()
    for t in is_parcaciklari:
        t.join()

    assert sonuc == {"ayse": ["ayse kaydı"], "mehmet": ["mehmet kaydı"]}
    assert not (tmp_path / "ortak.db").exists()   # ortak dosyaya hiç dokunulmadı
