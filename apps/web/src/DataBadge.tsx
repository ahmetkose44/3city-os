import { usePoll } from './hooks'
import { locale, tr } from './i18n'

export type SourceState = { key: string; name: string; state: 'canli' | 'temsili' | 'yok'; last: string | null; provider: string | null; live_n: number; mock_n: number; detail?: string }
export type DataStatus = { sources: SourceState[]; live: string[]; mock: string[]; summary: string }

export const ago = (iso: string | null) => {
  if (!iso) return ''
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000)
  return s < 90 ? tr('az önce') : tr(s < 5400 ? `${Math.round(s / 60)} dk önce` : `${Math.round(s / 3600)} sa önce`)
}

// Üst bant: hangi kaynak canlı, hangisi temsili. Harita, binalar ve sınırlar her zaman gerçektir.
export function DataBadge({ tenant }: { tenant: string }) {
  const d = usePoll<DataStatus>('/api/v1/data-status', tenant, 60000).data
  if (!d) return <span className="mockbadge">{tr('VERİ DURUMU…')}</span>
  const cls = d.mock.length === 0 ? 'mockbadge live' : d.live.length === 0 ? 'mockbadge' : 'mockbadge mixed'
  const en = locale() === 'en'
  const title = [d.live.length ? `${en ? 'Live' : 'Canlı'}: ${d.live.map(tr).join(', ')}` : '', d.mock.length ? `${en ? 'Simulated' : 'Temsili'}: ${d.mock.map(tr).join(', ')}` : '',
    tr('Harita, binalar ve sınırlar gerçektir.')].filter(Boolean).join('\n')
  const label = d.mock.length === 0 ? tr('CANLI VERİ') : d.live.length === 0 ? tr('TEMSİLİ VERİ')
    : en ? `PARTLY LIVE · ${d.live.length} OF ${d.live.length + d.mock.length} SOURCES` : `KISMEN CANLI · ${d.live.length} canlı, ${d.mock.length} temsili kaynak`
  return <span className={cls} title={title}>{label}</span>
}
