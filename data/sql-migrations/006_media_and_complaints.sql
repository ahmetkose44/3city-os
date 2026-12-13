-- 006: açık kaynak medya takibi ve ihbar / şikâyet yönetimi

-- Yerel medya ve sosyal medyadaki herkese açık paylaşımlar.
-- KVKK: yalnızca herkese açık içerik; kişisel veri en az düzeyde (kullanıcı adı), 90 gün saklama önerilir.
CREATE TABLE media_post (
  id          text PRIMARY KEY,                -- kaynak:kimlik
  source      text NOT NULL,                   -- rss | google_news | bluesky | mock
  outlet      text NOT NULL,                   -- yayın / platform adı
  author      text,
  url         text,
  title       text,
  body        text NOT NULL,
  published_at timestamptz NOT NULL,
  fetched_at  timestamptz NOT NULL DEFAULT now(),
  keywords    text[] NOT NULL,                 -- eşleşen izleme kelimeleri
  tenants     text[] NOT NULL,                 -- ilgili belediyeler
  topic       text,                            -- su | trafik | temizlik | ulasim | afet | ...
  sentiment   real,                            -- -1 olumsuz .. +1 olumlu
  mentions_mayor boolean NOT NULL DEFAULT false,
  is_mock     boolean NOT NULL DEFAULT false
);
CREATE INDEX ON media_post (published_at DESC);

-- Saha ekipleri (su arıza, fen işleri, temizlik, zabıta, park-bahçe...)
CREATE TABLE field_team (
  id         text PRIMARY KEY,
  tenant_id  text NOT NULL REFERENCES tenant(id),
  name       text NOT NULL,
  unit       text NOT NULL,                    -- su | fen | temizlik | zabita | park | ulasim | itfaiye
  status     text NOT NULL DEFAULT 'available' CHECK (status IN ('available','en_route','on_site','off_duty')),
  is_mock    boolean NOT NULL DEFAULT true,
  geom       geometry(Point, 4326) NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now()
);

-- İhbar ve şikâyetler: ALO 153, Beyaz Masa, web, mobil uygulama, CİMER, sosyal medya
CREATE SEQUENCE complaint_seq START 10001;
CREATE TABLE complaint (
  id           text PRIMARY KEY,               -- IHB-10001
  tenant_id    text NOT NULL REFERENCES tenant(id),   -- sorumlu belediye
  channel      text NOT NULL CHECK (channel IN ('alo153','beyaz_masa','web','mobil','cimer','sosyal_medya','e_posta')),
  category     text NOT NULL,                  -- su_ariza | yol_kaldirim | temizlik | aydinlatma | gurultu | zabita | park | ulasim | diger
  description  text NOT NULL,
  citizen_ref  text,                           -- KVKK: ad/telefon burada değil, çağrı merkezi kaydına referans
  priority     smallint NOT NULL DEFAULT 2 CHECK (priority BETWEEN 1 AND 3),   -- 3 acil
  status       text NOT NULL DEFAULT 'received'
               CHECK (status IN ('received','assigned','in_progress','resolved','rejected')),
  team_id      text REFERENCES field_team(id),
  neighborhood_id text REFERENCES neighborhood(id),
  geom         geometry(Point, 4326),
  sla_due      timestamptz NOT NULL,
  resolution_note text,
  is_mock      boolean NOT NULL DEFAULT false,
  created_at   timestamptz NOT NULL DEFAULT now(),
  assigned_at  timestamptz,
  started_at   timestamptz,
  resolved_at  timestamptz
);
CREATE INDEX ON complaint (created_at DESC);
CREATE INDEX ON complaint (status);

CREATE TABLE complaint_event (                 -- durum geçmişi
  id           bigserial PRIMARY KEY,
  complaint_id text NOT NULL REFERENCES complaint(id),
  ts           timestamptz NOT NULL DEFAULT now(),
  actor        text NOT NULL,
  status       text NOT NULL,
  note         text
);

GRANT SELECT ON media_post, field_team, complaint, complaint_event TO app_user;
GRANT INSERT, UPDATE ON complaint, field_team TO app_user;
GRANT INSERT ON complaint_event TO app_user;
GRANT USAGE ON SEQUENCE complaint_seq, complaint_event_id_seq TO app_user;

ALTER TABLE complaint ENABLE ROW LEVEL SECURITY;
CREATE POLICY complaint_rw ON complaint USING (tenant_can_see(tenant_id)) WITH CHECK (tenant_can_see(tenant_id));
ALTER TABLE field_team ENABLE ROW LEVEL SECURITY;
CREATE POLICY team_rw ON field_team USING (tenant_can_see(tenant_id)) WITH CHECK (tenant_can_see(tenant_id));
ALTER TABLE media_post ENABLE ROW LEVEL SECURITY;
CREATE POLICY media_read ON media_post FOR SELECT USING (app_tenant() = 'malatya-bb' OR app_tenant() = ANY (tenants));
