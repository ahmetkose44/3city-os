# Kimlik doğrulama (Keycloak / OIDC)

3City OS iki kipte çalışır. Kip API'nin `AUTH_MODE` değişkeniyle seçilir; pano ve saha uygulaması kipi
`/api/v1/auth/config` adresinden kendisi öğrenir.

| Kip | Ne zaman | Kimlik nereden gelir |
|---|---|---|
| `dev` (varsayılan) | Geliştirme ve gösterim | Üst çubuktaki rol ve kullanıcı seçimi (`X-Role`, `X-User`, `X-Tenant` başlıkları). Herkes her rolü seçebilir. **Gerçek veriyle kullanılmaz.** |
| `oidc` | Pilot ve üretim | Keycloak girişi. Kullanıcı, belediye ve rol imzalı erişim jetonundan okunur; başlıkla değiştirilemez. |

## Çalıştırma

```bash
AUTH_MODE=oidc docker compose --profile auth up
```

- Pano: http://localhost:8080 → Keycloak giriş sayfasına yönlenir.
- Keycloak yönetim: http://localhost:8081 (kullanıcı `admin`, şifre `KC_ADMIN_PASSWORD`, varsayılan `admin-dev-sifre`).
- Realm tanımı: `infra/keycloak/3city-realm.json` (ilk açılışta içe aktarılır).

## Kurallar

- **Belediye** = Keycloak grubu: `malatya-bb`, `battalgazi`, `yesilyurt`. Büyükşehir kullanıcısı ilçe görünümüne
  geçebilir; ilçe kullanıcısı yalnız kendi belediyesini görür (veritabanı RLS kuralları da ayrıca uygulanır).
- **Rol** = realm rolü: `baskan`, `amir`, `kom`, `itfaiye`, `su`, `cevre`, `sosyal`, `ekip`. Birden fazla rolü olan
  kullanıcı üst çubuktan hangisiyle çalışacağını seçer; hesabında olmayan rolü seçemez.
- **Saha ekibi**: kullanıcı adı ekip kodudur (ör. `ek-su-1` → `EK-SU-1`), rolü `ekip`. Telefonda ekip seçme ekranı çıkmaz.
- Jeton 5 dakika geçerlidir, arka planda yenilenir; oturum 8 saat hareketsizlikte kapanır.
- Giriş PKCE ile yapılır, tarayıcıda gizli anahtar tutulmaz. Anlık ihbar akışı (SSE) jetonu adreste taşır ve
  jeton yenilenince yeniden bağlanır.
- İki aşamalı onayda öneren ve onaylayan farklı kişi olmak zorundadır; oidc kipinde bu kimlik jetondan geldiği için
  taklit edilemez.

## Gösterim hesapları (yalnız yerel geliştirme)

Hepsinin şifresi `Demo.2026!`. Pilot öncesinde silinmeli ya da şifreleri değiştirilmelidir.

| Kullanıcı | Belediye | Rol |
|---|---|---|
| baskan.bb | Büyükşehir | Belediye Başkanı |
| amir.bb | Büyükşehir | Vardiya amiri + KOM operatörü |
| kom.bb | Büyükşehir | KOM operatörü |
| itfaiye.bb / su.bb / sosyal.bb | Büyükşehir | İtfaiye / MASKİ / Sosyal hizmetler |
| kom.battalgazi, amir.battalgazi | Battalgazi | KOM / Vardiya amiri |
| kom.yesilyurt | Yeşilyurt | KOM operatörü |
| ek-su-1, ek-bg-fen, ek-ys-fen | ilgili belediye | Saha ekibi (telefon) |
| grd-bg-01 | Battalgazi | Grid görevlisi (telefon, grid kipi) |

## Üretime geçerken

1. Keycloak'ı `start` kipinde, harici PostgreSQL ve TLS ile çalıştırın; `KC_HOSTNAME`, `OIDC_ISSUER`,
   `OIDC_PUBLIC_URL` ve istemcinin `redirectUris` değerlerini gerçek alan adıyla değiştirin.
2. Belediyenin mevcut dizini (Active Directory / LDAP) varsa Keycloak "User Federation" ile bağlayın; kullanıcılar
   belediye şifresiyle girer, grup ve rol eşlemesi Keycloak'ta yapılır.
3. Gösterim hesaplarını kaldırın, yöneticiler için iki adımlı doğrulamayı (OTP) zorunlu yapın.
