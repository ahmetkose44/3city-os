// Oturum. Sunucu AUTH_MODE=oidc ise Keycloak girişi zorunludur (PKCE, gizli anahtar tarayıcıda tutulmaz);
// değilse geliştirme kipi: rol ve kullanıcı üst çubuktan seçilir.
import type Keycloak from 'keycloak-js'

export type AuthMode = 'dev' | 'oidc'
let mode: AuthMode = 'dev'
let kc: Keycloak | null = null

export const authMode = () => mode

export async function initAuth(): Promise<AuthMode> {
  let cfg: { mode: AuthMode; url: string; realm: string; client_id: string }
  try {
    const r = await fetch('/api/v1/auth/config')
    cfg = await r.json()
  } catch {
    return mode // API'ye ulaşılamıyorsa geliştirme kipiyle aç, hatalar panelde görünür
  }
  if (cfg.mode !== 'oidc') return mode
  const { default: KeycloakCtor } = await import('keycloak-js')
  kc = new KeycloakCtor({ url: cfg.url, realm: cfg.realm, clientId: cfg.client_id })
  await kc.init({ onLoad: 'login-required', pkceMethod: 'S256', checkLoginIframe: false })
  mode = 'oidc'
  return mode
}

// Geçerli erişim jetonu; süresi 30 sn içinde dolacaksa önce yeniler. Yenilenemezse giriş sayfasına gider.
export async function token(): Promise<string | null> {
  if (!kc) return null
  try {
    await kc.updateToken(30)
  } catch {
    await kc.login()
  }
  return kc.token ?? null
}

export function logout() {
  kc?.logout({ redirectUri: location.origin + location.pathname })
}

export function accountName(): string | null {
  const p = kc?.tokenParsed as { name?: string; preferred_username?: string } | undefined
  return p?.name ?? p?.preferred_username ?? null
}

// Hesabın izin verdiği roller ve belediyeler (oidc kipinde /api/v1/meta'dan). Geliştirme kipinde null: hepsi serbest.
export type Allowed = { roles: string[]; tenants: string[]; user: string; name: string }
let allowed: Allowed | null = null
export const allowedForAccount = () => allowed

export async function loadAllowed(): Promise<Allowed | null> {
  if (mode !== 'oidc') return null
  // Rol ve kiracı başlığı göndermeden sor: sunucu hesabın varsayılanını seçer
  const r = await fetch('/api/v1/meta', { headers: { Authorization: `Bearer ${await token()}` } })
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? `HTTP ${r.status}`)
  const m = await r.json()
  allowed = { roles: m.my_roles, tenants: m.my_tenants, user: m.me.user, name: m.display_name }
  return allowed
}
