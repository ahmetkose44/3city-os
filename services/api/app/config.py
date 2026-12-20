"""Ortam değişkenlerinden okunan ayarlar."""
import os

# API bu rolle bağlanır (RLS uygulanır). Seed ve mock akış yönetici rolüyle bağlanır.
DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://app_user:app_user_dev_password@localhost:5432/threecity")
ADMIN_DATABASE_URL = os.environ.get("ADMIN_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/threecity")

# Coğrafi veri klasörü (data/geo)
GEO_DIR = os.environ.get("GEO_DIR", os.path.join(os.path.dirname(__file__), "..", "..", "..", "data", "geo"))

# Mock akış: kaç saniyede bir ölçüm yazılır
MOCK_INTERVAL_S = int(os.environ.get("MOCK_INTERVAL_S", "30"))

# TEMSİLİ ihbar akışı (gerçek çağrı merkezi bağlanınca 0)
MOCK_COMPLAINTS = os.environ.get("MOCK_COMPLAINTS", "1") == "1"
MOCK_SENSORS = os.environ.get("MOCK_SENSORS", "1") == "1"  # TEMSİLİ mikro hava sensörleri ve akıllı direkler
MOCK_GRID = os.environ.get("MOCK_GRID", "1") == "1"  # TEMSİLİ grid devriyesi ve görevli bildirimleri

# AFAD deprem akışı (gerçek, açık API). Kapatmak için AFAD_ENABLED=0
AFAD_ENABLED = os.environ.get("AFAD_ENABLED", "1") == "1"
USGS_ENABLED = os.environ.get("USGS_ENABLED", "1") == "1"   # ikinci kaynak (USGS M2.5+), AFAD ile tekrarlar elenir
AFAD_URL = os.environ.get("AFAD_URL", "https://deprem.afad.gov.tr/apiv2/event/filter")

# Ekonomik varsayımlar (TEMSİLİ, belediye verisiyle güncellenecek)
WATER_UNIT_COST_TL = float(os.environ.get("WATER_UNIT_COST_TL", "12"))   # TL/m³ üretim+enerji maliyeti
VALUE_OF_TIME_TL_H = float(os.environ.get("VALUE_OF_TIME_TL_H", "150"))  # TL/araç-saat

TENANTS = ("malatya-bb", "battalgazi", "yesilyurt")
METRO = "malatya-bb"

# Kimlik doğrulama. "dev": kimlik X-User/X-Tenant/X-Role başlıklarından (yalnız geliştirme ve gösterim).
# "oidc": Keycloak jetonu zorunlu; kullanıcı, belediye (groups) ve rol (realm rolleri) jetondan okunur.
AUTH_MODE = os.environ.get("AUTH_MODE", "dev")
OIDC_ISSUER = os.environ.get("OIDC_ISSUER", "http://localhost:8081/realms/3city")          # jetondaki iss
OIDC_JWKS_URL = os.environ.get("OIDC_JWKS_URL", OIDC_ISSUER + "/protocol/openid-connect/certs")  # API'nin anahtar adresi
OIDC_CLIENT_ID = os.environ.get("OIDC_CLIENT_ID", "3city-web")
OIDC_PUBLIC_URL = os.environ.get("OIDC_PUBLIC_URL", "http://localhost:8081")                # tarayıcının gittiği adres
OIDC_REALM = os.environ.get("OIDC_REALM", "3city")
