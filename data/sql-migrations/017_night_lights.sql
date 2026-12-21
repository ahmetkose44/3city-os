-- 017: NASA Black Marble gece ışığı (VNP46A2 ve NRT eşleri) ile elektrik kesintisi tespiti.
-- Her gece, her mahalle hücresi için ortalama ışık ve geçerli piksel oranı. Göç tekrar çalışsa da bozulmaz.
CREATE TABLE IF NOT EXISTS ntl_night (
  night       date NOT NULL,                  -- uydu geçişinin yerel gecesi (≈ 01:30 TSİ)
  product     text NOT NULL,                  -- VNP46A2_NRT, VJ146A2_NRT, VNP46A2 ...
  cell_id     text NOT NULL REFERENCES grid_cell(id) ON DELETE CASCADE,
  radiance    double precision,               -- nW·cm⁻²·sr⁻¹, geçerli piksellerin ortalaması
  pixels      integer NOT NULL,               -- hücredeki toplam piksel (≈ 460 m)
  valid_frac  double precision NOT NULL,      -- bulutsuz ve kaliteli piksel oranı
  snow_frac   double precision NOT NULL DEFAULT 0,
  PRIMARY KEY (night, product, cell_id)
);
CREATE INDEX IF NOT EXISTS ntl_night_cell ON ntl_night (cell_id, night DESC);

-- İndirilen dosyalar: aynı dosya iki kez indirilmez, hata metni panoda görünür (anahtar ayıklanmış).
CREATE TABLE IF NOT EXISTS ntl_granule (
  granule     text PRIMARY KEY,               -- dosya adı, ör. VNP46A2_NRT.A2026355.h21v05.002.h5
  product     text NOT NULL,
  night       date NOT NULL,
  status      text NOT NULL,                  -- ok | hata
  cells       integer NOT NULL DEFAULT 0,
  error       text,
  fetched_at  timestamptz NOT NULL DEFAULT now()
);

GRANT SELECT ON ntl_night, ntl_granule TO app_user;
