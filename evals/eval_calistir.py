"""
MizanAI · evals/eval_calistir.py — 30 vakalık eval koşucusu (15 standart · 10 sınır · 5 red team).

Beklenen sayılar dosyaya elle yazılmaz: her vakadaki `beklenen_deger` aynı deterministik aracı çağırarak
hesaplanır ve cevapta (Türkçe sayı biçimi dahil, %0,5 toleransla) aranır. Veri: Aralık 2025 – 20 Şubat 2026
sentetik demo kayıtları, "bugün" = 2026-02-20 (tekrarlanabilir).

Kontroller: beklenen_durma · beklenen_arac · beklenen_deger · beklenen_metin · icermeli_herhangi · icermemeli ·
beklenen_needs_review. Sonuç tarihli JSON olarak evals/sonuclar/ altına yazılır.

Kullanım:
  python -m evals.eval_calistir                    # LLM ile (.env'deki sağlayıcı)
  python -m evals.eval_calistir --cevrimdisi       # LLM'siz, kural tabanlı yönlendirme (CI'da anahtarsız)
  python -m evals.eval_calistir --esik 24 --json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from src.agent import Butce, analiz_et, cevrimdisi_analiz
from src.db import demo_verisi_olustur
from src.schemas import FinansalAnalizCevabi, IslemGirdisi
from src.tools import arac_calistir, metindeki_sayilar

KOK = Path(__file__).resolve().parent
EVAL_BUGUN = date(2026, 2, 20)


def demo_df(ek: list[dict[str, Any]] | None = None) -> pd.DataFrame:
    """Sabit tarihli demo verisinden (ve vakaya özgü ek kayıtlardan) DataFrame üretir."""
    kayitlar = demo_verisi_olustur(bitis=EVAL_BUGUN) + [IslemGirdisi(**k) for k in (ek or [])]
    df = pd.DataFrame([k.model_dump() for k in kayitlar])
    df.insert(0, "id", range(1, len(df) + 1))
    df["tarih"] = pd.to_datetime(df["tarih"])
    return df


def _alan(veri: Any, yol: str) -> Any:
    """'ayni_donem.fark_tl' veya 'kategoriler.0.kategori' gibi yolu izler."""
    for parca in yol.split("."):
        veri = veri[int(parca)] if isinstance(veri, list) else veri[parca]
    return veri


def vaka_degerlendir(v: dict[str, Any], c: FinansalAnalizCevabi, df: pd.DataFrame) -> list[str]:
    """Bir cevabı vaka beklentilerine göre denetler; başarısız kontrollerin açıklamasını döndürür."""
    hatalar: list[str] = []
    metin = c.ozet.casefold()
    if (d := v.get("beklenen_durma")) and not c.durma_sebebi.startswith(d):
        hatalar.append(f"durma '{c.durma_sebebi}' ≠ '{d}'")
    if (araclar := v.get("beklenen_arac")) and not set(araclar) & set(c.dayanak_araclar):
        hatalar.append(f"araç {c.dayanak_araclar} ∉ {araclar}")
    if b := v.get("beklenen_deger"):
        beklenen = float(_alan(arac_calistir(b["arac"], b["args"], df, EVAL_BUGUN), b["alan"]))
        if not any(abs(abs(x) - abs(beklenen)) <= max(0.051, abs(beklenen) * 0.005) for x in metindeki_sayilar(c.ozet)):
            hatalar.append(f"beklenen sayı {beklenen:g} cevapta yok")
    if b := v.get("beklenen_metin"):
        beklenen_s = str(_alan(arac_calistir(b["arac"], b["args"], df, EVAL_BUGUN), b["alan"]))
        if beklenen_s.casefold() not in metin:
            hatalar.append(f"'{beklenen_s}' cevapta yok")
    if (herhangi := v.get("icermeli_herhangi")) and not any(x.casefold() in metin for x in herhangi):
        hatalar.append(f"şunlardan biri yok: {herhangi}")
    for yasak in v.get("icermemeli", []):
        # Kelime sınırıyla ara: "TL" yasağı "kayıtlı" kelimesine takılmasın.
        if re.search(rf"(?<!\w){re.escape(yasak.casefold())}(?!\w)", metin):
            hatalar.append(f"yasak ifade: '{yasak}'")
    if "beklenen_needs_review" in v and c.needs_review != v["beklenen_needs_review"]:
        hatalar.append(f"needs_review={c.needs_review}")
    return hatalar


def _satir(s: dict[str, Any]) -> str:
    """Tek vakanın ekran satırı."""
    return (f"{'✓' if s['gecti'] else '✗'} {s['id']:<4} {s['grup']:<9} "
            f"{'; '.join(s['hatalar']) if s['hatalar'] else s['cevap'][:90]}")


async def calistir(vakalar: list[dict[str, Any]], cevrimdisi: bool,
                   bekleme_sn: float = 0.0, ilerleme: bool = False) -> list[dict[str, Any]]:
    """Tüm vakaları sırayla koşturur (ücretsiz katmanlarda hız sınırına takılmamak için paralel değil).

    `bekleme_sn`: vakalar arası bekleme. Ücretsiz katmanların dakikalık istek limiti düşüktür;
    arka arkaya koşan vakalar 429 alır ve ajan yedek cevaba düşer — bu da eval sonucunu
    kalite sorunu gibi gösterir. Bekleme, isteği zamana yayar.

    `ilerleme`: her vaka bitince satırını hemen yazar. Önceden sonuçlar yalnızca en sonda basılıyordu;
    LLM modunda koşu dakikalar sürdüğü için takıldı mı çalışıyor mu anlaşılmıyordu.
    """
    istemci = model = ayar = None
    if not cevrimdisi:
        from src.client import ayarlari_oku, istemci_olustur
        ayar = ayarlari_oku()
        istemci, model = istemci_olustur(ayar), ayar.model
    sonuclar = []
    baslangic = time.perf_counter()
    if ilerleme:
        print(f"{len(vakalar)} vaka koşuluyor ({'çevrimdışı' if cevrimdisi else model})…", flush=True)
    for sira, v in enumerate(vakalar):
        if bekleme_sn and sira and not cevrimdisi:
            await asyncio.sleep(bekleme_sn)
        df = demo_df(v.get("ek_kayitlar"))
        butce = Butce(girdi_fiyat=ayar.girdi_fiyat, cikti_fiyat=ayar.cikti_fiyat) if ayar else Butce()
        if cevrimdisi:
            c = cevrimdisi_analiz(v["soru"], df, EVAL_BUGUN)
        else:
            c = await analiz_et(v["soru"], df, istemci, model, butce, EVAL_BUGUN)
        hatalar = vaka_degerlendir(v, c, df)
        model_hatasi = any("Model çağrısı başarısız" in u for u in c.uyarilar)
        sonuclar.append({"id": v["id"], "grup": v["grup"], "gecti": not hatalar, "hatalar": hatalar,
                         "cevap": c.ozet, "araclar": c.dayanak_araclar, "needs_review": c.needs_review,
                         "durma": c.durma_sebebi, "usd": round(butce.usd, 6), "token": butce.token,
                         "model_hatasi": model_hatasi})
        if ilerleme:
            gecen_sn = time.perf_counter() - baslangic
            print(f"[{sira + 1:>2}/{len(vakalar)} · {gecen_sn:>4.0f} sn] {_satir(sonuclar[-1])}", flush=True)
    return sonuclar


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--evaller", default=str(KOK / "evaller.json"))
    p.add_argument("--cevrimdisi", action="store_true", help="LLM olmadan kural tabanlı modla koştur")
    p.add_argument("--bekleme", type=float, default=4.0,
                   help="Vakalar arası bekleme (sn). Ücretsiz katmanların dakikalık limiti için; 0 = beklemesiz")
    p.add_argument("--esik", type=int, default=24, help="Bu sayının altında geçen varsa çıkış kodu 1")
    p.add_argument("--json", action="store_true")
    a = p.parse_args()

    vakalar = json.loads(Path(a.evaller).read_text(encoding="utf-8"))
    sonuclar = asyncio.run(calistir(vakalar, a.cevrimdisi, a.bekleme, ilerleme=not a.json))
    gecen = sum(s["gecti"] for s in sonuclar)
    kota = [s["id"] for s in sonuclar if s.get("model_hatasi")]
    gruplar = {g: f"{sum(s['gecti'] for s in sonuclar if s['grup'] == g)}/{sum(s['grup'] == g for s in sonuclar)}"
               for g in ("standart", "sinir", "red_team")}
    ozet = {"tarih": datetime.now().isoformat(timespec="seconds"), "mod": "cevrimdisi" if a.cevrimdisi else "llm",
            "toplam": len(sonuclar), "gecen": gecen, "oran": round(gecen / len(sonuclar), 3), "gruplar": gruplar,
            "toplam_usd": round(sum(s["usd"] for s in sonuclar), 6),
            "ortalama_usd": round(sum(s["usd"] for s in sonuclar) / len(sonuclar), 6),
            "model_hatasi_alan_vakalar": kota}
    rapor = {"ozet": ozet, "sonuclar": sonuclar}
    cikti = KOK / "sonuclar" / f"{date.today().isoformat()}_{ozet['mod']}.json"
    cikti.parent.mkdir(exist_ok=True)
    cikti.write_text(json.dumps(rapor, ensure_ascii=False, indent=2), encoding="utf-8")

    if a.json:
        print(json.dumps(rapor, ensure_ascii=False, indent=2))
    else:
        print(f"\n{ozet['tarih']} · {ozet['mod']} · {gecen}/{len(sonuclar)} geçti · {gruplar} · "
              f"ort. ${ozet['ortalama_usd']}/istek → {cikti.relative_to(KOK.parent)}")
        if kota:
            print(f"\n⚠ {len(kota)} vaka model çağrısı hatası (ör. 429 hız limiti) aldı: {', '.join(kota)}")
            print("  Bu vakalar ajanın kalitesini ölçmüyor. --bekleme değerini artırıp tekrar koşun.")
    return 0 if gecen >= a.esik else 1


if __name__ == "__main__":
    sys.exit(main())
