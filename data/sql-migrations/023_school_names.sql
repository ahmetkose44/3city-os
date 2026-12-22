-- Kurum adının resmi kaynaktan geldiği (ör. ABD'de NCES okul listesi) ve okul binasının adı
ALTER TABLE poi ADD COLUMN IF NOT EXISTS official boolean NOT NULL DEFAULT false;
ALTER TABLE building ADD COLUMN IF NOT EXISTS name text;
