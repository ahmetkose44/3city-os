-- 3City OS çekirdek şema 001: uzantılar, kiracılar, uygulama rolü
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS timescaledb;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- Uygulama bu rolle bağlanır. Tablo sahibi değildir, bu yüzden satır düzeyi
-- güvenlik (RLS) her sorguda uygulanır.
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_user') THEN
    CREATE ROLE app_user LOGIN PASSWORD 'app_user_dev_password';
  END IF;
END $$;

CREATE TABLE tenant (
  id          text PRIMARY KEY,               -- malatya-bb | battalgazi | yesilyurt
  name        text NOT NULL,
  short_name  text NOT NULL,
  kind        text NOT NULL CHECK (kind IN ('metropolitan', 'district')),
  district_code text UNIQUE                   -- coğrafi verideki ilçe kodu (bg, ys)
);

INSERT INTO tenant (id, name, short_name, kind, district_code) VALUES
  ('malatya-bb', 'Malatya Büyükşehir Belediyesi', 'Büyükşehir', 'metropolitan', NULL),
  ('battalgazi', 'Battalgazi Belediyesi', 'Battalgazi', 'district', 'bg'),
  ('yesilyurt',  'Yeşilyurt Belediyesi',  'Yeşilyurt',  'district', 'ys');

-- Oturumun kiracısı: API her işlemde SET LOCAL app.tenant = '...' yapar.
CREATE FUNCTION app_tenant() RETURNS text LANGUAGE sql STABLE AS
$$ SELECT current_setting('app.tenant', true) $$;

-- Büyükşehir her şeyi görür; ilçe yalnızca kendi kayıtlarını ve paylaşılanları.
CREATE FUNCTION tenant_can_see(row_tenant text, shared text[] DEFAULT '{}') RETURNS boolean
LANGUAGE sql STABLE AS
$$ SELECT app_tenant() = 'malatya-bb' OR app_tenant() = row_tenant OR app_tenant() = ANY (shared) $$;
