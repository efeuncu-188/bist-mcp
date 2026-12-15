# BIST Takip — MCP sunucusu

Borsa İstanbul verilerine anlık erişim ve teknik analiz.

Borsa İstanbul hisselerini, teknik görünümü, analist görüşlerini ve KAP bildirimlerini Claude'a takip ettiren küçük bir MCP sunucusu.

> **Önemli:** Bu eklentinin verdiği her şey bilgi amaçlıdır, **yatırım tavsiyesi değildir**. Teknik sinyal fiyat verisinden mekanik olarak hesaplanır; analist görüşleri ilgili kurumlara aittir ve yanılabilir. Eklenti alım-satım yapmaz, aracı kuruma bağlanmaz.

## Araçlar

| Araç | Ne yapar | Örnek |
|---|---|---|
| `get_quote` | Son fiyat, günlük değişim (%), gün içi yüksek/düşük, hacim | `ticker="TUPRS"` |
| `get_quotes` | Birden fazla hisse için aynı bilgiler (en fazla 30) | `tickers=["TUPRS","ASELS","KRDMB"]` |
| `get_history` | Geçmiş fiyatlar ve dönem değişimi | `ticker="ASELS", period="3mo"` |
| `get_technical_analysis` | **Eklentinin kendi analizi**: ortalamalar, RSI, MACD, Bollinger, destek/direnç ve gerekçeli özet sinyal | `ticker="TUPRS", period="1y"` |
| `get_fundamentals` | **Temel analiz verisi**: F/K, PD/DD, FD/FAVÖK, kâr marjları, özsermaye kârlılığı, net borç, büyüme, çeyreklik tablolar; isteğe bağlı benzer hisselerle karşılaştırma | `ticker="TUPRS", peers=["PETKM"]` |
| `get_analyst_views` | **Başkalarının görüşleri**, her biri kaynak ve tarihle (aşağıda) | `ticker="TUPRS"` |
| `add_analyst_view` | Okuduğun bir analist / aracı kurum görüşünü kendi notlarına kaydeder | `ticker="TUPRS", source="İş Yatırım", date="2026-12-12", rating="AL", target_price=250` |
| `get_kap_news` | Şirketin son KAP bildirimleri | `ticker="ASELS", days=7` |

Ticker'ı `TUPRS` gibi yazman yeterli, `.IS` eki otomatik eklenir.

## Teknik analiz nasıl çalışıyor

Günlük kapanış verisinden hesaplanır (`teknik.py`):

| Gösterge | Ayar | Sinyale etkisi |
|---|---|---|
| Basit ortalama (SMA) | 20, 50, 200 gün | Fiyat 50 ve 200 günlüğün üstündeyse +1, altındaysa −1; son 10 günde golden/death cross ±1 |
| Üssel ortalama (EMA) | 20, 50 gün | Bilgi olarak verilir |
| RSI | 14 gün (Wilder) | 70 üstü −1 (aşırı alım), 30 altı +1 (aşırı satım) |
| MACD | 12, 26, 9 | Sinyal çizgisinin üstü +1, altı −1 |
| Bollinger | 20 gün, 2 sapma | Bant dışına taşma not edilir |
| Destek / direnç | Son 120 gündeki dönüş noktaları | Fiyata en yakın 3'er seviye |
| Hacim | 20 günlük ortalamaya oran | 1,5 kat üstü not edilir |

Toplam puan +2 ve üstü **olumlu**, −2 ve altı **olumsuz**, arası **nötr / kararsız**. Her sonuçta puanın gerekçeleri tek tek yazar. 200 günlük ortalama için `period="1y"` veya daha uzun seç.

## Analist ve aracı kurum görüşleri

`get_analyst_views` üç bölüm döner ve bunları eklentinin kendi sinyalinden **ayrı** tutar:

| Bölüm | Kaynak | Not |
|---|---|---|
| `yahoo_consensus` | Yahoo Finance analist verisi | Ortalama/en düşük/en yüksek hedef fiyat, AL-TUT-SAT dağılımı, son not değişiklikleri. BIST hisselerinde kapsama hisseye göre değişir; bazılarında boş gelebilir. |
| `news_headlines` | Google Haberler RSS | Son 30 günde "hedef fiyat / model portföy / al-tut tavsiyesi" geçen haber başlıkları: tarih, yayıncı ve link. Haber metni alınmaz, yayıncıya aittir. |
| `my_notes` | Senin kayıtların (`analist_notlari.json`) | Bir raporda okuduğun görüşü `add_analyst_view` ile kaydedersin; kurum, tarih, tavsiye, hedef fiyat ve link saklanır. |

Kaynakların durumu (14 Aralık 2026'da bakıldı):

| Kaynak | Durum | Neden |
|---|---|---|
| Yahoo Finance analist verisi | Eklendi | Herkese açık, fiyatlarla aynı kaynak |
| Google Haberler RSS | Eklendi (sadece başlık + link) | Herkese açık haber akışı |
| İş Yatırım araştırma sitesi ve önerileri | Otomatik alınmıyor | Sitede içeriğin izinsiz kopyalanması ve dağıtılması yasak deniyor; bazı yazılar giriş ve kota istiyor. Okuyup `add_analyst_view` ile notlarına ekleyebilirsin. |
| Diğer aracı kurumların PDF bültenleri ve model portföyleri | Otomatik alınmıyor | Telif kurumlarda; aynı şekilde not olarak eklenebilir |
| TradingView, Investing.com | Kullanılmıyor | Resmî ücretsiz API yok, şartları otomatik veri çekmeyi kısıtlıyor |
| X (Twitter) analistleri | Kullanılmıyor | Resmî API ücretli |

## 1. Bilgisayarında çalıştırma

Python 3.10 veya üstü gerekir.

```bash
cd bist-mcp
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

İnternetsiz deneme (sahte veriyle, her şeyin çalıştığını görmek için):

```bash
BIST_MCP_FAKE_DATA=1 python server.py --http --port 8000
```

Windows PowerShell'de: `$env:BIST_MCP_FAKE_DATA="1"; python server.py --http --port 8000`

Gerçek veriyle:

```bash
python server.py                    # stdio (Claude Code için)
python server.py --http --port 8000 # HTTP: http://127.0.0.1:8000/mcp
```

## 2. Claude Code ile kullanma

Klasörün tam yolunu kendi yolunla değiştir:

```bash
claude mcp add bist-takip -- /TAM/YOL/bist-mcp/.venv/bin/python /TAM/YOL/bist-mcp/server.py
```

Örnek sorular:
- "TUPRS'un teknik görünümü ne, destek ve dirençler nerede?"
- "ASELS için analistler ne diyor? Kendi teknik sinyalinle karşılaştır."
- "İş Yatırım TUPRS için 12 Aralık'ta AL, hedef 250 TL demiş, notlarıma kaydet."

## 3. Render'a kurup Claude Duet'e eklemek (ücretsiz plan)

Claude Duet bulutta çalıştığı için sunucunun internetten erişilebilen bir **https adresi** olmalı. Render kodu GitHub'dan alıp `Dockerfile` ile kendisi kurar; bilgisayarına bir şey kurman gerekmez.

**Ücretsiz plan (Render'ın sayfasından, 14–15 Aralık 2026):** ayda 750 saat; 15 dakika istek gelmezse uyur, ilk istekte yaklaşık 1 dakikada uyanır; dosyalar her yeniden başlatmada silinir.

1. **GitHub:** github.com'da hesabın yoksa aç. **New repository** ile `bist-mcp` adında bir depo oluştur (Private olabilir). Zip'i bilgisayarında aç, depoda **Add file > Upload files** ile `server.py`, `teknik.py`, `requirements.txt`, `Dockerfile` ve `README.md` dosyalarını sürükle, **Commit changes**'e bas.
2. **Render hesabı:** render.com'da **Get Started** ile GitHub hesabınla kaydol.
3. **Servis:** panelde **New > Web Service**, GitHub'daki `bist-mcp` deposunu seç ve şunları gir:
   - Name: `bist-takip`
   - Region: **Frankfurt** (Türkiye'ye en yakın)
   - Language: **Docker**
   - Instance Type: **Free**
4. **Deploy Web Service**'e bas. Kayıtlarda **Live** yazınca üstte `https://bist-takip.onrender.com` gibi bir adres görünür.
5. **Claude Duet'e ekle:** **Settings > Plugins > Add custom connector** bölümüne adresin sonuna `/mcp` ekleyerek gir, örneğin `https://bist-takip.onrender.com/mcp`.
6. **Dene:** "TUPRS'un fiyatı ve teknik görünümü ne?" diye sor. Sunucu uyuyorsa ilk soru zaman aşımına uğrayabilir; bir dakika sonra tekrar sor.

Kodu güncellemek için dosyaları GitHub'a tekrar yüklemen yeterli; Render kendiliğinden yeniden kurar.

## 4. Alternatif: Google Cloud Run'a kurmak

Sunucu uyumasın istersen Google Cloud Run da kullanılabilir. Hiçbir şey kurman gerekmez; her şey tarayıcıdaki **Cloud Shell** üzerinden yapılır. Yaklaşık 10–15 dakika sürer.

### Maliyet (14–15 Aralık 2026'da Google'ın sayfalarından)

| Kalem | Ücretsiz kota | Bu eklenti için tahmin |
|---|---|---|
| Cloud Run | Ayda 2 milyon istek, 180.000 vCPU-saniye, 360.000 GiB-saniye | Kişisel kullanımda kotanın çok altında kalır |
| Artifact Registry (imaj deposu) | Ayda 0,5 GB | İmaj bu boyuta yakın; aşarsa GB başına ayda yaklaşık 0,10 $ |
| Cloud Build (imajı derleme) | — | Her kurulumda birkaç dakikalık derleme; çok küçük |

Faturalandırma hesabı açmak için kart istenir. Sürpriz olmasın diye **Billing > Budgets & alerts** bölümünden 1 $'lık bir bütçe uyarısı kur. Uyarı harcamayı durdurmaz, sadece e-posta atar.

### Adımlar

1. **Proje ve faturalandırma (senin adımın):** https://console.cloud.google.com adresine Google hesabınla gir, `bist-takip` adında yeni bir proje oluştur ve projeye faturalandırma hesabı bağla.
2. **Cloud Shell'i aç:** konsolun sağ üstündeki `>_` simgesine tıkla. Alttaki terminalde gcloud hazır gelir.
3. **Dosyaları yükle:** Cloud Shell'in üç nokta menüsünden **Upload** ile `bist-mcp-cloudrun.zip` dosyasını yükle, sonra:

   ```bash
   unzip -o bist-mcp-cloudrun.zip -d bist-mcp && cd bist-mcp
   ```

4. **Gerekli servisleri aç:**

   ```bash
   gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com
   ```

5. **Kur:**

   ```bash
   gcloud run deploy bist-takip --source . --region europe-west1 --allow-unauthenticated --memory 512Mi --max-instances 2
   ```

   Depo oluşturmayı sorarsa `Y` de. Bitince `Service URL: https://bist-takip-....run.app` satırı çıkar.

   Derleme izin hatasıyla durursa şunu çalıştırıp 5. adımı tekrarla:

   ```bash
   PROJECT_NUMBER=$(gcloud projects describe $(gcloud config get-value project) --format='value(projectNumber)')
   gcloud projects add-iam-policy-binding $(gcloud config get-value project) \
     --member=serviceAccount:${PROJECT_NUMBER}-compute@developer.gserviceaccount.com --role=roles/run.builder
   ```

6. **Claude Duet'e ekle:** eklenti adresi `Service URL` + `/mcp`, örneğin `https://bist-takip-xxxx.europe-west1.run.app/mcp`. Claude Duet'te **Settings > Plugins > Add custom connector** bölümüne bu adresi gir.
7. **Dene:** "TUPRS'un fiyatı ve teknik görünümü ne?" diye sor.

### Bilmen gerekenler

- Sunucu boştayken kapanır; ilk istekte birkaç saniye geç açılabilir. Bu, ücretsiz kalmanın bedeli.
- Bu sürümde giriş/şifre yok: adresi bilen herkes araçları kullanabilir. Veriler zaten herkese açık; yine de adresi paylaşma. Bu yüzden sunucuda not yazma (`add_analyst_view`) kapalıdır. Notlarını bilgisayarındaki Claude Code kurulumunda tutabilirsin.
- Yahoo bazı bulut sunucularının IP'lerini engelleyebilir. `get_quote` hata verirse bunu bana söyle, başka bir veri yolu bakarız.
- Kodu güncellediğinde 5. adımdaki komutu tekrar çalıştırman yeterli.
- Durdurmak istersen: `gcloud run services delete bist-takip --region europe-west1`

## Dosyalar

- `server.py` — sunucu ve araçlar
- `teknik.py` — teknik gösterge hesapları
- `requirements.txt` — gerekli kütüphaneler
- `Dockerfile` — Cloud Run'ın sunucuyu nasıl başlatacağı
- `analist_notlari.json` — ilk notu kaydettiğinde oluşur
