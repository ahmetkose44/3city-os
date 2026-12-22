-- 014: dış trafik kaynakları (TomTom ücretsiz katman ve kurumsal akış), yol eşleme, kota sayacı
-- Hızlar yol parçası (road.id) başına tutulur; kaynak ve güven ayrı alanlardadır. Ham yanıt saklanmaz.

-- Doğrudan eşleme için harita kimlikleri (boşsa geometriyle eşlenir). Overture GERS kimliği 32 onaltılık karakter.
ALTER TABLE road ADD COLUMN gers_id text;
ALTER TABLE road ADD COLUMN osm_way_id bigint;
CREATE INDEX ON road (gers_id) WHERE gers_id IS NOT NULL;
CREATE INDEX ON road (osm_way_id) WHERE osm_way_id IS NOT NULL;

CREATE TABLE traffic_speed_obs (
  ts            timestamptz NOT NULL,
  road_id       bigint NOT NULL,
  source        text NOT NULL CHECK (source IN ('tomtom_tile','tomtom_segment','tomtom_feed','tomtom_datex')),
  minutes_ahead smallint NOT NULL DEFAULT 0,      -- 0 = şimdi, >0 = TomTom tahmini
  speed_kmh     real,
  free_flow_kmh real,
  rel_speed     real,                             -- hız / serbest akış hızı (0-1)
  travel_time_s real,
  confidence    real,                             -- 0-1 (TomTom güveni × eşleme puanı)
  closure       boolean NOT NULL DEFAULT false,
  match         text NOT NULL                     -- geom | openlr | gers | osm
);
SELECT create_hypertable('traffic_speed_obs', 'ts');
CREATE INDEX ON traffic_speed_obs (road_id, ts DESC);

-- Dış konum referansı → yol parçaları (karo geometrisi ve OpenLR her seferinde yeniden eşlenmesin)
CREATE TABLE traffic_ref_map (
  ref        text PRIMARY KEY,                    -- g:<geometri özeti> | o:<openlr özeti>
  road_ids   bigint[] NOT NULL,
  score      real NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE traffic_incident_ext (
  id          text PRIMARY KEY,
  source      text NOT NULL,
  category    smallint,                            -- 1 kaza, 6 sıkışıklık, 7 şerit kapalı, 8 yol kapalı, 9 yol çalışması...
  magnitude   smallint,                            -- 0 bilinmiyor, 1 hafif, 2 orta, 3 büyük, 4 kapalı/süresiz
  description text,
  from_name   text,
  to_name     text,
  length_m    real,
  delay_s     integer,
  start_time  timestamptz,
  end_time    timestamptz,
  road_ids    bigint[] NOT NULL DEFAULT '{}',
  geom        geometry(Geometry, 4326),
  seen_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON traffic_incident_ext USING gist (geom);

-- Güzergâh çapraz kontrolü: TomTom canlı süre ile bizim modelin süresi
CREATE TABLE traffic_route_check (
  ts            timestamptz NOT NULL DEFAULT now(),
  corridor      text NOT NULL,
  tomtom_s      real NOT NULL,
  tomtom_delay_s real,
  model_s       real,
  length_m      real
);
CREATE INDEX ON traffic_route_check (corridor, ts DESC);

CREATE TABLE api_quota (
  provider      text NOT NULL,
  product       text NOT NULL,
  month         date NOT NULL,
  used          integer NOT NULL DEFAULT 0,
  budget        integer NOT NULL,
  last_at       timestamptz,
  last_error    text,
  last_error_at timestamptz,
  PRIMARY KEY (provider, product, month)
);

GRANT SELECT ON traffic_speed_obs, traffic_ref_map, traffic_incident_ext, traffic_route_check, api_quota TO app_user;
