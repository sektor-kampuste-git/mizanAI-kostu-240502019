"""src/client.py — sağlayıcıdan bağımsız istemci ayarları (ağsız; gerçek istek yapılmaz)."""
from __future__ import annotations

import pytest

from src import client

SAGLAYICILAR = [
    ("https://openrouter.ai/api/v1", "openai/gpt-6-luna", "OpenRouter"),
    ("https://generativelanguage.googleapis.com/v1beta/openai/", "gemini-3.5-flash-lite", "Gemini"),
    ("https://api.groq.com/openai/v1", "llama-4-scout", "Groq"),
    ("http://localhost:11434/v1", "qwen3.5:4b", "Ollama"),
]


@pytest.fixture
def temiz_ortam(monkeypatch: pytest.MonkeyPatch):
    """Testler arası sızıntı olmasın diye tüm LLM_* değişkenlerini siler."""
    for ad in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL", "LLM_TIMEOUT", "LLM_MAX_RETRIES",
               "GIRDI_FIYAT", "CIKTI_FIYAT"):
        monkeypatch.delenv(ad, raising=False)
    return monkeypatch


@pytest.mark.parametrize("base_url,model,beklenen_ad", SAGLAYICILAR)
def test_ayarlar_dort_saglayicida_da_okunur(temiz_ortam, base_url, model, beklenen_ad):
    """Aynı kod, yalnızca ortam değişkenleri değişerek dört sağlayıcıda da kurulur."""
    temiz_ortam.setenv("LLM_BASE_URL", base_url)
    temiz_ortam.setenv("LLM_API_KEY", "test-anahtar")
    temiz_ortam.setenv("LLM_MODEL", model)
    ayar = client.ayarlari_oku()
    assert (ayar.base_url, ayar.model) == (base_url, model)
    assert ayar.saglayici == beklenen_ad
    assert client.llm_hazir_mi() is True


@pytest.mark.parametrize("eksik", ["LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"])
def test_eksik_degisken_anlasilir_hata_verir(temiz_ortam, eksik):
    """Anahtar koda gömülü değil; eksikse kullanıcıya ne yapacağını söyleyen hata çıkar."""
    for ad, deger in (("LLM_BASE_URL", "https://x/v1"), ("LLM_API_KEY", "k"), ("LLM_MODEL", "m")):
        if ad != eksik:
            temiz_ortam.setenv(ad, deger)
    with pytest.raises(RuntimeError, match=eksik):
        client.ayarlari_oku()
    assert client.llm_hazir_mi() is False


def test_bos_string_anahtar_eksik_sayilir(temiz_ortam):
    """.env'de LLM_API_KEY="" bırakılırsa uygulama çevrimdışı moda düşmeli, yarım yapılandırmayla değil."""
    temiz_ortam.setenv("LLM_BASE_URL", "https://openrouter.ai/api/v1")
    temiz_ortam.setenv("LLM_API_KEY", "   ")
    temiz_ortam.setenv("LLM_MODEL", "openrouter/free")
    assert client.llm_hazir_mi() is False


def test_yeniden_deneme_ve_fiyat_ortamdan_okunur(temiz_ortam):
    """429 (hız limiti) için yeniden deneme sayısı ve maliyet fiyatları .env'den ayarlanabilir."""
    temiz_ortam.setenv("LLM_BASE_URL", "https://api.groq.com/openai/v1")
    temiz_ortam.setenv("LLM_API_KEY", "k")
    temiz_ortam.setenv("LLM_MODEL", "llama-4-scout")
    assert client.ayarlari_oku().max_yeniden_deneme == 4          # varsayılan
    temiz_ortam.setenv("LLM_MAX_RETRIES", "7")
    temiz_ortam.setenv("GIRDI_FIYAT", "0.25")
    ayar = client.ayarlari_oku()
    assert ayar.max_yeniden_deneme == 7 and ayar.girdi_fiyat == 0.25


def test_istemci_ayarlarla_kurulur(temiz_ortam):
    """İstemci nesnesi doğru base_url ve yeniden deneme sayısıyla oluşturulur (istek yapılmaz)."""
    temiz_ortam.setenv("LLM_BASE_URL", "https://openrouter.ai/api/v1")
    temiz_ortam.setenv("LLM_API_KEY", "k")
    temiz_ortam.setenv("LLM_MODEL", "openrouter/free")
    temiz_ortam.setenv("LLM_MAX_RETRIES", "3")
    istemci = client.istemci_olustur()
    assert str(istemci.base_url).startswith("https://openrouter.ai/api/v1")
    assert istemci.max_retries == 3
