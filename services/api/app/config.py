"""Ortam değişkenlerinden okunan ayarlar. Şehre özgü varsayılanlar şehir paketinden gelir (app/city.py, CITY=...)."""
import os

from . import city as _city

CITY = _city.CITY_ID

# API bu rolle bağlanır (RLS uygulanır). Seed ve mock akış yönetici rolüyle bağlanır.
DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://app_user:app_user_dev_password@localhost:5432/threecity")
ADMIN_DATABASE_URL = os.environ.get("ADMIN_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/threecity")

# Coğrafi veri klasörü (data/geo)
GEO_DIR = os.environ.get("GEO_DIR", os.path.join(os.path.dirname(__file__), "..", "..", "..", _city.CITY.get("geo_dir", "data/geo")))

# Mock akış: kaç saniyede bir ölçüm yazılır
MOCK_INTERVAL_S = int(os.environ.get("MOCK_INTERVAL_S", "30"))

# TEMSİLİ ihbar akışı (gerçek çağrı merkezi bağlanınca 0)
MOCK_COMPLAINTS = os.environ.get("MOCK_COMPLAINTS", "1") == "1"
MOCK_SENSORS = os.environ.get("MOCK_SENSORS", "1") == "1"  # TEMSİLİ mikro hava sensörleri ve akıllı direkler
MOCK_GRID = os.environ.get("MOCK_GRID", "1") == "1"  # TEMSİLİ grid devriyesi ve görevli bildirimleri

# AFAD deprem akışı (gerçek, açık API). Kapatmak için AFAD_ENABLED=0
AFAD_ENABLED = (os.environ.get("AFAD_ENABLED") or ("1" if _city.has("quakes", "afad") else "0")) == "1"
USGS_ENABLED = (os.environ.get("USGS_ENABLED") or ("1" if _city.has("quakes", "usgs") else "0")) == "1"   # ikinci kaynak (USGS M2.5+), AFAD ile tekrarlar elenir
AFAD_URL = os.environ.get("AFAD_URL", "https://deprem.afad.gov.tr/apiv2/event/filter")

# Ekonomik varsayımlar (TEMSİLİ, belediye verisiyle güncellenecek)
WATER_UNIT_COST_TL = float(os.environ.get("WATER_UNIT_COST_TL", "12"))   # TL/m³ üretim+enerji maliyeti
VALUE_OF_TIME_TL_H = float(os.environ.get("VALUE_OF_TIME_TL_H", "150"))  # TL/araç-saat

TENANTS = _city.TENANT_IDS
METRO = _city.METRO

# Kimlik doğrulama. "dev": kimlik X-User/X-Tenant/X-Role başlıklarından (yalnız geliştirme ve gösterim).
# "oidc": Keycloak jetonu zorunlu; kullanıcı, belediye (groups) ve rol (realm rolleri) jetondan okunur.
AUTH_MODE = os.environ.get("AUTH_MODE", "dev")
OIDC_ISSUER = os.environ.get("OIDC_ISSUER", "http://localhost:8081/realms/3city")          # jetondaki iss
OIDC_JWKS_URL = os.environ.get("OIDC_JWKS_URL", OIDC_ISSUER + "/protocol/openid-connect/certs")  # API'nin anahtar adresi
OIDC_CLIENT_ID = os.environ.get("OIDC_CLIENT_ID", "3city-web")
OIDC_PUBLIC_URL = os.environ.get("OIDC_PUBLIC_URL", "http://localhost:8081")                # tarayıcının gittiği adres
OIDC_REALM = os.environ.get("OIDC_REALM", "3city")

# TomTom trafik (bkz. docs/tomtom-trafik.md). Anahtar yoksa hiçbir istek atılmaz, temsili kamera akışı sürer.
# 511NY (New York State DOT) olay akışı: ücretsiz, NYSDOT onayından sonra kullanıcı adı ve parola verilir
NY511_USER = os.environ.get("NY511_USER", "").strip()
NY511_PASSWORD = os.environ.get("NY511_PASSWORD", "").strip()
NY511_EVENTS_URL = os.environ.get("NY511_EVENTS_URL") or "https://nysdot.carsprogram.org/carsapi_v1/api/events"
TOMTOM_API_KEY = os.environ.get("TOMTOM_API_KEY", "")
TOMTOM_BASE_URL = os.environ.get("TOMTOM_BASE_URL", "https://api.tomtom.com").rstrip("/")
TOMTOM_API_FAMILY = os.environ.get("TOMTOM_API_FAMILY", "orbis")          # orbis (apiVersion=2) | legacy (v4/v5)
TOMTOM_FLOW_ZOOM = int(os.environ.get("TOMTOM_FLOW_ZOOM", "13"))
TOMTOM_FLOW_ATTRIBUTES = os.environ.get("TOMTOM_FLOW_ATTRIBUTES", "")      # Orbis karo "attributes" (ör. openlr eklemek için)
TOMTOM_LANG = os.environ.get("TOMTOM_LANG") or _city.SOURCES.get("tomtom_lang", "en-US")
# Aylık bütçe (istek). Ücretsiz katman: karo 200 bin, olay ayrıntısı 2,5 bin, segment 20 bin. Pay bırakılır.
TOMTOM_BUDGET = {
    "flow_tile": int(os.environ.get("TOMTOM_FLOW_TILE_BUDGET", "60000")),
    "incidents": int(os.environ.get("TOMTOM_INCIDENT_BUDGET", "2200")),
    "flow_segment": int(os.environ.get("TOMTOM_SEGMENT_BUDGET", "15000")),
    "routing": int(os.environ.get("TOMTOM_ROUTING_BUDGET", "2000")),
}
TOMTOM_MIN_INTERVAL_S = int(os.environ.get("TOMTOM_MIN_INTERVAL_S", "300"))   # karo yoklaması en sık 5 dk
TOMTOM_KEEP_HOURS = int(os.environ.get("TOMTOM_KEEP_HOURS", "48"))            # ham hız kayıtları ne kadar saklanır
# Kurumsal akış (sözleşme sonrası): protobuf TrafficFlowGroup ve/veya DATEX II adresi
TOMTOM_FEED_URL = os.environ.get("TOMTOM_FEED_URL", "")
TOMTOM_DATEX_URL = os.environ.get("TOMTOM_DATEX_URL", "")
TOMTOM_FEED_INTERVAL_S = int(os.environ.get("TOMTOM_FEED_INTERVAL_S", "60"))

# NASA Black Marble gece ışığı ve elektrik kesintisi (bkz. docs/nasa-gece-isigi.md). Jeton yoksa katman kapalı.
EARTHDATA_TOKEN = os.environ.get("EARTHDATA_TOKEN", "").strip()
NTL_PRODUCTS = [p.strip() for p in os.environ.get("NTL_PRODUCTS", "VNP46A2_NRT,VJ146A2_NRT,VJ246A2_NRT,VNP46A2,VJ146A2").split(",") if p.strip()]
NTL_CMR_URL = os.environ.get("NTL_CMR_URL", "https://cmr.earthdata.nasa.gov")
NTL_INTERVAL_S = int(os.environ.get("NTL_INTERVAL_S", "10800"))        # 3 saatte bir yeni dosya ara
NTL_BACKFILL_DAYS = int(os.environ.get("NTL_BACKFILL_DAYS", "90"))     # ilk çalışmada geriye doğru doldurulan gece (arşiv ≈ 7 hafta geriden gelir)
NTL_MAX_PER_CYCLE = int(os.environ.get("NTL_MAX_PER_CYCLE", "60"))
NTL_KEEP_DAYS = int(os.environ.get("NTL_KEEP_DAYS", "400"))

# Ücretsiz çevre kaynakları (bkz. docs/cevre-kaynaklari.md)
OPENMETEO_ENABLED = os.environ.get("OPENMETEO_ENABLED", "1") == "1"
OPENMETEO_URL = os.environ.get("OPENMETEO_URL", "https://api.open-meteo.com/v1/forecast")
OPENMETEO_API_KEY = os.environ.get("OPENMETEO_API_KEY", "").strip()      # ticari kullanım için (customer- ucu)
OPENMETEO_MODELS = os.environ.get("OPENMETEO_MODELS", "")                # boş: en iyi eşleşme; ör. ecmwf_ifs
WEATHER_INTERVAL_S = int(os.environ.get("WEATHER_INTERVAL_S", "3600"))
# Tahmin noktaları şehir paketinden: kimlik, ad, enlem, boylam
WEATHER_POINTS = _city.WEATHER_POINTS
CDSE_CLIENT_ID = os.environ.get("CDSE_CLIENT_ID", "").strip()
CDSE_CLIENT_SECRET = os.environ.get("CDSE_CLIENT_SECRET", "").strip()
CDSE_TOKEN_URL = os.environ.get("CDSE_TOKEN_URL", "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token")
CDSE_STATS_URL = os.environ.get("CDSE_STATS_URL", "https://sh.dataspace.copernicus.eu/api/v1/statistics")
CDSE_BUDGET = int(os.environ.get("CDSE_BUDGET", "8000"))                  # ücretsiz hesap ayda 10.000 istek
CDSE_PU_BUDGET = float(os.environ.get("CDSE_PU_BUDGET", "8000"))          # ve 10.000 işlem birimi (PU)
CDSE_REQ_PER_MIN = int(os.environ.get("CDSE_REQ_PER_MIN", "100"))         # sınır 300; güvenli pay
CDSE_PU_PER_MIN = float(os.environ.get("CDSE_PU_PER_MIN", "200"))         # sınır 300

# Google Photorealistic 3D Tiles (gerçekçi fotoğraf görünümü). Anahtar yoksa kapalı. Ücretli birim: kök karo seti isteği.
GOOGLE_MAPS_API_KEY = os.environ.get("GOOGLE_MAPS_API_KEY", "")
GOOGLE_3D_MONTHLY_CAP = int(os.environ.get("GOOGLE_3D_MONTHLY_CAP") or "900")   # ayda ilk 1.000 ücretsiz; altında kalınır
