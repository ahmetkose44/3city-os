-- 008: saha ekibi uygulaması, kurum noktaları, mahalle nüfus ve sosyal veri, KVKK hassas erişim

-- ---------- kurum noktaları (Overture Places, ODbL) ----------
CREATE TABLE poi (
  id       bigserial PRIMARY KEY,
  category text NOT NULL,          -- okul | saglik | emniyet | kamu | valilik | belediye | park | ibadet
  name     text,
  neighborhood_id text REFERENCES neighborhood(id),
  geom     geometry(Point, 4326) NOT NULL
);
CREATE INDEX ON poi USING gist (geom);
GRANT SELECT ON poi TO app_user;

-- ---------- saha ekibi uygulaması ----------
ALTER TABLE complaint DROP CONSTRAINT complaint_channel_check;
ALTER TABLE complaint ADD CONSTRAINT complaint_channel_check
  CHECK (channel IN ('alo153','beyaz_masa','web','mobil','cimer','sosyal_medya','e_posta','sosyal_hizmet'));
ALTER TABLE complaint
  ADD COLUMN en_route_at timestamptz,
  ADD COLUMN arrived_at  timestamptz,
  ADD COLUMN arrival_distance_m integer,          -- varış bildirimindeki konumun kayda uzaklığı
  ADD COLUMN social_person_id text;               -- sosyal hizmet ziyareti ise kişi kaydı (yalnız atanan ekibe açılır)

-- İşi kapatmanın kanıtı: konum ve saat damgalı fotoğraf
CREATE TABLE complaint_photo (
  id           bigserial PRIMARY KEY,
  complaint_id text NOT NULL REFERENCES complaint(id),
  team_id      text NOT NULL REFERENCES field_team(id),
  taken_at     timestamptz NOT NULL,
  geom         geometry(Point, 4326) NOT NULL,
  distance_m   integer NOT NULL,                  -- kayıt noktasına uzaklık
  mime         text NOT NULL,
  sha256       text NOT NULL,
  bytes        bytea NOT NULL,
  uploaded_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON complaint_photo (complaint_id);

-- Çevrimdışı telefondan gelen eylemler bağlantı dönünce yeniden gönderilir: aynı eylem iki kez işlenmez
CREATE TABLE field_action (
  client_action_id uuid PRIMARY KEY,
  complaint_id     text NOT NULL,
  team_id          text NOT NULL,
  action           text NOT NULL,
  client_ts        timestamptz,
  result           jsonb NOT NULL,
  received_at      timestamptz NOT NULL DEFAULT now()
);

-- Vatandaşa bildirim kuyruğu: "ekibiniz yola çıktı", "talebiniz çözüldü".
-- Telefon numarası 3City'de yok (KVKK): bildirim, kaydın geldiği çağrı merkezine geri çağrı ile ya da
-- belediye uygulaması kullanıcısına anlık bildirimle gider.
CREATE TABLE citizen_notice (
  id           bigserial PRIMARY KEY,
  complaint_id text NOT NULL REFERENCES complaint(id),
  kind         text NOT NULL CHECK (kind IN ('received','en_route','arrived','resolved')),
  text         text NOT NULL,
  status       text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','sent','logged','failed')),
  via          text,
  error        text,
  created_at   timestamptz NOT NULL DEFAULT now(),
  sent_at      timestamptz
);
CREATE INDEX ON citizen_notice (status) WHERE status = 'queued';

GRANT SELECT, INSERT ON complaint_photo, field_action, citizen_notice TO app_user;
GRANT USAGE ON SEQUENCE complaint_photo_id_seq, citizen_notice_id_seq TO app_user;
ALTER TABLE complaint_photo ENABLE ROW LEVEL SECURITY;
CREATE POLICY photo_rw ON complaint_photo
  USING (EXISTS (SELECT 1 FROM complaint k WHERE k.id = complaint_id))
  WITH CHECK (EXISTS (SELECT 1 FROM complaint k WHERE k.id = complaint_id));

-- ---------- mahalle nüfus ve sosyal veri (toplulaştırılmış) ----------
CREATE TABLE nb_demography (
  neighborhood_id text NOT NULL REFERENCES neighborhood(id),
  tenant_id       text NOT NULL REFERENCES tenant(id),
  age_band        text NOT NULL,                 -- 0-14 | 15-24 | 25-44 | 45-64 | 65-79 | 80+
  male            integer NOT NULL,
  female          integer NOT NULL,
  is_mock         boolean NOT NULL DEFAULT true,
  PRIMARY KEY (neighborhood_id, age_band)
);
CREATE TABLE nb_social (
  neighborhood_id   text PRIMARY KEY REFERENCES neighborhood(id),
  tenant_id         text NOT NULL REFERENCES tenant(id),
  disabled          integer NOT NULL,            -- engelli kişi
  severe_disabled   integer NOT NULL,            -- ağır engelli (%70+)
  care_dependent    integer NOT NULL,            -- bakıma muhtaç (evde bakım kaydı)
  elderly_alone     integer NOT NULL,            -- yalnız yaşayan 65+
  satisfaction      real,                        -- belediye anketi, 0-100
  satisfaction_n    integer,                     -- anket yanıt sayısı
  -- gerçek konumlardan hesaplanan erişim (poi tablosu)
  nearest_health_km real,
  nearest_park_km   real,
  worship_1km       integer,
  parks_800m        integer,
  is_mock           boolean NOT NULL DEFAULT true
);
GRANT SELECT ON nb_demography, nb_social TO app_user;
ALTER TABLE nb_demography ENABLE ROW LEVEL SECURITY;
CREATE POLICY demo_read ON nb_demography FOR SELECT USING (tenant_can_see(tenant_id));
ALTER TABLE nb_social ENABLE ROW LEVEL SECURITY;
CREATE POLICY social_read ON nb_social FOR SELECT USING (tenant_can_see(tenant_id));

-- ---------- kişi düzeyi hassas kayıtlar (KVKK özel nitelikli veri) ----------
-- app_user bu tabloyu DOĞRUDAN OKUYAMAZ. Okuma yalnız aşağıdaki fonksiyonlarla, geçerli bir erişim izniyle olur.
CREATE TABLE social_person (
  id              text PRIMARY KEY,              -- SH-4123
  tenant_id       text NOT NULL REFERENCES tenant(id),
  neighborhood_id text NOT NULL REFERENCES neighborhood(id),
  full_name       text NOT NULL,
  masked_name     text NOT NULL,
  age             smallint NOT NULL,
  condition       text NOT NULL,                 -- yalnız yaşıyor | yatağa bağımlı | ağır engelli ...
  need            text NOT NULL,                 -- sıcak yemek | tahliyede araç | evde sağlık ...
  address         text NOT NULL,
  address_masked  text NOT NULL,
  geom            geometry(Point, 4326),
  is_mock         boolean NOT NULL DEFAULT true
);
REVOKE ALL ON social_person FROM app_user;

CREATE TABLE sensitive_access (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  actor           text NOT NULL,
  role            text NOT NULL,
  tenant_id       text NOT NULL REFERENCES tenant(id),
  neighborhood_id text NOT NULL REFERENCES neighborhood(id),
  purpose         text NOT NULL,
  opened_at       timestamptz NOT NULL DEFAULT now(),
  expires_at      timestamptz NOT NULL DEFAULT now() + interval '15 minutes',
  closed_at       timestamptz
);
GRANT SELECT, INSERT, UPDATE (closed_at) ON sensitive_access TO app_user;

-- İzin geçerliyse (aynı kullanıcı, sosyal hizmet rolü, süresi dolmamış, kapatılmamış) o mahallenin maskeli listesi.
CREATE FUNCTION social_persons(p_access uuid, p_actor text) RETURNS TABLE
  (id text, masked_name text, age smallint, condition text, need text, address_masked text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT p.id, p.masked_name, p.age, p.condition, p.need, p.address_masked
  FROM social_person p JOIN sensitive_access a ON a.neighborhood_id = p.neighborhood_id
  WHERE a.id = p_access AND a.actor = p_actor AND a.role = 'sosyal' AND a.closed_at IS NULL AND a.expires_at > now()
  ORDER BY p.id
$$;
-- Tam ad ve adres yalnız o kişi için açılmış ziyaret görevine atanmış ekibe.
CREATE FUNCTION social_visit_detail(p_complaint text, p_team text) RETURNS TABLE
  (full_name text, age smallint, condition text, need text, address text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT p.full_name, p.age, p.condition, p.need, p.address
  FROM complaint k JOIN social_person p ON p.id = k.social_person_id
  WHERE k.id = p_complaint AND k.team_id = p_team AND k.status IN ('assigned','in_progress')
$$;
CREATE FUNCTION social_person_point(p_access uuid, p_actor text, p_person text) RETURNS TABLE
  (neighborhood_id text, tenant_id text, lon float8, lat float8, masked_name text, condition text, need text, age smallint)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT p.neighborhood_id, p.tenant_id, ST_X(p.geom), ST_Y(p.geom), p.masked_name, p.condition, p.need, p.age
  FROM social_person p JOIN sensitive_access a ON a.neighborhood_id = p.neighborhood_id
  WHERE a.id = p_access AND a.actor = p_actor AND a.role = 'sosyal' AND a.closed_at IS NULL AND a.expires_at > now()
    AND p.id = p_person
$$;
REVOKE ALL ON FUNCTION social_persons, social_visit_detail, social_person_point FROM PUBLIC;
GRANT EXECUTE ON FUNCTION social_persons, social_visit_detail, social_person_point TO app_user;
