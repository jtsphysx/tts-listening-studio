# 🎙️ TTS & Listening Exam Web Studio

Çok sesli SSML Listening Sınavı, Word (`.docx`) sınav ayrıştırma (**EMRE-TTS AGENT**), hazır şablonlar (**TEMPLATES**), **Kayıtlılar** kütüphanesi ve Neural TTS motorlarını tek bir modern web arayüzünde birleştiren web uygulaması.

---

## ✨ Özellikler

- **🎭 Çok Sesli SSML Listening Stüdyosu:** Normal metin (Ses 1), **Kalın** (Ses 2) ve *İtalik* (Ses 3) biçimlendirmesini otomatik çok sesli SSML koduna çevirir; soru/cevap duraklamalarını (`1s`, `10s`) ve görsel zaman çizelgesini oluşturur.
- **📋 Hazır Sınav Şablonları (TEMPLATES):** 8-21 formatı dahil 6 adet profesyonel sınav şablonu.
- **🤖 EMRE-TTS AGENT:** `.docx` veya ham metin sınav dosyalarını otomatik ayrıştırır, denetim tablosunu çıkarır, tek tıkla soru bazlı ve tek parça Master MP3 + ZIP üretir.
- **💾 Kayıtlılar (Kütüphane):** Üretilen sınavları, metinleri ve SSML kodlarını saklar; tek tıkla görüntüleme ve yeniden seslendirme sunar.
- **🌐 Bulut & Yerel Uyumlu:** Linux sunucularda (Render, Railway, GitHub Codespaces, Docker) **Neural Edge TTS** ile API anahtarsız çalışır; yerel Windows bilgisayarlarda ek olarak çevrimdışı SAPI5 ve Piper ONNX motorlarını destekler.

---

## 🚀 GitHub'a Yükleme

1. GitHub'da yeni ve boş bir depo (repository) oluşturun (ör. `tts-listening-studio`).
2. Proje klasöründe terminali açıp aşağıdaki komutları çalıştırın:

```bash
git remote add origin https://github.com/KULLANICI_ADINIZ/tts-listening-studio.git
git branch -M main
git push -u origin main
```

---

## 🌍 İstediğiniz Bilgisayardan Web App Olarak Çalıştırma

### Seçenek 1: Render.com ile Ücretsiz 24/7 Canlı Web App (Önerilen)
Projede hazır `render.yaml` ve `Dockerfile` bulunmaktadır:
1. [render.com](https://render.com) hesabınıza GitHub ile giriş yapın.
2. **New + → Blueprint** (veya **Web Service**) seçeneğine tıklayın.
3. GitHub'daki `tts-listening-studio` deponuzu seçin.
4. Render otomatik olarak `Dockerfile` ve `/health` kontrolünü algılar. **Apply / Create Web Service** deyin.
5. Birkaç dakika içinde size özel bir web adresi verilir (ör. `https://tts-listening-studio.onrender.com`) — telefon, tablet veya istediğiniz herhangi bir bilgisayardan tarayıcıyla açıp kullanabilirsiniz!

### Seçenek 2: Doğrudan GitHub Codespaces Üzerinden Çalıştırma
Projede `.devcontainer/devcontainer.json` hazırdır:
1. GitHub deponuzda yeşil **Code** butonuna → **Codespaces** → **Create codespace on main** tıklayın.
2. Ortam otomatik olarak `ffmpeg` ve gerekli paketleri kurar.
3. Terminalde şu komutu çalıştırın:
   ```bash
   python web_server.py
   ```
4. `8080` portu otomatik olarak tarayıcıda önizleme linki olarak açılır.

### Seçenek 3: Railway / Fly.io / Docker ile Çalıştırma
```bash
docker build -t tts-listening-studio .
docker run -p 8080:8080 tts-listening-studio
```
Tarayıcıdan `http://localhost:8080` adresini açın.

### Seçenek 4: Kendi Bilgisayarınızda Yerel Olarak Çalıştırma
```bash
pip install -r requirements-web.txt
python web_server.py
```
Tarayıcıdan `http://localhost:8080` adresini açın.

---

## ⚙️ Ortam Değişkenleri (Opsiyonel)

| Değişken | Varsayılan | Açıklama |
| --- | --- | --- |
| `PORT` | `8080` | Web sunucusunun dinleyeceği port (Render/Railway otomatik atar) |
| `HOST` | `0.0.0.0` | Dinlenecek ağ adresi |
| `DATA_DIR` | `./output` | Kayıtlı sınavların ve ses dosyalarının saklanacağı kalıcı klasör yolu |
