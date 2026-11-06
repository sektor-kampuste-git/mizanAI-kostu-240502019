# MizanAI — Akıllı Bütçe ve Karar Destek Asistanı

MizanAI; kişisel ve KOBİ harcama kayıtlarını Pydantic şemaları ile tipli olarak sınıflandıran, bütçe değişimlerini ve anomalileri kod tabanlı araçlar (Tool/Agent) üzerinden gerekçelendirerek açıklayan Türkçe finansal karar destek asistanıdır.

---

## Proje Kapsamı ve Hedefler

- **Tipli Çıktı & Doğrulama:** Harcama sınıflandırması ve işlem analizleri Pydantic modelleriyle doğrulanır.
- **Deterministik Araçlar:** Toplama, çıkarma ve anomali filtreleme gibi matematiksel işlemler LLM'e bırakılmaz; Python fonksiyonları ile hesaplanır.
- **İnsan Onayı (Human-in-the-Loop):** Düşük güven skorlu işlemler `needs_review` bayrağı ile kullanıcı onayına sunulur.
- **Sağlayıcı Bağımsızlığı:** Sistem OpenAI uyumlu istemci mimarisiyle OpenRouter, Gemini ve Groq üzerinde çalışacak şekilde kurgulanmıştır.
- **Yönetişim & Güvenlik:** EU AI Act (Sınırlı Risk) ve KVKK uyumlu anonim/sentetik veri işleme altyapısı.

---

## Proje Durumu

- [x] Proje konusu ve mimari tasarımı belirlendi
- [x] GitHub reposu organizasyon altında private olarak oluşturuldu
- [ ] Pydantic şemaları ve validator testleri (`tests/`)
- [ ] Araç fonksiyonları ve ajan döngüsü (`src/`)
- [ ] 30 vakalık otomatik eval seti (`evals/`)
- [ ] Canlı demo yayını ve maliyet analizi

---

*Not: Detaylı mimari şema, eval tablosu, maliyet hesabı ve demo bağlantıları geliştirme aşamalarına paralel olarak güncellenecektir.*
