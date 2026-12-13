-- 007: ALO 153 / Beyaz Masa anlık kayıt entegrasyonu (Open311 GeoReport v2 biçimi)

-- Dış sistemdeki kayıt kimliği: aynı kayıt iki kez gelirse (yeniden deneme, çekme + web kancası) tek satır kalır.
ALTER TABLE complaint
  ADD COLUMN source_system     text,              -- alo153 | beyaz_masa | cimer | ...
  ADD COLUMN external_id       text,              -- çağrı merkezi kayıt numarası
  ADD COLUMN source_created_at timestamptz,       -- kaydın çağrı merkezinde açıldığı an
  ADD COLUMN address           text,
  ADD COLUMN suggested_team_id text REFERENCES field_team(id);   -- en yakın uygun ekip önerisi
CREATE UNIQUE INDEX complaint_external_uq ON complaint (source_system, external_id) WHERE external_id IS NOT NULL;

-- Entegrasyon günlüğü: her gelen kaydın sonucu ve gecikmesi (bağlantı sağlığı göstergesi için)
CREATE TABLE intake_log (
  id            bigserial PRIMARY KEY,
  ts            timestamptz NOT NULL DEFAULT now(),
  source_system text NOT NULL,
  transport     text NOT NULL,                    -- webhook | poll
  external_id   text,
  complaint_id  text,
  outcome       text NOT NULL,                    -- created | updated | duplicate | rejected
  latency_ms    integer,                          -- çağrı merkezinde açılış → 3City'ye düşüş
  error         text
);
CREATE INDEX ON intake_log (ts DESC);

-- Çekme (polling) işçisinin kaldığı yer
CREATE TABLE intake_cursor (
  source_system text PRIMARY KEY,
  cursor        text NOT NULL,
  updated_at    timestamptz NOT NULL DEFAULT now()
);

GRANT SELECT, INSERT ON intake_log TO app_user;
GRANT USAGE ON SEQUENCE intake_log_id_seq TO app_user;
GRANT SELECT, INSERT, UPDATE ON intake_cursor TO app_user;

-- Panoya anlık itme: her yeni kayıt ve durum değişikliği LISTEN 'complaint' dinleyicilerine düşer.
CREATE FUNCTION complaint_notify() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM pg_notify('complaint', json_build_object(
    'op', lower(TG_OP), 'id', NEW.id, 'tenant', NEW.tenant_id, 'status', NEW.status,
    'channel', NEW.channel, 'category', NEW.category, 'priority', NEW.priority)::text);
  RETURN NEW;
END $$;
CREATE TRIGGER complaint_notify AFTER INSERT OR UPDATE OF status, team_id ON complaint
  FOR EACH ROW EXECUTE FUNCTION complaint_notify();
