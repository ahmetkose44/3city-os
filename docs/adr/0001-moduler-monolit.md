# ADR 0001: İlk sürüm modüler monolit

**Durum:** Kabul edildi (v0.1) · **Tarih:** 2026-12-13

## Bağlam
Mimari belge 18 ayrı servis öngörüyor (water-service, mobility-air-service, emergency-service, incident-service, audit-ledger, notification...). Ekip küçük ve pilot belediyelerle gereksinimler hâlâ netleşiyor.

## Karar
v0.1 tek bir Python API sürecinde çalışır; her servis `app/routers/` ve `app/domain/` altında ayrı bir modüldür. Modüller birbirini doğrudan çağırmaz, ortak veritabanı şeması ve denetim zinciri üzerinden konuşur. Arka plan işleri (`mock-feed`, `notifier`) ayrı süreçlerdir.

## Sonuç
- Kurulum tek `docker compose up` ile çalışır, belediye BT ekibine gösterilebilir.
- Bir modül yük veya ekip nedeniyle ayrılacağı zaman router'ı ve domain'i kendi servisine taşınır; API yolları değişmez.
- Kafka, Orion-LD, Keycloak, Temporal gibi bileşenler gerçek veri ve kullanıcı geldiğinde eklenir (bkz. yol haritası).
