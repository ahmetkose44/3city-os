-- 021: Mahalle başına bina sayısı ve risk payı sorguları. Nassau'da 405 bin bina var; dizinsiz her mahalle için tüm tablo taranıyordu.
CREATE INDEX IF NOT EXISTS building_neighborhood_idx ON building (neighborhood_id) INCLUDE (risk_class);
