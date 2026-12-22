-- 013: hava kalitesi mikro sensör ağı ve akıllı aydınlatma direkleri
-- Pekin: binlerce düşük maliyetli PM2.5 sensörü kirliliğin kaynağını sokak düzeyinde bulur ve denetim ekibini
-- oraya yönlendirir. Akıllı direk: aydınlatma + kamera + sensör + 5G baz istasyonu + şarj + acil çağrı butonu.

CREATE TABLE air_sensor (
  id              text PRIMARY KEY,                 -- HK-001
  tenant_id       text NOT NULL REFERENCES tenant(id),
  neighborhood_id text REFERENCES neighborhood(id),
  grid_cell_id    text REFERENCES grid_cell(id),
  source_bias     real NOT NULL DEFAULT 1,          -- TEMSİLİ: çevresindeki kaynak yoğunluğu (sanayi, kömürlü ısınma)
  is_mock         boolean NOT NULL DEFAULT true,
  geom            geometry(Point, 4326) NOT NULL
);
CREATE INDEX ON air_sensor USING gist (geom);

CREATE TABLE air_reading (
  ts         timestamptz NOT NULL,
  sensor_id  text NOT NULL REFERENCES air_sensor(id),
  pm25       real NOT NULL,
  pm10       real NOT NULL,
  no2        real NOT NULL,
  is_mock    boolean NOT NULL DEFAULT true
);
SELECT create_hypertable('air_reading', 'ts');
CREATE INDEX ON air_reading (sensor_id, ts DESC);

-- Sıcak nokta: sensör, çevresindeki sensörlerden belirgin yüksekse yerel bir kaynak vardır
CREATE TABLE air_hotspot (
  id           bigserial PRIMARY KEY,
  sensor_id    text NOT NULL REFERENCES air_sensor(id),
  detected_at  timestamptz NOT NULL DEFAULT now(),
  pm25         real NOT NULL,
  background   real NOT NULL,                       -- çevredeki sensörlerin medyanı
  likely_source text NOT NULL,
  status       text NOT NULL DEFAULT 'open' CHECK (status IN ('open','dispatched','closed')),
  complaint_id text REFERENCES complaint(id),
  closed_at    timestamptz
);
CREATE INDEX ON air_hotspot (status);

CREATE TABLE smart_pole (
  id          text PRIMARY KEY,                     -- AD-001
  tenant_id   text NOT NULL REFERENCES tenant(id),
  road_name   text,
  has_camera  boolean NOT NULL, has_air boolean NOT NULL, has_noise boolean NOT NULL,
  has_5g      boolean NOT NULL, has_ev boolean NOT NULL, has_sos boolean NOT NULL,
  led_w       smallint NOT NULL,                    -- LED armatür gücü (eski sodyum armatür 250 W)
  status      text NOT NULL DEFAULT 'ok' CHECK (status IN ('ok','fault','offline')),
  is_mock     boolean NOT NULL DEFAULT true,
  geom        geometry(Point, 4326) NOT NULL
);
CREATE INDEX ON smart_pole USING gist (geom);

CREATE TABLE pole_event (
  id          bigserial PRIMARY KEY,
  pole_id     text NOT NULL REFERENCES smart_pole(id),
  ts          timestamptz NOT NULL DEFAULT now(),
  kind        text NOT NULL CHECK (kind IN ('sos','fault','noise','crowd','ev')),
  detail      text NOT NULL,
  status      text NOT NULL DEFAULT 'open' CHECK (status IN ('open','handled')),
  incident_id text,
  handled_by  text,
  handled_at  timestamptz,
  is_mock     boolean NOT NULL DEFAULT true
);
CREATE INDEX ON pole_event (status, ts DESC);

ALTER TABLE complaint DROP CONSTRAINT complaint_channel_check;
ALTER TABLE complaint ADD CONSTRAINT complaint_channel_check
  CHECK (channel IN ('alo153','beyaz_masa','web','mobil','cimer','sosyal_medya','e_posta','sosyal_hizmet','grid','sensor'));

-- Hava ve aydınlatma verisi kamuya açık bilgi niteliğinde: tüm kiracılar okur; yazma işçilerde ve onaylı uçlarda
GRANT SELECT ON air_sensor, air_reading, smart_pole TO app_user;
GRANT SELECT, UPDATE ON air_hotspot, pole_event TO app_user;
