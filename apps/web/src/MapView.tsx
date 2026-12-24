// Gerçek 3D Malatya: Overture/OSM bina hacimleri (API vektör karoları), AWS arazi modeli,
// gerçek ilçe ve mahalle sınırları; üzerine canlı varlıklar, olaylar, depremler ve senaryo sonuçları.
import * as maplibregl from 'maplibre-gl'
import { ROAD_EVENT } from './roadEvents'
import type { GeoJSONSource, MapGeoJSONFeature, MapMouseEvent } from 'maplibre-gl'
// MapLibre 6 işçisini paketleyiciye açıkça ver (üretim derlemesinde göreli yol çalışmıyor)
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import { useEffect, useRef, useState } from 'react'
import AddressSearch, { type Place } from './AddressSearch'
import { api, type Any, type FC } from './api'
import { bcp47, city, tr, translateHtml } from './i18n'
import type { Picked } from './real3d/scene'
import { Real3D, realCfg, type RealIndex, type RealMode } from './real3d/control'

export type BuildingMode = 'height' | 'risk' | 'use'
export type ChoroMode = 'none' | 'density' | 'risk' | 'quake' | 'social' | 'score'
export type Layers = { buildings: boolean; roads: boolean; water: boolean; labels: boolean; assets: boolean; incidents: boolean; quakes: boolean; coverage: boolean; complaints: boolean; teams: boolean; poi: boolean; vehicles: boolean; transit: boolean; infra: boolean; works: boolean; aircraft: boolean; fires: boolean; eonet: boolean; daynight: boolean; traffic: boolean; grid: boolean; sensors: boolean; ntl?: boolean; airsat?: boolean; heat?: boolean; airports?: boolean; roadevents?: boolean }

export type Overlays = {
  districts?: FC; neighborhoods?: FC; assets?: FC; incidents?: FC; quakes?: FC
  coverage?: { stations: Any[]; recommended?: Any }
  quakeResult?: { neighborhoods: Any[]; fault_line: number[][] } | null
  focus?: [number, number] | [number, number, number] | null   // [boylam, enlem, (yakınlık)]
  complaints?: FC; teams?: FC; poi?: FC
  nbValues?: Record<string, number> | null   // sosyal göstergeler: mahalle başına değer (renklendirme)
  vehicles?: FC; transitLines?: FC; transitStops?: FC; infra?: FC; works?: FC; zoning?: FC
  airports?: FC; roadEvents?: FC; aircraft?: FC; fires?: FC; eonet?: FC
  traffic?: FC; cameras?: FC; trafficPlan?: FC   // akıllı yönlendirme: yük oranı, kameralar, seçili öneri
  gridCells?: FC; gridOfficers?: FC                // grid yönetimi: mahalle hücreleri ve muhtarlar (ya da 500 m hücreler)
  airSat?: FC; heat?: FC                           // Sentinel-5P bölgeleri, Landsat yaz sıcaklığı
  nightLights?: FC                                 // NASA gece ışığı: mahalle başına olası elektrik kesintisi
  airSensors?: FC; poles?: FC                      // mikro hava sensörleri ve akıllı direkler
}

// Canlı araçlar: her tür ayrı renkte yanıp sönen ışık (Ahmet Bey, 2026-12-13)
export const VEHICLE_KINDS: [string, string, string][] = [
  ['tram', 'Trambüs', '#00a888'], ['bus', 'Otobüs', '#2fd07a'], ['zabita', 'Zabıta', '#257de0'],
  ['itfaiye', 'İtfaiye', '#ec4647'], ['hizmet', 'Belediye hizmet', '#f2a600'], ['tuzlama', 'Tuzlama', '#f4f4f4'],
]
// Altyapı şebekeleri. Elektrik ve iletişim OSM'den gerçek; su, kanalizasyon, doğalgaz ve fiber kurum verisi gelene kadar
// yol sınıfına göre şematik (yol ekseninden kaydırılarak çizilir).
export const NETWORKS: [string, string, string, string[] | null, number][] = [
  ['elek', 'Elektrik (gerçek, OSM)', '#ec4647', null, 0], ['su', 'İçme suyu ana hat (şematik)', '#3a9fd8', ['trunk', 'primary', 'secondary'], -3],
  ['kanal', 'Kanalizasyon (şematik)', '#a07852', ['primary', 'secondary', 'tertiary'], 3], ['gaz', 'Doğalgaz (şematik)', '#f2a600', ['primary', 'secondary', 'tertiary'], -6],
  ['fiber', 'Fiber internet (şematik)', '#8a6fe0', ['primary', 'secondary'], 6], ['ilet', 'İletişim kuleleri (gerçek, OSM)', '#00a888', null, 0],
]
// Dış canlı katmanlar (OpenSky, NASA FIRMS, USGS, NASA EONET) — prototiple aynı renkler
export const AIR_COLORS = { iyi: '#2e9e3e', orta: '#c9b800', hassas: '#f2a600', sagliksiz: '#ec4647', cok: '#8b1e8f' }
export const GRID_COLORS = { ok: '#2e9e3e', watch: '#f2a600', alert: '#ec4647' }
// Gece ışığı: kesinti kırmızı, düşüş turuncu, normal soluk mavi; bulutlu/veri az gri tarama
export const NTL_COLORS: Record<string, string> = { olasi_kesinti: '#ec4647', dusus: '#f28c28', normal: '#338ced', bulutlu: '#6b6b6b', karli: '#9aa4ad', veri_az: '#4a4a4a', karanlik: '#2c2c34', veri_yok: '#3a3a3a' }
export const EXT_COLORS = { aircraft: '#e6f0ff', fire: '#ff6a2b', usgs: '#fbb315', eonet: '#8a6fe0', airport: '#7fd4ff' }

// Gece-gündüz sınırı: Güneş'in deklinasyonu ve Güneş'in tam tepede olduğu boylamdan gece bölgesi çokgeni
export function nightPolygon(date = new Date()) {
  const rad = Math.PI / 180
  const d = (date.getTime() - Date.UTC(date.getUTCFullYear(), 0, 0)) / 864e5
  const decl = -23.44 * Math.cos(((360 / 365) * (d + 10)) * rad)
  const utcH = date.getUTCHours() + date.getUTCMinutes() / 60
  const subLon = -15 * (utcH - 12)
  const pts: [number, number][] = []
  for (let lon = -180; lon <= 180; lon += 2) {
    const lat = Math.atan(-Math.cos((lon - subLon) * rad) / Math.tan((Math.abs(decl) < 0.1 ? 0.1 : decl) * rad)) / rad
    pts.push([lon, lat])
  }
  const pole = decl > 0 ? -90 : 90
  return { type: 'FeatureCollection', features: [{ type: 'Feature', properties: {}, geometry: { type: 'Polygon', coordinates: [[...pts, [180, pole], [-180, pole], pts[0]]] } }] }
}
const WORK_COLORS: Any = ['match', ['get', 'kind'], 'urgent', '#dc3c3d', 'planned', '#fbb315', 'permit', '#9887ef', '#999']

// Kurum renk kodu (Ahmet Bey, 2026-12-13): okul, sağlık, emniyet, kamu, valilik, belediye, park, ibadethane
export const POI_CATS: [string, string, string][] = [
  ['okul', 'Okul', '#f2a600'], ['saglik', 'Sağlık', '#ec4647'], ['emniyet', 'Emniyet ve jandarma', '#257de0'],
  ['kamu', 'Kamu kurumu', '#00a888'], ['valilik', 'Valilik ve kaymakamlık', '#6a4ce2'], ['belediye', 'Belediye', '#e24d8b'],
  ['park', 'Park ve bahçe', '#2e9e3e'], ['ibadet', 'İbadethane', '#d6c08f'],
]

const STREET_LABELS: [string, string[], number, number, string][] = [
  ['street-minor', ['residential', 'unclassified', 'living_street'], 15, 10.5, '#aeb8cc'],
  ['street-mid', ['secondary', 'tertiary'], 13, 11, '#d5d9e2'],
  ['street-major', ['motorway', 'trunk', 'primary'], 11, 12, '#ffd9a0'],
]

maplibregl.setWorkerUrl(workerUrl)

const ORIGIN = typeof window !== 'undefined' ? window.location.origin : ''
// Başlangıç görünümü şehir paketinden (Malatya varsayılanı)
const start = () => ({ center: (city()?.center ?? [38.312, 38.352]) as [number, number], zoom: city()?.zoom ?? 13.4, pitch: 62, bearing: -22 })

// Koyu tema kategorik ve durum renkleri (styles.css ile aynı)
export const C = {
  s1: '#338ced', s2: '#e76624', s3: '#00a888', s4: '#d28e05', s5: '#e24d8b', s6: '#0aac23', s7: '#9887ef', s8: '#eb6263',
  good: '#0aac23', warning: '#fbb315', serious: '#f18a59', critical: '#dc3c3d',
}
export const BUILDING_USE: [string, string, string][] = [
  ['apartments', 'Konut (apartman)', C.s1], ['house', 'Müstakil konut', C.s3], ['commercial', 'Ticari', C.s2],
  ['industrial', 'Sanayi', C.s7], ['school', 'Okul', C.s4], ['hospital', 'Sağlık', C.s8], ['mosque', 'İbadet', C.s5],
  ['public', 'Kamu', C.s6],
]
export const RISK: [string, string, string][] = [
  ['A', 'A · 2018 sonrası / yeni', C.good], ['B', 'B · güçlendirilmiş', '#7fb8f0'], ['C', 'C · orta risk', C.serious], ['D', 'D · yüksek risk', C.critical],
]
const BLUE = ['#0e3d7e', '#1757ac', '#2370cd', '#338ced', '#6aabf1', '#9dc8f7', '#cce3fd']

function buildingColor(mode: BuildingMode): Any {
  if (mode === 'risk') return ['match', ['get', 'risk'], ...RISK.flatMap(r => [r[0], r[2]]), '#666']
  if (mode === 'use') return ['match', ['coalesce', ['get', 'class'], 'apartments'], ...BUILDING_USE.flatMap(r => [r[0], r[2]]), '#7a7a7a']
  return ['interpolate', ['linear'], ['get', 'h'], 3, BLUE[0], 8, BLUE[1], 14, BLUE[2], 20, BLUE[3], 30, BLUE[4], 45, BLUE[5], 70, BLUE[6]]
}

function choroPaint(mode: ChoroMode): Any {
  if (mode === 'density') return ['interpolate', ['linear'], ['coalesce', ['get', 'density'], 0], 0, '#0e3d7e', 5000, '#2370cd', 15000, '#6aabf1', 30000, '#cce3fd']
  if (mode === 'risk') return ['interpolate', ['linear'], ['coalesce', ['get', 'risky_share'], 0], 0.3, '#4a1d0a', 0.5, '#a3430f', 0.65, '#e76624', 0.8, '#ffc49e']
  // Senaryodaki en yüksek ağır hasar oranına göre normalize edilmiş (0-1)
  if (mode === 'social') return ['interpolate', ['linear'], ['coalesce', ['feature-state', 'sv'], 0], 0, '#1b1530', 0.25, '#3b2a6e', 0.5, '#6a4ce2', 0.75, '#9887ef', 1, '#d9d1ff']
  // Mahalle puanı: düşük kırmızı, orta sarı, yüksek yeşil
  if (mode === 'score') return ['interpolate', ['linear'], ['coalesce', ['feature-state', 'sv'], 0], 0, '#ec4647', 0.5, '#f2a600', 1, '#2e9e3e']
  if (mode === 'quake') return ['interpolate', ['linear'], ['coalesce', ['feature-state', 'heavy'], 0], 0, '#2a1416', 0.25, '#6b1d1f', 0.5, '#b3282a', 0.75, '#eb6263', 1, '#ffc2c2']
  return '#000'
}

function circlePoly(lon: number, lat: number, km: number, n = 64) {
  const pts = []
  for (let i = 0; i <= n; i++) {
    const a = (i / n) * Math.PI * 2
    pts.push([lon + (km / (111.32 * Math.cos((lat * Math.PI) / 180))) * Math.cos(a), lat + (km / 110.57) * Math.sin(a)])
  }
  return { type: 'Polygon', coordinates: [pts] }
}

const EMPTY: FC = { type: 'FeatureCollection', features: [] }

export default function MapView({ overlays, layers, buildingMode, choro, onSelect, tenantDistrict, poiFilter, infraNets = [] }: {
  overlays: Overlays; layers: Layers; buildingMode: BuildingMode; choro: ChoroMode; poiFilter: string[]; infraNets?: string[]
  onSelect: (f: { kind: string; props: Any; lngLat: [number, number] } | null) => void
  tenantDistrict: string | null
}) {
  const el = useRef<HTMLDivElement>(null)
  const map = useRef<maplibregl.Map | null>(null)
  const [ready, setReady] = useState(false)
  const [is3d, setIs3d] = useState(true)
  const [rotating, setRotating] = useState(false)
  const hoverPopup = useRef<maplibregl.Popup | null>(null)
  const pin = useRef<maplibregl.Marker | null>(null)
  // Gerçekçi 3B görünüm (yalnız 3B paketi olan şehirde)
  const real = useRef<Real3D | null>(null)
  const [realIndex, setRealIndex] = useState<RealIndex | null>(null)
  const [realMode, setRealMode] = useState<RealMode>('off')
  const [credit, setCredit] = useState('')
  const [realError, setRealError] = useState<string | null>(null)
  const onSelectRef = useRef(onSelect)
  onSelectRef.current = onSelect

  useEffect(() => {
    const m = new maplibregl.Map({
      container: el.current!,
      ...start(),
      maxPitch: 80,
      ...(realCfg() ? { canvasContextAttributes: { antialias: true } } : {}),
      attributionControl: { compact: true, customAttribution: tr('Overture Maps · © OpenStreetMap katkıcıları (ODbL) · Arazi: AWS Terrain Tiles') },
      style: {
        version: 8,
        glyphs: `${location.origin}/fonts/{fontstack}/{range}.pbf`, // yerel Noto Sans (OFL), dış sunucu gerekmez
        sky: { 'sky-color': '#0b1220', 'horizon-color': '#1d2a44', 'fog-color': '#0b0b0b', 'sky-horizon-blend': 0.6, 'horizon-fog-blend': 0.6, 'fog-ground-blend': 0.3, 'atmosphere-blend': 0.6 },
        light: { anchor: 'viewport', color: '#ffffff', intensity: 0.35, position: [1.4, 210, 40] },
        sources: {
          dem: { type: 'raster-dem', tiles: ['https://elevation-tiles-prod.s3.amazonaws.com/terrarium/{z}/{x}/{y}.png'], encoding: 'terrarium', tileSize: 256, maxzoom: 14 },
          dem2: { type: 'raster-dem', tiles: ['https://elevation-tiles-prod.s3.amazonaws.com/terrarium/{z}/{x}/{y}.png'], encoding: 'terrarium', tileSize: 256, maxzoom: 14 },
          buildings: { type: 'vector', tiles: [`${ORIGIN}/api/v1/geo/tiles/buildings/{z}/{x}/{y}.pbf`], minzoom: 13, maxzoom: 16 },
          roads: { type: 'vector', tiles: [`${ORIGIN}/api/v1/geo/tiles/roads/{z}/{x}/{y}.pbf`], minzoom: 8, maxzoom: 16 },
          streets: { type: 'vector', tiles: [`${ORIGIN}/api/v1/geo/tiles/streets/{z}/{x}/{y}.pbf`], minzoom: 11, maxzoom: 16 },
          water: { type: 'vector', tiles: [`${ORIGIN}/api/v1/geo/tiles/water/{z}/{x}/{y}.pbf`], minzoom: 6, maxzoom: 14 },
        },
        layers: [
          { id: 'bg', type: 'background', paint: { 'background-color': '#11141b' } },
          { id: 'hillshade', type: 'hillshade', source: 'dem2', paint: { 'hillshade-exaggeration': 0.55, 'hillshade-shadow-color': '#05070b', 'hillshade-highlight-color': '#3a4560', 'hillshade-accent-color': '#1a2030' } },
          { id: 'water-fill', type: 'fill', source: 'water', 'source-layer': 'water', filter: ['==', ['geometry-type'], 'Polygon'], paint: { 'fill-color': '#12395e', 'fill-opacity': 0.9 } },
          { id: 'water-line', type: 'line', source: 'water', 'source-layer': 'water', filter: ['==', ['geometry-type'], 'LineString'], paint: { 'line-color': '#1f5f96', 'line-width': ['interpolate', ['linear'], ['zoom'], 10, 0.6, 16, 3] } },
        ],
      },
    })
    map.current = m
    ;Object.assign(window, { __3cmap: m, __3creal: () => real.current, __3ctip: (f: MapGeoJSONFeature) => translateHtml(tooltipHtml(f)), __3cselect: (kind: string, props: Any) => onSelectRef.current({ kind, props, lngLat: [0, 0] }) }) // test ve hata ayıklama için
    m.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), 'bottom-right')
    m.addControl(new maplibregl.ScaleControl({ unit: city()?.units === 'imperial' ? 'imperial' : 'metric' }), 'bottom-left')
    m.on('load', () => {
      m.setTerrain({ source: 'dem', exaggeration: 1.35 })
      const gj = (id: string) => m.addSource(id, { type: 'geojson', data: EMPTY, promoteId: 'id' })
      ;['districts', 'neighborhoods', 'assets', 'incidents', 'quakes', 'coverage', 'faults', 'newstation', 'complaints', 'teams', 'poi', 'vehicles', 'transit-lines', 'transit-stops', 'infra', 'works', 'zoning', 'airports', 'road-events', 'aircraft', 'fires', 'eonet', 'night', 'traffic', 'cameras', 'traffic-plan', 'grid-cells', 'grid-officers', 'air-sensors', 'poles', 'ntl-cells', 'airsat', 'heat'].forEach(gj)

      // Başlangıçta da durum (feature-state) okuyan ifade: sabit renkten bu ifadeye sonradan geçmek MapLibre'de hata veriyor
      m.addLayer({ id: 'night', type: 'fill', source: 'night', paint: { 'fill-color': '#000814', 'fill-opacity': 0.35 } })
      m.addLayer({ id: 'nb-choro', type: 'fill', source: 'neighborhoods', paint: { 'fill-color': choroPaint('social'), 'fill-opacity': 0 } })
      m.addLayer({ id: 'nb-fill', type: 'fill', source: 'neighborhoods', paint: { 'fill-color': '#9dc8f7', 'fill-opacity': ['case', ['boolean', ['feature-state', 'hover'], false], 0.16, 0] } })
      m.addLayer({ id: 'nb-line', type: 'line', source: 'neighborhoods', paint: { 'line-color': '#7d8bb0', 'line-opacity': 0.45, 'line-width': ['interpolate', ['linear'], ['zoom'], 11, 0.4, 16, 1.4] } })
      m.addLayer({ id: 'roads-minor', type: 'line', source: 'roads', 'source-layer': 'roads', filter: ['!', ['in', ['get', 'class'], ['literal', ['motorway', 'trunk', 'primary', 'secondary', 'rail']]]], minzoom: 13,
        paint: { 'line-color': '#3a4256', 'line-width': ['interpolate', ['linear'], ['zoom'], 13, 0.5, 17, 4] } })
      m.addLayer({ id: 'roads-major', type: 'line', source: 'roads', 'source-layer': 'roads', filter: ['in', ['get', 'class'], ['literal', ['motorway', 'trunk', 'primary', 'secondary']]],
        paint: { 'line-color': ['match', ['get', 'class'], ['motorway', 'trunk'], '#e7a74c', 'primary', '#c9a46a', '#8e8d86'], 'line-width': ['interpolate', ['linear'], ['zoom'], 9, 0.8, 16, 6] } })
      m.addLayer({ id: 'rail', type: 'line', source: 'roads', 'source-layer': 'roads', filter: ['==', ['get', 'class'], 'rail'], paint: { 'line-color': '#9a9aa8', 'line-width': 1.4, 'line-dasharray': [3, 2] } })
      m.addLayer({ id: 'district-line', type: 'line', source: 'districts', paint: { 'line-color': ['match', ['get', 'id'], 'bg', C.s2, C.s3], 'line-width': 2.5, 'line-dasharray': [4, 2], 'line-opacity': 0.9 } })
      m.addLayer({ id: 'coverage-fill', type: 'fill', source: 'coverage', paint: { 'fill-color': C.s6, 'fill-opacity': 0.09 } })
      m.addLayer({ id: 'coverage-line', type: 'line', source: 'coverage', paint: { 'line-color': C.s6, 'line-width': 1.5, 'line-opacity': 0.7 } })
      m.addLayer({ id: 'newstation-line', type: 'line', source: 'newstation', paint: { 'line-color': C.warning, 'line-width': 2, 'line-dasharray': [2, 2] } })
      // Grid hücreleri: yeşil = düzenli devriye, sarı = açık iş ya da 8 saattir uğranmadı, kırmızı = SLA aşımı ya da 24 saattir uğranmadı
      m.addLayer({ id: 'grid-cells', type: 'fill', source: 'grid-cells', layout: { visibility: 'none' }, paint: {
        'fill-color': ['match', ['get', 'state'], 'ok', GRID_COLORS.ok, 'watch', GRID_COLORS.watch, GRID_COLORS.alert],
        'fill-opacity': ['case', ['boolean', ['feature-state', 'hover'], false], 0.5, ['match', ['get', 'state'], 'ok', 0.14, 'watch', 0.22, 0.36]] } })
      m.addLayer({ id: 'grid-line', type: 'line', source: 'grid-cells', layout: { visibility: 'none' }, paint: {
        'line-color': ['match', ['get', 'state'], 'ok', GRID_COLORS.ok, 'watch', GRID_COLORS.watch, GRID_COLORS.alert], 'line-opacity': 0.55,
        'line-width': ['interpolate', ['linear'], ['zoom'], 11, 0.3, 16, 1.2] } })
      // Sentinel-5P: 30 günlük ortancaya oran (×1 normal, ×1,5 üstü belirgin artış); veri yoksa çizilmez
      m.addLayer({ id: 'airsat', type: 'fill', source: 'airsat', layout: { visibility: 'none' }, filter: ['has', 'ratio'], paint: {
        'fill-color': ['interpolate', ['linear'], ['coalesce', ['get', 'ratio'], 1], 0.6, '#3b7dd8', 1, '#8a8a8a', 1.3, '#f2a600', 1.8, '#ec4647'],
        'fill-opacity': 0.32, 'fill-outline-color': 'rgba(255,255,255,0.25)' } })
      // Landsat: kent ortalamasından fark (°C), mavi serin → kırmızı sıcak
      m.addLayer({ id: 'heat', type: 'fill', source: 'heat', layout: { visibility: 'none' }, filter: ['has', 'anomaly'], paint: {
        'fill-color': ['interpolate', ['linear'], ['coalesce', ['get', 'anomaly'], 0], -4, '#2f6fd0', -1, '#7fa8dc', 0, '#9a9a9a', 1.5, '#f2a600', 4, '#ec4647'],
        'fill-opacity': ['case', ['boolean', ['feature-state', 'hover'], false], 0.6, 0.38] } })
      m.addLayer({ id: 'ntl-cells', type: 'fill', source: 'ntl-cells', layout: { visibility: 'none' }, paint: {
        'fill-color': ['match', ['get', 'status'], ...Object.entries(NTL_COLORS).flat(), '#3a3a3a'] as unknown as maplibregl.ExpressionSpecification,
        'fill-opacity': ['case', ['boolean', ['feature-state', 'hover'], false], 0.6,
          ['match', ['get', 'status'], 'olasi_kesinti', 0.5, 'dusus', 0.38, 'normal', 0.1, 0.06]] } })
      m.addLayer({ id: 'ntl-line', type: 'line', source: 'ntl-cells', layout: { visibility: 'none' },
        filter: ['in', ['get', 'status'], ['literal', ['olasi_kesinti', 'dusus']]],
        paint: { 'line-color': ['match', ['get', 'status'], 'olasi_kesinti', NTL_COLORS.olasi_kesinti, NTL_COLORS.dusus], 'line-width': 1.6 } })
      m.addLayer({ id: 'buildings-3d', type: 'fill-extrusion', source: 'buildings', 'source-layer': 'buildings', minzoom: 13,
        paint: { 'fill-extrusion-color': buildingColor('height'), 'fill-extrusion-height': ['get', 'h'], 'fill-extrusion-base': 0, 'fill-extrusion-opacity': 0.92, 'fill-extrusion-vertical-gradient': true } })
      m.addLayer({ id: 'faults', type: 'line', source: 'faults', paint: { 'line-color': C.critical, 'line-width': 3.5, 'line-dasharray': [3, 2] } })
      m.addLayer({ id: 'quakes', type: 'circle', source: 'quakes', paint: {
        'circle-radius': ['interpolate', ['linear'], ['get', 'magnitude'], 1, 4, 3, 9, 5, 18, 7, 32], 'circle-color': C.s8, 'circle-opacity': 0.35,
        'circle-stroke-color': ['match', ['get', 'source'], 'usgs', EXT_COLORS.usgs, C.s8], 'circle-stroke-width': ['match', ['get', 'source'], 'usgs', 2.5, 1.5], 'circle-pitch-alignment': 'map' } })
      m.addLayer({ id: 'fires', type: 'circle', source: 'fires', paint: {
        'circle-radius': ['interpolate', ['linear'], ['coalesce', ['get', 'frp_mw'], 1], 0, 4, 20, 9, 100, 14], 'circle-color': EXT_COLORS.fire,
        'circle-blur': 0.3, 'circle-opacity': 0.9, 'circle-stroke-color': '#ffd0b0', 'circle-stroke-width': 1 } })
      m.addLayer({ id: 'eonet', type: 'circle', source: 'eonet', paint: {
        'circle-radius': 10, 'circle-color': 'rgba(138,111,224,0.25)', 'circle-stroke-color': EXT_COLORS.eonet, 'circle-stroke-width': 2.5 } })
      m.addLayer({ id: 'assets', type: 'circle', source: 'assets', paint: {
        'circle-radius': ['interpolate', ['linear'], ['zoom'], 11, 5, 16, 10],
        'circle-color': ['match', ['get', 'type'], 'AirQualityObserved', C.s3, 'TrafficFlowObserved', C.s4, 'WaterNetwork', C.s1, 'Tank', '#6aabf1', 'FireStation', C.s8, 'AssemblyArea', C.s6, '#999'],
        'circle-stroke-width': 2.5,
        'circle-stroke-color': ['match', ['coalesce', ['get', 'level'], 'none'], 'ok', C.good, 'warn', C.warning, 'crit', C.critical, '#0b0b0b'] } })
      m.addLayer({ id: 'complaints', type: 'circle', source: 'complaints', paint: {
        'circle-radius': ['interpolate', ['linear'], ['zoom'], 11, 4.5, 16, 9],
        'circle-color': ['match', ['get', 'status'], 'received', C.critical, 'assigned', C.warning, 'in_progress', C.serious, 'resolved', C.good, '#777'],
        'circle-opacity': ['match', ['get', 'status'], ['resolved', 'rejected'], 0.45, 0.95],
        'circle-stroke-color': '#0b0b0b', 'circle-stroke-width': 1 } })
      m.addLayer({ id: 'teams', type: 'circle', source: 'teams', paint: {
        'circle-radius': ['interpolate', ['linear'], ['zoom'], 11, 5, 16, 9], 'circle-color': '#ffffff',
        'circle-stroke-width': 3, 'circle-stroke-color': ['match', ['get', 'status'], 'available', C.good, 'en_route', C.warning, 'on_site', C.s1, '#777'] } })
      m.addLayer({ id: 'grid-officers', type: 'circle', source: 'grid-officers', layout: { visibility: 'none' }, paint: {
        'circle-radius': ['interpolate', ['linear'], ['zoom'], 11, 3.5, 16, 7], 'circle-color': ['match', ['get', 'status'], 'off_duty', '#555', '#a78bfa'],
        'circle-stroke-color': '#0b0b0b', 'circle-stroke-width': 1.5 } })
      m.addLayer({ id: 'poles', type: 'circle', source: 'poles', layout: { visibility: 'none' }, paint: {
        'circle-radius': ['interpolate', ['linear'], ['zoom'], 11, 2.5, 16, 6], 'circle-color': ['case', ['!=', ['get', 'status'], 'ok'], '#ec4647', ['>', ['get', 'dim_pct'], 0], '#ffe9a8', '#6b7280'],
        'circle-stroke-color': '#0b0b0b', 'circle-stroke-width': 1 } })
      m.addLayer({ id: 'air-sensors', type: 'circle', source: 'air-sensors', layout: { visibility: 'none' }, paint: {
        'circle-radius': ['interpolate', ['linear'], ['zoom'], 11, 6, 16, 12],
        'circle-color': ['match', ['get', 'level'], 'iyi', AIR_COLORS.iyi, 'orta', AIR_COLORS.orta, 'hassas', AIR_COLORS.hassas, 'sagliksiz', AIR_COLORS.sagliksiz, AIR_COLORS.cok],
        'circle-opacity': 0.9, 'circle-stroke-color': '#0b0b0b', 'circle-stroke-width': 1.5 } })
      m.addLayer({ id: 'poi', type: 'circle', source: 'poi', minzoom: 11, paint: {
        'circle-radius': ['interpolate', ['linear'], ['zoom'], 11, 2.5, 14, 5, 17, 8],
        'circle-color': ['match', ['get', 'category'], ...POI_CATS.flatMap(c => [c[0], c[2]]), '#999'] as Any,
        'circle-stroke-color': '#0b0b0b', 'circle-stroke-width': 1 } })
      m.addLayer({ id: 'poi-labels', type: 'symbol', source: 'poi', minzoom: 15.5, layout: {
        'text-field': ['coalesce', ['get', 'name'], ''], 'text-font': ['Noto Sans Regular'], 'text-size': 10.5, 'text-offset': [0, 1], 'text-anchor': 'top', 'text-optional': true },
        paint: { 'text-color': ['match', ['get', 'category'], ...POI_CATS.flatMap(c => [c[0], c[2]]), '#ccc'] as Any, 'text-halo-color': '#0b0b0b', 'text-halo-width': 1.4 } })
      // Altyapı: şematik şebekeler (yol katmanından), gerçek enerji hatları ve tesisler
      NETWORKS.filter(n => n[3]).forEach(([k, , color, classes, off]) => m.addLayer({ id: `net-${k}`, type: 'line', source: 'roads', 'source-layer': 'roads', minzoom: 11,
        filter: ['in', ['get', 'class'], ['literal', classes]], layout: { visibility: 'none', 'line-cap': 'round' },
        paint: { 'line-color': color, 'line-width': ['interpolate', ['linear'], ['zoom'], 11, 1, 16, 2.6], 'line-offset': ['interpolate', ['linear'], ['zoom'], 11, off * 0.3, 16, off], 'line-dasharray': k === 'kanal' ? [2, 1.5] : [1, 0] } }))
      m.addLayer({ id: 'infra-lines', type: 'line', source: 'infra', filter: ['==', ['geometry-type'], 'LineString'], layout: { visibility: 'none' },
        paint: { 'line-color': ['match', ['get', 'kind'], 'pl', '#ec4647', 'pi', '#f2a600', '#999'], 'line-width': ['interpolate', ['linear'], ['zoom'], 10, 1.2, 16, 3], 'line-opacity': 0.9 } })
      m.addLayer({ id: 'infra-points', type: 'circle', source: 'infra', filter: ['all', ['==', ['geometry-type'], 'Point'], ['!=', ['get', 'kind'], 'pt']], layout: { visibility: 'none' },
        paint: { 'circle-radius': ['match', ['get', 'kind'], ['ss', 'pp', 'dam'], 7, 5], 'circle-color': ['match', ['get', 'kind'], 'ss', '#ff8a80', 'pp', '#ff5252', 'gen', '#ffd54f', 'ct', '#00a888', 'dam', '#3a9fd8', 'rs', '#9a9aa8', 'bs', '#2fd07a', 'sig', '#fbb315', '#ccc'],
          'circle-stroke-color': '#0b0b0b', 'circle-stroke-width': 1.5 } })
      m.addLayer({ id: 'infra-towers', type: 'circle', source: 'infra', minzoom: 13.5, filter: ['==', ['get', 'kind'], 'pt'], layout: { visibility: 'none' },
        paint: { 'circle-radius': 2, 'circle-color': '#ec4647' } })
      // Toplu taşıma hatları ve durakları
      // Akıllı yönlendirme: yük oranı (v/c) yeşil → sarı → kırmızı; seçili öneride koridor kesikli kırmızı, alternatifler yeşil
      m.addLayer({ id: 'traffic', type: 'line', source: 'traffic', layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: {
        'line-color': ['interpolate', ['linear'], ['get', 'x'], 0.5, '#2e9e3e', 0.75, '#f2a600', 0.9, '#ec4647', 1.1, '#9b1c1c'],
        'line-width': ['interpolate', ['linear'], ['zoom'], 11, ['case', ['get', 'measured'], 3, 1.5], 16, ['case', ['get', 'measured'], 9, 5]],
        'line-opacity': 0.9 } })
      m.addLayer({ id: 'traffic-plan', type: 'line', source: 'traffic-plan', filter: ['==', ['get', 'role'], 'route'],
        layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': '#22c55e', 'line-width': 7, 'line-opacity': 0.95 } })
      m.addLayer({ id: 'traffic-plan-corridor', type: 'line', source: 'traffic-plan', filter: ['==', ['get', 'role'], 'corridor'],
        layout: { 'line-join': 'round' }, paint: { 'line-color': '#ff4d4d', 'line-width': 5, 'line-dasharray': [1.5, 1.2] } })
      m.addLayer({ id: 'cameras', type: 'circle', source: 'cameras', paint: {
        'circle-radius': 6, 'circle-color': '#0b0b0b', 'circle-stroke-color': '#338ced', 'circle-stroke-width': 2.5 } })
      m.addLayer({ id: 'transit-lines', type: 'line', source: 'transit-lines', layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: { 'line-color': ['get', 'color'], 'line-width': ['interpolate', ['linear'], ['zoom'], 10, ['match', ['get', 'mode'], 'tram', 2.5, 1.4], 16, ['match', ['get', 'mode'], 'tram', 6, 3.5]], 'line-opacity': 0.75 } })
      m.addLayer({ id: 'transit-stops', type: 'circle', source: 'transit-stops', minzoom: 13, paint: { 'circle-radius': 3.5, 'circle-color': '#0b0b0b', 'circle-stroke-color': '#efefef', 'circle-stroke-width': 1.5 } })
      // Yol bakım-onarım, AYKOME kazı izinleri, kaçak yapı şüpheleri
      m.addLayer({ id: 'works', type: 'circle', source: 'works', paint: { 'circle-radius': ['interpolate', ['linear'], ['zoom'], 11, 5, 16, 10], 'circle-color': WORK_COLORS, 'circle-stroke-color': '#0b0b0b', 'circle-stroke-width': 2 } })
      m.addLayer({ id: 'zoning', type: 'circle', source: 'zoning', paint: { 'circle-radius': 9, 'circle-color': 'rgba(220,60,61,0.25)', 'circle-stroke-color': '#dc3c3d', 'circle-stroke-width': 2.5 } })
      m.addLayer({ id: 'incidents-halo', type: 'circle', source: 'incidents', paint: { 'circle-radius': 14, 'circle-color': C.critical, 'circle-opacity': 0.25, 'circle-stroke-width': 0 } })
      m.addLayer({ id: 'incidents', type: 'circle', source: 'incidents', paint: {
        'circle-radius': 8, 'circle-color': ['match', ['get', 'type'], 'fire', C.critical, 'pipe_burst', C.s1, 'traffic', C.warning, 'air', C.s3, C.serious],
        'circle-stroke-color': '#fff', 'circle-stroke-width': 2 } })
      // Canlı araçlar: hale yanıp söner, çekirdek her zaman görünür
      m.addLayer({ id: 'vehicles-halo', type: 'circle', source: 'vehicles', paint: {
        'circle-radius': ['interpolate', ['linear'], ['zoom'], 11, 9, 16, 20], 'circle-blur': 0.5,
        'circle-color': ['match', ['get', 'kind'], ...VEHICLE_KINDS.flatMap(v => [v[0], v[2]]), '#fff'] as Any,
        'circle-opacity': ['match', ['get', 'kind'], 'itfaiye', 0.5, 0.5] } })
      m.addLayer({ id: 'vehicles', type: 'circle', source: 'vehicles', paint: {
        'circle-radius': ['interpolate', ['linear'], ['zoom'], 11, 4, 16, 8],
        'circle-color': ['match', ['get', 'kind'], ...VEHICLE_KINDS.flatMap(v => [v[0], v[2]]), '#fff'] as Any,
        'circle-stroke-color': '#0b0b0b', 'circle-stroke-width': 1 } })
      // Havaalanları (FAA): pistler, noktalar ve adlar
      m.addLayer({ id: 'runways', type: 'line', source: 'airports', filter: ['==', ['geometry-type'], 'LineString'], layout: { visibility: 'none' },
        paint: { 'line-color': '#c9d2e6', 'line-width': ['interpolate', ['exponential', 2], ['zoom'], 9, 1.5, 16, 24], 'line-opacity': 0.75 } })
      m.addLayer({ id: 'airports', type: 'circle', source: 'airports', filter: ['==', ['geometry-type'], 'Point'], layout: { visibility: 'none' }, paint: {
        'circle-radius': ['case', ['get', 'faa_status'], 8, ['==', ['get', 'kind'], 'airport'], 6, 4], 'circle-color': '#0b0b0b', 'circle-stroke-color': EXT_COLORS.airport, 'circle-stroke-width': 3 } })
      m.addLayer({ id: 'airport-labels', type: 'symbol', source: 'airports', filter: ['==', ['geometry-type'], 'Point'], layout: { visibility: 'none',
        'text-field': ['step', ['zoom'], ['get', 'code'], 11, ['get', 'name']], 'text-font': ['Noto Sans Regular'], 'text-size': ['case', ['==', ['get', 'kind'], 'airport'], 14, 10.5], 'text-offset': [0, -1.1], 'text-anchor': 'bottom',
        'symbol-sort-key': ['case', ['get', 'faa_status'], 0, ['==', ['get', 'kind'], 'airport'], 1, 2] },
        paint: { 'text-color': EXT_COLORS.airport, 'text-halo-color': '#0b0b0b', 'text-halo-width': 1.6 } })
      // Kaza, kapanma, yol çalışması (511NY, TomTom)
      m.addLayer({ id: 'road-events', type: 'circle', source: 'road-events', layout: { visibility: 'none' }, paint: {
        'circle-radius': ['interpolate', ['linear'], ['zoom'], 9, 4, 14, 8], 'circle-stroke-color': '#0b0b0b', 'circle-stroke-width': 2, 'circle-pitch-alignment': 'viewport',
        'circle-color': ['match', ['get', 'kind'], ...Object.entries(ROAD_EVENT).flatMap(([k, v]) => [k, v[1]]), '#ffffff'] as unknown as maplibregl.ExpressionSpecification } })
      // Canlı uçaklar (ADS-B): açık mavi-beyaz, havalimanına yaklaşanlar büyük
      m.addLayer({ id: 'aircraft', type: 'circle', source: 'aircraft', paint: {
        'circle-radius': ['case', ['to-boolean', ['get', 'approach']], 7, 5], 'circle-color': EXT_COLORS.aircraft,
        'circle-stroke-color': ['case', ['to-boolean', ['get', 'approach']], '#338ced', '#0b0b0b'], 'circle-stroke-width': 2, 'circle-pitch-alignment': 'viewport' } })
      m.addLayer({ id: 'aircraft-labels', type: 'symbol', source: 'aircraft', layout: {
        'text-field': ['get', 'callsign'], 'text-font': ['Noto Sans Regular'], 'text-size': 10.5, 'text-offset': [0, 1.2], 'text-anchor': 'top', 'text-optional': true },
        paint: { 'text-color': EXT_COLORS.aircraft, 'text-halo-color': '#0b0b0b', 'text-halo-width': 1.4 } })
      // Cadde ve sokak adları: önce ana yollar, yaklaştıkça küçük sokaklar
      if (city()?.ui?.street_labels) STREET_LABELS.forEach(([id, classes, minzoom, size, color]) => m.addLayer({ id, type: 'symbol', source: 'streets', 'source-layer': 'streets', minzoom,
        filter: ['in', ['get', 'class'], ['literal', classes]], layout: {
          'symbol-placement': 'line', 'symbol-spacing': 320, 'text-field': ['get', 'name'], 'text-font': ['Noto Sans Regular'], 'text-size': size,
          'text-pitch-alignment': 'viewport', 'text-max-angle': 40, 'text-padding': 4 },
        paint: { 'text-color': color, 'text-halo-color': '#0b0b0b', 'text-halo-width': 1.6 } }))
      m.addLayer({ id: 'nb-labels', type: 'symbol', source: 'neighborhoods', minzoom: 13.5, layout: {
        'text-field': ['get', 'name'], 'text-font': ['Noto Sans Regular'], 'text-size': 11, 'text-padding': 6 },
        paint: { 'text-color': '#c9d2e6', 'text-halo-color': '#0b0b0b', 'text-halo-width': 1.5 } })
      m.addLayer({ id: 'asset-labels', type: 'symbol', source: 'assets', minzoom: 14.5, layout: {
        'text-field': ['get', 'name'], 'text-font': ['Noto Sans Regular'], 'text-size': 11, 'text-offset': [0, 1.4], 'text-anchor': 'top' },
        paint: { 'text-color': '#efefef', 'text-halo-color': '#0b0b0b', 'text-halo-width': 1.5 } })

      // Etkileşim: üzerine gelince ipucu, tıklayınca ayrıntı paneli
      hoverPopup.current = new maplibregl.Popup({ closeButton: false, closeOnClick: false, className: 'hover-pop', offset: 12 })
      let hoveredNb: string | number | undefined
      const interactive = ['road-events', 'air-sensors', 'poles', 'grid-officers', 'cameras', 'traffic-plan', 'traffic-plan-corridor', 'traffic', 'aircraft', 'airports', 'fires', 'eonet', 'vehicles', 'incidents', 'teams', 'complaints', 'works', 'zoning', 'assets', 'quakes', 'poi', 'transit-stops', 'infra-points', 'transit-lines', 'infra-lines', 'buildings-3d', 'grid-cells', 'ntl-cells', 'heat', 'airsat', 'nb-fill']
      m.on('mousemove', (e: MapMouseEvent) => {
        const f = m.queryRenderedFeatures(e.point, { layers: interactive.filter(l => m.getLayer(l)) })[0] as MapGeoJSONFeature | undefined
        const b = !f || f.layer.id === 'nb-fill' || f.layer.id === 'buildings-3d' ? real.current?.pick(e.point) : null
        m.getCanvas().style.cursor = f || b ? 'pointer' : ''
        if (hoveredNb !== undefined) m.setFeatureState({ source: 'neighborhoods', id: hoveredNb }, { hover: false })
        hoveredNb = undefined
        if (b) { hoverPopup.current!.setLngLat(e.lngLat).setHTML(translateHtml(realTooltip(b))).addTo(m); return }
        if (!f) { hoverPopup.current!.remove(); return }
        if (f.layer.id === 'nb-fill') {
          hoveredNb = f.id
          if (hoveredNb !== undefined) m.setFeatureState({ source: 'neighborhoods', id: hoveredNb }, { hover: true })
        }
        hoverPopup.current!.setLngLat(e.lngLat).setHTML(translateHtml(tooltipHtml(f))).addTo(m)
      })
      m.on('click', (e: MapMouseEvent) => {
        const f = m.queryRenderedFeatures(e.point, { layers: interactive.filter(l => m.getLayer(l)) })[0] as MapGeoJSONFeature | undefined
        const b = !f || f.layer.id === 'nb-fill' || f.layer.id === 'buildings-3d' ? real.current?.pick(e.point) : null
        if (b) {
          const props = { h: b.h, est: !b.measured, lidar: b.measured, roof: ROOF_TR[b.roof], class: REAL_CLASS[b.cls] }
          api.get<Any>(`/api/v1/geo/building?lon=${b.lng.toFixed(6)}&lat=${b.lat.toFixed(6)}`).catch(() => ({}))
            .then(rec => onSelectRef.current({ kind: 'building', props: { ...rec, ...props, class: rec.class ?? props.class }, lngLat: [b.lng, b.lat] }))
          return
        }
        if (!f) { onSelectRef.current(null); return }
        const kind = f.layer.id === 'nb-fill' ? 'neighborhood' : f.layer.id === 'buildings-3d' ? 'building' : f.layer.id.replace(/s$/, '')
        onSelectRef.current({ kind, props: { ...f.properties, id: f.properties.id ?? f.id }, lngLat: [e.lngLat.lng, e.lngLat.lat] })
      })
      setReady(true)
    })
    // Olay noktalarında nabız animasyonu
    let raf = 0
    const pulse = (t: number) => {
      if (m.getLayer('incidents-halo')) {
        const k = (t % 1600) / 1600
        m.setPaintProperty('incidents-halo', 'circle-radius', 10 + k * 22)
        m.setPaintProperty('incidents-halo', 'circle-opacity', 0.45 * (1 - k))
      }
      if (m.getLayer('vehicles-halo')) {
        // Tür başına farklı yanıp sönme fazı: itfaiye hızlı, diğerleri yavaş
        const ph = (ms: number, off = 0) => 0.1 + 0.85 * Math.max(0, Math.sin(((t + off) % ms) / ms * Math.PI * 2))
        m.setPaintProperty('vehicles-halo', 'circle-opacity', ['match', ['get', 'kind'], 'itfaiye', ph(700), 'zabita', ph(900, 300), 'tuzlama', ph(1500, 500), 'hizmet', ph(1700, 200), ph(2200)])
      }
      raf = requestAnimationFrame(pulse)
    }
    raf = requestAnimationFrame(pulse)
    return () => { cancelAnimationFrame(raf); m.remove() }
  }, [])

  // Veri katmanlarını güncelle
  useEffect(() => {
    const m = map.current
    if (!ready || !m) return
    const set = (id: string, data: Any) => (m.getSource(id) as GeoJSONSource | undefined)?.setData(data ?? EMPTY)
    set('districts', overlays.districts)
    set('neighborhoods', overlays.neighborhoods)
    set('assets', overlays.assets && { ...overlays.assets, features: overlays.assets.features.map(f => ({ ...f, properties: { ...f.properties, level: f.properties.status?.level } })) })
    set('incidents', overlays.incidents)
    set('quakes', overlays.quakes)
    set('complaints', overlays.complaints)
    set('teams', overlays.teams)
    set('poi', overlays.poi)
    set('vehicles', overlays.vehicles)
    set('transit-lines', overlays.transitLines)
    set('transit-stops', overlays.transitStops)
    set('infra', overlays.infra)
    set('works', overlays.works)
    set('zoning', overlays.zoning)
    set('airports', overlays.airports)
    set('road-events', overlays.roadEvents)
    set('aircraft', overlays.aircraft)
    set('fires', overlays.fires)
    set('eonet', overlays.eonet)
    set('traffic', overlays.traffic)
    set('cameras', overlays.cameras)
    set('traffic-plan', overlays.trafficPlan)
    set('grid-cells', overlays.gridCells)
    set('ntl-cells', overlays.nightLights)
    set('airsat', overlays.airSat)
    set('heat', overlays.heat)
    set('grid-officers', overlays.gridOfficers)
    set('air-sensors', overlays.airSensors)
    set('poles', overlays.poles)
    const cov = overlays.coverage
    set('coverage', cov && { type: 'FeatureCollection', features: cov.stations.map(s => ({ type: 'Feature', properties: { name: s.name }, geometry: circlePoly(s.lon, s.lat, s.radius_km) })) })
    set('newstation', cov?.recommended && { type: 'FeatureCollection', features: [{ type: 'Feature', properties: {}, geometry: circlePoly(cov.recommended.lon, cov.recommended.lat, cov.stations[0]?.radius_km ?? 3.3) }] })
    const q = overlays.quakeResult
    set('faults', q && { type: 'FeatureCollection', features: [{ type: 'Feature', properties: {}, geometry: { type: 'LineString', coordinates: q.fault_line } }] })
    m.removeFeatureState({ source: 'neighborhoods' })
    const maxR = Math.max(1e-6, ...(q?.neighborhoods ?? []).map(n => n.heavy_ratio))
    q?.neighborhoods.forEach(n => m.setFeatureState({ source: 'neighborhoods', id: n.id }, { heavy: n.heavy_ratio / maxR }))
    const sv = overlays.nbValues
    if (sv) {
      const vals = Object.values(sv).filter(v => v != null)
      const lo = Math.min(...vals), hi = Math.max(...vals)
      Object.entries(sv).forEach(([id, v]) => v != null && m.setFeatureState({ source: 'neighborhoods', id }, { sv: (v - lo) / ((hi - lo) || 1) }))
    }
  }, [ready, overlays])

  useEffect(() => {
    const m = map.current
    if (!ready || !m) return
    m.setPaintProperty('buildings-3d', 'fill-extrusion-color', buildingColor(buildingMode))
    if (choro !== 'none') m.setPaintProperty('nb-choro', 'fill-color', choroPaint(choro))
    m.setPaintProperty('nb-choro', 'fill-opacity', choro === 'none' ? 0 : 0.62)
    const vis = (id: string, on: boolean) => m.getLayer(id) && m.setLayoutProperty(id, 'visibility', on ? 'visible' : 'none')
    vis('buildings-3d', layers.buildings)
    ;['roads-minor', 'roads-major', 'rail'].forEach(l => vis(l, layers.roads))
    ;['water-fill', 'water-line'].forEach(l => vis(l, layers.water))
    ;['nb-labels', ...STREET_LABELS.map(s => s[0])].forEach(l => vis(l, layers.labels))
    vis('asset-labels', layers.labels && layers.assets)
    vis('assets', layers.assets)
    ;['incidents', 'incidents-halo'].forEach(l => vis(l, layers.incidents))
    vis('quakes', layers.quakes)
    vis('complaints', layers.complaints)
    vis('teams', layers.teams)
    ;['poi', 'poi-labels'].forEach(l => { vis(l, layers.poi); if (m.getLayer(l)) m.setFilter(l, ['in', ['get', 'category'], ['literal', poiFilter]]) })
    ;['coverage-fill', 'coverage-line', 'newstation-line'].forEach(l => vis(l, layers.coverage))
    ;['vehicles', 'vehicles-halo'].forEach(l => vis(l, layers.vehicles))
    ;['transit-lines', 'transit-stops'].forEach(l => vis(l, layers.transit))
    vis('works', layers.works)
    ;['airports', 'airport-labels', 'runways'].forEach(l => vis(l, !!layers.airports))
    vis('road-events', !!layers.roadevents)
    ;['aircraft', 'aircraft-labels'].forEach(l => vis(l, layers.aircraft))
    vis('fires', layers.fires)
    vis('eonet', layers.eonet)
    ;['traffic', 'cameras'].forEach(l => vis(l, layers.traffic))
    vis('night', layers.daynight)
    ;['grid-cells', 'grid-line', 'grid-officers'].forEach(l => vis(l, layers.grid))
    ;['ntl-cells', 'ntl-line'].forEach(l => vis(l, !!layers.ntl))
    vis('airsat', !!layers.airsat)
    vis('heat', !!layers.heat)
    ;['air-sensors', 'poles'].forEach(l => vis(l, layers.sensors))
    vis('zoning', layers.works)
    NETWORKS.filter(n => n[3]).forEach(([k]) => vis(`net-${k}`, layers.infra && infraNets.includes(k)))
    vis('infra-lines', layers.infra && infraNets.includes('elek'))
    vis('infra-towers', layers.infra && infraNets.includes('elek'))
    if (m.getLayer('infra-points')) {
      vis('infra-points', layers.infra)
      const kinds = [...(infraNets.includes('elek') ? ['ss', 'pp', 'gen'] : []), ...(infraNets.includes('ilet') ? ['ct'] : []), ...(infraNets.includes('su') ? ['dam'] : []), 'rs', 'bs']
      m.setFilter('infra-points', ['all', ['==', ['geometry-type'], 'Point'], ['in', ['get', 'kind'], ['literal', kinds]]])
    }
    real.current?.layers(true)
  }, [ready, buildingMode, choro, layers, poiFilter, infraNets])

  useEffect(() => {
    const m = map.current
    if (!ready || !m || !realCfg()) return
    api.get<RealIndex>('/api/v1/geo/3d').then(ix => {
      if (!Object.keys(ix.places).length) return
      real.current = new Real3D(m, ix, setCredit, status => setRealError(status === 429 ? 'Bu ayın Google 3D sınırı doldu; görünüm ay başında yeniden açılır.' : '3D görünüm yüklenemedi.'))
      setRealIndex(ix)
    }).catch(() => { /* 3B paketi yoksa düğme görünmez */ })
    return () => { real.current = null }
  }, [ready])

  const showReal = (mode: RealMode) => {
    const m = map.current, r = real.current
    if (!m || !r || !realIndex) return
    setRealError(null)
    setRealMode(mode)
    r.set(mode).catch(() => { setRealError('3D görünüm yüklenemedi.'); setRealMode('off') })
    if (mode === 'off') return
    setIs3d(true)
    if (!m.getTerrain()) m.setTerrain({ source: 'dem', exaggeration: 1 })
    const c = m.getCenter(), inside = Object.values(realIndex.places).some(({ bbox: b }) => c.lng > b[0] && c.lng < b[2] && c.lat > b[1] && c.lat < b[3])
    const v = realCfg()?.view ?? [...Object.values(realIndex.places)[0].center, 16.4]
    if (!inside || m.getZoom() < 14.5) m.flyTo({ center: [v[0], v[1]], zoom: v[2], pitch: 64, bearing: -28, duration: 2200 })
  }

  // Gece-gündüz çizgisi dakikada bir güncellenir
  useEffect(() => {
    const m = map.current
    if (!ready || !m) return
    const upd = () => (m.getSource('night') as GeoJSONSource | undefined)?.setData(nightPolygon() as Any)
    upd()
    const i = setInterval(upd, 60000)
    return () => clearInterval(i)
  }, [ready])

  // Kiracı değişince ilçeye uç
  useEffect(() => {
    const m = map.current
    if (!ready || !m || !overlays.districts) return
    const f = overlays.districts.features.find(f => f.properties.id === tenantDistrict)
    if (!f) { m.flyTo({ ...start(), duration: 1800 }); return }
    const b = new maplibregl.LngLatBounds()
    f.geometry.coordinates.flat(2).forEach((c: [number, number]) => b.extend(c))
    m.fitBounds(b, { padding: 60, pitch: 50, duration: 1800 })
  }, [ready, tenantDistrict, overlays.districts])

  useEffect(() => {
    const m = map.current
    if (ready && m && overlays.focus) m.flyTo({ center: [overlays.focus[0], overlays.focus[1]], zoom: overlays.focus[2] ?? 15.5, pitch: 60, duration: 1400 })
  }, [ready, overlays.focus])

  useEffect(() => {
    const m = map.current
    if (!rotating || !m) return
    let raf = 0
    const spin = () => { m.setBearing(m.getBearing() + 0.08); raf = requestAnimationFrame(spin) }
    raf = requestAnimationFrame(spin)
    return () => cancelAnimationFrame(raf)
  }, [rotating])

  const goTo = (p: Place | null) => {
    pin.current?.remove()
    pin.current = null
    const m = map.current
    if (!m || !p) return
    pin.current = new maplibregl.Marker({ color: '#EF4A66' }).setLngLat([p.lon, p.lat]).addTo(m)
    m.flyTo({ center: [p.lon, p.lat], zoom: p.zoom, pitch: 50, duration: 1600 })
  }

  const toggle3d = () => {
    const m = map.current!
    const next = !is3d
    setIs3d(next)
    m.easeTo({ pitch: next ? 62 : 0, bearing: next ? -22 : 0, duration: 900 })
    m.setTerrain(next ? { source: 'dem', exaggeration: real.current?.exaggeration ?? 1.35 } : null)
  }

  return (
    <div className="map-wrap">
      <div ref={el} className="map" />
      {city()?.ui?.address_search && <AddressSearch onGo={goTo} />}
      {realMode !== 'off' && <div className="real-note">
        {realError ? <b>{tr(realError)}</b> : realMode === 'city'
          ? <><b>{tr('Syosset 3D denemesi')}</b> {tr('Bina yüksekliği, çatı ve ağaçlar ölçüldü (USGS, 2014). Duvar rengi ve pencereler temsilidir.')} <small>{realCfg()?.credit}</small></>
          : <><b className="gmaps">Google Maps</b> {tr('Binalar, ağaçlar ve zemin: Google. Canlı veriler ve adlar: NassAI.')} <small>{credit}</small></>}
      </div>}
      <div className="map-tools">
        {realIndex && <button onClick={() => showReal(realMode === 'city' ? 'off' : 'city')} className={realMode === 'city' ? 'on' : ''} title={tr('Ölçülmüş binalarla gerçekçi 3D görünüm')}>{tr('Gerçekçi 3D')}</button>}
        {realIndex?.photo.enabled && <button onClick={() => showReal(realMode === 'photo' ? 'off' : 'photo')} className={realMode === 'photo' ? 'on' : ''} title={tr('Google fotoğraflarından 3D görünüm')}>{tr('Fotoğraf 3D')}</button>}
        <button onClick={toggle3d} className={is3d ? 'on' : ''}>{is3d ? '3D' : '2D'}</button>
        <button onClick={() => setRotating(r => !r)} className={rotating ? 'on' : ''} title="Kamerayı döndür">⟳</button>
        <button onClick={() => map.current?.flyTo({ ...start(), duration: 1500 })} title="Başlangıç görünümü">⌂</button>
      </div>
    </div>
  )
}

const ROOF_TR = ['düz', 'beşik', 'kırma']
// Karo sınıf kodları (services/api/app/seed.py CLASS_CODES)
const REAL_CLASS = [undefined, 'apartments', 'school', 'mosque', 'industrial', 'hospital', 'commercial', 'house', undefined, 'public']
function realTooltip(b: Picked) {
  const use = USE_TR[REAL_CLASS[b.cls] ?? '']
  return `<b>${esc(use ?? 'Bina')}</b><br>${Math.round(b.h)} m${b.measured ? '' : ' (tahmini)'}`
}
function esc(s: unknown) {
  return String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]!)
}
const INFRA_TR: Record<string, string> = { pl: 'Enerji nakil hattı', pt: 'Direk', ss: 'Trafo merkezi', pp: 'Santral', gen: 'Üretim tesisi', ct: 'İletişim kulesi', pi: 'Boru hattı', dam: 'Baraj', rs: 'Raylı sistem istasyonu', bs: 'Otogar', sig: 'Trafik sinyali' }
const USE_TR = Object.fromEntries(BUILDING_USE.map(b => [b[0], b[1]]))
function tooltipHtml(f: MapGeoJSONFeature) {
  const p = f.properties as Any
  switch (f.layer.id) {
    case 'buildings-3d':
      return `<b>${esc(p.name ?? USE_TR[p.class] ?? 'Bina')}</b><br>${p.name ? esc(USE_TR[p.class]) + ' · ' : ''}${Math.round(p.h)} m${p.est ? ' (tahmini)' : ''} · risk sınıfı ${esc(p.risk)} <small>(temsili)</small>`
    case 'nb-fill':
      return `<b>${esc(p.name)}</b><br>${Number(p.population ?? 0).toLocaleString(bcp47())} kişi <small>(temsili)</small> · ${Number(p.buildings ?? 0).toLocaleString(bcp47())} bina`
    case 'poi':
      return `<b>${esc(p.name || 'Adsız')}</b><br>${esc(POI_CATS.find(c => c[0] === p.category)?.[1] ?? p.category)}`
    case 'incidents':
      return `<b>${esc(p.title)}</b><br>${esc(p.state_tr)} · şiddet ${esc(p.severity)}/4`
    case 'complaints':
      return `<b>${esc(p.id)} · ${esc(p.category_tr ?? p.category)}</b><br>${esc(p.description)}<br><small>${esc(p.status_tr ?? p.status)}${p.team ? ' · ' + esc(p.team) : ''}</small>`
    case 'teams':
      return `<b>${esc(p.name)}</b><br>${esc({ available: 'Müsait', en_route: 'Yolda', on_site: 'Sahada' }[p.status as string] ?? p.status)} · ${esc(p.active)} aktif iş${p.current_job ? '<br><small>' + esc(p.current_job) + '</small>' : ''}`
    case 'vehicles': {
      const k = VEHICLE_KINDS.find(v => v[0] === p.kind)
      const tr = p.kind === 'tram' || p.kind === 'bus'
      return `<b style="color:${k?.[2]}">● ${esc(p.name)}</b><br>${esc(tr ? p.line_name ?? k?.[1] : k?.[1])} · ${esc(p.status)}${tr && p.load_pct == null ? '' : ` · ${esc(p.speed_kmh)} km/sa`}`
        + (tr ? `<br><small>${p.load_pct == null ? '' : `doluluk %${esc(p.load_pct)} · `}${Number(p.delay_min) > 0.5 ? esc(p.delay_min) + ' dk gecikme' : 'zamanında'}${p.next_stop ? ' · sonraki durak ' + esc(p.next_stop) : ''}</small>` : '')
        + (p.kind === 'tuzlama' ? `<br><small>kalan tuz ${esc(p.salt_t)} t · bugün ${esc(p.km_today)} km</small>` : '')
    }
    case 'aircraft':
      return `<b style="color:${EXT_COLORS.aircraft}">✈ ${esc(p.callsign)}</b><br>${p.alt_m != null ? esc(p.alt_m) + ' m · ' : ''}${esc(p.speed_kmh)} km/sa · ${esc(p.country ?? [p.model, p.registration].filter(Boolean).join(' · '))}${p.approach ? '<br><small>' + esc(p.approach) + '</small>' : ''}<br><small>${p.country ? 'OpenSky' : 'adsb.lol'} (ADS-B)${p.id?.startsWith('mock') ? ' · temsili' : ''}</small>`
    case 'road-events':
      return `<b style="color:${ROAD_EVENT[p.kind]?.[1]}">${ROAD_EVENT[p.kind]?.[0]}</b>${p.road ? `<br>${esc(p.road)}` : ''}${p.text ? `<br><span>${esc(p.text)}</span>` : ''}<br><small>${esc(p.source)}</small>`
    case 'airports':
      return `<b style="color:${EXT_COLORS.airport}">${esc(p.name)}</b><br>${esc(p.code)}<br><small>FAA</small>`
    case 'fires':
      return `<b style="color:${EXT_COLORS.fire}">Aktif yangın noktası</b><br>${esc(p.acq)} · ${esc(p.frp_mw)} MW ışınım<br><small>NASA FIRMS VIIRS${String(p.id).startsWith('mf') ? ' · temsili' : ''}</small>`
    case 'eonet':
      return `<b style="color:${EXT_COLORS.eonet}">${esc(p.title)}</b><br>${esc(p.category)}<br><small>NASA EONET</small>`
    case 'traffic':
      return `<b>${esc(p.name)}</b><br>yük oranı ${esc(p.x)} · ${esc(p.speed_kmh)} km/sa<br><small>${p.measured ? 'kamera ölçümü' : String(p.source ?? '').startsWith('tomtom') ? 'TomTom canlı hız' : 'tahmini arka plan akışı'}${p.sensitive ? ' · ' + (p.sensitive === 'okul' ? 'okul bölgesi' : 'mahalle içi') : ''}</small>`
    case 'grid-cells':
      if (p.kind === 'mahalle')
        return `<b>${esc(p.neighborhood)} Mahallesi</b><br>${p.person_hidden ? '<small>iş sayıları temsili · muhtar rehberde</small>' : 'Muhtar ' + esc(p.muhtar ?? 'veri yok') + (p.officer_phone ? ' · ' + esc(p.officer_phone) : '')}<br><small>${p.metrics_mock ? 'TEMSİLİ · ' : ''}${esc(p.open)} açık iş${Number(p.overdue) ? ' · ' + esc(p.overdue) + ' SLA aşımı' : ''}${Number(p.pending_verify) ? ' · ' + esc(p.pending_verify) + ' teyit bekliyor' : ''}</small>`
      return `<b>Grid hücresi ${esc(p.id)}</b> · ${esc(p.neighborhood)}<br>${esc(p.officer)}<br><small>${p.hours_since == null ? 'son 7 günde devriye yok' : 'son devriye ' + esc(p.hours_since) + ' sa önce'} · ${esc(p.open)} açık iş${Number(p.overdue) ? ' · ' + esc(p.overdue) + ' SLA aşımı' : ''}</small>`
    case 'airsat':
      return `<b>Uydu NO₂ bölgesi</b><br>${p.value != null ? esc(p.value) + ' µmol/m²' : 'veri yok'}${p.ratio != null ? ' · normalin ×' + esc(p.ratio) : ''}<br><small>Sentinel-5P, ≈ 5 km</small>`
    case 'heat':
      return `<b>${esc(p.name ?? p.id)}</b><br>${p.mean_c == null ? 'veri yok' : `yaz ortalaması ${esc(p.mean_c)} °C · kent ortalamasından ${p.anomaly > 0 ? '+' : ''}${esc(p.anomaly)} °C`}<br><small>Landsat 8-9 termal bant</small>`
    case 'ntl-cells':
      return `<b style="color:${NTL_COLORS[p.status] ?? '#ccc'}">${esc(p.name ?? p.id)}</b><br>${esc(p.label)}${p.ratio != null ? ' · normalin %' + Math.round(p.ratio * 100) + "'i" : ''}<br><small>${p.radiance != null ? 'ışık ' + esc(Number(p.radiance).toFixed(1)) + ' nW' + (p.baseline != null ? ' (normal ' + esc(Number(p.baseline).toFixed(1)) + ')' : '') + ' · ' : ''}${p.night ? esc(p.night) + ' gecesi · ' : ''}NASA Black Marble</small>`
    case 'air-sensors':
      return `<b>Mikro hava sensörü ${esc(p.id)}</b> · ${esc(p.neighborhood)}<br>PM2.5 ${esc(p.pm25)} µg/m³ · ${esc(p.level_tr)}<br><small>PM10 ${esc(p.pm10)} · NO₂ ${esc(p.no2)} · 24 sa ort. ${esc(p.pm25_24h)} (temsili)</small>`
    case 'poles':
      return `<b>Akıllı direk ${esc(p.id)}</b><br>${esc(p.road_name)}<br><small>${p.status !== 'ok' ? 'ARIZALI' : p.dim_pct ? 'ışık %' + esc(p.dim_pct) : 'gündüz kapalı'} · ${[p.has_camera && 'kamera', p.has_air && 'hava', p.has_noise && 'gürültü', p.has_5g && '5G', p.has_ev && 'şarj', p.has_sos && 'acil buton'].filter(Boolean).join(', ')} (temsili)</small>`
    case 'grid-officers':
      if (p.unit === 'muhtar')
        return `<b style="color:#a78bfa">● ${esc(p.person_name)}</b><br><small>${esc(String(p.name).replace(/ Muhtarı .*$/, ''))} muhtarı${p.phone ? ' · ' + esc(p.phone) : ''}</small>`
      return `<b style="color:#a78bfa">● ${esc(p.name)}</b><br><small>${esc(p.id)} · ${esc(p.cells)} hücre · ${p.status === 'off_duty' ? 'mesai dışı' : p.current_cell ? esc(p.current_cell) + ' hücresinde devriyede' : 'görevde'} (temsili)</small>`
    case 'cameras':
      return `<b style="color:#338ced">◉ ${esc(p.name)}</b><br><small>Kavşak kamerası ${esc(p.id)} · temsili sayım</small>`
    case 'traffic-plan':
    case 'traffic-plan-corridor':
      return `<b>${p.role === 'corridor' ? 'Sıkışık koridor' : p.role === 'route' ? 'Önerilen alternatif' : 'Ek yük alan yol'}</b><br>${esc(p.name ?? '')}`
    case 'transit-lines':
      return `<b style="color:${esc(p.color)}">${esc(p.name)}</b><br>${esc(p.km)} km · ${esc(p.vehicles)} araç${p.avg_delay_min != null ? ' · ort. gecikme ' + esc(p.avg_delay_min) + ' dk' : ''}${p.is_mock ? ' <small>(temsili hat)</small>' : ''}`
    case 'transit-stops':
      return `<b>${esc(p.name || 'Durak')}</b><br><small>${esc(p.line_id)} hattı</small>`
    case 'works':
      return `<b>${esc(p.work)}</b><br>${esc(p.road_name)} · ${esc(p.owner_org)}<br><small>${esc({ urgent: 'Ani tamirat', planned: 'Planlı çalışma', permit: 'AYKOME kazı izni' }[p.kind as string])}${p.kind === 'planned' ? ' · %' + Math.round(p.progress * 100) : ''}</small>`
    case 'zoning':
      return `<b>${esc(p.title)}</b><br><small>kaçak yapı şüphesi · saha kontrolü bekliyor (temsili)</small>`
    case 'infra-points': case 'infra-lines':
      return `<b>${esc(INFRA_TR[p.kind] ?? p.kind)}</b>${p.name ? '<br>' + esc(p.name) : ''}<br><small>OpenStreetMap (gerçek)</small>`
    case 'quakes':
      return `<b>M${esc(p.magnitude)} · ${esc(p.location)}</b><br>${esc(p.source === 'afad' ? 'AFAD (gerçek)' : p.source === 'usgs' ? 'USGS (gerçek)' : 'temsili')}`
    default: {
      const v = typeof p.values === 'string' ? JSON.parse(p.values) : p.values ?? {}
      const st = typeof p.status === 'string' ? JSON.parse(p.status) : p.status
      const main = v.pm10 != null ? `PM10 ${Math.round(v.pm10)} µg/m³` : v.delay != null ? `Gecikme ${Math.round(v.delay)} sn` : v.flow != null ? `Debi ${Math.round(v.flow)} m³/sa` : v.level_pct != null ? `Doluluk %${Math.round(v.level_pct)}` : ''
      return `<b>${esc(p.name)}</b><br>${esc(main)} ${st ? `· ${esc(st.label)}` : ''}`
    }
  }
}
