-- 015: model ↔ TomTom güzergâh kalibrasyonu.
-- Bu dosyadan itibaren göçler tekrar çalıştırılabilir yazılır (IF NOT EXISTS): yeni kurulumda initdb,
-- mevcut kurulumda seed (app/migrate.py) uygular; ikisi de çalışırsa zarar yok.
ALTER TABLE traffic_route_check ADD COLUMN IF NOT EXISTS model_len_m  real;     -- modelin seçtiği yolun uzunluğu
ALTER TABLE traffic_route_check ADD COLUMN IF NOT EXISTS model_ff_s   real;     -- modelin serbest akış süresi (kalibrasyonsuz)
ALTER TABLE traffic_route_check ADD COLUMN IF NOT EXISTS ff_by_class  jsonb;    -- {sınıf: serbest akış sn} (kalibrasyonsuz)
ALTER TABLE traffic_route_check ADD COLUMN IF NOT EXISTS n_junctions  integer;  -- yoldaki sinyalize kavşak sayısı

CREATE TABLE IF NOT EXISTS traffic_calibration (
  id               bigserial PRIMARY KEY,
  ts               timestamptz NOT NULL DEFAULT now(),
  factors          jsonb NOT NULL,         -- {sınıf: süre çarpanı}; >1 model fazla hızlıydı
  junction_delay_s real NOT NULL,          -- boş yolda kavşak başına gecikme (sn)
  n_samples        integer NOT NULL,       -- kullanılan ölçüm (yol eşleşen)
  n_mismatch       integer NOT NULL,       -- uzunluğu tutmayan, dışarıda bırakılan ölçüm
  mape_before      real,                   -- kalibrasyonsuz serbest akış hatası (%)
  mape_after       real,                   -- kalibrasyonlu serbest akış hatası (%)
  live_mape        real,                   -- canlı model ↔ TomTom hatası, son 48 saat (%)
  calibrated       boolean NOT NULL DEFAULT false
);
GRANT SELECT ON traffic_calibration TO app_user;
