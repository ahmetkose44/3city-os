// Gerçekçi 3B görünümü haritaya takar ve sökerken haritanın eski görünümünü aynen geri verir.
import type { Map as MlMap } from 'maplibre-gl'
import type { Any } from '../api'
import { city } from '../i18n'
import type { Picked, Scene3D } from './scene'

export type RealMode = 'off' | 'city' | 'photo'
export type RealIndex = { z: number; places: Record<string, { nb: string; center: [number, number]; bbox: [number, number, number, number]; tiles: [number, number][] }>; photo: { enabled: boolean; used: number; cap: number } }
type Cfg = { imagery?: string; lean?: [number, number]; credit?: string; view?: [number, number, number] }
export const realCfg = () => (city()?.ui as Any)?.real3d as Cfg | undefined

const DAY = { 'sky-color': '#8db7e6', 'horizon-color': '#dfe9f2', 'fog-color': '#cfdbe6', 'sky-horizon-blend': 0.7, 'horizon-fog-blend': 0.7, 'fog-ground-blend': 0.75, 'atmosphere-blend': 0.5 }
// Gündüz renkleri: [katman, özellik, değer]
const PAINT: [string, string, Any][] = [
  ['bg', 'background-color', '#8b9378'], ['buildings-3d', 'fill-extrusion-color', '#cfc9bc'], ['buildings-3d', 'fill-extrusion-opacity', 1],
  ['roads-minor', 'line-color', '#70726f'], ['roads-minor', 'line-width', ['interpolate', ['exponential', 2], ['zoom'], 13, 1, 16, 5, 19, 40]],
  ['roads-major', 'line-color', '#666866'], ['roads-major', 'line-width', ['interpolate', ['exponential', 2], ['zoom'], 11, 1.4, 16, 9, 19, 70]],
  ['water-fill', 'fill-color', '#4f7f9c'], ['water-line', 'line-color', '#4f7f9c'], ['nb-line', 'line-opacity', 0],
]

export class Real3D {
  mode: RealMode = 'off'
  private scene: Scene3D | null = null
  private saved: [string, string, Any][] = []
  private hidden = new Set<string>()      // bizim gizlediğimiz, normal haritada açık olan katmanlar
  private sky: Any
  private loaded: Promise<void> | null = null
  private pictured = false
  private photo: Scene3D['photo'] = null

  constructor(private m: MlMap, private index: RealIndex, private onCredit: (s: string) => void, private onError: (status: number) => void) {}

  get exaggeration() { return this.mode === 'off' ? 1.35 : 1 }

  async set(mode: RealMode) {
    const { m, index } = this, cfg = realCfg()
    if (mode === this.mode) return
    if (mode !== 'off' && !this.scene) {
      const { Scene3D } = await import('./scene')
      this.scene = new Scene3D(cfg?.view ? [cfg.view[0], cfg.view[1]] : Object.values(index.places)[0].center)
      this.scene.imagery = cfg?.imagery ?? null
      this.scene.lean = cfg?.lean ?? [0, 0]
      m.addLayer(this.scene, 'faults')      // canlı noktalar, araçlar ve adlar binaların üstünde kalır
    }
    if (mode === 'photo' && !this.photo) {
      const { Photo } = await import('./photo')
      this.photo = new Photo(cfg?.view ? [cfg.view[0], cfg.view[1]] : Object.values(index.places)[0].center, () => m.triggerRepaint(), this.onCredit, this.onError)
    }
    const was = this.mode
    this.mode = mode
    if (was === 'off') this.dress()
    this.scene!.on = mode === 'city'
    this.scene!.photo = mode === 'photo' ? this.photo : null
    if (mode === 'off') this.undress()
    if (mode === 'city') {
      this.loaded ??= Promise.all(Object.values(index.places).map(p => this.scene!.load(index.z, p.tiles))).then(() => { /* hepsi çizildi */ })
      this.loaded.catch(() => { this.loaded = null; this.onError(0) })
    }
    this.layers()
    if (m.getTerrain()) m.setTerrain({ source: 'dem', exaggeration: this.exaggeration })
    m.triggerRepaint()
  }

  private dress() {
    const { m } = this, cfg = realCfg()
    this.sky = m.getStyle().sky
    m.setSky(DAY as Any)
    if (cfg?.imagery && !m.getSource('aerial')) {
      m.addSource('aerial', { type: 'raster', tiles: [cfg.imagery.replaceAll('{size}', '512')], tileSize: 256, minzoom: 12, maxzoom: 19 })
      m.addLayer({ id: 'aerial', type: 'raster', source: 'aerial', paint: { 'raster-fade-duration': 200 } }, 'night')
      // Hava fotoğrafı geldiyse çizgi yollar gizlenir; gelmezse yollar kalır
      const seen = (e: Any) => { if (e.sourceId === 'aerial' && e.tile?.state === 'loaded') { this.pictured = true; m.off('sourcedata', seen); this.layers() } }
      m.on('sourcedata', seen)
    }
  }

  private undress() {
    const { m } = this
    for (const [id, k, v] of this.saved) m.setPaintProperty(id, k as Any, v)
    this.saved = []
    m.setSky(this.sky)
    m.setFilter('buildings-3d', null)
    this.hidden.forEach(id => m.setLayoutProperty(id, 'visibility', 'visible'))
    this.hidden.clear()
    if (m.getLayer('aerial')) m.setLayoutProperty('aerial', 'visibility', 'none')
  }

  /** fresh: katman paneli görünürlükleri az önce kendisi yazdı (gizli olan gerçekten kapalıdır) */
  layers(fresh = false) {
    const { m } = this
    if (this.mode === 'off') return
    const hide = (id: string) => {
      if (!m.getLayer(id)) return
      if (m.getLayoutProperty(id, 'visibility') !== 'none') this.hidden.add(id)
      else if (fresh && id !== 'hillshade') this.hidden.delete(id)
      m.setLayoutProperty(id, 'visibility', 'none')
    }
    for (const [id, k, v] of PAINT) {
      const now = m.getPaintProperty(id, k as Any)
      if (JSON.stringify(now) !== JSON.stringify(v)) {
        this.saved = this.saved.filter(s => s[0] !== id || s[1] !== k)
        this.saved.push([id, k, now])
        m.setPaintProperty(id, k as Any, v)
      }
    }
    hide('hillshade'); hide('night'); hide('nb-labels')
    if (m.getLayer('aerial')) m.setLayoutProperty('aerial', 'visibility', 'visible')
    if (this.pictured) ['roads-minor', 'roads-major', 'rail', 'water-fill', 'water-line'].forEach(hide)
    if (this.mode === 'photo') hide('buildings-3d')
    else {
      if (this.hidden.delete('buildings-3d')) m.setLayoutProperty('buildings-3d', 'visibility', 'visible')
      m.setFilter('buildings-3d', ['!', ['in', ['get', 'nb'], ['literal', Object.values(this.index.places).map(p => p.nb)]]])
    }
  }

  pick(p: { x: number; y: number }): Picked | null { return this.mode === 'city' ? this.scene?.pick(p) ?? null : null }
  stats() { return this.scene?.stats() }
}
