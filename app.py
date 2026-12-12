"""
MizanAI · app.py — Streamlit arayüzü (yalnızca sunum katmanı; hesap ve model mantığı src/ altında).

Sekmeler:
  📊 Özet          → aylık gösterge kartları, nakit akışı ve kategori dağılımı
  💸 Kayıtlar      → günlük gelir/gider girişi (SQLite), kayıt listesi, silme
  🔁 Düzenli       → her ay otomatik işlenen maaş/kira/taksit şablonları
  🤖 MizanAI'a Sor → doğal dil sorusu → ajan → Türkçe açıklama + deterministik grafik + araç izi
  🔒 Gizlilik      → KVKK aydınlatma metni, veri dışa aktarma ve silme

Çalıştırma:  streamlit run app.py   (Windows'ta ilke engellerse: python -m streamlit run app.py)
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import tempfile
import time
import uuid
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st
from pydantic import ValidationError

from src import arayuz, db
from src.agent import Butce, analiz_et, cevrimdisi_analiz, kategori_oner, tl
from src.charts import dagilim_grafigi, grafikleri_olustur, nakit_akisi_grafigi
from src.client import ayarlari_oku, istemci_olustur, llm_hazir_mi
from src.schemas import (GELIR_KATEGORILERI, GIDER_KATEGORILERI, DuzenliKayit, FinansalAnalizCevabi,
                         IslemGirdisi)
from src.tools import (AY_ADI_TR, get_cashflow_summary, get_month_comparison, get_monthly_category_total,
                       get_spending_breakdown)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")

st.set_page_config(page_title="MizanAI · Harcama Analizi", page_icon="⚖️", layout="wide",
                   initial_sidebar_state="expanded")

ORNEK_SORULAR = [
    "Bu ay geçen aydan kaç lira fazla harcadım?",
    "Bu ay en çok nereye harcadım?",
    "Bu ay olağan dışı bir harcamam var mı?",
    "Geçen ay gelirim ve giderim ne kadardı?",
]

arayuz.stil_yukle()


def tl_kisa(x: float) -> str:
    """Özet kartları için kuruşsuz TL: 54101.3 → '54.101 ₺'."""
    return f"{'-' if x < 0 else ''}{abs(x):,.0f} ₺".replace(",", ".")


def rozet(metin: str, sinif: str) -> str:
    """Küçük renkli etiket (gelir/gider/pasif)."""
    return f'<span class="mz-rozet {sinif}">{metin}</span>'


# ----------------------------------------------------------------- herkese açık demo modu
# MIZAN_HERKESE_ACIK=1 (Streamlit Cloud gizli ayarlarında) → her ziyaretçi kendi geçici veritabanını
# kullanır; bir kişinin girdiği kayıtları başkası göremez (KVKK md.12, veri güvenliği). Oturum
# demo verisiyle başlar, sekme kapanınca dosya sahipsiz kalır ve 24 saat sonra silinir.
HERKESE_ACIK = os.getenv("MIZAN_HERKESE_ACIK", "").strip() == "1"
OTURUM_SORU_LIMITI = int(os.getenv("MIZAN_OTURUM_SORU_LIMITI", "15"))
_DEMO_KLASORU = Path(tempfile.gettempdir()) / "mizanai_oturumlar"


def _eski_oturumlari_temizle(azami_yas_sn: int = 24 * 3600) -> None:
    """Sahipsiz kalan oturum dosyalarını siler (yalnızca herkese açık modda çağrılır)."""
    sinir = time.time() - azami_yas_sn
    for f in _DEMO_KLASORU.glob("mizan_*.db"):
        try:
            if f.stat().st_mtime < sinir:
                f.unlink()
        except OSError:
            pass


if HERKESE_ACIK:
    if "db_yolu" not in st.session_state:
        _DEMO_KLASORU.mkdir(parents=True, exist_ok=True)
        _eski_oturumlari_temizle()
        st.session_state["db_yolu"] = str(_DEMO_KLASORU / f"mizan_{uuid.uuid4().hex}.db")
        db.oturum_yolu_ayarla(st.session_state["db_yolu"])
        db.demo_verisi_yukle(bitis=date.today())
    db.oturum_yolu_ayarla(st.session_state["db_yolu"])
    st.info("**Herkese açık demo.** Sentetik verilerle başlar; eklediğiniz kayıtlar yalnızca bu tarayıcı "
            "oturumunda tutulur, başka ziyaretçiler göremez ve 24 saat içinde silinir. "
            "Lütfen gerçek kişisel veya finansal bilgi girmeyin.", icon="🔒")

# ----------------------------------------------------------------- veri ve otomatik işleme
bugun = date.today()
yeni_kayitlar = db.duzenli_kayitlari_isle(bugun=bugun)   # idempotent: işlenmiş aylar tekrar yazılmaz
df = db.islemleri_getir()
sablonlar = db.duzenli_getir()


# ----------------------------------------------------------------- yan panel
with st.sidebar:
    arayuz.bolum_basligi("Model")
    if llm_hazir_mi():
        ayar = ayarlari_oku()
        st.markdown(f'<div class="mz-satir" style="margin-bottom:.8rem">'
                    f'<div class="mz-ikon gelir">🟢</div><div class="mz-satir-govde">'
                    f'<div class="mz-satir-ad" style="font-size:.88rem">{arayuz.kacis(ayar.model)}</div>'
                    f'<div class="mz-satir-alt">{arayuz.kacis(ayar.saglayici)} · bağlı</div></div></div>',
                    unsafe_allow_html=True)
    else:
        st.markdown('<div class="mz-satir" style="margin-bottom:.8rem">'
                    '<div class="mz-ikon pasif">⚪</div><div class="mz-satir-govde">'
                    '<div class="mz-satir-ad" style="font-size:.88rem">Çevrimdışı mod</div>'
                    '<div class="mz-satir-alt">Kural tabanlı · .env boş</div></div></div>',
                    unsafe_allow_html=True)

    if yeni_kayitlar:
        toplam = sum(k["tutar"] for k in yeni_kayitlar)
        st.markdown(f'<div class="mz-bilgi" style="font-size:.8rem">🔁 <b>{len(yeni_kayitlar)} düzenli '
                    f'kayıt</b> otomatik işlendi ({tl_kisa(toplam)}).</div>', unsafe_allow_html=True)

    arayuz.bolum_basligi("Durum")
    st.markdown(
        f'<div style="font-size:.82rem;line-height:1.75;color:var(--mz-soluk)">'
        f'<b style="color:var(--mz-metin)">{len(df)}</b> işlem kaydı<br>'
        f'<b style="color:var(--mz-metin)">{len(sablonlar)}</b> düzenli şablon<br>'
        f'Son hesaplama: <b style="color:var(--mz-metin)">{arayuz.son_guncelleme()}</b></div>',
        unsafe_allow_html=True)

    arayuz.bolum_basligi("Kapsam")
    st.markdown(
        '<div style="font-size:.8rem;line-height:1.65;color:var(--mz-soluk)">'
        '<b style="color:var(--mz-metin)">Yapar:</b> harcama/gelir özeti, aylık karşılaştırma, '
        'olağan dışı tutar tespiti.<br><br>'
        '<b style="color:var(--mz-metin)">Yapmaz:</b> kredi skoru, yatırım tavsiyesi, para transferi.<br><br>'
        'Tüm sayılar Python/Pandas ile hesaplanır; model yalnızca açıklar. Düşük güvenli cevaplar '
        '⚠️ ile işaretlenir.</div>', unsafe_allow_html=True)
    st.divider()
    st.caption("Yapay zeka kullanır (EU AI Act md. 50). Gerçek kişisel veri girmeyin.")


arayuz.baslik_cubugu(bugun)
sek_ozet, sek_kayit, sek_duzenli, sek_sor, sek_gizlilik = st.tabs(
    ["Özet", "Kayıtlar", "Düzenli Kayıtlar", "MizanAI'a Sor", "Gizlilik ve Veri"])


# ----------------------------------------------------------------- 1) özet
with sek_ozet:
    if df.empty:
        arayuz.bos_durum("📊", "Henüz veri yok",
                         "<b>Kayıtlar</b> sekmesinden gelir/gider ekleyin, <b>Düzenli Kayıtlar</b>'dan "
                         "maaşınızı tanımlayın ya da demo verisini yükleyin.")
    else:
        nakit = get_cashflow_summary(df, "bu_ay", bugun=bugun)
        kars = get_month_comparison(df, "bu_ay", bugun=bugun)
        ayni = kars.get("ayni_donem")
        fark = ayni["fark_tl"] if ayni else kars["fark_tl"]
        oran = nakit["tasarruf_orani_yuzde"]
        gelir_adedi = get_monthly_category_total(df, "bu_ay", tur="gelir", bugun=bugun)["islem_sayisi"]

        st.markdown(f"### {AY_ADI_TR[bugun.month]} {bugun.year}")
        arayuz.kartlari_ciz([
            # Kartın değeri bu aya ait; alt satır da bu ayın kayıt sayısını saymalı. Tüm zamanların
            # sayısını göstermek "0 ₺ / 8 kayıt" gibi kendi içinde çelişen bir kart üretiyordu.
            arayuz.gosterge_karti("Gelir", tl_kisa(nakit["gelir_tl"]), tur="gelir",
                                  alt=f"{gelir_adedi} kayıt" if gelir_adedi else "bu ay gelir kaydı yok"),
            arayuz.gosterge_karti(
                "Gider", tl_kisa(nakit["gider_tl"]), tur="gider",
                delta=tl_kisa(abs(fark)),
                delta_yon="artis" if fark > 0 else ("azalis" if fark < 0 else "sabit"),
                alt=f"geçen ayın ilk {ayni['gun_sayisi']} gününe göre" if ayni else "geçen aya göre"),
            arayuz.gosterge_karti("Net", tl_kisa(nakit["net_tl"]),
                                  tur="gelir" if nakit["net_tl"] >= 0 else "gider", alt="gelir − gider"),
            arayuz.gosterge_karti(
                "Tasarruf oranı",
                "—" if oran is None else f"{'-' if oran < 0 else ''}%{abs(oran):.0f}", tur="notr",
                alt="gelirin harcanmayan kısmı" if (oran or 0) >= 0 else "gelirden fazla harcandı"),
        ])

        if ayni:
            arayuz.bilgi_seridi(
                f"<b>Ay henüz tamamlanmadı.</b> Gider karşılaştırmaları {AY_ADI_TR[bugun.month]} ayının ilk "
                f"{ayni['gun_sayisi']} günü ile geçen ayın aynı günleri arasında yapılıyor — yarım ayı tam "
                f"ayla kıyaslamak yanıltıcı olurdu.")

        sol, sag = st.columns(2)
        with sol:
            st.plotly_chart(nakit_akisi_grafigi(nakit), use_container_width=True,
                            config={"displayModeBar": False}, key="ozet_nakit_akisi")
        with sag:
            dagilim = get_spending_breakdown(df, "bu_ay", bugun=bugun)
            if dagilim["kategoriler"]:
                st.plotly_chart(dagilim_grafigi(dagilim), use_container_width=True,
                                config={"displayModeBar": False}, key="ozet_dagilim")
            else:
                arayuz.bos_durum("🧾", "Bu ay gider kaydı yok", "Kayıt ekledikçe dağılım burada görünecek.")


# ----------------------------------------------------------------- 2) kayıtlar
with sek_kayit:
    sol, sag = st.columns([1, 1.7], gap="large")

    with sol:
        st.subheader("Yeni kayıt")
        tur = st.radio("Tür", ["gider", "gelir"], horizontal=True, format_func=str.capitalize, key="tek_tur")
        with st.form("kayit_formu", clear_on_submit=True):
            tarih = st.date_input("Tarih", value=bugun, max_value=bugun, format="DD.MM.YYYY")
            kategori = st.selectbox("Kategori", GIDER_KATEGORILERI if tur == "gider" else GELIR_KATEGORILERI)
            tutar = st.number_input("Tutar (TL)", min_value=0.0, step=10.0, format="%.2f")
            aciklama = st.text_input("Açıklama (isteğe bağlı)", max_chars=200,
                                     placeholder="ör. Haftalık market alışverişi")
            gonder = st.form_submit_button("Kaydet", type="primary", use_container_width=True)
        if gonder:
            try:
                girdi = IslemGirdisi(tarih=tarih, tur=tur, kategori=kategori, tutar=tutar, aciklama=aciklama)
            except ValidationError as hata:
                for e in hata.errors():
                    alan = e["loc"][0] if e["loc"] else ""
                    mesaj = ("Tutar 0'dan büyük olmalı." if alan == "tutar" and e["type"] == "greater_than"
                             else e["msg"].removeprefix("Value error, "))
                    st.error(f"**{alan}**: {mesaj}")
            else:
                db.islem_ekle(girdi)
                if girdi.aciklama != aciklama.strip():
                    st.info("Açıklamadaki kişisel veri maskelendi.", icon="🔒")
                st.success(f"Kaydedildi: {girdi.kategori} · {tl(girdi.tutar)}")
                st.rerun()

        with st.expander("Kategoriden emin değil misiniz? MizanAI önersin"):
            st.caption("Model yalnızca **öneri** üretir; kategoriyi siz seçersiniz. Düşük güvenli öneriler "
                       "⚠️ ile işaretlenir.")
            on_metin = st.text_input("Harcama açıklaması", key="oneri_metin",
                                     placeholder="ör. Migros alışverişi")
            on_tutar = st.number_input("Tutar (TL)", min_value=0.0, step=10.0, value=100.0,
                                       format="%.2f", key="oneri_tutar")
            if st.button("Kategori öner", use_container_width=True, disabled=not llm_hazir_mi(),
                         help=None if llm_hazir_mi() else "Bu özellik için .env'de LLM ayarı gerekir."):
                if on_metin.strip():
                    ayar = ayarlari_oku()
                    with st.spinner("Öneriliyor…"):
                        oneri = asyncio.run(kategori_oner(
                            on_metin, on_tutar, GIDER_KATEGORILERI if tur == "gider" else GELIR_KATEGORILERI,
                            istemci_olustur(ayar), ayar.model))
                    kutu = st.warning if oneri.needs_review else st.success
                    kutu(f"**{oneri.kategori.value}** · güven {oneri.guven_skoru:.2f}\n\n{oneri.gerekce}",
                         icon="⚠️" if oneri.needs_review else "💡")
                    if oneri.needs_review:
                        st.caption("Güven eşiğin (0,65) altında — kategoriyi kendiniz doğrulayın.")
                    st.caption("Öneriyi beğendiyseniz yukarıdaki formda aynı kategoriyi seçip kaydedin.")
                else:
                    st.error("Önce bir açıklama yazın.")

        st.divider()
        c1, c2 = st.columns(2)
        if c1.button("Demo verisi yükle", use_container_width=True, help="Son 3 aya ait sentetik kayıtlar"):
            st.toast(f"{db.demo_verisi_yukle(bitis=bugun)} sentetik kayıt eklendi.")
            st.rerun()
        with c2.popover("Tümünü sil", use_container_width=True):
            st.write("Tüm işlem kayıtları kalıcı olarak silinir. Düzenli şablonlar kalır.")
            if st.button("Evet, sil", type="primary"):
                db.tumunu_sil()
                st.rerun()

    with sag:
        st.subheader("Kayıtlar")
        if df.empty:
            arayuz.bos_durum("🧾", "Kayıt yok", "Soldaki formla ilk gelir ya da giderinizi ekleyin.")
        else:
            gorunum = df.sort_values(["tarih", "id"], ascending=False).head(100).copy()
            # Elle girilen kayıtlarda duzenli_id boştur (NaN). Python'da bool(NaN) True döndüğü için
            # düz bir `if x` kontrolü tüm satırları "Düzenli" gösteriyordu; pd.notna ile bakılıyor.
            gorunum["Kaynak"] = gorunum["duzenli_id"].map(
                lambda x: "🔁 Düzenli" if pd.notna(x) else "✍️ Elle")
            gorunum["tarih"] = gorunum["tarih"].dt.strftime("%d.%m.%Y")
            gorunum["tutar"] = gorunum.apply(
                lambda r: ("+" if r["tur"] == "gelir" else "−") + tl(r["tutar"]), axis=1)
            st.dataframe(
                gorunum[["id", "tarih", "tur", "kategori", "tutar", "aciklama", "Kaynak"]].rename(
                    columns={"id": "No", "tarih": "Tarih", "tur": "Tür", "kategori": "Kategori",
                             "tutar": "Tutar", "aciklama": "Açıklama"}),
                hide_index=True, use_container_width=True, height=420)
            st.caption(f"Toplam {len(df)} kayıt · en yeni 100 tanesi gösteriliyor.")

            with st.expander("Kayıt sil"):
                secilen = st.selectbox(
                    "Kayıt no", df.sort_values("id", ascending=False)["id"].tolist(),
                    format_func=lambda i: f"#{i} · {df.loc[df['id'] == i, 'kategori'].iat[0]} · "
                                          f"{tl(df.loc[df['id'] == i, 'tutar'].iat[0])}")
                if st.button("Seçili kaydı sil"):
                    db.islem_sil(int(secilen))
                    st.rerun()


# ----------------------------------------------------------------- 3) düzenli kayıtlar
with sek_duzenli:
    st.caption("Her ay tekrarlayan gelir ve giderlerinizi bir kez tanımlayın; uygulama vadesi geldikçe "
               "kayıtlara otomatik ekler. Taksitli ödemelerde son ayı yazarsanız o aydan sonra eklemeyi durdurur.")
    sol, sag = st.columns([1, 1.7], gap="large")

    with sol:
        st.subheader("Yeni düzenli kayıt")
        d_tur = st.radio("Tür", ["gider", "gelir"], horizontal=True, format_func=str.capitalize, key="duz_tur")
        with st.form("duzenli_formu", clear_on_submit=True):
            ad = st.text_input("Ad", max_chars=80,
                               placeholder="ör. Maaş · Kira · Araba kredisi taksiti")
            d_kategori = st.selectbox("Kategori",
                                      GIDER_KATEGORILERI if d_tur == "gider" else GELIR_KATEGORILERI)
            d_tutar = st.number_input("Aylık tutar (TL)", min_value=0.0, step=100.0, format="%.2f")
            d_gun = st.number_input("Ayın kaçında", min_value=1, max_value=31, value=1,
                                    help="29-31 seçerseniz kısa aylarda ayın son gününe çekilir.")
            b1, b2 = st.columns(2)
            d_bas = b1.text_input("Başlangıç (YYYY-AA)", value=f"{bugun.year}-{bugun.month:02d}")
            suresiz = b2.checkbox("Süresiz", value=(d_tur == "gelir"),
                                  help="Maaş/kira gibi bitiş tarihi olmayan kayıtlar için işaretleyin.")
            d_bit = st.text_input("Bitiş / son taksit ayı (YYYY-AA)", value="", disabled=suresiz,
                                  placeholder="ör. 2027-06")
            d_gonder = st.form_submit_button("Tanımla", type="primary", use_container_width=True)

        if d_gonder:
            try:
                kayit = DuzenliKayit(ad=ad, tur=d_tur, kategori=d_kategori, tutar=d_tutar, ayin_gunu=int(d_gun),
                                     baslangic=d_bas.strip(), bitis=None if suresiz else d_bit.strip() or None)
            except ValidationError as hata:
                for e in hata.errors():
                    alan = e["loc"][0] if e["loc"] else ""
                    st.error(f"**{alan}**: {e['msg'].removeprefix('Value error, ')}")
            else:
                if not suresiz and not kayit.bitis:
                    st.error("Bitiş ayı girin ya da **Süresiz** kutusunu işaretleyin.")
                else:
                    db.duzenli_ekle(kayit)
                    st.success(f"Tanımlandı: {kayit.ozet()}")
                    st.rerun()

    with sag:
        st.subheader("Tanımlı kayıtlar")
        if not sablonlar:
            arayuz.bos_durum("🔁", "Henüz düzenli kayıt yok",
                             "Soldan maaşınızı, kiranızı ya da bir taksidinizi tanımlayın; "
                             "uygulama her ay kendisi işlesin.")
        for k in sablonlar:
            uretilen, toplam = db.duzenli_ilerleme(k)
            sinif = k.tur if k.aktif else "pasif"
            ikon = "💰" if k.tur == "gelir" else ("🧾" if k.aktif else "⏸")
            rozetler = rozet("GELİR", "rz-gelir") if k.tur == "gelir" else rozet("GİDER", "rz-gider")
            if not k.aktif:
                rozetler += " " + rozet("DURAKLATILDI", "rz-pasif")
            sure = (f"{uretilen}/{toplam} taksit işlendi" if toplam
                    else f"süresiz · {uretilen} kayıt işlendi")
            st.markdown(
                f'<div class="mz-satir"><div class="mz-ikon {sinif}">{ikon}</div>'
                f'<div class="mz-satir-govde">'
                f'<div class="mz-satir-ad">{arayuz.kacis(k.ad)} &nbsp;{rozetler}</div>'
                f'<div class="mz-satir-alt">{arayuz.kacis(k.kategori)} · her ayın {k.ayin_gunu}\'i · '
                f'{k.baslangic}{" → " + k.bitis if k.bitis else " →"} · {sure}</div>'
                f'{arayuz.ilerleme_cubugu(uretilen, toplam) if toplam else ""}</div>'
                f'<div class="mz-satir-tutar {k.tur}">'
                f'{"+" if k.tur == "gelir" else "−"}{tl_kisa(k.tutar)}</div></div>',
                unsafe_allow_html=True)
            a1, a2, _ = st.columns([1, 1, 3])
            if a1.button("Duraklat" if k.aktif else "Devam et", key=f"durdur{k.id}",
                         use_container_width=True):
                db.duzenli_durdur(int(k.id or 0), not k.aktif)
                st.rerun()
            with a2.popover("Sil", use_container_width=True):
                st.write(f"**{k.ad}** şablonu silinecek; bundan sonra yeni kayıt üretilmeyecek.")
                if uretilen:
                    st.warning(f"Bu şablon şu ana dek **{uretilen} işlem** üretti. Varsayılan olarak bunlar "
                               "kayıtlarda kalır (gerçekten yapılmış ödemeler). Şablonu yanlış tanımladıysanız "
                               "aşağıdaki kutuyu işaretleyin, yoksa kayıtlarda öksüz satırlar kalır.", icon="⚠️")
                    hepsi = st.checkbox(f"{uretilen} işlemi de sil", key=f"hep{k.id}")
                else:
                    st.caption("Bu şablondan henüz işlem üretilmedi.")
                    hepsi = False
                if st.button("Sil", type="primary", key=f"silonay{k.id}"):
                    db.duzenli_sil(int(k.id or 0), islemleri_de_sil=hepsi)
                    st.rerun()


# ----------------------------------------------------------------- 4) soru-cevap
def cevabi_goster(c: FinansalAnalizCevabi) -> None:
    """Ajan cevabını, grafiği ve şeffaflık bilgilerini çizer."""
    (st.warning if c.needs_review else st.success)(c.ozet, icon="⚠️" if c.needs_review else "✅")
    if c.needs_review:
        st.caption("Bu cevap insan incelemesi gerektiriyor: kendi kayıtlarınızla karşılaştırın.")
    for i, fig in enumerate(grafikleri_olustur(c.grafik_verisi)):
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False},
                        key=f"cevap_grafik_{i}")
    for u in c.uyarilar:
        st.caption(f"ℹ️ {u}")
    with st.expander("Nasıl hesaplandı? (gerekçe ve araç çağrıları)"):
        st.markdown(f"**Gerekçe:** {c.gerekce}")
        st.markdown(f"**Güven:** {c.guven_skoru:.2f} · **Durum:** `{c.durma_sebebi}`")
        for k in c.arac_kayitlari:
            st.markdown(f"**Adım {k.adim} · `{k.arac}`** `{k.argumanlar}` · {k.sure_ms} ms")
            st.json(k.sonuc, expanded=False)


with sek_sor:
    st.caption("Sorular kayıtlı verileriniz üzerinde cevaplanır. Sayıları model değil, hesaplama araçları üretir.")
    cols = st.columns(len(ORNEK_SORULAR))
    for col, ornek in zip(cols, ORNEK_SORULAR):
        if col.button(ornek, use_container_width=True):
            st.session_state["soru"] = ornek
    soru = st.text_input("Sorunuz", key="soru", placeholder="ör. Bu ay geçen aydan kaç lira fazla harcadım?")
    sorulan = st.session_state.get("soru_sayisi", 0)
    limit_doldu = HERKESE_ACIK and sorulan >= OTURUM_SORU_LIMITI
    if HERKESE_ACIK:
        st.caption(f"Demo kotası: bu oturumda {OTURUM_SORU_LIMITI - sorulan if not limit_doldu else 0} "
                   f"model sorusu hakkınız kaldı; dolunca cevaplar kural tabanlı modla verilir.")
    if st.button("Sor", type="primary") and soru.strip():
        st.session_state["soru_sayisi"] = sorulan + 1
        with st.spinner("Hesaplanıyor…"):
            if llm_hazir_mi() and not limit_doldu:
                ayar = ayarlari_oku()
                butce = Butce(girdi_fiyat=ayar.girdi_fiyat, cikti_fiyat=ayar.cikti_fiyat)
                cevap = asyncio.run(analiz_et(soru, df, istemci_olustur(ayar), ayar.model, butce, bugun))
                st.session_state["butce"] = butce.ozet()
            else:
                cevap = cevrimdisi_analiz(soru, df, bugun)
                st.session_state["butce"] = None
        st.session_state["cevap"] = cevap
    if "cevap" in st.session_state:
        cevabi_goster(st.session_state["cevap"])
        if st.session_state.get("butce"):
            b = st.session_state["butce"]
            st.caption(f"{b['adim']} model adımı · {b['token']} token · ${b['usd']:.5f} · {b['sure_sn']} sn")


# ----------------------------------------------------------------- 5) gizlilik ve veri (KVKK)
with sek_gizlilik:
    SAKLAMA_YERI = ("bu tarayıcı oturumuna özel geçici bir SQLite dosyasında tutulur; diğer ziyaretçiler "
                    "göremez" if HERKESE_ACIK else
                    "ortamdaki yerel bir SQLite dosyasında (`data/mizan.db`) tutulur")
    SAKLAMA_SURESI = ("Herkese açık demoda oturum dosyası en geç 24 saat içinde otomatik silinir."
                      if HERKESE_ACIK else "Veriler siz silene kadar saklanır; otomatik bir süre uygulanmaz.")
    st.subheader("Aydınlatma metni")
    st.markdown(f"""
**Veri sorumlusu.** Bu uygulama bir ders projesi prototipidir; verileriniz yalnızca uygulamanın çalıştığı
{SAKLAMA_YERI}, üçüncü taraflara satılmaz veya aktarılmaz.

**İşlenen veriler.** Girdiğiniz işlem tarihi, türü, kategorisi, tutarı ve serbest metin açıklaması ile
düzenli kayıt şablonları. Hesap açılmadığı için ad, e-posta, telefon gibi kimlik verisi *istenmez*.

**Otomatik maskeleme (veri minimizasyonu).** Açıklama ve şablon adı alanlarına yazdığınız TCKN, IBAN, kart
numarası, telefon ve e-posta adresi **kaydedilmeden önce** düzenli ifadelerle maskelenir (`[TCKN]`, `[IBAN]`…).
Maskeleme yalnızca veritabanını değil, dil modeline giden metni ve izleri de kapsar.

**Yurt dışına aktarım.** Soru sorduğunuzda sorunuz ve araç sonuçları, seçtiğiniz LLM sağlayıcısının
(Google, OpenRouter, Groq) sunucularına gider. Sağlayıcı yurt dışındaysa bu bir yurt dışı aktarımdır;
maskeleme bu nedenle model çağrısından **önce** uygulanır. Yerel Ollama seçilirse hiçbir veri dışarı çıkmaz.

**Saklama süresi.** {SAKLAMA_SURESI} Bu sekmeden istediğiniz an tamamını silebilirsiniz.

**Haklarınız (KVKK md. 11).** Verilerinize erişme, düzeltme, silme ve makine okunur biçimde alma
haklarınızı aşağıdaki düğmelerle doğrudan kullanabilirsiniz. Düzeltme için ilgili kaydı silip yeniden
girebilirsiniz.

**Kapsam dışı.** Bu sistem kredi değerliliği değerlendirmesi yapmaz (EU AI Act Ek III kapsamında yüksek
riskli sayılacak kullanım), yatırım tavsiyesi vermez ve para transferi gerçekleştirmez. Olağan dışı olarak
işaretlenen harcamalar bir dolandırıcılık iddiası değildir.
    """)

    st.divider()
    st.subheader("Verilerinizi yönetin")
    g1, g2 = st.columns(2)
    with g1:
        st.markdown("**Dışa aktar** — tüm kayıtlarınızın makine okunur kopyası (KVKK md. 11/b-d).")
        disa = db.verileri_disa_aktar()
        st.download_button(
            "📥 Verilerimi JSON olarak indir",
            data=json.dumps(disa, ensure_ascii=False, indent=2).encode("utf-8"),
            file_name=f"mizanai_verilerim_{bugun.isoformat()}.json", mime="application/json",
            use_container_width=True)
        st.caption(f"{disa['islem_sayisi']} işlem · {disa['duzenli_kayit_sayisi']} düzenli kayıt")
    with g2:
        st.markdown("**Sil** — saklanan her şeyi kalıcı olarak kaldırır (KVKK md. 7 ve md. 11/e).")
        with st.popover("🗑️ Tüm verilerimi sil", use_container_width=True):
            st.write("İşlem kayıtlarının **ve** düzenli şablonların tamamı kalıcı olarak silinecek. "
                     "Bu işlem geri alınamaz.")
            if st.button("Evet, hepsini sil", type="primary"):
                for k in db.duzenli_getir():
                    db.duzenli_sil(int(k.id or 0), islemleri_de_sil=True)
                db.tumunu_sil()
                st.success("Tüm verileriniz silindi.")
                st.rerun()
