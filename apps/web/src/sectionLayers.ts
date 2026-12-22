// Her bölümün haritada gösterdiği katmanlar ([ui] section_layers). Taban harita, sokak adları ve sınırlar hep kalır;
// başka bir katman elle açılabilir, bölüm değişince o bölümün görünümü gelir.
import type { View } from './App'
import type { Layers } from './MapView'

type Key = keyof Layers
const BASE: Key[] = ['buildings', 'roads', 'water', 'labels']
const GENERAL: Key[] = ['incidents', 'quakes', 'fires', 'eonet']
const SECTION: Partial<Record<View, Key[]>> = {
  command: GENERAL, decision: GENERAL,
  grid: ['grid'], sensors: ['sensors'], water: ['assets'], weather: ['assets'], traffic: ['traffic', 'roadevents'], mobility: ['traffic', 'assets'],
  transit: ['transit', 'vehicles'], airports: ['airports', 'aircraft'], infra: ['infra'], ops: ['works', 'vehicles'],
  emergency: ['incidents', 'vehicles', 'assets', 'quakes', 'fires'], complaints: ['complaints', 'teams'], citizen: ['complaints'], field: ['teams', 'complaints'],
}
// Aynı katmanın yalnız bölümle ilgili türleri; burada yazmayan bölümde hepsi
const KINDS: Partial<Record<View, { assets?: string[]; vehicles?: string[]; poi?: string[] }>> = {
  water: { assets: ['WaterNetwork', 'Tank'] }, weather: { assets: ['AirQualityObserved'] }, traffic: { assets: ['TrafficFlowObserved'] },
  mobility: { assets: ['AirQualityObserved', 'TrafficFlowObserved'] },
  transit: { vehicles: ['tram', 'bus'] }, ops: { vehicles: ['hizmet', 'tuzlama'] },
  emergency: { vehicles: ['itfaiye'], assets: ['FireStation'], poi: ['saglik', 'emniyet'] },
}

export function sectionLayers(view: View, now: Layers): Layers {
  const on = new Set<string>(SECTION[view] ?? [])
  return Object.fromEntries(Object.keys(now).map(k => [k, BASE.includes(k as Key) ? now[k as Key] : on.has(k)]).concat([...on].map(k => [k, true]))) as Layers
}
const FIELD = { assets: 'type', vehicles: 'kind', poi: 'category' } as const
export function inSection(view: View, layer: keyof typeof FIELD, props: Record<string, unknown>): boolean {
  const kinds = KINDS[view]?.[layer]
  return !kinds || kinds.includes(String(props[FIELD[layer]]))
}
