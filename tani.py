"""
MizanAI · tani.py — LLM sağlayıcı bağlantı teşhisi.

Çalıştırma:  python tani.py
Sonuç hem ekrana yazılır hem de tani_cikti.txt dosyasına kaydedilir.
API anahtarı ASLA tam olarak yazdırılmaz (yalnızca ilk 8 karakter + uzunluk).
"""
from __future__ import annotations

import asyncio
import os
import sys
import traceback
from io import StringIO

from dotenv import find_dotenv, load_dotenv

load_dotenv(find_dotenv(usecwd=True))

rapor = StringIO()


def yaz(*parcalar: object) -> None:
    """Hem ekrana hem rapora yazar."""
    satir = " ".join(str(p) for p in parcalar)
    print(satir)
    rapor.write(satir + "\n")


def hata_detayi(e: Exception) -> None:
    """İstisnayı, varsa HTTP gövdesiyle birlikte raporlar."""
    yaz("  HATA:", type(e).__name__, "-", str(e)[:300])
    govde = getattr(e, "response", None)
    if govde is not None:
        try:
            yaz("  GÖVDE:", govde.text[:1200])
        except Exception:
            pass
    for alan in ("status_code", "code", "type", "param"):
        deger = getattr(e, alan, None)
        if deger is not None:
            yaz(f"  {alan}:", deger)


def maskele(anahtar: str) -> str:
    """Anahtarı güvenli biçimde özetler: yanlış anahtar yapıştırıldığını anlamaya yetecek kadar, fazlası değil."""
    if not anahtar:
        return "(BOŞ!)"
    return f"{anahtar[:4]}… ({len(anahtar)} karakter)"


def main() -> int:
    base_url = os.getenv("LLM_BASE_URL", "")
    api_key = os.getenv("LLM_API_KEY", "")
    model = os.getenv("LLM_MODEL", "")

    yaz("=" * 60)
    yaz("MizanAI bağlantı teşhisi")
    yaz("=" * 60)
    yaz("Python     :", sys.version.split()[0])
    yaz("BASE_URL   :", base_url or "(BOŞ!)")
    yaz("MODEL      :", model or "(BOŞ!)")
    yaz("API_KEY    :", maskele(api_key))

    try:
        import openai
        yaz("openai sürümü:", openai.__version__)
    except Exception as e:  # noqa: BLE001
        yaz("openai paketi yüklenemedi:", repr(e))
        return 1

    if not (base_url and api_key and model):
        yaz("\n.env eksik: LLM_BASE_URL / LLM_API_KEY / LLM_MODEL üçünün de dolu olması gerekiyor.")
        return 1

    from openai import OpenAI
    istemci = OpenAI(base_url=base_url, api_key=api_key, timeout=60, max_retries=0)

    # --- Test 0: sağlayıcı hangi modelleri sunuyor
    yaz("\n--- Test 0: model listesi ---")
    try:
        modeller = [m.id for m in istemci.models.list().data]
        yaz("  Toplam model:", len(modeller))
        yaz("  Seçtiğin model listede mi?:", "EVET" if model in modeller else "HAYIR")
        ucretsiz = [m for m in modeller if m.endswith(":free") or m == "openrouter/free"]
        if ucretsiz:
            yaz("  Ücretsiz modellerden ilk 10:", ", ".join(sorted(ucretsiz)[:10]))
    except Exception as e:  # noqa: BLE001
        hata_detayi(e)

    # --- Test 1: araçsız sohbet
    yaz("\n--- Test 1: araçsız basit istek ---")
    test1 = False
    try:
        y = istemci.chat.completions.create(
            model=model, messages=[{"role": "user", "content": "Tek cümleyle merhaba de."}], max_tokens=50)
        yaz("  OK:", (y.choices[0].message.content or "")[:200])
        if getattr(y, "model", None):
            yaz("  Yanıtlayan model:", y.model)
        test1 = True
    except Exception as e:  # noqa: BLE001
        hata_detayi(e)

    # --- Test 2: ajanın gerçek araç şemalarıyla
    yaz("\n--- Test 2: araçlı istek (tool calling) ---")
    test2 = False
    try:
        from src.tools import ARAC_SEMALARI
        y = istemci.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": "Harcama sorularını araçlarla cevapla."},
                      {"role": "user", "content": "Bu ay geçen aydan ne kadar fazla harcadım?"}],
            tools=ARAC_SEMALARI, tool_choice="auto", temperature=0, max_tokens=600)
        mesaj = y.choices[0].message
        cagrilar = getattr(mesaj, "tool_calls", None) or []
        yaz("  OK. Araç çağrısı sayısı:", len(cagrilar))
        for tc in cagrilar:
            yaz("   →", tc.function.name, tc.function.arguments)
        if not cagrilar:
            yaz("   (model araç çağırmadı, düz metin döndü):", (mesaj.content or "")[:200])
        test2 = True
    except Exception as e:  # noqa: BLE001
        hata_detayi(e)

    # --- Test 3: uçtan uca ajan
    yaz("\n--- Test 3: uçtan uca ajan (demo veri) ---")
    if test2:
        try:
            from src.agent import Butce, analiz_et
            from src.client import istemci_olustur
            from evals.eval_calistir import EVAL_BUGUN, demo_df
            c = asyncio.run(analiz_et("Bu ay geçen aydan kaç lira fazla harcadım?", demo_df(),
                                      istemci_olustur(), model, Butce(), EVAL_BUGUN))
            yaz("  ÖZET      :", c.ozet[:400])
            yaz("  Araçlar   :", c.dayanak_araclar)
            yaz("  İnceleme? :", c.needs_review, "| Durum:", c.durma_sebebi)
            yaz("  Uyarılar  :", c.uyarilar)
            yaz("  Grafik    :", "var" if c.grafik_verisi else "yok")
        except Exception as e:  # noqa: BLE001
            hata_detayi(e)
            rapor.write(traceback.format_exc())
    else:
        yaz("  Test 2 başarısız olduğu için atlandı.")

    yaz("\n" + "=" * 60)
    yaz("SONUÇ:", "Test1", "✓" if test1 else "✗", "| Test2", "✓" if test2 else "✗")
    yaz("=" * 60)
    return 0 if (test1 and test2) else 1


if __name__ == "__main__":
    kod = main()
    with open("tani_cikti.txt", "w", encoding="utf-8") as f:
        f.write(rapor.getvalue())
    print("\n→ Rapor yazıldı: tani_cikti.txt")
    sys.exit(kod)
