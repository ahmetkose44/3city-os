-- 005: vatandaş uyarıları (SMS, belediye uygulaması push bildirimi, e-posta)

-- Uyarı almak için kayıt olan vatandaşlar. KVKK: açık rıza zamanı ve kanal tercihi saklanır.
-- Gerçekte e-Devlet / belediye uygulaması kaydından gelir. Seed'deki kayıtlar TEMSİLİDİR.
CREATE TABLE subscriber (
  id              bigserial PRIMARY KEY,
  tenant_id       text NOT NULL REFERENCES tenant(id),
  neighborhood_id text REFERENCES neighborhood(id),
  full_name       text NOT NULL,
  phone           text,                        -- E.164, ör. +905550000001
  email           text,
  push_token      text,                        -- belediye uygulaması cihaz jetonu (FCM/APNs)
  channels        text[] NOT NULL,             -- sms | push | email
  consent_at      timestamptz NOT NULL,        -- KVKK açık rıza
  is_mock         boolean NOT NULL DEFAULT true
);
CREATE INDEX ON subscriber (neighborhood_id);

CREATE TABLE alert (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     text NOT NULL,                 -- yayınlayan kiracı
  action_id     uuid REFERENCES action_request(id),
  event         text NOT NULL,                 -- earthquake | air | water_outage | fire | flood | other
  severity      text NOT NULL CHECK (severity IN ('Minor','Moderate','Severe','Extreme')),
  headline      text NOT NULL,
  body          text NOT NULL,
  neighborhoods text[] NOT NULL,               -- hedef mahalleler (boş = kiracının tamamı)
  channels      text[] NOT NULL,
  cap_xml       text NOT NULL,                 -- OASIS CAP 1.2 iletisi (AFAD / diğer sistemlerle paylaşım)
  status        text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','sending','sent','failed')),
  created_by    text NOT NULL,
  created_at    timestamptz NOT NULL DEFAULT now(),
  sent_at       timestamptz
);

CREATE TABLE alert_delivery (
  id            bigserial PRIMARY KEY,
  alert_id      uuid NOT NULL REFERENCES alert(id),
  subscriber_id bigint NOT NULL REFERENCES subscriber(id),
  channel       text NOT NULL,
  status        text NOT NULL,                 -- sent | failed | skipped
  provider      text NOT NULL,                 -- log | smtp | netgsm | fcm ...
  provider_ref  text,
  error         text,
  ts            timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON alert_delivery (alert_id);

-- Otomatik kuralların aynı olay için tekrar tekrar uyarı önermemesi için
CREATE TABLE rule_fire (
  rule      text NOT NULL,
  key       text NOT NULL,
  fired_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (rule, key)
);

GRANT SELECT ON subscriber, alert, alert_delivery TO app_user;
GRANT INSERT ON alert TO app_user;
ALTER TABLE alert ENABLE ROW LEVEL SECURITY;
CREATE POLICY alert_read ON alert FOR SELECT USING (tenant_can_see(tenant_id));
CREATE POLICY alert_insert ON alert FOR INSERT WITH CHECK (tenant_id = app_tenant());
ALTER TABLE subscriber ENABLE ROW LEVEL SECURITY;
CREATE POLICY subscriber_read ON subscriber FOR SELECT USING (tenant_can_see(tenant_id));
