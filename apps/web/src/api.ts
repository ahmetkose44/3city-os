// API istemcisi. Kimlik şimdilik başlıklarla gönderilir (geliştirme modu); üretimde Keycloak jetonu.
export type Session = { tenant: string; role: string; user: string }

let session: Session = JSON.parse(localStorage.getItem('3city.session') ?? 'null') ?? {
  tenant: 'malatya-bb', role: 'kom', user: 'operator.ayse',
}
export const getSession = () => session
export function setSession(s: Session) {
  session = s
  localStorage.setItem('3city.session', JSON.stringify(s))
}

async function req<T>(method: string, path: string, body?: unknown, tenant?: string): Promise<T> {
  const r = await fetch(path, {
    method,
    headers: {
      'Content-Type': 'application/json',
      'X-Tenant': tenant ?? session.tenant,
      'X-Role': session.role,
      'X-User': session.user,
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  const data = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error((data as { detail?: string }).detail ?? `HTTP ${r.status}`)
  return data as T
}

// Kimlik başlığı gereken ikili içerik (ör. kapatma fotoğrafı) için nesne adresi
export async function blobUrl(path: string): Promise<string> {
  const r = await fetch(path, { headers: { 'X-Tenant': session.tenant, 'X-Role': session.role, 'X-User': session.user } })
  if (!r.ok) throw new Error(`HTTP ${r.status}`)
  return URL.createObjectURL(await r.blob())
}

export const api = {
  get: <T,>(p: string, tenant?: string) => req<T>('GET', p, undefined, tenant),
  post: <T,>(p: string, body?: unknown) => req<T>('POST', p, body),
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Any = any
export type FC = { type: 'FeatureCollection'; features: { type: 'Feature'; id?: string; geometry: Any; properties: Any }[] }
