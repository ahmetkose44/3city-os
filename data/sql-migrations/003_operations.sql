-- 003: operasyon tabloları (varlıklar, ölçümler, olaylar, senaryolar, onay, denetim)

-- Sahadaki varlıklar: sensör, DMA, depo, itfaiye istasyonu, toplanma alanı, kavşak...
CREATE TABLE asset (
  id          text PRIMARY KEY,                -- NGSI-LD URN
  type        text NOT NULL,                   -- AirQualityObserved | TrafficFlowObserved | WaterNetwork | FireStation | ...
  tenant_id   text NOT NULL REFERENCES tenant(id),  -- sahibi (su, ulaşım, itfaiye: malatya-bb)
  district_code text REFERENCES district(code),     -- bulunduğu ilçe (ilçe okuma izni için)
  name        text NOT NULL,
  props       jsonb NOT NULL DEFAULT '{}',
  is_mock     boolean NOT NULL DEFAULT true,   -- true: temsili varlık, gerçek envanterle değişecek
  geom        geometry(Geometry, 4326) NOT NULL
);
CREATE INDEX ON asset USING gist (geom);
CREATE INDEX ON asset (type);

-- Zaman serisi ölçümleri (TimescaleDB hypertable)
CREATE TABLE observation (
  entity_id  text NOT NULL,
  attr       text NOT NULL,                    -- pm10 | pm25 | no2 | flow | pressure | volume | delay ...
  ts         timestamptz NOT NULL,
  value      double precision,
  quality    real,                             -- 0-1 veri kalite skoru
  source     text NOT NULL,                    -- mock | afad | cevre-bakanligi | scada-maski ...
  tenant_id  text NOT NULL
);
SELECT create_hypertable('observation', 'ts');
CREATE INDEX ON observation (entity_id, attr, ts DESC);

CREATE TABLE incident (
  id           text PRIMARY KEY,               -- urn:ngsi-ld:3city:Incident:...
  tenant_id    text NOT NULL REFERENCES tenant(id),  -- kaydı açan kiracı
  assignees    text[] NOT NULL,                -- ilçeler arası paylaşım
  type         text NOT NULL,                  -- fire | pipe_burst | traffic | air | earthquake ...
  title        text NOT NULL,
  description  text,
  severity     smallint NOT NULL CHECK (severity BETWEEN 1 AND 4),
  state        text NOT NULL DEFAULT 'detected'
               CHECK (state IN ('detected','verified','assigned','responding','closed')),
  dispatched_unit text,
  is_mock      boolean NOT NULL DEFAULT true,
  geom         geometry(Point, 4326) NOT NULL,
  neighborhood_id text REFERENCES neighborhood(id),
  opened_at    timestamptz NOT NULL DEFAULT now(),
  closed_at    timestamptz
);

CREATE SEQUENCE incident_seq START 2100;

CREATE TABLE earthquake_event (                -- AFAD akışı veya mock
  id         text PRIMARY KEY,
  ts         timestamptz NOT NULL,
  magnitude  real NOT NULL,
  depth_km   real,
  location   text,
  source     text NOT NULL,                    -- afad | mock
  geom       geometry(Point, 4326) NOT NULL
);

CREATE TABLE scenario (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id  text NOT NULL,
  kind       text NOT NULL,                    -- quake | pressure | signal | coverage
  params     jsonb NOT NULL,
  result     jsonb,
  model      text NOT NULL,                    -- model adı ve sürümü (Promise Gate kaynağı)
  created_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE action_request (                  -- iki aşamalı onay
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id   text NOT NULL,                   -- yetkili kiracı (işlemi uygulayacak olan)
  origin_tenant text NOT NULL,                 -- talebi açan kiracı (ilçe talebi ise ilçe)
  action      text NOT NULL,                   -- signal_plan | pressure_setpoint | valve | mass_alert | dispatch
  target      text NOT NULL,
  params      jsonb NOT NULL DEFAULT '{}',
  reason      text NOT NULL,
  proposed_by text NOT NULL,
  approved_by text,
  status      text NOT NULL DEFAULT 'pending'
              CHECK (status IN ('pending','approved','rejected')),
  created_at  timestamptz NOT NULL DEFAULT now(),
  decided_at  timestamptz
);

CREATE TABLE audit_log (                       -- yalnızca ekleme, hash zinciri
  seq        bigserial PRIMARY KEY,
  ts         timestamptz NOT NULL DEFAULT now(),
  actor      text NOT NULL,
  tenant_id  text NOT NULL,
  action     text NOT NULL,
  payload    jsonb NOT NULL,
  prev_hash  text NOT NULL,
  hash       text NOT NULL                     -- sha256(prev_hash || seq || ts || actor || tenant || action || payload)
);
-- Denetim kaydı değiştirilemez: güncelleme ve silme yasak.
CREATE FUNCTION audit_immutable() RETURNS trigger LANGUAGE plpgsql AS
$$ BEGIN RAISE EXCEPTION 'audit_log yalnızca ekleme yapılabilir'; END $$;
CREATE TRIGGER audit_no_update BEFORE UPDATE OR DELETE ON audit_log
  FOR EACH ROW EXECUTE FUNCTION audit_immutable();

-- Onaylanan işlemlerin etkisi (ör. uyarlanabilir sinyal planı açık mı, DMA basınç hedefi).
-- Mock veri akışı bu ayarları okur; gerçek sistemde OT komut kapısına (IEC 62443) gider.
CREATE TABLE control_setting (
  key        text PRIMARY KEY,                 -- signal_plan:adaptive | pressure_setpoint:{dma}
  tenant_id  text NOT NULL,
  value      jsonb NOT NULL,
  updated_by text NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now()
);
