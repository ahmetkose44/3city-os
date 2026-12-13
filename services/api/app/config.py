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

# AFAD deprem akışı (gerçek, açık API). Kapatmak için AFAD_ENABLED=0
AFAD_ENABLED = os.environ.get("AFAD_ENABLED", "1") == "1"
USGS_ENABLED = os.environ.get("USGS_ENABLED", "1") == "1"   # ikinci kaynak (USGS M2.5+), AFAD ile tekrarlar elenir
AFAD_URL = os.environ.get("AFAD_URL", "https://deprem.afad.gov.tr/apiv2/event/filter")

# Ekonomik varsayımlar (TEMSİLİ, belediye verisiyle güncellenecek)
WATER_UNIT_COST_TL = float(os.environ.get("WATER_UNIT_COST_TL", "12"))   # TL/m³ üretim+enerji maliyeti
VALUE_OF_TIME_TL_H = float(os.environ.get("VALUE_OF_TIME_TL_H", "150"))  # TL/araç-saat

TENANTS = ("malatya-bb", "battalgazi", "yesilyurt")
METRO = "malatya-bb"
