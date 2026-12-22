-- 012: vatandaş süper uygulaması ve mahalle performans puanı
-- Tek uygulama: başvuru (şikâyet / talep), takip, puanlama, e-hizmet başvurusu, randevu, mahalle uyarıları, yakın noktalar.
-- KVKK: telefon numarası saklanmaz; tuzlu SHA-256 özeti ve son 4 hanesi tutulur. Üretimde giriş e-Devlet ile yapılır.

CREATE TABLE citizen (
  id              bigserial PRIMARY KEY,
  phone_hash      text NOT NULL UNIQUE,
  phone_last4     text NOT NULL,
  full_name       text,
  neighborhood_id text REFERENCES neighborhood(id),
  consent_at      timestamptz NOT NULL DEFAULT now(),   -- KVKK aydınlatma ve açık rıza
  created_at      timestamptz NOT NULL DEFAULT now(),
  is_mock         boolean NOT NULL DEFAULT false
);

CREATE TABLE citizen_otp (
  phone_hash  text PRIMARY KEY,
  code_hash   text NOT NULL,
  expires_at  timestamptz NOT NULL,
  attempts    smallint NOT NULL DEFAULT 0
);

CREATE TABLE citizen_session (
  token_hash  text PRIMARY KEY,
  citizen_id  bigint NOT NULL REFERENCES citizen(id),
  expires_at  timestamptz NOT NULL,
  created_at  timestamptz NOT NULL DEFAULT now()
);

-- Vatandaşın açtığı kayıt ve sonuca verdiği puan (12345 modelindeki memnuniyet adımı)
ALTER TABLE complaint
  ADD COLUMN citizen_id      bigint REFERENCES citizen(id),
  ADD COLUMN citizen_rating  smallint CHECK (citizen_rating BETWEEN 1 AND 5),
  ADD COLUMN citizen_comment text,
  ADD COLUMN rated_at        timestamptz;
CREATE INDEX ON complaint (citizen_id);
CREATE INDEX ON complaint (neighborhood_id, created_at DESC);

-- e-Belediye hizmetleri: başvuru ve randevu
CREATE TABLE eservice (
  code        text PRIMARY KEY,
  name        text NOT NULL,
  unit        text NOT NULL,                  -- sorumlu müdürlük
  scope       text NOT NULL CHECK (scope IN ('bb','ilce')),   -- 5216: Büyükşehir mi, mahallenin ilçesi mi
  sla_days    smallint NOT NULL,
  kind        text NOT NULL CHECK (kind IN ('application','appointment','info')),
  description text NOT NULL,
  fields      jsonb NOT NULL DEFAULT '[]'      -- formda sorulacak alanlar
);

INSERT INTO eservice VALUES
  ('su_abonelik', 'Su aboneliği açma / kapama', 'MASKİ Abone İşleri', 'bb', 2, 'application', 'Yeni abonelik, taşınma ya da kapatma talebi.', '[{"k":"adres","l":"Adres"},{"k":"tesisat","l":"Tesisat no (varsa)"}]'),
  ('su_ariza_bilgi', 'Planlı su kesintileri', 'MASKİ', 'bb', 0, 'info', 'Mahallenizdeki planlı kesinti ve arıza bilgisi.', '[]'),
  ('imar_durumu', 'İmar durumu belgesi', 'İmar ve Şehircilik Müdürlüğü', 'ilce', 5, 'application', 'Ada / parsel için imar durumu belgesi.', '[{"k":"ada","l":"Ada"},{"k":"parsel","l":"Parsel"}]'),
  ('isyeri_ruhsat', 'İşyeri açma ve çalışma ruhsatı', 'Zabıta Müdürlüğü', 'ilce', 15, 'application', 'Gayrisıhhi olmayan işyerleri için ruhsat başvurusu.', '[{"k":"unvan","l":"İşyeri unvanı"},{"k":"faaliyet","l":"Faaliyet konusu"}]'),
  ('sosyal_yardim', 'Sosyal yardım başvurusu', 'Sosyal Hizmetler Müdürlüğü', 'ilce', 10, 'application', 'Gıda, yakacak ve nakdi yardım talebi; hane ziyareti planlanır.', '[{"k":"hane","l":"Hanedeki kişi sayısı"}]'),
  ('evde_bakim', 'Evde bakım ve yaşlı destek', 'Sosyal Hizmetler Müdürlüğü', 'bb', 7, 'application', 'Yaşlı ve engelli bireyler için evde bakım, temizlik ve sağlık desteği.', '[{"k":"kisi","l":"Destek alacak kişi"}]'),
  ('cenaze', 'Cenaze hizmetleri', 'Mezarlıklar Müdürlüğü', 'bb', 0, 'application', 'Cenaze nakli, defin ve taziye çadırı talebi. 7/24 ALO 188.', '[{"k":"yer","l":"Cenazenin bulunduğu yer"}]'),
  ('agac_budama', 'Ağaç budama / kesim talebi', 'Park ve Bahçeler Müdürlüğü', 'ilce', 10, 'application', 'Tehlike oluşturan ağaçlar için budama ya da kesim.', '[{"k":"adres","l":"Adres"}]'),
  ('nikah', 'Nikâh randevusu', 'Evlendirme Memurluğu', 'ilce', 0, 'appointment', 'Nikâh salonu ve memur randevusu.', '[]'),
  ('imar_gorusme', 'İmar müdürlüğü görüşme randevusu', 'İmar ve Şehircilik Müdürlüğü', 'ilce', 0, 'appointment', 'Proje ve ruhsat için yüz yüze görüşme.', '[]'),
  ('halk_gunu', 'Başkanla halk günü randevusu', 'Özel Kalem', 'bb', 0, 'appointment', 'Belediye başkanının halk günü görüşmesi.', '[]'),
  ('vergi_borc', 'Emlak vergisi ve borç sorgulama', 'Mali Hizmetler Müdürlüğü', 'ilce', 0, 'info', 'Borç sorgulama ve ödeme e-Belediye üzerinden yapılır.', '[]');

CREATE TABLE citizen_application (
  id           text PRIMARY KEY,                -- BSV-10001
  citizen_id   bigint NOT NULL REFERENCES citizen(id),
  service_code text NOT NULL REFERENCES eservice(code),
  tenant_id    text NOT NULL REFERENCES tenant(id),
  status       text NOT NULL DEFAULT 'received' CHECK (status IN ('received','review','approved','rejected','completed')),
  payload      jsonb NOT NULL DEFAULT '{}',
  note         text,
  due_at       timestamptz,
  created_at   timestamptz NOT NULL DEFAULT now(),
  updated_at   timestamptz NOT NULL DEFAULT now(),
  is_mock      boolean NOT NULL DEFAULT false
);
CREATE SEQUENCE citizen_application_seq START 10001;
CREATE INDEX ON citizen_application (citizen_id);

CREATE TABLE citizen_appointment (
  id           bigserial PRIMARY KEY,
  citizen_id   bigint NOT NULL REFERENCES citizen(id),
  service_code text NOT NULL REFERENCES eservice(code),
  tenant_id    text NOT NULL REFERENCES tenant(id),
  slot_at      timestamptz NOT NULL,
  status       text NOT NULL DEFAULT 'booked' CHECK (status IN ('booked','cancelled','done')),
  created_at   timestamptz NOT NULL DEFAULT now(),
  is_mock      boolean NOT NULL DEFAULT false
);
CREATE UNIQUE INDEX citizen_appointment_slot ON citizen_appointment (service_code, tenant_id, slot_at) WHERE status = 'booked';

-- Vatandaş uçları kiracıdan bağımsızdır; satır sahipliği uygulama katmanında citizen_id ile denetlenir.
GRANT SELECT, INSERT, UPDATE ON citizen, citizen_otp, citizen_session, citizen_application, citizen_appointment TO app_user;
GRANT DELETE ON citizen_otp, citizen_session TO app_user;
GRANT SELECT ON eservice TO app_user;
GRANT USAGE ON SEQUENCE citizen_id_seq, citizen_application_seq, citizen_appointment_id_seq TO app_user;

-- Vatandaşın başvuruya eklediği fotoğraf da aynı tabloda tutulur (ekip yerine vatandaş yükler)
ALTER TABLE complaint_photo ALTER COLUMN team_id DROP NOT NULL;
ALTER TABLE complaint_photo ADD COLUMN uploaded_by text;
