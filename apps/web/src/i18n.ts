// Arayüz dili (tr, en). Anahtar Türkçe metnin kendisidir: tr() çeviri yoksa Türkçeyi gösterir, böylece
// ekranlar adım adım çevrilebilir. Dil şehir paketinden gelir (/api/v1/city/config), kullanıcı üst banttan değiştirebilir.
import { useEffect, useState } from 'react'

export type Locale = 'tr' | 'en'
let LOCALE: Locale = (localStorage.getItem('3c.lang') as Locale) || 'tr'
const subs = new Set<(l: Locale) => void>()

export function locale(): Locale { return LOCALE }
export function setLocale(l: Locale) {
  LOCALE = l
  localStorage.setItem('3c.lang', l)
  document.documentElement.lang = l
  subs.forEach(f => f(l))
}
export function useLocale(): [Locale, (l: Locale) => void] {
  const [l, set] = useState(LOCALE)
  useEffect(() => { subs.add(set); return () => { subs.delete(set) } }, [])
  return [l, setLocale]
}
/** Türkçe kaynak metni seçili dile çevirir (sözlükte yoksa olduğu gibi). */
export function tr(s: string): string {
  if (LOCALE === 'tr' || !s) return s
  return EN[s] ?? s
}
/** Tarih/saat için dil etiketi */
export function bcp47(): string { return LOCALE === 'en' ? 'en-US' : 'tr-TR' }

export type CityConfig = {
  id: string; name: string; country: string; locale: Locale; locales: Locale[]; timezone: string; currency: string
  currency_symbol: string; units: string; bbox: number[]; center: [number, number]; zoom: number; metro: string
  tenants: { id: string; name: string; short_name: string; kind: string; district_code?: string }[]
  demo: boolean; label_real: string; label_mock: string
  admin: { unit: string; unit_label: Record<string, string>; officer_role: string; officer_label: Record<string, string> }
  hotline: { number: string; name: string }
}
let CITY: CityConfig | null = null
export function city(): CityConfig | null { return CITY }
/** Şehir paketini bir kez okur; dil kullanıcı seçmediyse paketin dilidir. */
export async function loadCity(): Promise<CityConfig | null> {
  try {
    const r = await fetch('/api/v1/city/config')
    if (!r.ok) return null
    CITY = await r.json()
    if (!localStorage.getItem('3c.lang') && CITY) setLocale(CITY.locale)
    return CITY
  } catch { return null }
}

// İngilizce sözlük. Panel içeriklerinin bir kısmı henüz Türkçe; eksik metin Türkçe görünür.
const EN: Record<string, string> = {
  // üst bant ve menü
  'Kent Operasyon Merkezi': 'City Operations Center', 'Çıkış': 'Sign out', 'Hesabınızdaki roller': 'Your roles',
  'Rol (geliştirme kipi)': 'Role (dev mode)', 'Dil': 'Language',
  'Komuta': 'Command', 'Grid yönetimi': 'Grid management', 'Mahalle karnesi': 'Neighbourhood scorecard',
  'Vatandaş uygulaması': 'Resident app', 'Akıllı sensörler': 'Smart sensors', 'Karar destek': 'Decision support',
  'Yönetim 360°': 'Management 360°', 'İhale takibi': 'Procurement tracking', 'Su': 'Water', 'Hava ve trafik': 'Weather & traffic',
  'Ulaşım': 'Transit', 'Altyapı': 'Infrastructure', 'Kent işletmesi': 'City operations', 'Deprem ve acil': 'Emergency',
  'İhbar ve şikâyet': 'Service requests', 'Saha ekipleri': 'Field crews', 'Nüfus ve sosyal': 'Population & social',
  'Medya takibi': 'Media monitoring', 'Vatandaş uyarıları': 'Public alerts', 'Onay ve denetim': 'Approvals & audit',
  // roller
  'KOM operatörü': 'Operations operator', 'Vardiya amiri': 'Shift supervisor', 'Belediye Başkanı': 'Mayor / Executive',
  'İtfaiye amiri': 'Fire chief', 'Su idaresi': 'Water utility', 'Çevre birimi': 'Environment unit',
  'Sosyal hizmetler uzmanı': 'Social services specialist',
  // harita paneli
  'Bina rengi': 'Building colour', 'Yükseklik': 'Height', 'Risk': 'Risk', 'Kullanım': 'Use',
  'Mahalle renklendirme': 'Area shading', 'Yok': 'None', 'Nüfus yoğunluğu': 'Population density',
  'Riskli yapı payı': 'Share of at-risk buildings', 'Deprem hasarı (senaryo)': 'Earthquake damage (scenario)',
  'Sosyal gösterge (Nüfus ve sosyal ekranından)': 'Social indicator (from Population & social)',
  'Mahalle puanı (Mahalle karnesi ekranından)': 'Area score (from the scorecard)', 'düşük': 'low', 'yüksek': 'high',
  'Canlı araçlar': 'Live vehicles', 'Kurumlar': 'Facilities', 'Katmanlar': 'Layers', 'Lejant': 'Legend',
  'Temel harita': 'Base map', 'Binalar (3D)': 'Buildings (3D)', 'Yollar': 'Roads', 'Su yüzeyleri': 'Water', 'Etiketler': 'Labels',
  'Şehir verisi': 'City data', 'Sensör ve tesisler': 'Sensors & facilities', 'Olaylar': 'Incidents', 'Depremler': 'Earthquakes',
  'İhbar ve şikâyetler': 'Service requests', 'Kurumlar ve ibadethaneler': 'Facilities & places of worship',
  'İtfaiye 8 dk kapsama': 'Fire 8-min coverage', 'Toplu taşıma hatları': 'Transit lines',
  'Trafik yükü ve kavşak kameraları': 'Traffic load & junction cameras', 'Altyapı şebekeleri': 'Utility networks',
  'Yol çalışmaları ve kazılar': 'Road works & excavations', 'Grid hücreleri ve görevliler': 'Grid cells & officers',
  'Mikro hava sensörleri ve akıllı direkler': 'Air micro-sensors & smart poles', 'Canlı akışlar': 'Live feeds',
  'Canlı uçaklar (OpenSky)': 'Live aircraft (OpenSky)', 'Yangın noktaları (NASA FIRMS)': 'Fire hotspots (NASA FIRMS)',
  'Doğal olaylar (NASA EONET)': 'Natural events (NASA EONET)', 'Gece-gündüz çizgisi': 'Day/night line',
  'Gece ışığı ve olası elektrik kesintisi (NASA)': 'Night lights & possible power outages (NASA)',
  'Uydudan hava kirliliği (Sentinel-5P)': 'Air pollution from satellite (Sentinel-5P)', 'Yaz ısı adası (Landsat)': 'Summer heat islands (Landsat)',
  'hepsini aç': 'all on', 'hepsini kapat': 'all off',
  // veri durumu
  'CANLI VERİ': 'LIVE DATA', 'TEMSİLİ VERİ': 'SIMULATED DATA', 'TEMSİLİ': 'SIMULATED', 'CANLI': 'LIVE', 'Kısmen canlı': 'Partly live',
  'Canlı veri': 'Live data', 'Temsili veri': 'Simulated data', 'veri yok': 'no data', 'az önce': 'just now',
  'Harita, binalar ve sınırlar gerçektir.': 'The map, buildings and boundaries are real.', 'VERİ DURUMU…': 'DATA STATUS…',
  // bölüm başlıkları
  'Aktif olaylar': 'Active incidents', 'Akıllı yönlendirme: kavşak kameraları': 'Smart routing: junction cameras',
  'Ani tamirat ve tadilatlar': 'Emergency repairs', 'Araç tipine göre': 'By vehicle type', 'Asfalt kapasitesi': 'Asphalt capacity',
  'Açık işi en çok olan hücreler': 'Cells with the most open work', 'Açık işi en çok olan mahalleler': 'Areas with the most open work',
  'Açık kayıtların sırası': 'Open request queue', 'Basınç yönetimi senaryosu': 'Pressure management scenario',
  'Başkanlık karar destek asistanı': 'Executive decision assistant', 'Belediyenin elektrik yükü ve maliyeti': 'Municipal electricity load & cost',
  'Birim bazında harcama': 'Spending by department', 'Birim ve ekip sıralaması': 'Department & crew ranking',
  'Bugünkü kapalı döngü': 'Today’s closed loop', 'Bütçeye göre en hızlı geri dönen müdahale paketi': 'Fastest-payback package within budget',
  "DMA'lar": 'DMAs', 'Denetim zinciri': 'Audit chain', 'Deprem senaryosu': 'Earthquake scenario', 'Direk olayları': 'Pole events',
  'Direklerdeki donanım': 'Pole equipment', 'Diğer 360° modüller': 'Other 360° modules', 'Ekip telefonu (canlı)': 'Crew phone (live)',
  'Ekipler': 'Crews', 'En geride kalan mahalleler': 'Lowest-ranked areas', 'En iyi mahalleler': 'Best areas',
  'En yüksek ölçümler': 'Highest readings', 'Gece ışığı ve olası elektrik kesintisi': 'Night lights & possible power outages',
  'Gelen kayıtlar, son 48 saat': 'Incoming requests, last 48 h', 'Gelir getirmeyen su, DMA bazında': 'Non-revenue water by DMA',
  'Grid görevlisinin telefonu (canlı)': 'Grid officer phone (live)', 'Gönderilen uyarılar': 'Sent alerts',
  'Görevli ligi (son 24 saat)': 'Officer league (24 h)', 'Güncel paylaşımlar': 'Latest posts', 'Gündem akışı, 3 saatlik': 'Topic flow, 3-hourly',
  'Harcama denetimi uyarıları': 'Spending audit flags', 'Haritada göster': 'Show on map', 'Haritadaki araçlar': 'Vehicles on the map',
  'Hatlar': 'Lines', 'Hava kalitesi istasyonları, anlık PM10': 'Air quality stations, current PM10',
  'Hava tahmini ve ekip uyarıları (72 saat)': 'Forecast & crew warnings (72 h)', 'Kanala göre (7 gün)': 'By channel (7 days)',
  'Kategoriye göre (7 gün)': 'By category (7 days)', 'Kavşak hizmet düzeyleri (HCM)': 'Junction levels of service (HCM)',
  'Kavşak sinyal yayını (SPaT)': 'Signal phase broadcast (SPaT)', 'Kayıtlar': 'Records',
  'Kazı izinleri ve çakışma kontrolü (AYKOME)': 'Excavation permits & conflict check', 'Kaçak yapı şüpheleri (haritada kırmızı halka)': 'Suspected unpermitted buildings (red rings)',
  'Kent beyni': 'City brain', 'Kişi düzeyinde kayıtlar kilitli': 'Person-level records locked', 'Konular': 'Topics',
  'Kış operasyonu': 'Winter operations', 'Memnun olmayan vatandaşlar': 'Dissatisfied residents',
  'Memnuniyeti en düşük mahalleler': 'Areas with the lowest satisfaction', 'Muhtar rehberi': 'Area-official directory',
  'Nasıl çalışır': 'How it works', 'Ne işe yarar': 'What it is for', 'Ne olur? Trafik kaydırma denemesi': 'What if? Traffic diversion test',
  'PM10, son 24 saat': 'PM10, last 24 h', 'Planlı yol bakım ve onarım çalışmaları': 'Planned road maintenance',
  'Puan nasıl hesaplanır': 'How the score works', 'Ruhsat süreci': 'Permit process', 'Saha ekipleri, anlık durum': 'Field crews, live status',
  'Sistemin çıkarımları': 'System insights', 'Son 30 gün: işler nerede gecikiyor': 'Last 30 days: where work is delayed',
  'Son depremler (7 gün)': 'Recent earthquakes (7 days)', 'Sözleşmesi devam eden işler ve yüklenici performansı': 'Active contracts & contractor performance',
  'Sıcak noktalar ve denetim': 'Hotspots & inspection', 'Tüm sıralama': 'Full ranking', 'Usulsüzlük ve israf uyarıları': 'Irregularity & waste flags',
  'Uyarlanabilir sinyal planı': 'Adaptive signal plan', 'Uyarı aboneleri': 'Alert subscribers', 'Uyarılar ve aktif olaylar': 'Alerts & active incidents',
 'Uygulamanın yaptıkları': 'What the app does',
  'Uğranmayan hücreler': 'Unvisited cells', 'Vatandaşın telefonu (canlı)': 'Resident phone (live)', 'Veri kaynakları': 'Data sources',
  'Veri nereden gelir': 'Where the data comes from', 'Yaklaşan randevular': 'Upcoming appointments', 'Yaş ve cinsiyet': 'Age & sex',
  'Yeni kayıt gir (çağrı merkezi)': 'New request (call centre)', 'Yeni uyarı': 'New alert', 'e-Belediye başvuruları': 'e-Government applications',
  'Çağrı merkezi bağlantısı': 'Call-centre integration', 'Önerilen kararlar': 'Recommended decisions',
  'Önümüzdeki 24 saat: iş yükü ve ekip kapasitesi': 'Next 24 h: workload & crew capacity', 'İhale süreci takibi': 'Procurement pipeline',
  'İki aşamalı onay kuyruğu': 'Two-step approval queue', 'İtfaiye 8 dakika kapsaması': 'Fire 8-minute coverage',
  'İçme suyu depoları (canlı)': 'Drinking-water tanks (live)', 'Şebekeler': 'Networks', 'Şehir PM2.5 (son 24 saat)': 'City PM2.5 (last 24 h)',
  'Şehre gelişler ve ulaşım haberleri': 'Arrivals & transport news',
  // gösterge etiketleri
  '65 yaş üstü': 'Aged 65+', 'Aktif iş': 'Active jobs', 'Akıllı direk': 'Smart pole', 'Ani tamirat': 'Emergency repair', 'Araç': 'Vehicles',
  'Açık ihbar / şikâyet': 'Open requests', 'Açık iş': 'Open jobs', 'Açık kayıt': 'Open records', 'Açık olay': 'Open incidents',
  'Bakıma muhtaç': 'Care-dependent', 'Başkan anılan': 'Mayor mentioned', 'Bekleyen başvuru': 'Pending applications', 'Bekleyen onay': 'Pending approvals',
  'Belediye GES gücü': 'Municipal solar capacity', 'Bugün gelen yolcu': 'Arrivals today', 'Bugünkü enerji': 'Energy today', 'CO₂': 'CO₂',
  'Depolardaki su': 'Water in tanks', 'Deprem (24 sa)': 'Earthquakes (24 h)', 'Devam eden sözleşme': 'Active contracts',
  'Devriye kapsaması': 'Patrol coverage', 'Değerlendirilen kayıt': 'Rated requests', 'Ekip': 'Crews', 'En geride': 'Lowest', 'En iyi': 'Best',
  'En kötü hava': 'Worst air', 'En zayıf alan': 'Weakest area', 'Enerji nakil hattı': 'Power lines', 'Engelli': 'Disabled',
  'Gecikmeli': 'Delayed', 'Geri dönüş': 'Payback', 'Geri kazanılan su': 'Water recovered', 'Geride kalan': 'Behind schedule',
  'Grid devriye kapsaması': 'Grid patrol coverage', 'Grid hücresi': 'Grid cells', 'Görevli bildirimi': 'Officer reports', 'Görevli': 'Officers',
  'Günlük yakıt': 'Daily fuel', 'Günlük yük profili (kW)': 'Daily load profile (kW)', 'Harcanan': 'Spent', 'Hava sıcak noktası': 'Air hotspot',
  'Hedef sürede': 'On time', 'Işıkta düşüş': 'Light drop', 'Kapalı döngü': 'Closed loop', 'Kapanan iş': 'Closed jobs', 'Kapat': 'Close',
  'Kaydırılan geçen trafik': 'Diverted through-traffic', 'Kayıp oranı': 'Loss rate', 'Kayıtlı vatandaş': 'Registered residents',
  'Kazı çakışması': 'Excavation conflicts', 'Keşif artışı %10 üstü': 'Cost overrun >10%', 'LED dönüşümü': 'LED retrofit',
  'Mahalle anketi': 'Area survey', 'Mahalle hücresi': 'Area cells', 'Mahallelerin durumu': 'Area status', 'Medya (24 sa)': 'Media (24 h)',
  'Memnuniyet endeksi': 'Satisfaction index', 'Memnuniyet': 'Satisfaction', 'Muhtar': 'Area official', 'Nüfus (kapsam)': 'Population (covered)',
  'Nüfus': 'Population', 'Olası kesinti': 'Possible outage', 'Olumsuz': 'Negative', 'Ort. kavşak gecikmesi': 'Avg junction delay',
  'Ort. çözüm süresi': 'Avg resolution time', 'Ortalama doluluk': 'Avg occupancy', 'Ortalama duygu': 'Avg sentiment', 'Ortalama teklif': 'Avg bids',
  'Paylaşım (48 sa)': 'Posts (48 h)', 'Pompayı geceye kaydır': 'Shift pumping to night', 'Puant payı': 'Peak share', 'Riskli işaretli': 'Flagged risky',
  'Seferdeki araç': 'Vehicles in service', 'Sensör': 'Sensors', 'Sevk süresi': 'Dispatch time', 'Son 24 saat': 'Last 24 h', 'Son gece': 'Last night',
  'Sosyal medya': 'Social media', 'Su girişi': 'Water input', 'Süre aşımı': 'Overdue', 'Süreci devam eden': 'In progress', 'Sıcak nokta': 'Hotspots',
  'Takipteki ihale': 'Tracked tenders', 'Tasarruf': 'Savings', 'Trafo ve santral': 'Substations & plants', 'Tuz stoku': 'Salt stock',
  'Tuzlama aracı yolda': 'Gritters out', 'Uyarı': 'Alerts', 'Uygulamadan talep': 'App requests',
  'Vatandaşın bulduğu / görevlinin bulduğu': 'Found by residents / by officers', 'Yalnız yaşayan 65+': '65+ living alone',
  'Yatırım bütçesi': 'Capital budget', 'Yaş ve cinsiyet piramidi': 'Age-sex pyramid', 'Yaşam memnuniyeti': 'Life satisfaction',
  'Yıllık fayda': 'Annual benefit', 'Yıllık maliyet': 'Annual cost', 'Yıllık tüketim': 'Annual consumption', 'Yıllık ödenek': 'Annual allocation',
  'Ödenek aşımı': 'Over allocation', 'İSG olayı': 'Safety incidents', 'İletişim kulesi': 'Telecom towers', 'İş sonrası anket': 'Post-job survey',
  'Şehir medyanı': 'City median', 'Şehir ortalaması': 'City average', 'Şüpheli işlem': 'Suspicious transactions',
  // veri kaynakları (/api/v1/data-status)
  'Trafik hızları': 'Traffic speeds', 'Trafik olayları': 'Traffic incidents', 'Deprem': 'Earthquakes', 'Kavşak kameraları': 'Junction cameras',
  'Su ve hava sensörleri': 'Water & air sensors', 'Mikro hava sensörleri': 'Air micro-sensors', 'Mahalle muhtarları': 'Area officials',
  'Gece ışığı (elektrik)': 'Night lights (power)', 'Hava tahmini': 'Weather forecast', 'Uydu hava kirliliği': 'Satellite air pollution',
  'Isı adası (yaz)': 'Heat islands (summer)',
  // sık kullanılan
  'Uyarı yok': 'No warnings', 'İlk veriler bekleniyor.': 'Waiting for first data.', 'Kent genelinde:': 'Citywide:',
}
