-- 004: satır düzeyi güvenlik ve uygulama rolü yetkileri
GRANT USAGE ON SCHEMA public TO app_user;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO app_user;
GRANT INSERT ON observation, incident, earthquake_event, scenario, action_request, audit_log TO app_user;
GRANT UPDATE ON incident, action_request TO app_user;
GRANT INSERT, UPDATE ON control_setting TO app_user;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO app_user;

ALTER TABLE incident ENABLE ROW LEVEL SECURITY;
CREATE POLICY incident_read ON incident FOR SELECT
  USING (tenant_can_see(tenant_id, assignees));
CREATE POLICY incident_write ON incident FOR INSERT WITH CHECK (tenant_can_see(tenant_id, assignees));
CREATE POLICY incident_update ON incident FOR UPDATE USING (tenant_can_see(tenant_id, assignees));

-- Varlıklar: sahibi görür; ilçe, kendi sınırındaki Büyükşehir varlıklarını okuyabilir.
ALTER TABLE asset ENABLE ROW LEVEL SECURITY;
CREATE POLICY asset_read ON asset FOR SELECT
  USING (app_tenant() = 'malatya-bb' OR tenant_id = app_tenant()
         OR district_code = (SELECT district_code FROM tenant WHERE id = app_tenant()));

ALTER TABLE observation ENABLE ROW LEVEL SECURITY;
CREATE POLICY observation_read ON observation FOR SELECT USING (
  app_tenant() = 'malatya-bb' OR tenant_id = app_tenant()
  OR EXISTS (SELECT 1 FROM asset a WHERE a.id = observation.entity_id));  -- asset RLS'i miras alır
CREATE POLICY observation_write ON observation FOR INSERT WITH CHECK (true);

ALTER TABLE action_request ENABLE ROW LEVEL SECURITY;
CREATE POLICY action_read ON action_request FOR SELECT
  USING (app_tenant() IN (tenant_id, origin_tenant) OR app_tenant() = 'malatya-bb');
CREATE POLICY action_insert ON action_request FOR INSERT WITH CHECK (origin_tenant = app_tenant());
CREATE POLICY action_update ON action_request FOR UPDATE USING (tenant_id = app_tenant());

ALTER TABLE scenario ENABLE ROW LEVEL SECURITY;
CREATE POLICY scenario_rw ON scenario USING (tenant_can_see(tenant_id)) WITH CHECK (tenant_id = app_tenant());

-- Denetim kaydı: herkes kendi kiracısının kayıtlarını, Büyükşehir hepsini görür.
-- Zincir doğrulaması tüm kayıtlar üzerinden yapılır (ayrı fonksiyon).
ALTER TABLE audit_log ENABLE ROW LEVEL SECURITY;
CREATE POLICY audit_read ON audit_log FOR SELECT USING (tenant_can_see(tenant_id));
CREATE POLICY audit_insert ON audit_log FOR INSERT WITH CHECK (true);

-- Zincir başı ve doğrulama için RLS'i atlayan güvenli fonksiyonlar
CREATE FUNCTION audit_last_hash() RETURNS text LANGUAGE sql STABLE SECURITY DEFINER AS
$$ SELECT coalesce((SELECT hash FROM audit_log ORDER BY seq DESC LIMIT 1), repeat('0', 64)) $$;
CREATE FUNCTION audit_chain() RETURNS SETOF audit_log LANGUAGE sql STABLE SECURITY DEFINER AS
$$ SELECT * FROM audit_log ORDER BY seq $$;
GRANT EXECUTE ON FUNCTION audit_last_hash(), audit_chain() TO app_user;
