// Google Photorealistic 3D Tiles: gerçek fotoğraftan 3B görünüm. Karolar kendi sunucumuzdan geçer (anahtar orada kalır, aylık
// sınır orada uygulanır) ve saklanmaz. Her açılış bir ücretli birimdir; oturum sayfa açık kaldıkça yeniden kullanılır.
import * as THREE from 'three'
import { TilesRenderer } from '3d-tiles-renderer'
import { GLTFExtensionsPlugin } from '3d-tiles-renderer/plugins'
import { DRACOLoader } from 'three/examples/jsm/loaders/DRACOLoader.js'
import type { Any } from '../api'

const PREFIX = '/api/v1/geo/photo'
// Long Island'da elipsoit ile deniz düzeyi arasındaki fark (GEOID18, yaklaşık): Google elipsoitten, harita deniz düzeyinden ölçer
const GEOID_M = -32

export class Photo {
  readonly tiles: TilesRenderer
  private scene = new THREE.Scene()
  private session: string | null = null
  private credits = new Map<string, number>()
  private last = ''

  constructor(center: [number, number], repaint: () => void, onCredit: (s: string) => void, onError: (status: number) => void) {
    const t = this.tiles = new TilesRenderer(`${location.origin}${PREFIX}/v1/3dtiles/root.json`)
    t.registerPlugin({
      // Karo adresleri "/v1/3dtiles/..." biçiminde gelir; oturum kodu ilk yanıttan sonra her isteğe eklenir
      preprocessURL: (u: string) => {
        const url = new URL(u, location.origin)
        if (!url.pathname.startsWith(PREFIX)) url.pathname = PREFIX + url.pathname
        const own = url.searchParams.get('session')
        if (own) this.session = own; else if (this.session) url.searchParams.set('session', this.session)
        return url.origin === location.origin ? url.toString() : `${location.origin}${url.pathname}${url.search}`
      },
    } as Any)
    const draco = new DRACOLoader().setDecoderPath('/draco/')
    t.registerPlugin(new GLTFExtensionsPlugin({ dracoLoader: draco, autoDispose: true } as Any))
    t.errorTarget = 20
    const lat = center[1] * Math.PI / 180, lon = center[0] * Math.PI / 180
    // Yer merkezli koordinatlardan haritanın yerel eksenlerine (x doğu, y kuzey, z yukarı)
    const frame = t.ellipsoid.getEastNorthUpFrame(lat, lon, GEOID_M, new THREE.Matrix4())
    t.group.matrixAutoUpdate = false
    t.group.matrix.copy(frame).invert()
    t.group.updateMatrixWorld(true)
    this.scene.add(t.group, new THREE.AmbientLight('#ffffff', 3.1))
    const e = t as Any
    e.addEventListener('needs-update', repaint)
    e.addEventListener('needs-render', repaint)
    e.addEventListener('load-model', (v: Any) => {
      // Fotoğrafın kendi ışığı var: yeniden ışıklandırılmaz
      v.scene.traverse((o: Any) => { if (o.isMesh && o.material?.map) o.material = new THREE.MeshBasicMaterial({ map: o.material.map }) })
      repaint()
    })
    e.addEventListener('tile-visibility-change', ({ tile, visible }: Any) => {
      for (const c of String(tile.engineData?.metadata?.asset?.copyright ?? '').split(';').map(x => x.trim()).filter(Boolean)) {
        const n = (this.credits.get(c) ?? 0) + (visible ? 1 : -1)
        if (n > 0) this.credits.set(c, n); else this.credits.delete(c)
      }
      const s = [...this.credits].sort((a, b) => b[1] - a[1]).map(x => x[0]).join('; ')
      if (s !== this.last) onCredit(this.last = s)
    })
    e.addEventListener('load-error', ({ error, url }: Any) => { if (/root\.json/.test(String(url))) onError(Number(/\b(4\d\d|5\d\d)\b/.exec(String(error?.message))?.[1] ?? 0)) })
  }

  render(renderer: THREE.WebGLRenderer, camera: THREE.PerspectiveCamera, size: [number, number]) {
    this.tiles.setCamera(camera)
    this.tiles.setResolution(camera, ...size)
    this.tiles.update()
    renderer.render(this.scene, camera)
  }

  dispose() { this.tiles.dispose() }
}
