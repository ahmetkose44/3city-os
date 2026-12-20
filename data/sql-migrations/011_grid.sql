-- 011: grid (hücre) yönetimi
-- Pekin'in kentsel grid yönetimi örneği: şehir yaklaşık 500 m x 500 m hücrelere bölünür, her hücrenin bir grid görevlisi
-- vardır. Görevli hücresini düzenli dolaşır, sorunu vatandaş aramadan önce görüp telefondan fotoğraflı bildirir,
-- kent yönetim merkezi işi ilgili birime yollar, iş bitince aynı görevli yerinde teyit eder (kapalı döngü).
-- Görevliler saha telefon uygulamasını kullanır; bu yüzden field_team içinde unit = 'grid' olarak tutulur.

CREATE TABLE grid_cell (
  id              text PRIMARY KEY,                 -- G-<doğu km>-<kuzey km> (UTM 37K, 500 m adım)
  tenant_id       text NOT NULL REFERENCES tenant(id),
  neighborhood_id text REFERENCES neighborhood(id), -- hücre merkezinin düştüğü mahalle
  officer_id      text REFERENCES field_team(id),   -- sorumlu grid görevlisi
  buildings       integer NOT NULL,
  population_est  integer NOT NULL,                 -- TEMSİLİ: mahalle nüfusu bina sayısına göre paylaştırıldı
  geom            geometry(Polygon, 4326) NOT NULL
);
CREATE INDEX ON grid_cell USING gist (geom);
CREATE INDEX ON grid_cell (officer_id);

-- Devriye: görevlinin hücreye girişi ve çıkışı (telefonda "hücreye giriş" ya da konumdan otomatik)
CREATE TABLE grid_patrol (
  id          bigserial PRIMARY KEY,
  cell_id     text NOT NULL REFERENCES grid_cell(id),
  officer_id  text NOT NULL REFERENCES field_team(id),
  started_at  timestamptz NOT NULL,
  ended_at    timestamptz,
  note        text,
  is_mock     boolean NOT NULL DEFAULT false,
  geom        geometry(Point, 4326)
);
CREATE INDEX ON grid_patrol (cell_id, started_at DESC);
CREATE INDEX ON grid_patrol (officer_id, started_at DESC);

-- Görevlinin bildirdiği kayıt ve kapanış teyidi
ALTER TABLE complaint DROP CONSTRAINT complaint_channel_check;
ALTER TABLE complaint ADD CONSTRAINT complaint_channel_check
  CHECK (channel IN ('alo153','beyaz_masa','web','mobil','cimer','sosyal_medya','e_posta','sosyal_hizmet','grid'));
ALTER TABLE complaint
  ADD COLUMN grid_cell_id  text REFERENCES grid_cell(id),
  ADD COLUMN reported_by   text,                   -- kaydı açan grid görevlisi (channel = 'grid')
  ADD COLUMN verify_status text CHECK (verify_status IN ('pending','confirmed','reopened')),
  ADD COLUMN verified_at   timestamptz,
  ADD COLUMN verified_by   text,
  ADD COLUMN reopen_count  smallint NOT NULL DEFAULT 0;
CREATE INDEX ON complaint (grid_cell_id, created_at DESC);

-- Konumu olan her kayıt hücresine bağlanır (vatandaş ihbarı da, görevli bildirimi de)
CREATE FUNCTION complaint_grid_cell() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.geom IS NOT NULL AND (NEW.grid_cell_id IS NULL OR TG_OP = 'UPDATE') THEN
    NEW.grid_cell_id := coalesce((SELECT id FROM grid_cell WHERE ST_Contains(geom, NEW.geom) LIMIT 1), NEW.grid_cell_id);
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER complaint_grid_cell BEFORE INSERT OR UPDATE OF geom ON complaint
  FOR EACH ROW EXECUTE FUNCTION complaint_grid_cell();

-- Çözülen kayıt, hücrenin grid görevlisine teyit için düşer
CREATE FUNCTION complaint_grid_verify() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.status = 'resolved' AND OLD.status IS DISTINCT FROM 'resolved' AND NEW.grid_cell_id IS NOT NULL THEN
    NEW.verify_status := 'pending';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER complaint_grid_verify BEFORE UPDATE ON complaint FOR EACH ROW EXECUTE FUNCTION complaint_grid_verify();

ALTER TABLE grid_cell ENABLE ROW LEVEL SECURITY;
CREATE POLICY grid_cell_read ON grid_cell FOR SELECT USING (tenant_can_see(tenant_id));
ALTER TABLE grid_patrol ENABLE ROW LEVEL SECURITY;
CREATE POLICY grid_patrol_rw ON grid_patrol
  USING (EXISTS (SELECT 1 FROM grid_cell g WHERE g.id = grid_patrol.cell_id))
  WITH CHECK (EXISTS (SELECT 1 FROM grid_cell g WHERE g.id = grid_patrol.cell_id));

GRANT SELECT ON grid_cell TO app_user;
GRANT SELECT, INSERT, UPDATE ON grid_patrol TO app_user;
GRANT USAGE ON SEQUENCE grid_patrol_id_seq TO app_user;
