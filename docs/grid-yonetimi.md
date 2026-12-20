# Grid yönetimi

Pekin 2004'ten beri şehri küçük hücrelere bölüp her hücreye sorumlu bir görevli veriyor (网格化管理). Sorunların büyük
kısmı vatandaş şikâyet etmeden görevlinin gözüyle bulunuyor, her iş yerinde teyit edilmeden kapanmıyor. 3City OS'teki
karşılığı aşağıdaki gibidir.

## Hücreler

- UTM 37K'da 500 m x 500 m kareler. İçinde en az 15 bina olan kare kentsel sayılır: Malatya'da 1.023 hücre
  (Battalgazi 395, Yeşilyurt 628). Kaynak: Overture/OSM bina verisi (gerçek).
- Hücrenin kiracısı ve mahallesi, merkezinin düştüğü mahalleden gelir. Nüfus, mahalle nüfusunun bina sayısına göre
  paylaştırılmasıyla tahmin edilir (TEMSİLİ, adres kayıt sistemiyle değişecek).
- Konumu olan her kayıt (ALO 153, CİMER, mobil, görevli) veritabanı tetikleyicisiyle hücresine bağlanır.

## Görevliler

- İlçe başına yaklaşık 12 hücreye bir görevli (`GRID_CELLS_PER_OFFICER`). Hücreler k-ortalamalar ile komşu gruplara
  ayrılır. 85 TEMSİLİ görevli: `GRD-BG-01` ... `GRD-YS-52`. Kadro netleşince bu sayı değişir.
- Görevliler saha telefonu uygulamasını kullanır (`field_team.unit = 'grid'`), ihbar atama listelerinde görünmez.

## Kapalı döngü (7 adım)

1. **Bulma**: görevli devriyede görür ya da vatandaş bildirir.
2. **Kayıt**: telefondan kategori, açıklama ve konumlu fotoğraf (SHA-256 özeti saklanır). Kanal `grid`.
3. **Sevk**: kayıt 5216'ya göre ilçeye ya da Büyükşehir'e, en yakın uygun ekip önerisiyle düşer.
4. **İşlem** ve 5. **Çözüm**: birim ekibi her zamanki gibi çalışır.
6. **Teyit**: çözülen kayıt hücrenin görevlisine düşer (`verify_status = pending`). Görevli yerinde bakıp onaylar ya da
   gerekçesini yazıp yeniden açar; yeniden açılan kayıt aynı ekibe döner, `reopen_count` artar.
7. **Kapanış**: teyit edilen kayıt kapanır.

## Hücre durumu

| Durum | Kural |
|---|---|
| Düzenli (yeşil) | son 8 saatte devriye var, açık iş yok |
| İzlenmeli (sarı) | 8 saattir uğranmadı ya da açık iş var |
| Uyarı (kırmızı) | 24 saattir uğranmadı ya da SLA'sı aşılmış iş var |

## Göstergeler

Devriye kapsaması (son 24 ve 8 saatte uğranan hücre payı), görevlinin bulduğu kayıtların payı, görevli bildiriminden
birime sevk süresi, teyit bekleyen iş, kapalı döngü oranı (çözülüp teyit edilen), yeniden açılma oranı ve görevli ligi.

## API

| Uç | Açıklama |
|---|---|
| `GET /api/v1/grid/summary` | göstergeler, bugünkü döngü, uğranmayan ve sorunlu hücreler, görevli ligi |
| `GET /api/v1/grid/cells` | hücreler (GeoJSON) ve durumları |
| `GET /api/v1/grid/cells/{id}` | hücre ayrıntısı: devriyeler, kayıtlar, 30 günlük konu dağılımı |
| `GET /api/v1/grid/officers` | görevliler ve anlık konumları |
| `GET /api/v1/field/grid` | görevlinin telefonu: hücreleri, açık devriye, teyit bekleyenler |
| `POST /api/v1/field/grid/checkin` | bulunduğu hücreye giriş (konumdan hücre bulunur, yalnız kendi hücresi) |
| `POST /api/v1/field/grid/report` | fotoğraflı bildirim |
| `POST /api/v1/field/grid/verify/{id}` | teyit: `confirm` ya da `reopen` (gerekçe zorunlu) |

Telefon eylemleri `client_action_id` taşır; internet yokken telefonda bekler, aynı eylem iki kez işlenmez.

## Temsili olanlar

Görevliler, devriyeler, görevli bildirimleri ve teyitler `MOCK_GRID=1` ile üretilir (gündüz görevlilerin %90'ı, gece
üçte biri sahada; %6'sı izinli). Gerçek kullanımda `MOCK_GRID=0` yapılır, kayıtlar yalnız telefondan gelir.
