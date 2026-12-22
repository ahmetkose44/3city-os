# Yol haritası

| Aşama | Süre (tahmini) | İçerik |
| --- | --- | --- |
| v0.1 (bu sürüm) | tamam | Monorepo, docker-compose, PostGIS + TimescaleDB, 3 kiracı, gerçek 3D Malatya, su / hava-trafik / deprem-acil modülleri, vatandaş uyarıları, iki aşamalı onay, denetim zinciri, AFAD akışı |
| Kimlik | 2 hafta | Keycloak (OIDC), e-Devlet girişi, rol yönetimi ekranı, OPA ile ABAC |
| İlk gerçek veri | 3-4 hafta | Çevre Bakanlığı hava istasyonları, MGM, TÜİK mahalle nüfusları, resmi takvim |
| Su pilotu | 6-8 hafta | MASKİ SCADA, 2-3 DMA, WNTR modeli, gerçek MNF ve basınç yönetimi |
| Olay ve itfaiye | 6-8 hafta | İtfaiye sevk entegrasyonu, OSRM ile gerçek yol süreleri, mobil saha uygulaması |
| Gerçek uyarı kanalları | 2 hafta | SMS sağlayıcı sözleşmesi, belediye uygulaması (Firebase), AFAD ile CAP paylaşımı |
| Simülasyon | paralel | EPANET/WNTR, SUMO, OpenQuake; Temporal ile senaryo kuyruğu |
| AI Mayor Copilot | paralel | Ajan araçları bu API'ye bağlanır, Promise Gate ile her rakamın kaynağı |
| Üretim altyapısı | 3-4 hafta | Kubernetes, Argo CD, yedekleme, izleme (Prometheus, Grafana), KVKK envanteri |
