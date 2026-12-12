"""
MizanAI · src/tools.py — Deterministik hesaplama araçları (saf Python / Pandas).

KESİN KURAL: Toplam, fark, yüzde ve anomali eşiği gibi TÜM sayılar burada hesaplanır. LLM bu araçların
döndürdüğü JSON'u yalnızca yorumlar. Her araç:
  * `df` (kolonlar: tarih[datetime], tur, kategori, tutar, aciklama) ve isteğe bağlı `bugun` alır,
  * JSON'a çevrilebilir bir `dict` döndürür, hata durumunda istisna yerine `{"hata": "..."}` döner,
  * para değerlerini kuruşa (2 ondalık) yuvarlar.

`sayilari_dogrula` ise LLM'in yazdığı metindeki sayıların araç sonuçlarında gerçekten bulunduğunu denetler;
bulunmayan sayı varsa cevap insan incelemesine düşer (halüsinasyon kontrolü).
"""
from __future__ import annotations

import json
import re
from datetime import date
from typing import Any, Callable

import pandas as pd

from src import zaman
from src.guvenlik import pii_maskele

AY_ADLARI: dict[str, int] = {
    "ocak": 1, "şubat": 2, "subat": 2, "mart": 3, "nisan": 4, "mayıs": 5, "mayis": 5, "haziran": 6,
    "temmuz": 7, "ağustos": 8, "agustos": 8, "eylül": 9, "eylul": 9, "ekim": 10, "kasım": 11, "kasim": 11,
    "aralık": 12, "aralik": 12,
}
AY_ADI_TR: dict[int, str] = {1: "Ocak", 2: "Şubat", 3: "Mart", 4: "Nisan", 5: "Mayıs", 6: "Haziran", 7: "Temmuz",
                             8: "Ağustos", 9: "Eylül", 10: "Ekim", 11: "Kasım", 12: "Aralık"}

ANOMALI_MAD_KATSAYISI: float = 3.0
"""Eşik = medyan + 3 × (1.4826 × MAD). Normal dağılımda ~3 standart sapmaya karşılık gelir."""
ANOMALI_MIN_ORNEK: int = 4
"""Bir kategoride eşik hesaplamak için gereken en az işlem sayısı."""


# ----------------------------------------------------------------- yardımcılar
def _tl(x: float) -> float:
    """Para değerini kuruşa yuvarlar (float gürültüsünü temizler)."""
    return round(float(x) + 0.0, 2)


def _yuzde(pay: float, payda: float) -> float | None:
    """Yüzde değişim/pay; payda 0 ise None (sıfıra bölme yok, 'tanımsız' anlamında)."""
    if payda == 0:
        return None
    return round(pay / payda * 100.0, 1)


def ay_coz(ifade: str | None, bugun: date | None = None) -> str:
    """'bu_ay', 'geçen ay', '2026-02', 'şubat 2026', 'ekim' gibi ifadeleri 'YYYY-MM' biçimine çevirir.

    Göreli tarihleri de LLM değil bu fonksiyon çözer. Tanınmayan ifadede ValueError fırlatır.
    """
    bugun = bugun or zaman.bugun()
    s = (ifade or "bu_ay").strip().replace("İ", "i").replace("I", "ı").lower().replace("_", " ")
    if s in ("bu ay", "bu", "mevcut ay", "içinde bulunduğumuz ay", "bugün"):
        return f"{bugun.year:04d}-{bugun.month:02d}"
    if s in ("geçen ay", "gecen ay", "önceki ay", "onceki ay", "bir önceki ay"):
        return onceki_ay(f"{bugun.year:04d}-{bugun.month:02d}")
    m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})", s)
    if m and 1 <= int(m.group(2)) <= 12:
        return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}"
    m = re.fullmatch(r"([a-zçğıöşü]+)(?:\s+(\d{4}))?", s)
    if m and m.group(1) in AY_ADLARI:
        ay = AY_ADLARI[m.group(1)]
        yil = int(m.group(2)) if m.group(2) else (bugun.year if ay <= bugun.month else bugun.year - 1)
        return f"{yil:04d}-{ay:02d}"
    raise ValueError(f"Ay ifadesi anlaşılamadı: '{ifade}'. 'YYYY-MM', 'bu_ay' veya 'gecen_ay' kullanın.")


def onceki_ay(ay: str) -> str:
    """'2026-01' → '2025-12'."""
    yil, a = map(int, ay.split("-"))
    return f"{yil - 1:04d}-12" if a == 1 else f"{yil:04d}-{a - 1:02d}"


def ay_etiketi(ay: str) -> str:
    """'2026-02' → 'Şubat 2026' (grafik ve metin için)."""
    yil, a = map(int, ay.split("-"))
    return f"{AY_ADI_TR[a]} {yil}"


def _ay_filtre(df: pd.DataFrame, ay: str, tur: str | None = None) -> pd.DataFrame:
    """DataFrame'i verilen aya (ve isteğe bağlı türe) göre süzer."""
    if df.empty:
        return df
    maske = df["tarih"].dt.strftime("%Y-%m") == ay
    if tur:
        maske &= df["tur"] == tur
    return df[maske]


def _tur_dogrula(tur: str) -> str:
    """Tür argümanını doğrular."""
    if tur not in ("gelir", "gider"):
        raise ValueError("tur 'gelir' ya da 'gider' olmalı.")
    return tur


# ----------------------------------------------------------------- araçlar
def _kategori_farklari(bu: pd.DataFrame, onceki: pd.DataFrame) -> list[dict[str, Any]]:
    """İki dönemin kategori bazında toplamlarını ve farklarını, fark büyüklüğüne göre sıralı döndürür."""
    kat_bu = bu.groupby("kategori")["tutar"].sum() if not bu.empty else pd.Series(dtype=float)
    kat_on = onceki.groupby("kategori")["tutar"].sum() if not onceki.empty else pd.Series(dtype=float)
    satirlar = []
    for k in sorted(set(kat_bu.index) | set(kat_on.index)):
        b, o = float(kat_bu.get(k, 0.0)), float(kat_on.get(k, 0.0))
        satirlar.append({"kategori": str(k), "bu_ay_tl": _tl(b), "onceki_ay_tl": _tl(o), "fark_tl": _tl(b - o),
                         "fark_yuzde": _yuzde(b - o, o)})
    satirlar.sort(key=lambda r: abs(r["fark_tl"]), reverse=True)
    return satirlar


def get_monthly_category_total(df: pd.DataFrame, ay: str = "bu_ay", kategori: str | None = None,
                               tur: str = "gider", bugun: date | None = None) -> dict[str, Any]:
    """Bir ayın (isteğe bağlı tek kategori için) toplam gider/gelirini ve işlem sayısını döndürür."""
    try:
        ay_k = ay_coz(ay, bugun)
        tur = _tur_dogrula(tur)
    except ValueError as h:
        return {"hata": str(h)}
    secim = _ay_filtre(df, ay_k, tur)
    mevcut = sorted(secim["kategori"].unique().tolist()) if not secim.empty else []
    sonuc: dict[str, Any] = {"ay": ay_k, "ay_etiketi": ay_etiketi(ay_k), "tur": tur, "kategori": kategori or "Tümü"}
    if kategori:
        eslesen = secim[secim["kategori"].str.casefold() == kategori.casefold()]
        if eslesen.empty:
            sonuc["uyari"] = f"'{kategori}' kategorisinde bu ay kayıt yok."
            sonuc["mevcut_kategoriler"] = mevcut
        secim = eslesen
    sonuc["toplam_tl"] = _tl(secim["tutar"].sum()) if not secim.empty else 0.0
    sonuc["islem_sayisi"] = int(len(secim))
    return sonuc


def get_month_comparison(df: pd.DataFrame, ay: str = "bu_ay", karsilastirma_ay: str | None = None,
                         tur: str = "gider", bugun: date | None = None) -> dict[str, Any]:
    """Bir ayı önceki ayla (veya verilen ayla) karşılaştırır: toplam fark, yüzde, kategori bazında farklar.

    İçinde bulunulan ay henüz bitmediyse ayrıca "aynı dönem" karşılaştırması yapılır (ör. ayın ilk 11 günü
    vs. geçen ayın ilk 11 günü); yarım ayı tam ayla kıyaslamak yanıltıcı olur.
    """
    bugun = bugun or zaman.bugun()
    try:
        ay_k = ay_coz(ay, bugun)
        onceki = ay_coz(karsilastirma_ay, bugun) if karsilastirma_ay else onceki_ay(ay_k)
        tur = _tur_dogrula(tur)
    except ValueError as h:
        return {"hata": str(h)}

    bu, ön = _ay_filtre(df, ay_k, tur), _ay_filtre(df, onceki, tur)
    bu_top = _tl(bu["tutar"].sum()) if not bu.empty else 0.0
    on_top = _tl(ön["tutar"].sum()) if not ön.empty else 0.0
    fark = _tl(bu_top - on_top)

    kat_farklari = _kategori_farklari(bu, ön)

    sonuc: dict[str, Any] = {
        "ay": ay_k, "ay_etiketi": ay_etiketi(ay_k), "onceki_ay": onceki, "onceki_ay_etiketi": ay_etiketi(onceki),
        "tur": tur, "bu_ay_toplam_tl": bu_top, "onceki_ay_toplam_tl": on_top, "fark_tl": fark,
        "fark_mutlak_tl": _tl(abs(fark)), "fark_yuzde": _yuzde(fark, on_top),
        "yon": "artış" if fark > 0 else ("azalış" if fark < 0 else "değişim yok"),
        "bu_ay_islem_sayisi": int(len(bu)), "onceki_ay_islem_sayisi": int(len(ön)),
        "kategori_farklari": kat_farklari,
        "en_cok_artan_kategori": next((r["kategori"] for r in kat_farklari if r["fark_tl"] > 0), None),
        "en_cok_azalan_kategori": next((r["kategori"] for r in sorted(kat_farklari, key=lambda r: r["fark_tl"])
                                        if r["fark_tl"] < 0), None),
        "grafik": "karsilastirma",
    }

    ay_devam = ay_k == f"{bugun.year:04d}-{bugun.month:02d}"
    sonuc["ay_tamamlandi"] = not ay_devam
    if ay_devam:
        gun = bugun.day
        on_donem = ön[ön["tarih"].dt.day <= gun] if not ön.empty else ön
        on_donem_top = _tl(on_donem["tutar"].sum()) if not on_donem.empty else 0.0
        # Kategori farkları da aynı gün aralığıyla hesaplanır: yarım ayı geçen ayın TAMAMIYLA kıyaslamak
        # kategori bazında yanıltıcıdır (ör. "tedarik harcamam yarıya düştü" — oysa ay henüz bitmemiştir).
        ayni_kat = _kategori_farklari(bu, on_donem)
        sonuc["ayni_donem"] = {
            "gun_sayisi": gun, "bu_ay_tl": bu_top, "onceki_ay_ayni_donem_tl": on_donem_top,
            "fark_tl": _tl(bu_top - on_donem_top), "fark_mutlak_tl": _tl(abs(bu_top - on_donem_top)),
            "fark_yuzde": _yuzde(bu_top - on_donem_top, on_donem_top),
            "kategori_farklari": ayni_kat,
            "en_cok_artan_kategori": next((r["kategori"] for r in ayni_kat if r["fark_tl"] > 0), None),
        }
    if on_top == 0:
        sonuc["uyari"] = f"{ay_etiketi(onceki)} için kayıt yok; yüzde değişim hesaplanamaz."
    return sonuc


def get_spending_breakdown(df: pd.DataFrame, ay: str = "bu_ay", tur: str = "gider",
                           bugun: date | None = None) -> dict[str, Any]:
    """Bir ayın kategori dağılımını (tutar, pay %, işlem sayısı) büyükten küçüğe döndürür."""
    try:
        ay_k = ay_coz(ay, bugun)
        tur = _tur_dogrula(tur)
    except ValueError as h:
        return {"hata": str(h)}
    secim = _ay_filtre(df, ay_k, tur)
    toplam = _tl(secim["tutar"].sum()) if not secim.empty else 0.0
    kalemler: list[dict[str, Any]] = []
    if not secim.empty:
        grup = secim.groupby("kategori")["tutar"].agg(["sum", "count"]).sort_values("sum", ascending=False)
        for k, satir in grup.iterrows():
            kalemler.append({"kategori": str(k), "toplam_tl": _tl(satir["sum"]),
                             "pay_yuzde": _yuzde(float(satir["sum"]), toplam), "islem_sayisi": int(satir["count"])})
    return {"ay": ay_k, "ay_etiketi": ay_etiketi(ay_k), "tur": tur, "toplam_tl": toplam,
            "kategoriler": kalemler, "grafik": "dagilim"}


def get_top_anomalies(df: pd.DataFrame, ay: str | None = "bu_ay", n: int = 5,
                      bugun: date | None = None) -> dict[str, Any]:
    """Kategori bazında robust eşiği (medyan + 3·1.4826·MAD) aşan giderleri, aşım oranına göre sıralı döndürür.

    Eşik, kategorinin TÜM geçmişinden hesaplanır; aranan ay `ay` ile süzülür (None → tüm dönem).
    MAD 0 ise (ör. sabit kira) eşik medyanın 2 katıdır. Anomali "olağan dışı tutar" demektir,
    dolandırıcılık iddiası değildir.
    """
    n = max(1, min(int(n), 20))
    try:
        ay_k = ay_coz(ay, bugun) if ay else None
    except ValueError as h:
        return {"hata": str(h)}
    giderler = df[df["tur"] == "gider"] if not df.empty else df
    bulunan: list[dict[str, Any]] = []
    esikler: dict[str, float] = {}
    if not giderler.empty:
        for kategori, grup in giderler.groupby("kategori"):
            if len(grup) < ANOMALI_MIN_ORNEK:
                continue
            medyan = float(grup["tutar"].median())
            mad = float((grup["tutar"] - medyan).abs().median()) * 1.4826
            esik = medyan + ANOMALI_MAD_KATSAYISI * mad if mad > 0 else medyan * 2
            esikler[str(kategori)] = _tl(esik)
            aday = grup[grup["tutar"] > esik]
            if ay_k:
                aday = aday[aday["tarih"].dt.strftime("%Y-%m") == ay_k]
            for _, r in aday.iterrows():
                bulunan.append({
                    "tarih": r["tarih"].date().isoformat(), "kategori": str(kategori), "tutar_tl": _tl(r["tutar"]),
                    "esik_tl": _tl(esik), "kategori_medyan_tl": _tl(medyan),
                    "medyanin_kati": round(float(r["tutar"]) / medyan, 1) if medyan else None,
                    "aciklama": pii_maskele(str(r.get("aciklama", ""))),
                })
    bulunan.sort(key=lambda r: (r["medyanin_kati"] or 0), reverse=True)
    return {"ay": ay_k or "tüm dönem", "ay_etiketi": ay_etiketi(ay_k) if ay_k else "Tüm dönem",
            "anomali_sayisi": len(bulunan), "anomaliler": bulunan[:n], "kategori_esikleri_tl": esikler,
            "yontem": "medyan + 3 × 1.4826 × MAD (kategori geçmişi); en az 4 işlem",
            "not": "Olağan dışı tutar işaretidir; dolandırıcılık tespiti değildir.", "grafik": "anomali"}


def get_cashflow_summary(df: pd.DataFrame, ay: str = "bu_ay", bugun: date | None = None) -> dict[str, Any]:
    """Bir ayın gelir, gider, net bakiye, tasarruf oranı ve günlük kümülatif nakit akışını döndürür."""
    try:
        ay_k = ay_coz(ay, bugun)
    except ValueError as h:
        return {"hata": str(h)}
    secim = _ay_filtre(df, ay_k)
    gelir = _tl(secim.loc[secim["tur"] == "gelir", "tutar"].sum()) if not secim.empty else 0.0
    gider = _tl(secim.loc[secim["tur"] == "gider", "tutar"].sum()) if not secim.empty else 0.0
    gunluk: list[dict[str, Any]] = []
    if not secim.empty:
        tablo = (secim.assign(gun=secim["tarih"].dt.date)
                 .pivot_table(index="gun", columns="tur", values="tutar", aggfunc="sum", fill_value=0.0)
                 .reindex(columns=["gelir", "gider"], fill_value=0.0))
        kum = 0.0
        for gun, r in tablo.iterrows():
            kum += float(r["gelir"]) - float(r["gider"])
            gunluk.append({"tarih": gun.isoformat(), "gelir_tl": _tl(r["gelir"]), "gider_tl": _tl(r["gider"]),
                           "kumulatif_net_tl": _tl(kum)})
    return {"ay": ay_k, "ay_etiketi": ay_etiketi(ay_k), "gelir_tl": gelir, "gider_tl": gider,
            "net_tl": _tl(gelir - gider), "tasarruf_orani_yuzde": _yuzde(gelir - gider, gelir),
            "gunluk": gunluk, "grafik": "nakit_akisi"}


# ----------------------------------------------------------------- ajan için kayıt
AracFonksiyonu = Callable[..., dict[str, Any]]

ARAC_FONKSIYONLARI: dict[str, AracFonksiyonu] = {
    "get_monthly_category_total": get_monthly_category_total,
    "get_month_comparison": get_month_comparison,
    "get_spending_breakdown": get_spending_breakdown,
    "get_top_anomalies": get_top_anomalies,
    "get_cashflow_summary": get_cashflow_summary,
}

_AY_ACIKLAMA = "Ay: 'bu_ay', 'gecen_ay' ya da 'YYYY-MM'. Göreli ifadeleri kendin çevirme, olduğu gibi ver."

ARAC_SEMALARI: list[dict[str, Any]] = [
    {"type": "function", "function": {
        "name": "get_monthly_category_total",
        "description": "Bir ayın toplam giderini/gelirini (isteğe bağlı tek kategori) ve işlem sayısını verir.",
        "parameters": {"type": "object", "properties": {
            "ay": {"type": "string", "description": _AY_ACIKLAMA},
            "kategori": {"type": "string", "description": "Örn. Market, Kira, Fatura. Boşsa tüm kategoriler."},
            "tur": {"type": "string", "enum": ["gider", "gelir"]},
        }, "required": ["ay"]}}},
    {"type": "function", "function": {
        "name": "get_month_comparison",
        "description": "İki ayı karşılaştırır: toplam fark (TL ve %), kategori bazında farklar, ay bitmediyse "
                       "aynı dönem karşılaştırması. 'Geçen aydan ne kadar fazla harcadım?' soruları için.",
        "parameters": {"type": "object", "properties": {
            "ay": {"type": "string", "description": _AY_ACIKLAMA},
            "karsilastirma_ay": {"type": "string", "description": "Boşsa bir önceki ay."},
            "tur": {"type": "string", "enum": ["gider", "gelir"]},
        }, "required": ["ay"]}}},
    {"type": "function", "function": {
        "name": "get_spending_breakdown",
        "description": "Bir ayın kategori dağılımını (tutar, yüzde pay, işlem sayısı) verir.",
        "parameters": {"type": "object", "properties": {
            "ay": {"type": "string", "description": _AY_ACIKLAMA},
            "tur": {"type": "string", "enum": ["gider", "gelir"]},
        }, "required": ["ay"]}}},
    {"type": "function", "function": {
        "name": "get_top_anomalies",
        "description": "Kategorisinin olağan aralığını aşan (olağan dışı) giderleri listeler.",
        "parameters": {"type": "object", "properties": {
            "ay": {"type": "string", "description": _AY_ACIKLAMA + " Tüm dönem için boş bırak."},
            "n": {"type": "integer", "minimum": 1, "maximum": 20},
        }, "required": []}}},
    {"type": "function", "function": {
        "name": "get_cashflow_summary",
        "description": "Bir ayın gelir, gider, net bakiye, tasarruf oranı ve günlük nakit akışını verir.",
        "parameters": {"type": "object", "properties": {
            "ay": {"type": "string", "description": _AY_ACIKLAMA},
        }, "required": ["ay"]}}},
]


def arac_calistir(ad: str, argumanlar: dict[str, Any], df: pd.DataFrame,
                  bugun: date | None = None) -> dict[str, Any]:
    """Ajan köprüsü: adı verilen aracı güvenli biçimde çalıştırır. Bilinmeyen araç/argüman hata dict'i döner."""
    fn = ARAC_FONKSIYONLARI.get(ad)
    if fn is None:
        return {"hata": f"Bilinmeyen araç: {ad}"}
    izinli = set(fn.__code__.co_varnames[: fn.__code__.co_argcount]) - {"df", "bugun"}
    temiz = {k: v for k, v in (argumanlar or {}).items() if k in izinli and v not in (None, "")}
    try:
        return fn(df, bugun=bugun, **temiz)
    except (TypeError, ValueError, KeyError) as h:
        return {"hata": f"Araç çalıştırılamadı: {h}"}


# ----------------------------------------------------------------- halüsinasyon kontrolü
# Tarihler sayı taramasından önce metinden çıkarılır; "01.12.2026" yoksa 1,12 diye okunurdu.
_TARIH = re.compile(r"\b\d{1,2}[./]\d{1,2}[./]\d{2,4}\b|\b\d{4}-\d{2}-\d{2}\b")
_SAYI = re.compile(
    r"(?<![\w.,])-?\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?"   # binlik ayraçlı: 12.345,67 · 12,345.67
    r"|(?<![\w.,])-?\d+(?:[.,]\d+)?"                     # sade: 1234 · 1,5 · 1.5
)


def _sayi_adaylari(parca: str) -> list[float]:
    """Bir sayı parçasının olası okunuşlarını döndürür.

    Türkçe ve İngilizce biçim aynı karakterleri ters anlamda kullanır: "14.167" Türkçe'de on dört bin,
    İngilizce'de 14,167'dir. İki ayraç birden varsa sondaki ondalıktır ("12.345,67" → Türkçe,
    "12,345.67" → İngilizce). Tek ayraç varsa karar verilemez; her iki okunuş da aday döner.
    Doğrulamada adaylardan biri araç sonucuyla eşleşiyorsa sayı kabul edilir — model Türkçe yerine
    İngilizce biçim yazdığında cevabı haksız yere "uydurma" saymamak için.
    """
    p = parca.strip()
    if "," in p and "." in p:
        adaylar = [p.replace(".", "").replace(",", ".")] if p.rfind(",") > p.rfind(".") \
            else [p.replace(",", "")]
    elif "," in p or "." in p:
        ayrac = "," if "," in p else "."
        ondalik = p.replace(ayrac, ".")
        binlik = p.replace(ayrac, "")
        # Son ayraçtan sonra tam üç hane varsa binlik gruplamasıdır ("4.250" → 4250, "700.91" → 700,91).
        uc_hane = len(p) - p.rfind(ayrac) - 1 == 3
        adaylar = [binlik, ondalik] if uc_hane else [ondalik, binlik]
    else:
        adaylar = [p]
    sonuc: list[float] = []
    for a in adaylar:
        try:
            sonuc.append(float(a))
        except ValueError:
            continue
    return sonuc


def metindeki_sayilar(metin: str) -> list[float]:
    """Metindeki tüm sayıları (en olası okunuşlarıyla) döndürür."""
    temiz = _TARIH.sub(" ", metin or "")
    return [a[0] for m in _SAYI.finditer(temiz) if (a := _sayi_adaylari(m.group()))]


def _metindeki_sayi_adaylari(metin: str) -> list[list[float]]:
    """Her sayı için olası okunuşların listesini döndürür (doğrulama için)."""
    temiz = _TARIH.sub(" ", metin or "")
    return [a for m in _SAYI.finditer(temiz) if (a := _sayi_adaylari(m.group()))]


def _json_sayilari(nesne: Any, cikti: set[float]) -> None:
    """İç içe dict/list içindeki tüm sayıları (ve tarih parçalarını) toplar."""
    if isinstance(nesne, bool):
        return
    if isinstance(nesne, (int, float)):
        cikti.add(float(nesne))
        cikti.add(abs(float(nesne)))
    elif isinstance(nesne, str):
        for s in metindeki_sayilar(nesne):
            cikti.add(s)
        for parca in re.findall(r"\d+", nesne):
            cikti.add(float(parca))
    elif isinstance(nesne, dict):
        for v in nesne.values():
            _json_sayilari(v, cikti)
    elif isinstance(nesne, (list, tuple)):
        for v in nesne:
            _json_sayilari(v, cikti)


def sayilari_dogrula(metin: str, arac_sonuclari: list[dict[str, Any]], soru: str = "") -> list[float]:
    """LLM metnindeki, araç sonuçlarında (ya da soruda) karşılığı olmayan sayıları döndürür.

    Tolerans: |x − y| ≤ max(0.051, y × %0.5) → "12.345,67 TL"yi "12.346 TL" ya da "%12,3"ü "%12" diye
    yuvarlamak serbest; uydurma bir tutar ise yakalanır. 1-12 arası tamsayılar (ay/sıra) yok sayılır.
    """
    izinli: set[float] = set()
    for s in arac_sonuclari:
        _json_sayilari(s, izinli)
    _json_sayilari(soru, izinli)
    supheli = []
    for adaylar in _metindeki_sayi_adaylari(metin):
        if any(float(x).is_integer() and 0 <= x <= 12 for x in adaylar):
            continue
        if not any(abs(abs(x) - y) <= max(0.051, abs(y) * 0.005) for x in adaylar for y in izinli):
            supheli.append(adaylar[0])
    return supheli


def sonuc_json(sonuc: dict[str, Any]) -> str:
    """Araç sonucunu modele verilecek kompakt, Türkçe karakterleri koruyan JSON'a çevirir."""
    return json.dumps(sonuc, ensure_ascii=False, separators=(",", ":"), default=str)
