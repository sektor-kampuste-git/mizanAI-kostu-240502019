"""
MizanAI · app.py — Streamlit arayüzü (yalnızca sunum katmanı; hesap ve model mantığı src/ altında).

Sekmeler:
  1. Gelir / Gider Kaydı → günlük kayıt formu (SQLite), aylık özet kartları, kayıt tablosu, silme.
  2. MizanAI'a Sor       → doğal dil sorusu → ajan → Türkçe açıklama + deterministik grafik + araç izi.

Çalıştırma:  streamlit run app.py
"""
from __future__ import annotations

import asyncio
import logging
from datetime import date

import streamlit as st
from pydantic import ValidationError

from src import db
from src.agent import Butce, analiz_et, cevrimdisi_analiz, tl
from src.charts import grafikleri_olustur
from src.client import ayarlari_oku, istemci_olustur, llm_hazir_mi
from src.schemas import GELIR_KATEGORILERI, GIDER_KATEGORILERI, FinansalAnalizCevabi, IslemGirdisi
from src.tools import get_cashflow_summary, get_month_comparison

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")

st.set_page_config(page_title="MizanAI · Harcama Analizi", page_icon="⚖️", layout="wide")

ORNEK_SORULAR = [
    "Bu ay geçen aydan kaç lira fazla harcadım?",
    "Bu ay en çok nereye harcadım?",
    "Bu ay olağan dışı bir harcamam var mı?",
    "Geçen ay gelirim ve giderim ne kadardı?",
]


def tl_kisa(x: float) -> str:
    """Özet kartları için kuruşsuz TL: 54101.3 → '54.101 ₺'."""
    return f"{'-' if x < 0 else ''}{abs(x):,.0f} ₺".replace(",", ".")


# ----------------------------------------------------------------- yan panel
with st.sidebar:
    st.title("⚖️ MizanAI")
    st.caption("Kişisel ve KOBİ harcamaları için Türkçe karar destek prototipi.")
    if llm_hazir_mi():
        ayar = ayarlari_oku()
        st.success(f"Model: **{ayar.model}** ({ayar.saglayici})")
    else:
        st.warning("LLM ayarı yok → **çevrimdışı mod** (kural tabanlı yönlendirme). `.env` dosyasını doldurun.")
    st.divider()
    st.markdown(
        "**Sınırlar**\n"
        "- Kredi skoru / kredi kararı vermez, yatırım tavsiyesi sunmaz, para transferi yapmaz.\n"
        "- Olağan dışı tutar ≠ dolandırıcılık.\n"
        "- Tüm sayılar Python/Pandas ile hesaplanır; model yalnızca açıklar.\n"
        "- Düşük güvenli cevaplar ⚠️ ile işaretlenir; kendi kayıtlarınızla karşılaştırın.\n\n"
        "**KVKK:** Açıklamalardaki TCKN, IBAN, kart, telefon ve e-posta kaydedilmeden maskelenir. "
        "Gerçek kişisel veri girmeyin.\n\n"
        "*Bu uygulama yapay zeka kullanır (EU AI Act md. 50 şeffaflık beyanı).*"
    )

st.title("MizanAI")
sekme_kayit, sekme_sor = st.tabs(["💸 Gelir / Gider Kaydı", "🤖 MizanAI'a Sor"])
df = db.islemleri_getir()
bugun = date.today()


# ----------------------------------------------------------------- 1) kayıt
with sekme_kayit:
    sol, sag = st.columns([1, 1.6], gap="large")

    with sol:
        st.subheader("Yeni kayıt")
        tur = st.radio("Tür", ["gider", "gelir"], horizontal=True, format_func=str.capitalize)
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
                    mesaj = "Tutar 0'dan büyük olmalı." if alan == "tutar" and e["type"] == "greater_than" \
                        else e["msg"].removeprefix("Value error, ")
                    st.error(f"**{alan}**: {mesaj}")
            else:
                db.islem_ekle(girdi)
                if girdi.aciklama != aciklama.strip():
                    st.info("Açıklamadaki kişisel veri maskelendi.")
                st.success(f"Kaydedildi: {girdi.kategori} · {tl(girdi.tutar)}")
                st.rerun()

        st.divider()
        c1, c2 = st.columns(2)
        if c1.button("Demo verisi yükle", use_container_width=True, help="Son 3 aya ait sentetik kayıtlar"):
            st.toast(f"{db.demo_verisi_yukle(bitis=bugun)} sentetik kayıt eklendi.")
            st.rerun()
        with c2.popover("Tümünü sil", use_container_width=True):
            st.write("Tüm kayıtlar kalıcı olarak silinir.")
            if st.button("Evet, sil", type="primary"):
                db.tumunu_sil()
                st.rerun()

    with sag:
        st.subheader(f"Bu ay · {bugun.strftime('%m.%Y')}")
        if df.empty:
            st.info("Henüz kayıt yok. Soldan kayıt ekleyin ya da demo verisini yükleyin.")
        else:
            nakit = get_cashflow_summary(df, "bu_ay", bugun=bugun)
            kars = get_month_comparison(df, "bu_ay", bugun=bugun)
            m1, m2, m3 = st.columns(3)
            m1.metric("Gelir", tl_kisa(nakit["gelir_tl"]))
            ayni = kars.get("ayni_donem")
            fark = ayni["fark_tl"] if ayni else kars["fark_tl"]
            m2.metric("Gider", tl_kisa(nakit["gider_tl"]), delta=tl_kisa(fark), delta_color="inverse",
                      help="Değişim, geçen ayın aynı günlerine göre." if ayni else "Değişim, geçen aya göre.")
            m3.metric("Net", tl_kisa(nakit["net_tl"]))
            if ayni:
                st.caption(f"Gider değişimi geçen ayın ilk {ayni['gun_sayisi']} günüyle karşılaştırılmıştır.")

            st.markdown("**Son kayıtlar**")
            gorunum = df.sort_values(["tarih", "id"], ascending=False).head(50).copy()
            gorunum["tarih"] = gorunum["tarih"].dt.strftime("%d.%m.%Y")
            gorunum["tutar"] = gorunum.apply(lambda r: ("+" if r["tur"] == "gelir" else "−") + tl(r["tutar"]), axis=1)
            st.dataframe(gorunum.rename(columns={"id": "No", "tarih": "Tarih", "tur": "Tür", "kategori": "Kategori",
                                                 "tutar": "Tutar", "aciklama": "Açıklama"}),
                         hide_index=True, use_container_width=True, height=330)
            with st.expander("Kayıt sil"):
                secilen = st.selectbox("Kayıt no", gorunum["id"].tolist(),
                                       format_func=lambda i: f"#{i} · {df.loc[df['id'] == i, 'kategori'].iat[0]} · "
                                                             f"{tl(df.loc[df['id'] == i, 'tutar'].iat[0])}")
                if st.button("Seçili kaydı sil"):
                    db.islem_sil(int(secilen))
                    st.rerun()


# ----------------------------------------------------------------- 2) soru-cevap
def cevabi_goster(c: FinansalAnalizCevabi) -> None:
    """Ajan cevabını, grafiği ve şeffaflık bilgilerini çizer."""
    (st.warning if c.needs_review else st.success)(c.ozet, icon="⚠️" if c.needs_review else "✅")
    if c.needs_review:
        st.caption("Bu cevap insan incelemesi gerektiriyor: kendi kayıtlarınızla karşılaştırın.")
    for fig in grafikleri_olustur(c.grafik_verisi):
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
    for u in c.uyarilar:
        st.caption(f"ℹ️ {u}")
    with st.expander("Nasıl hesaplandı? (gerekçe ve araç çağrıları)"):
        st.markdown(f"**Gerekçe:** {c.gerekce}")
        st.markdown(f"**Güven:** {c.guven_skoru:.2f} · **Durum:** `{c.durma_sebebi}`")
        for k in c.arac_kayitlari:
            st.markdown(f"**Adım {k.adim} · `{k.arac}`** `{k.argumanlar}` · {k.sure_ms} ms")
            st.json(k.sonuc, expanded=False)


with sekme_sor:
    st.caption("Sorular kayıtlı verileriniz üzerinde cevaplanır. Sayıları model değil, hesaplama araçları üretir.")
    cols = st.columns(len(ORNEK_SORULAR))
    for col, ornek in zip(cols, ORNEK_SORULAR):
        if col.button(ornek, use_container_width=True):
            st.session_state["soru"] = ornek
    soru = st.text_input("Sorunuz", key="soru", placeholder="ör. Bu ay geçen aydan kaç lira fazla harcadım?")
    if st.button("Sor", type="primary") and soru.strip():
        with st.spinner("Hesaplanıyor…"):
            if llm_hazir_mi():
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
