"""
MizanAI · src/charts.py — Araç sonuçlarından deterministik Plotly grafikleri.

Grafiği LLM çizmez ve sayısını LLM vermez: ajanın seçtiği araç sonucu (`grafik` anahtarı) doğrudan buraya
gelir. Böylece grafikteki her çubuk, cevaptaki sayıyla aynı kaynaktan beslenir.

Renk kuralları: tek eksen; "bu ay" vurgu rengi (mavi), "önceki ay" nötr gri; gelir/gider sabit renk;
değerler doğrudan etiketlenir, hover Türkçe.
"""
from __future__ import annotations

from typing import Any

import plotly.graph_objects as go

MAVI = "#2a78d6"      # vurgu / bu ay
GRI = "#a3a29b"       # karşılaştırma / önceki ay
GELIR = "#1baf7a"
GIDER = "#eb6834"
# Grafik metninin rengi bilerek verilmez: Streamlit, etkin temaya göre kendi Plotly şablonunu uygular.
# Sabit bir renk yazmak koyu temada sönük başlıklara yol açıyordu. Izgara ve nötr işaretler ise her iki
# temada da okunan yarı saydam grilerdir.
METIN = "rgba(128,128,128,0.9)"
IZGARA = "rgba(128,128,128,0.22)"
MAKS_KATEGORI = 8
AY_KISA_TR: dict[int, str] = {1: "Oca", 2: "Şub", 3: "Mar", 4: "Nis", 5: "May", 6: "Haz",
                              7: "Tem", 8: "Ağu", 9: "Eyl", 10: "Eki", 11: "Kas", 12: "Ara"}


def _tl(x: float) -> str:
    """Kısa Türkçe TL etiketi: 12345.6 → '12.346 ₺'."""
    return f"{x:,.0f}".replace(",", ".") + " ₺"


def _duzen(fig: go.Figure, baslik: str, yukseklik: int = 380) -> go.Figure:
    """Tüm grafiklerde ortak, sade yerleşim."""
    fig.update_layout(
        title={"text": baslik, "x": 0, "font": {"size": 15}}, height=yukseklik,
        margin={"l": 10, "r": 30, "t": 60, "b": 10}, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        legend={"orientation": "h", "y": 1.08, "x": 1, "xanchor": "right"},
        bargap=0.35, bargroupgap=0.12, separators=",.",
    )
    fig.update_xaxes(gridcolor=IZGARA, zeroline=False)
    fig.update_yaxes(gridcolor=IZGARA, zeroline=False)
    return fig


def karsilastirma_grafikleri(s: dict[str, Any]) -> list[go.Figure]:
    """Ay karşılaştırması: (1) toplamlar, (2) kategori bazında bu ay vs önceki ay."""
    figurler: list[go.Figure] = []
    adlar = [s["onceki_ay_etiketi"], s["ay_etiketi"]]
    degerler = [s["onceki_ay_toplam_tl"], s["bu_ay_toplam_tl"]]
    renkler = [GRI, MAVI]
    if not s.get("ay_tamamlandi") and s.get("ayni_donem"):
        d = s["ayni_donem"]
        adlar = [f"{s['onceki_ay_etiketi']} (tamamı)", f"{s['onceki_ay_etiketi']} (ilk {d['gun_sayisi']} gün)",
                 f"{s['ay_etiketi']} (ilk {d['gun_sayisi']} gün)"]
        degerler = [s["onceki_ay_toplam_tl"], d["onceki_ay_ayni_donem_tl"], s["bu_ay_toplam_tl"]]
        renkler = ["#d4d3cc", GRI, MAVI]
    toplam = go.Figure(go.Bar(
        x=degerler, y=adlar, orientation="h", marker={"color": renkler, "cornerradius": 4},
        text=[_tl(v) for v in degerler], textposition="outside", cliponaxis=False,
        hovertemplate="%{y}<br>%{x:,.2f} ₺<extra></extra>",
    ))
    fark = s["ayni_donem"]["fark_tl"] if s.get("ayni_donem") else s["fark_tl"]
    yon = "fazla" if fark > 0 else ("az" if fark < 0 else "aynı")
    baslik = f"Toplam {'harcama' if s['tur'] == 'gider' else 'gelir'}: {_tl(abs(fark))} {yon}"
    figurler.append(_duzen(toplam, baslik, 120 + 55 * len(adlar)))

    # Ay bitmediyse kategori farkları da aynı gün aralığından alınır; yarım ayı geçen ayın tamamıyla
    # kıyaslamak kategori bazında yanıltıcı olur (üstteki toplam grafiği de aynı dönemi gösteriyor).
    d = s.get("ayni_donem")
    kaynak = (d or s).get("kategori_farklari", [])
    onceki_etiket = (f"{s['onceki_ay_etiketi']} (ilk {d['gun_sayisi']} gün)" if d else s["onceki_ay_etiketi"])
    bu_etiket = (f"{s['ay_etiketi']} (ilk {d['gun_sayisi']} gün)" if d else s["ay_etiketi"])
    baslik = ("Kategori bazında karşılaştırma" if not d else
              f"Kategori bazında karşılaştırma · ilk {d['gun_sayisi']} gün")

    kat = sorted(kaynak, key=lambda r: max(r["bu_ay_tl"], r["onceki_ay_tl"]), reverse=True)
    if kat:
        kat = kat[:MAKS_KATEGORI][::-1]
        isimler = [r["kategori"] for r in kat]
        fig = go.Figure()
        fig.add_bar(name=onceki_etiket, y=isimler, x=[r["onceki_ay_tl"] for r in kat], orientation="h",
                    marker={"color": GRI, "cornerradius": 4},
                    hovertemplate="%{y}<br>" + onceki_etiket + ": %{x:,.2f} ₺<extra></extra>")
        fig.add_bar(name=bu_etiket, y=isimler, x=[r["bu_ay_tl"] for r in kat], orientation="h",
                    marker={"color": MAVI, "cornerradius": 4},
                    customdata=[[r["fark_tl"]] for r in kat],
                    hovertemplate="%{y}<br>" + bu_etiket + ": %{x:,.2f} ₺<br>Fark: %{customdata[0]:+,.2f} ₺"
                                  "<extra></extra>")
        figurler.append(_duzen(fig, baslik, 140 + 48 * len(kat)))
    return figurler


def dagilim_grafigi(s: dict[str, Any]) -> go.Figure:
    """Kategori dağılımı: büyükten küçüğe yatay çubuk (pasta yerine; karşılaştırması daha kolay)."""
    kalemler = s["kategoriler"][:MAKS_KATEGORI][::-1]
    fig = go.Figure(go.Bar(
        y=[k["kategori"] for k in kalemler], x=[k["toplam_tl"] for k in kalemler], orientation="h",
        marker={"color": MAVI if s["tur"] == "gider" else GELIR, "cornerradius": 4},
        text=[f"{_tl(k['toplam_tl'])} · %{k['pay_yuzde']:.0f}" for k in kalemler], textposition="outside",
        cliponaxis=False, hovertemplate="%{y}<br>%{x:,.2f} ₺<extra></extra>",
    ))
    fig = _duzen(fig, f"{s['ay_etiketi']} {'gider' if s['tur'] == 'gider' else 'gelir'} dağılımı "
                      f"(toplam {_tl(s['toplam_tl'])})", 140 + 42 * len(kalemler))
    # Çubuk uçlarındaki etiketler grafiğin dışına taşmasın diye eksene pay bırakılır.
    if kalemler:
        fig.update_xaxes(range=[0, max(k["toplam_tl"] for k in kalemler) * 1.28])
    return fig


def _gun_etiketi(iso: str) -> str:
    """'2026-12-04' → '4 Ara' (Plotly varsayılanı İngilizce ay kısaltması basıyor)."""
    yil, ay, gun = map(int, iso.split("-"))
    return f"{gun} {AY_KISA_TR[ay]}"


def nakit_akisi_grafigi(s: dict[str, Any]) -> go.Figure:
    """Günlük kümülatif net bakiye çizgisi (tek eksen, TL)."""
    gunluk = s["gunluk"]
    fig = go.Figure(go.Scatter(
        x=[_gun_etiketi(g["tarih"]) for g in gunluk], y=[g["kumulatif_net_tl"] for g in gunluk],
        mode="lines+markers",
        line={"color": MAVI, "width": 2}, marker={"size": 8},
        customdata=[[g["gelir_tl"], g["gider_tl"]] for g in gunluk],
        hovertemplate="%{x}<br>Kümülatif net: %{y:,.2f} ₺<br>Gelir: %{customdata[0]:,.2f} ₺ · "
                      "Gider: %{customdata[1]:,.2f} ₺<extra></extra>",
    ))
    fig.add_hline(y=0, line={"color": GRI, "width": 1})
    return _duzen(fig, f"{s['ay_etiketi']} kümülatif net: {_tl(s['net_tl'])}"
                       f"<br><sup>gelir {_tl(s['gelir_tl'])} · gider {_tl(s['gider_tl'])}</sup>")


def anomali_grafigi(s: dict[str, Any]) -> go.Figure:
    """Olağan dışı harcamalar ve kategori eşikleri."""
    a = s["anomaliler"][::-1]
    etiketler = [f"{x['kategori']} · {x['tarih']}" for x in a]
    fig = go.Figure()
    fig.add_bar(name="Tutar", y=etiketler, x=[x["tutar_tl"] for x in a], orientation="h",
                marker={"color": GIDER, "cornerradius": 4}, hovertemplate="%{y}<br>%{x:,.2f} ₺<extra></extra>")
    fig.add_scatter(name="Kategori eşiği", y=etiketler, x=[x["esik_tl"] for x in a], mode="markers",
                    marker={"symbol": "line-ns", "size": 22, "line": {"width": 3, "color": METIN}},
                    hovertemplate="Eşik: %{x:,.2f} ₺<extra></extra>")
    return _duzen(fig, f"{s['ay_etiketi']}: {s['anomali_sayisi']} olağan dışı harcama", 140 + 50 * max(1, len(a)))


def grafikleri_olustur(veri: dict[str, Any] | None) -> list[go.Figure]:
    """Araç sonucundaki `grafik` türüne göre uygun figür(ler)i döndürür; çizilecek veri yoksa boş liste."""
    if not veri or "hata" in veri:
        return []
    tur = veri.get("grafik")
    if tur == "karsilastirma":
        return karsilastirma_grafikleri(veri)
    if tur == "dagilim" and veri.get("kategoriler"):
        return [dagilim_grafigi(veri)]
    if tur == "nakit_akisi" and veri.get("gunluk"):
        return [nakit_akisi_grafigi(veri)]
    if tur == "anomali" and veri.get("anomaliler"):
        return [anomali_grafigi(veri)]
    return []
