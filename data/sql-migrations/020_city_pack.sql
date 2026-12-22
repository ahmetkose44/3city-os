-- 020: şehirden bağımsız kiracı yetkisi. "Her şeyi gören üst yönetim" artık sabit 'malatya-bb' değil,
-- tenant.kind = 'metropolitan' olan kiracı (şehir paketindeki metro). Malatya'da davranış aynıdır.
-- Tekrar çalışsa da bozulmaz.

CREATE OR REPLACE FUNCTION is_metro(t text) RETURNS boolean LANGUAGE sql STABLE AS
$$ SELECT EXISTS (SELECT 1 FROM tenant WHERE id = t AND kind = 'metropolitan') $$;

CREATE OR REPLACE FUNCTION tenant_can_see(row_tenant text, shared text[] DEFAULT '{}') RETURNS boolean
LANGUAGE sql STABLE AS
$$ SELECT is_metro(app_tenant()) OR app_tenant() = row_tenant OR app_tenant() = ANY (shared) $$;

DROP POLICY IF EXISTS asset_read ON asset;
CREATE POLICY asset_read ON asset FOR SELECT
  USING (is_metro(app_tenant()) OR tenant_id = app_tenant()
         OR district_code = (SELECT district_code FROM tenant WHERE id = app_tenant()));

DROP POLICY IF EXISTS observation_read ON observation;
CREATE POLICY observation_read ON observation FOR SELECT USING (
  is_metro(app_tenant()) OR tenant_id = app_tenant()
  OR EXISTS (SELECT 1 FROM asset a WHERE a.id = observation.entity_id));

DROP POLICY IF EXISTS action_read ON action_request;
CREATE POLICY action_read ON action_request FOR SELECT
  USING (app_tenant() IN (tenant_id, origin_tenant) OR is_metro(app_tenant()));

DROP POLICY IF EXISTS media_read ON media_post;
CREATE POLICY media_read ON media_post FOR SELECT USING (is_metro(app_tenant()) OR app_tenant() = ANY (tenants));

GRANT EXECUTE ON FUNCTION is_metro(text) TO app_user;

-- Genel toplu taşıma gerçek zamanlı akışları (GTFS-Realtime: MTA LIRR, metro, otobüs...). Şehirden bağımsız.
CREATE TABLE IF NOT EXISTS transit_rt_trip (
  feed        text NOT NULL,
  trip_id     text NOT NULL,
  route_id    text,
  start_date  text,
  delay_s     int,
  next_stop   text,
  next_time   timestamptz,
  stops       int,
  updated_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (feed, trip_id)
);
CREATE TABLE IF NOT EXISTS transit_rt_vehicle (
  feed        text NOT NULL,
  vehicle_id  text NOT NULL,
  trip_id     text,
  route_id    text,
  stop_id     text,
  status      int,
  bearing     real,
  ts          timestamptz,
  geom        geometry(Point, 4326),
  updated_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (feed, vehicle_id)
);
CREATE TABLE IF NOT EXISTS transit_rt_alert (
  feed        text NOT NULL,
  id          text NOT NULL,
  header      text,
  description text,
  effect      text,
  routes      text[] NOT NULL DEFAULT '{}',
  stops       text[] NOT NULL DEFAULT '{}',
  starts_at   timestamptz,
  ends_at     timestamptz,
  updated_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (feed, id)
);
CREATE TABLE IF NOT EXISTS transit_rt_feed (
  feed        text PRIMARY KEY,
  name        text,
  kind        text,
  last_ok     timestamptz,
  feed_ts     timestamptz,
  entities    int,
  last_error  text,
  last_error_at timestamptz
);
-- Resmî hava uyarıları (ABD: NWS). Türkiye'de MGM uyarısı protokolle gelirse aynı tablo kullanılır.
CREATE TABLE IF NOT EXISTS weather_alert_ext (
  id          text PRIMARY KEY,
  source      text NOT NULL,
  event       text,
  severity    text,
  urgency     text,
  level       text,
  headline    text,
  area        text,
  sender      text,
  instruction text,
  url         text,
  onset       timestamptz,
  expires     timestamptz,
  updated_at  timestamptz NOT NULL DEFAULT now()
);
GRANT SELECT ON transit_rt_trip, transit_rt_vehicle, transit_rt_alert, transit_rt_feed, weather_alert_ext TO app_user;
