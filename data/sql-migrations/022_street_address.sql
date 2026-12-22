-- 022: adres araması için sokaklar ve kapı numaraları (kamuya açık veri, kişi bilgisi içermez). Tekrar çalışsa da bozulmaz.
CREATE TABLE IF NOT EXISTS street (
  id       integer PRIMARY KEY,
  name     text NOT NULL,
  city     text NOT NULL,
  postcode text,
  search   text NOT NULL,          -- app/addresses.py: küçük harf, tam ve kısaltılmış sözcükler
  n        integer NOT NULL,       -- kapı numarası sayısı
  geom     geometry(Point, 4326) NOT NULL
);
CREATE TABLE IF NOT EXISTS address (
  street_id integer NOT NULL REFERENCES street(id),
  number    text NOT NULL,
  geom      geometry(Point, 4326) NOT NULL,
  PRIMARY KEY (street_id, number)
);
GRANT SELECT ON street, address TO app_user;
