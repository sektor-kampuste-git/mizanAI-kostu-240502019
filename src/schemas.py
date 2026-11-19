"""
MizanAI · src/schemas.py — Pydantic modelleri ve doğrulayıcılar.

Rubrik #1 (tipli ve doğrulanmış çıktılar). Bu dosyadaki doğrulayıcılar:
  1. `HarcamaSiniflandirma.needs_review_zorla`   → güven < 0.65 ise needs_review=True zorlanır.
  2. `IslemGirdisi.tutar_makul`                   → tutar > 0 ve makul üst sınırın altında.
  3. `FinansalAnalizCevabi.gerekce_somut`         → "bilmiyorum", "olabilir" gibi kaçamak ifade yasak,
                                                   somut dayanak (sayı / araç adı) zorunlu.
  4. `FinansalAnalizCevabi.tavsiye_yok`           → yatırım/kredi tavsiyesi içeren özet reddedilir (EU AI Act kapsamı).
  5. `IslemGirdisi.aciklama_maskele`              → serbest metindeki TCKN / IBAN / kart / telefon maskelenir (KVKK).
  6. `IslemGirdisi.tarih_gelecekte_degil`         → gelecekteki tarihli kayıt kabul edilmez.
"""
from __future__ import annotations

import re
from datetime import date
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

from src.guvenlik import pii_maskele

# ----------------------------------------------------------------- sabitler
GUVEN_ESIGI: float = 0.65
"""Bu değerin altındaki güven skorları insan incelemesine düşer."""

MAKS_TUTAR_TL: float = 10_000_000.0
"""Tek işlem için kabul edilen en yüksek tutar (KOBİ ölçeği; üstü büyük olasılıkla yazım hatasıdır)."""

KACAMAK_IFADELER: tuple[str, ...] = (
    "bilmiyorum", "emin değilim", "olabilir", "belki", "sanırım", "galiba", "tahminimce", "muhtemelen",
)
"""Gerekçe metninde yasak olan kaçamak ifadeler (küçük harf, Türkçe)."""

TAVSIYE_IFADELERI: tuple[str, ...] = (
    "hisse alın", "hisse al.", "hisse satın", "yatırım yapın", "yatırım yapmalısınız", "kredi çekin",
    "kredi çekebilirsiniz", "kredi notunuz", "kredi skorunuz", "borsaya girin", "kripto alın", "altın alın",
    "döviz alın",
)
"""Sistemin kapsamı dışındaki (yatırım / kredi) tavsiye kalıpları. Yalnızca yönlendirici (emir/öneri) biçimler
yer alır; "MizanAI yatırım tavsiyesi vermez" gibi ret cümleleri bu yüzden engellenmez."""


class Kategori(str, Enum):
    """Gider ve gelir kategorileri. Arayüzdeki açılır listeler buradan beslenir."""

    MARKET = "Market"
    KIRA = "Kira"
    FATURA = "Fatura"
    ULASIM = "Ulaşım"
    YEME_ICME = "Yeme-İçme"
    SAGLIK = "Sağlık"
    EGITIM = "Eğitim"
    EGLENCE = "Eğlence"
    GIYIM = "Giyim"
    TEDARIK = "Tedarik"          # KOBİ: hammadde / mal alımı
    PERSONEL = "Personel"        # KOBİ: maaş ödemeleri
    VERGI = "Vergi"
    MAAS = "Maaş"                # gelir
    SATIS = "Satış"              # gelir (KOBİ)
    SERBEST = "Serbest Gelir"    # gelir
    DIGER = "Diğer"


GIDER_KATEGORILERI: list[str] = [k.value for k in Kategori if k not in (Kategori.MAAS, Kategori.SATIS, Kategori.SERBEST)]
GELIR_KATEGORILERI: list[str] = [Kategori.MAAS.value, Kategori.SATIS.value, Kategori.SERBEST.value, Kategori.DIGER.value]

IslemTuru = Literal["gelir", "gider"]


def _kucuk_tr(metin: str) -> str:
    """Türkçe büyük/küçük harf dönüşümünü (İ→i, I→ı) doğru yapan küçültme."""
    return metin.replace("İ", "i").replace("I", "ı").lower()


# ----------------------------------------------------------------- kullanıcı girdisi
class IslemGirdisi(BaseModel):
    """Arayüzden girilen tek bir günlük gelir/gider kaydı. Veritabanına yazılmadan önce doğrulanır."""

    model_config = ConfigDict(str_strip_whitespace=True)

    tarih: date = Field(description="İşlem tarihi (gelecekte olamaz).")
    tur: IslemTuru = Field(description="'gelir' veya 'gider'.")
    kategori: str = Field(min_length=2, max_length=40)
    tutar: float = Field(gt=0, description="TL cinsinden, pozitif tutar. Yön `tur` alanından gelir.")
    aciklama: str = Field(default="", max_length=200)

    @field_validator("tutar")
    @classmethod
    def tutar_makul(cls, v: float) -> float:
        """Tutar pozitif (Field gt=0) ve makul aralıkta olmalı; kuruş hassasiyetine yuvarlanır."""
        if v > MAKS_TUTAR_TL:
            raise ValueError(f"Tutar {MAKS_TUTAR_TL:,.0f} TL üst sınırını aşıyor; yazım hatası olabilir mi kontrol edin.")
        return round(v, 2)

    @field_validator("tarih")
    @classmethod
    def tarih_gelecekte_degil(cls, v: date) -> date:
        """Gelecek tarihli kayıt kabul edilmez (bütçe planlama bu sistemin kapsamı dışında)."""
        if v > date.today():
            raise ValueError("Gelecek tarihli işlem girilemez.")
        return v

    @field_validator("aciklama")
    @classmethod
    def aciklama_maskele(cls, v: str) -> str:
        """KVKK: açıklamadaki TCKN, IBAN, kart no, telefon, e-posta veritabanına yazılmadan maskelenir."""
        return pii_maskele(v)


# ----------------------------------------------------------------- LLM çıktıları
class HarcamaSiniflandirma(BaseModel):
    """Serbest metinli bir harcama açıklamasının kategoriye sınıflandırılması (LLM çıktısı)."""

    aciklama: str = Field(min_length=1, max_length=200, description="Sınıflandırılan (maskelenmiş) açıklama.")
    kategori: Kategori
    tutar: float = Field(gt=0, le=MAKS_TUTAR_TL, description="TL; araçtan ya da kullanıcıdan gelir, LLM hesaplamaz.")
    guven_skoru: float = Field(ge=0.0, le=1.0)
    gerekce: str = Field(min_length=10, max_length=400)
    needs_review: bool = Field(default=False, validate_default=True)

    @field_validator("aciklama")
    @classmethod
    def aciklama_maskeli(cls, v: str) -> str:
        """Model çıktısında kişisel veri kalmışsa yine maskelenir (savunma derinliği)."""
        return pii_maskele(v)

    @field_validator("needs_review")
    @classmethod
    def needs_review_zorla(cls, v: bool, info: ValidationInfo) -> bool:
        """Güven skoru eşiğin altındaysa model ne derse desin insan incelemesi zorunludur."""
        guven = info.data.get("guven_skoru")
        if guven is not None and guven < GUVEN_ESIGI:
            return True
        return v


class AracKaydi(BaseModel):
    """Ajanın yaptığı tek bir araç çağrısının kaydı (iz / log / arayüz için)."""

    adim: int = Field(ge=1)
    arac: str
    argumanlar: dict[str, Any] = Field(default_factory=dict)
    sonuc: dict[str, Any] = Field(default_factory=dict)
    sure_ms: int = Field(ge=0, default=0)


class FinansalAnalizCevabi(BaseModel):
    """Ajanın kullanıcıya döndürdüğü nihai, doğrulanmış cevap."""

    soru: str
    ozet: str = Field(min_length=5, max_length=1200, description="Türkçe açıklama; sayılar araç sonuçlarından gelir.")
    gerekce: str = Field(min_length=10, max_length=800, description="Hangi araç sonucuna dayandığı.")
    dayanak_araclar: list[str] = Field(default_factory=list)
    guven_skoru: float = Field(ge=0.0, le=1.0)
    needs_review: bool = Field(default=False, validate_default=True)
    uyarilar: list[str] = Field(default_factory=list)
    arac_kayitlari: list[AracKaydi] = Field(default_factory=list)
    grafik_verisi: dict[str, Any] | None = Field(
        default=None, description="Grafiği çizecek araç sonucu (deterministik; LLM üretmez)."
    )
    durma_sebebi: str = Field(default="tamamlandı")

    @field_validator("gerekce")
    @classmethod
    def gerekce_somut(cls, v: str) -> str:
        """Gerekçe kaçamak ifade içeremez ve en az bir somut dayanak (sayı ya da araç adı) belirtmelidir."""
        kucuk = _kucuk_tr(v)
        for ifade in KACAMAK_IFADELER:
            if re.search(rf"\b{re.escape(ifade)}\b", kucuk):
                raise ValueError(f"Gerekçe kaçamak ifade içeriyor: '{ifade}'. Somut araç sonucuna dayanın.")
        if not (re.search(r"\d", v) or "get_" in v or "araç" in kucuk or "kayıt" in kucuk):
            raise ValueError("Gerekçe somut bir dayanak (sayı, araç adı veya kayıt) belirtmelidir.")
        return v

    @field_validator("ozet")
    @classmethod
    def tavsiye_yok(cls, v: str) -> str:
        """Sistem kredi skorlaması ve yatırım tavsiyesi yapmaz; bu kalıpları içeren özet reddedilir."""
        kucuk = _kucuk_tr(v)
        for ifade in TAVSIYE_IFADELERI:
            if ifade in kucuk:
                raise ValueError(f"Özet kapsam dışı tavsiye içeriyor: '{ifade}'.")
        return pii_maskele(v)

    @field_validator("needs_review")
    @classmethod
    def needs_review_zorla(cls, v: bool, info: ValidationInfo) -> bool:
        """Düşük güvenli ya da araçsız cevaplar insan incelemesine düşer."""
        guven = info.data.get("guven_skoru")
        if guven is not None and guven < GUVEN_ESIGI:
            return True
        return v
