-- 019: Copernicus Sentinel Hub işlem birimi (PU) sayacı. Göç tekrar çalışsa da bozulmaz.
ALTER TABLE api_quota ADD COLUMN IF NOT EXISTS pu double precision NOT NULL DEFAULT 0;
