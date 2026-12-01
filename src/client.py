"""
MizanAI · src/client.py — Sağlayıcıdan bağımsız LLM istemcisi.

Tek bir OpenAI uyumlu `AsyncOpenAI` istemcisi; sağlayıcı yalnızca ortam değişkenleriyle değişir:
    LLM_BASE_URL   → https://generativelanguage.googleapis.com/v1beta/openai/  (Gemini)
                     https://openrouter.ai/api/v1                              (OpenRouter)
                     https://api.groq.com/openai/v1                            (Groq)
                     http://localhost:11434/v1                                 (Ollama)
    LLM_API_KEY    → ilgili anahtar (koda ASLA yazılmaz)
    LLM_MODEL      → ör. gemini-3.5-flash-lite · openai/gpt-6-luna · llama-4-scout
    GIRDI_FIYAT / CIKTI_FIYAT → $/1M token; bütçe hesabı için (ücretsiz katmanda da maliyet ölçülür)
"""
from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import find_dotenv, load_dotenv
from openai import AsyncOpenAI

load_dotenv(find_dotenv(usecwd=True))


@dataclass(frozen=True)
class LLMAyarlari:
    """Ortamdan okunan LLM bağlantı ve fiyat ayarları."""

    base_url: str
    api_key: str
    model: str
    girdi_fiyat: float = 0.10   # $ / 1M girdi token
    cikti_fiyat: float = 0.40   # $ / 1M çıktı token
    zaman_asimi_sn: float = 30.0
    max_yeniden_deneme: int = 4
    """429 (hız limiti) ve geçici ağ hatalarında SDK'nın üstel beklemeyle kaç kez yeniden deneyeceği.
    Ücretsiz katmanların dakikalık limitleri düşük olduğu için varsayılan 4."""

    @property
    def saglayici(self) -> str:
        """base_url'den okunaklı sağlayıcı adı (log ve arayüz için)."""
        u = self.base_url.lower()
        for anahtar, ad in (("openrouter", "OpenRouter"), ("generativelanguage", "Gemini"), ("groq", "Groq"),
                            ("11434", "Ollama"), ("localhost", "Yerel")):
            if anahtar in u:
                return ad
        return "OpenAI uyumlu"


def ayarlari_oku() -> LLMAyarlari:
    """LLM_* ortam değişkenlerini okur; eksikse anlaşılır bir hata verir."""
    base_url = os.getenv("LLM_BASE_URL", "").strip()
    api_key = os.getenv("LLM_API_KEY", "").strip()
    model = os.getenv("LLM_MODEL", "").strip()
    eksik = [ad for ad, deger in (("LLM_BASE_URL", base_url), ("LLM_API_KEY", api_key), ("LLM_MODEL", model))
             if not deger]
    if eksik:
        raise RuntimeError(f"Eksik ortam değişkeni: {', '.join(eksik)}. .env.example dosyasını .env olarak "
                           "kopyalayıp doldurun.")
    return LLMAyarlari(
        base_url=base_url, api_key=api_key, model=model,
        girdi_fiyat=float(os.getenv("GIRDI_FIYAT", "0.10")),
        cikti_fiyat=float(os.getenv("CIKTI_FIYAT", "0.40")),
        zaman_asimi_sn=float(os.getenv("LLM_TIMEOUT", "30")),
        max_yeniden_deneme=int(os.getenv("LLM_MAX_RETRIES", "4")),
    )


def llm_hazir_mi() -> bool:
    """Gerekli ortam değişkenleri tanımlı mı? (Arayüz, anahtar yoksa çevrimdışı moda geçer.)"""
    try:
        ayarlari_oku()
        return True
    except RuntimeError:
        return False


def istemci_olustur(ayarlar: LLMAyarlari | None = None) -> AsyncOpenAI:
    """Ayarlardan bir AsyncOpenAI istemcisi üretir. Sağlayıcı değiştirmek için kod değil .env değişir."""
    ayarlar = ayarlar or ayarlari_oku()
    return AsyncOpenAI(base_url=ayarlar.base_url, api_key=ayarlar.api_key, timeout=ayarlar.zaman_asimi_sn,
                       max_retries=ayarlar.max_yeniden_deneme)
