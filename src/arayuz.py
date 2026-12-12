"""
MizanAI · src/arayuz.py — Arayüzün görsel bileşenleri (CSS, başlık çubuğu, kartlar).

Sunum katmanının yalnızca *görünüm* kısmı burada toplanır; `app.py` iş akışını kurar, bu modül onu giydirir.
Vurgu renkleri `src/charts.py` ile aynı paletten gelir, böylece kartlar ve grafikler tek dil konuşur.

**Tema:** Yüzey, kenarlık ve ikincil metin renkleri mutlak değerlerle değil, Streamlit'in o an kullandığı
yazı renginden (`currentColor`) `color-mix` ile türetilir; ana metin rengi hiç verilmez, miras alınır.
Böylece açık/koyu hangi temada çizilirse çizilsin bileşenler kendiliğinden uyar.

Bu yol iki başarısız denemeden sonra seçildi: (1) CSS'te `prefers-color-scheme` kullanmak — işletim
sistemi tercihine bakar, Streamlit ise kendi ayarına; (2) temayı `st.context.theme` ile Python'dan okumak
— o da tarayıcı tercihini bildirirken Streamlit açık tema çizebiliyor. Her iki durumda da koyu kart
üzerinde koyu yazı gibi okunamaz sonuçlar çıktı. Renk tek kaynaktan, boyama anında türetilince sorun
yapısal olarak ortadan kalkıyor.
"""
from __future__ import annotations

import html
from datetime import date

import streamlit as st

from src.charts import GELIR, GIDER, MAVI
from src.zaman import simdi

GUN_ADI_TR: dict[int, str] = {0: "Pazartesi", 1: "Salı", 2: "Çarşamba", 3: "Perşembe", 4: "Cuma",
                              5: "Cumartesi", 6: "Pazar"}
AY_ADI_TR: dict[int, str] = {1: "Ocak", 2: "Şubat", 3: "Mart", 4: "Nisan", 5: "Mayıs", 6: "Haziran",
                             7: "Temmuz", 8: "Ağustos", 9: "Eylül", 10: "Ekim", 11: "Kasım", 12: "Aralık"}

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

:root {{
  --mz-mavi: {MAVI};
  --mz-gelir: {GELIR};
  --mz-gider: {GIDER};
  /* Tema-bağımsız: hepsi o anki yazı renginden türer, dolayısıyla açık/koyu farkı kendiliğinden işler. */
  --mz-yuzey:  color-mix(in srgb, currentColor 3.5%, transparent);
  --mz-yuzey2: color-mix(in srgb, currentColor 7%, transparent);
  --mz-kenar:  color-mix(in srgb, currentColor 13%, transparent);
  --mz-kenar2: color-mix(in srgb, currentColor 22%, transparent);
  --mz-soluk:  color-mix(in srgb, currentColor 58%, transparent);
  --mz-golge: 0 1px 2px color-mix(in srgb, currentColor 5%, transparent);
}}

html, body, [class*="st-"], button, input, textarea, select {{
  font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
}}
/* Streamlit'in Material ikonları ligatürle çizilir; yazı tipi kuralı onları ezerse düğmelerde
   "expand_more" gibi ham metin görünür. İkon fontunu geri veriyoruz. */
[data-testid="stIconMaterial"], .material-icons, .material-symbols-rounded,
[class*="material-symbols"], [class*="material-icons"] {{
  font-family: 'Material Symbols Rounded', 'Material Icons' !important;
}}
.block-container {{ padding-top: 1.4rem; padding-bottom: 3rem; max-width: 1380px; }}
h1, h2, h3 {{ letter-spacing: -.02em; font-weight: 650; }}
#MainMenu, footer, header[data-testid="stHeader"] {{ visibility: hidden; height: 0; }}

/* ---------------- başlık çubuğu ---------------- */
.mz-bar {{
  display: flex; align-items: center; justify-content: space-between; gap: 1rem;
  padding: .9rem 1.3rem; margin-bottom: 1.1rem;
  background: var(--mz-yuzey); border: 1px solid var(--mz-kenar);
  border-radius: 16px; box-shadow: var(--mz-golge);
}}
.mz-marka {{ display: flex; align-items: center; gap: .85rem; }}
.mz-logo {{
  width: 42px; height: 42px; border-radius: 12px; display: grid; place-items: center;
  background: linear-gradient(135deg, var(--mz-mavi), #5aa0ef); font-size: 1.3rem;
  box-shadow: 0 2px 8px color-mix(in srgb, var(--mz-mavi) 32%, transparent);
}}
.mz-ad {{ font-size: 1.35rem; font-weight: 700; line-height: 1.1; letter-spacing: -.02em; }}
.mz-slogan {{ font-size: .78rem; color: var(--mz-soluk); }}
.mz-tarih {{ text-align: right; line-height: 1.22; }}
.mz-tarih-gun {{ font-size: .8rem; font-weight: 600; color: var(--mz-soluk); }}
.mz-tarih-saat {{ font-size: 1.5rem; font-weight: 700; letter-spacing: -.02em;
                  font-variant-numeric: tabular-nums; }}

/* ---------------- gösterge kartları ---------------- */
.mz-kartlar {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: .85rem; }}
.mz-kart {{
  background: var(--mz-yuzey); border: 1px solid var(--mz-kenar); border-radius: 14px;
  padding: 1rem 1.15rem; box-shadow: var(--mz-golge); position: relative; overflow: hidden;
}}
.mz-kart::before {{ content:""; position:absolute; left:0; top:0; bottom:0; width:3px;
                    background: var(--mz-mavi); }}
.mz-kart.gelir::before {{ background: var(--mz-gelir); }}
.mz-kart.gider::before {{ background: var(--mz-gider); }}
.mz-kart.notr::before  {{ background: var(--mz-kenar2); }}
.mz-kart-baslik {{ font-size: .73rem; font-weight: 600; letter-spacing: .06em; text-transform: uppercase;
                   color: var(--mz-soluk); }}
.mz-kart-deger {{ font-size: 1.7rem; font-weight: 700; margin-top: .3rem; letter-spacing: -.03em;
                  font-variant-numeric: tabular-nums; }}
.mz-kart-alt {{ font-size: .76rem; color: var(--mz-soluk); margin-top: .25rem; }}
.mz-delta {{ display: inline-flex; align-items: center; gap: .2rem; font-size: .76rem; font-weight: 600;
             padding: .12rem .45rem; border-radius: 999px; margin-top: .35rem; }}
.mz-delta.artis  {{ background: color-mix(in srgb, var(--mz-gider) 16%, transparent); color: var(--mz-gider); }}
.mz-delta.azalis {{ background: color-mix(in srgb, var(--mz-gelir) 16%, transparent); color: var(--mz-gelir); }}
.mz-delta.sabit  {{ background: var(--mz-yuzey2); color: var(--mz-soluk); }}

/* ---------------- liste kartları ---------------- */
.mz-satir {{
  background: var(--mz-yuzey); border: 1px solid var(--mz-kenar); border-radius: 14px;
  padding: .9rem 1.05rem; margin-bottom: .55rem; box-shadow: var(--mz-golge);
  display: flex; align-items: center; gap: .9rem;
}}
.mz-ikon {{ width: 38px; height: 38px; border-radius: 11px; display: grid; place-items: center;
            font-size: 1.05rem; flex-shrink: 0; background: var(--mz-yuzey2); }}
.mz-ikon.gelir {{ background: color-mix(in srgb, var(--mz-gelir) 14%, transparent); }}
.mz-ikon.gider {{ background: color-mix(in srgb, var(--mz-gider) 14%, transparent); }}
.mz-ikon.pasif {{ filter: grayscale(1); opacity: .65; }}
.mz-satir-govde {{ flex: 1; min-width: 0; }}
.mz-satir-ad {{ font-weight: 600; font-size: .96rem; }}
.mz-satir-alt {{ font-size: .78rem; color: var(--mz-soluk); margin-top: .12rem; }}
.mz-satir-tutar {{ font-weight: 700; font-size: 1.02rem; white-space: nowrap;
                   font-variant-numeric: tabular-nums; }}
.mz-satir-tutar.gelir {{ color: var(--mz-gelir); }}
.mz-satir-tutar.gider {{ color: var(--mz-gider); }}
.mz-ilerleme {{ height: 5px; border-radius: 999px; background: var(--mz-kenar); margin-top: .45rem;
                overflow: hidden; }}
.mz-ilerleme > span {{ display: block; height: 100%; border-radius: 999px; background: var(--mz-mavi); }}

/* ---------------- rozetler, şeritler, boş durum ---------------- */
.mz-rozet {{ display: inline-block; font-size: .68rem; font-weight: 700; padding: .14rem .5rem;
             border-radius: 999px; letter-spacing: .04em; }}
.rz-gelir {{ background: color-mix(in srgb, var(--mz-gelir) 18%, transparent); color: var(--mz-gelir); }}
.rz-gider {{ background: color-mix(in srgb, var(--mz-gider) 18%, transparent); color: var(--mz-gider); }}
.rz-pasif {{ background: var(--mz-yuzey2); color: var(--mz-soluk); }}
.mz-bilgi {{ background: color-mix(in srgb, var(--mz-mavi) 9%, transparent);
             border-left: 3px solid var(--mz-mavi); border-radius: 0 10px 10px 0;
             padding: .65rem .95rem; margin: .9rem 0; font-size: .86rem; }}
.mz-bos {{ text-align: center; padding: 2.6rem 1rem; border: 1px dashed var(--mz-kenar2);
           border-radius: 16px; color: var(--mz-soluk); background: var(--mz-yuzey); }}
.mz-bos-ikon {{ font-size: 2rem; display: block; margin-bottom: .5rem; opacity: .75; }}
.mz-bolum {{ font-size: .76rem; font-weight: 700; letter-spacing: .07em; text-transform: uppercase;
             color: var(--mz-soluk); margin: 1.2rem 0 .5rem; }}

/* ---------------- Streamlit bileşenlerinin rötuşu ---------------- */
div[data-baseweb="tab-list"] {{ gap: .3rem; border-bottom: 1px solid var(--mz-kenar); }}
button[data-baseweb="tab"] {{ font-size: .92rem; font-weight: 550; padding: .45rem 1rem;
                              border-radius: 10px 10px 0 0; }}
div[data-testid="stForm"] {{ background: var(--mz-yuzey); border: 1px solid var(--mz-kenar);
                             border-radius: 14px; padding: 1.15rem 1.25rem; box-shadow: var(--mz-golge); }}
.stButton button, .stDownloadButton button {{ border-radius: 10px; font-weight: 550; }}
div[data-testid="stDataFrame"] {{ border: 1px solid var(--mz-kenar); border-radius: 12px; overflow: hidden; }}
section[data-testid="stSidebar"] {{ border-right: 1px solid var(--mz-kenar); }}
div[data-testid="stExpander"] {{ border: 1px solid var(--mz-kenar); border-radius: 12px; }}
</style>
"""


def kacis(metin: object) -> str:
    """Kullanıcıdan gelen metni HTML'e gömmeden önce güvenli hale getirir.

    Kartlar `unsafe_allow_html=True` ile çizildiği için, serbest metin alanlarına (düzenli kayıt adı gibi)
    yazılan `<img src=x onerror=...>` benzeri bir içerik doğrudan çalışırdı. Uygulamada kullanıcı ayrımı
    olmadığından — herkes aynı veritabanını görür — bu, kalıcı (stored) bir XSS'e karşılık gelir.
    Yalnızca kullanıcı verisi için kullanılır; şablonlardaki kasıtlı HTML'e dokunulmaz.
    """
    return html.escape(str(metin), quote=True)


def stil_yukle() -> None:
    """Uygulamanın CSS'ini sayfaya enjekte eder (app.py'de bir kez çağrılır)."""
    st.markdown(CSS, unsafe_allow_html=True)


def tarih_metni(g: date) -> str:
    """4 Aralık 2026 · Cuma"""
    return f"{g.day} {AY_ADI_TR[g.month]} {g.year} · {GUN_ADI_TR[g.weekday()]}"


@st.fragment(run_every="1s")
def _saat(bugun: date) -> None:
    """Saniyede bir yenilenen tarih-saat bloğu.

    `st.fragment` yalnızca bu parçayı yeniler, sayfanın tamamını değil. Daha önce denenen `components.html`
    çözümü ayrı bir iframe açtığı için sayfanın renklerini miras alamıyor ve temayla uyumsuz kalıyordu.
    """
    st.markdown(f'<div class="mz-tarih"><div class="mz-tarih-gun">{tarih_metni(bugun)}</div>'
                f'<div class="mz-tarih-saat">{simdi().strftime("%H:%M:%S")}</div></div>',
                unsafe_allow_html=True)


def baslik_cubugu(bugun: date) -> None:
    """Marka, slogan ve canlı saat içeren üst çubuğu çizer."""
    with st.container(border=False):
        sol, sag = st.columns([3, 1.1], vertical_alignment="center")
        with sol:
            st.markdown(
                '<div class="mz-marka">'
                '  <div class="mz-logo">⚖️</div>'
                '  <div><div class="mz-ad">MizanAI</div>'
                '       <div class="mz-slogan">Harcamalarınızı anlatan Türkçe karar destek asistanı</div>'
                '  </div></div>', unsafe_allow_html=True)
        with sag:
            _saat(bugun)
    st.markdown('<div style="height:1px;background:var(--mz-kenar);margin:.9rem 0 1.1rem"></div>',
                unsafe_allow_html=True)


def gosterge_karti(baslik: str, deger: str, *, tur: str = "notr", alt: str = "",
                   delta: str = "", delta_yon: str = "sabit") -> str:
    """Tek bir gösterge kartının HTML'ini üretir (st.metric'ten daha fazla biçim denetimi için)."""
    ok = {"artis": "↑", "azalis": "↓", "sabit": "→"}[delta_yon]
    delta_html = f'<div class="mz-delta {delta_yon}">{ok} {delta}</div>' if delta else ""
    alt_html = f'<div class="mz-kart-alt">{alt}</div>' if alt else ""
    return (f'<div class="mz-kart {tur}"><div class="mz-kart-baslik">{baslik}</div>'
            f'<div class="mz-kart-deger">{deger}</div>{delta_html}{alt_html}</div>')


def kartlari_ciz(kartlar: list[str]) -> None:
    """Gösterge kartlarını duyarlı bir ızgarada çizer."""
    st.markdown(f'<div class="mz-kartlar">{"".join(kartlar)}</div>', unsafe_allow_html=True)


def ilerleme_cubugu(uretilen: int, toplam: int) -> str:
    """Taksit ilerlemesini kart içinde çizen ince çubuk (st.progress kartın dışında kalıyordu)."""
    oran = min(uretilen / toplam, 1.0) if toplam else 0.0
    return f'<div class="mz-ilerleme"><span style="width:{oran * 100:.1f}%"></span></div>'


def bos_durum(ikon: str, baslik: str, aciklama: str) -> None:
    """Veri yokken gösterilen boş durum kutusu."""
    st.markdown(f'<div class="mz-bos"><span class="mz-bos-ikon">{ikon}</span>'
                f'<b>{baslik}</b><br><span style="font-size:.86rem">{aciklama}</span></div>',
                unsafe_allow_html=True)


def bilgi_seridi(metin: str) -> None:
    """Vurgulu açıklama şeridi."""
    st.markdown(f'<div class="mz-bilgi">{metin}</div>', unsafe_allow_html=True)


def bolum_basligi(metin: str) -> None:
    """Küçük, büyük harfli bölüm ayracı."""
    st.markdown(f'<div class="mz-bolum">{metin}</div>', unsafe_allow_html=True)


def son_guncelleme() -> str:
    """Sayfanın en son ne zaman hesaplandığı (sunucu saati)."""
    return simdi().strftime("%H:%M:%S")
