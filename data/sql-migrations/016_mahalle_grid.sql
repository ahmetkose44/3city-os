-- 016: grid hücresi = mahalle, görevli = mahalle muhtarı (Ahmet, 2026-12-21).
-- 500 m kare hücreler yerine her mahalle bir hücre; sorumlu, belediye sitesinde yayımlanan muhtar.
-- Tekrar çalıştırılabilir (initdb ve seed ikisi de uygulayabilir).
ALTER TABLE grid_cell ALTER COLUMN geom TYPE geometry(MultiPolygon, 4326) USING ST_Multi(geom);
ALTER TABLE grid_cell ADD COLUMN IF NOT EXISTS kind        text NOT NULL DEFAULT 'kare';  -- kare | mahalle
ALTER TABLE grid_cell ADD COLUMN IF NOT EXISTS name        text;                          -- mahalle adı
ALTER TABLE grid_cell ADD COLUMN IF NOT EXISTS geom_source text;                          -- sınırın kaynağı / yaklaşık mı

ALTER TABLE field_team ADD COLUMN IF NOT EXISTS person_name text;   -- muhtarın adı (görevli gerçek kişi ise)
ALTER TABLE field_team ADD COLUMN IF NOT EXISTS phone       text;   -- yalnız yayımlanmış iletişim; depoda tutulmaz
ALTER TABLE field_team ADD COLUMN IF NOT EXISTS source_url  text;   -- adın / telefonun kaynağı
ALTER TABLE field_team ADD COLUMN IF NOT EXISTS source_date date;
