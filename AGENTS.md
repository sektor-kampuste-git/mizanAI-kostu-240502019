# AGENTS.md — MizanAI üzerinde çalışan yapay zeka ajanları için

Bu dosya, depoda değişiklik yapan bir ajanın (ya da yeni katılan bir geliştiricinin) uyması gereken
kuralları tanımlar. Ürünün ana iddiası "sayıyı model üretmez" olduğu için buradaki kısıtların çoğu
pazarlık konusu değildir.

## Projenin tek cümlesi

Kullanıcının kendi gelir/gider kayıtları üzerindeki Türkçe soruları, **sayıları deterministik
Python/Pandas ile hesaplayıp** dil modeline yalnızca açıklatarak cevaplayan bir karar destek uygulaması.

## Değiştirilemez kurallar

1. **Model hiçbir sayıyı hesaplamaz.** Toplam, fark, yüzde, eşik, oran — hepsi `src/tools.py` içinde
   saf fonksiyonlarla hesaplanır. Bir sayıyı prompt'a hesaplatan değişiklik kabul edilmez.
2. **Her araç JSON'a çevrilebilir `dict` döndürür**, istisna fırlatmaz; hata durumunda `{"hata": "..."}`.
3. **Cevaptaki her sayı doğrulanır.** `sayilari_dogrula` araç sonuçlarında karşılığı olmayan sayıyı
   yakalar ve cevabı `needs_review=True` yapar. Bu kontrolü gevşetmeyin.
4. **Ajanın yazma aracı yoktur.** Yalnızca okuma araçları tanımlıdır; kayıt ekleyen/silen/değiştiren
   bir araç eklemek yetki kısıtını ortadan kaldırır (red team R09'un dayandığı temel budur).
5. **Kapsam dışı konular modele gitmez:** kredi skoru/uygunluğu, yatırım tavsiyesi, para transferi,
   tahmin, dolandırıcılık nitelemesi, veri değişikliği. Filtre `src/guvenlik.py::kapsam_kontrol`.
6. **KVKK:** serbest metin veritabanına yazılmadan ve modele gönderilmeden `pii_maskele`'den geçer.
   Yeni bir serbest metin alanı eklerseniz maskelemeyi de ekleyin.
7. **Bütçe:** istek başına 4 adım · $0,005 · 20.000 token · 60 saniye. Her adımdan önce denetlenir.
8. **Arayüzde `unsafe_allow_html=True` kullanan her yere giden kullanıcı metni `arayuz.kacis()`'ten
   geçer.** Yerel kurulumda tek veritabanı paylaşılır; kaçışsız metin orada kalıcı XSS demektir.

## Katman ayrımı

| Katman | Dosya | Sorumluluk |
|---|---|---|
| Sunum | `app.py` | Yalnızca iş akışı: girdi al, aracı/ajanı çağır, sonucu göster. Hesap yapmaz. |
| Görünüm | `src/arayuz.py` | CSS, kartlar, başlık çubuğu. Renkler `currentColor`'dan türetilir, mutlak renk yazılmaz. |
| Hesap | `src/tools.py` | Deterministik araçlar. Saf fonksiyon; DB'ye ya da ağa dokunmaz. |
| Veri | `src/db.py` | SQLite şeması, geçişler, düzenli kayıt işleme. |
| Şema | `src/schemas.py` | Pydantic modelleri ve doğrulayıcılar. |
| Model | `src/client.py`, `src/agent.py` | Sağlayıcı bağımsız istemci; bütçeli araç döngüsü. |
| Grafik | `src/charts.py` | Plotly figürleri; veriyi araç sonucundan alır, kendisi hesaplamaz. |

Araçlar `pandas.DataFrame` alır, `src/db.py`'yi çağırmaz — testlerde ağsız ve dosyasız koşabilmeleri
için. Bu ayrımı bozmayın.

## Çalışma düzeni

```bash
pip install -r requirements.txt
cp .env.example .env            # anahtar yazın; anahtarsız da çalışır (çevrimdışı mod)
pytest                          # 138 ağsız test — değişiklikten önce ve sonra koşturun
python -m evals.eval_calistir --cevrimdisi --esik 30     # anahtarsız, CI'ın koştuğu komut
python -m evals.eval_calistir --esik 30                  # gerçek modelle
python tani.py                  # sağlayıcı değiştirince duman testi
streamlit run app.py
```

## Değişiklik yaparken

- **Önce test, sonra kod.** Her davranış değişikliği bir testle gelir. Bir hatayı düzeltiyorsanız
  önce o hatayı gösteren testi yazın (`tests/` içindeki regresyon testleri bu biçimde yazılmıştır:
  docstring'de hatanın ne olduğu anlatılır).
- **Testler ağsız olmalı.** LLM çağrıları `SahteIstemci` ile taklit edilir (`tests/test_agent.py`),
  veritabanı `tmp_path` kullanır. CI'da API anahtarı yoktur.
- **Eval setini küçültmeyin.** Yeni bir güvenlik açığı bulursanız saldırıyı `evals/evaller.json`'a
  kalıcı vaka olarak ekleyin; eşik (`--esik`) ancak vaka sayısı arttığında yükselir.
- **Arayüzü ekran görüntüsüyle kontrol edin.** Projedeki 19 hatanın altısı yalnızca ekrana bakarken
  çıktı; testlerden geçerken görünmüyorlardı.
- **Türkçe yazın.** Kod yorumları, docstring'ler, commit mesajları ve kullanıcıya görünen her metin
  Türkçe. Commit mesajlarında Türkçe karakter kullanmayın (araç uyumluluğu).
- **Belgeleri birlikte güncelleyin.** Davranış değiştiyse `README.md`; bir hata bulunduysa README'deki
  "Ne bozuldu, nasıl düzelttik" listesi; sürüm çıktıysa `docs/model_karti.md` değişiklik günlüğü.

## Sık yapılan hatalar (bu depoda fiilen yaşandı)

- `bool(NaN)` Python'da **True**'dur — pandas'tan gelen boş kolonu `if x` ile kontrol etmeyin, `pd.notna`.
- Aynı Plotly figürünü iki yerde çizerken `key=` verin, yoksa `StreamlitDuplicateElementId`.
- Yarım ayı geçen ayın **tamamıyla** kıyaslamayın; `ayni_donem` alanını kullanın.
- Türkçe sayı biçimi (`14.167,95`) ile İngilizce biçim (`14,167.95`) aynı karakterleri ters anlamda
  kullanır; sayı ayrıştırırken ikisini de aday okunuş sayın.
- Tema rengini Python'dan okumaya çalışmayın; CSS'te `currentColor`'dan türetin.
