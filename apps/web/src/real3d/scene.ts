// Gerçekçi 3B şehir: MapLibre içinde three.js ile çizilen özel katman. Karolar scripts/nassau/build_3d.py çıktısıdır:
// çatı biçimi, yükseklik ve ağaçlar USGS lazer ölçümünden; cephe rengi ve pencereler temsilidir.
import * as THREE from 'three'
import * as maplibregl from 'maplibre-gl'
import type { CustomLayerInterface, CustomRenderMethodInput, Map as MlMap } from 'maplibre-gl'
import type { Any } from '../api'
import { groundShadow, roofMaterial, treeGeometry, treeMaterial, wallMaterial } from './materials'
import type { Photo } from './photo'

export type Picked = { h: number; measured: boolean; roof: number; cls: number; lng: number; lat: number }
type Tile = { x: number; y: number; z: number; b: [number, number, number, number, number, number[][][]][]; t: number[]; g: number[] }
type Building = Omit<Picked, 'lng' | 'lat'> & { x: number; y: number }
type Chunk = {
  center: THREE.Vector3; solid: THREE.Mesh[]; near?: THREE.InstancedMesh; far?: THREE.InstancedMesh
  roof?: THREE.MeshLambertMaterial; bounds: [number, number, number, number]; asked?: boolean
}
const SPLIT = 8              // zoom 14 karosu 8 x 8 parçaya bölünür (≈ 230 m)
const NEAR = 380, TREES = 2600, PHOTO = 900   // metre: ayrıntılı ağaç, ağaç görünme, çatı fotoğrafı uzaklığı
const SUN = new THREE.Vector3(-0.32, -0.72, 0.72).normalize()   // öğle sonrası; hava fotoğrafındaki gölgelerle aynı yön
const EARTH = 20037508.342789244

const WALLS = ['#e9e5da', '#f3f1ea', '#d9d4c7', '#c9cdd0', '#b9c3c9', '#a9b4a6', '#d8c7a8', '#9b5b47', '#8c4f3f', '#c7b9a4', '#e6dfcf', '#8f9aa3']
const OFFICE = ['#c9c4ba', '#b7b1a6', '#a7664f', '#d6d2c8', '#9aa1a6', '#bfa78c']
const SCHOOL = 2, STAND = 10     // karo sınıf kodları: okul (tuğla), tribün (penceresiz)
const ROOFS = ['#6f6a65', '#5f6064', '#827a72', '#8c7a69', '#6b737b', '#8a847d', '#66594f', '#9c9084']
const FLAT_ROOFS = ['#b9b7b1', '#a3a29d', '#cfcdc6', '#8f8f8c']
const rand = (n: number) => { const x = Math.sin(n * 127.1 + 311.7) * 43758.5453; return x - Math.floor(x) }

export class Scene3D implements CustomLayerInterface {
  id = 'real3d'
  type = 'custom' as const
  renderingMode = '3d' as const
  on = false
  photo: Photo | null = null
  /** Çatı fotoğrafı adresi ({bbox-epsg-3857} ve {size} ile); boşsa çatılar temsili renkte */
  imagery: string | null = null
  /** Eğik çekim: fotoğrafta çatının yükseklik başına kayması (doğu, kuzey) */
  lean: [number, number] = [0, 0]
  private map!: MlMap
  private gl!: WebGL2RenderingContext
  private renderer!: THREE.WebGLRenderer
  private scene = new THREE.Scene()
  private city = new THREE.Group()
  private camera = new THREE.PerspectiveCamera()
  private sun = new THREE.DirectionalLight('#fff0d8', 3.9)
  private chunks: Chunk[] = []
  private buildings: Building[] = []
  private origin: maplibregl.MercatorCoordinate
  private s: number
  private m = new THREE.Matrix4()
  private shadowAt = new THREE.Vector3(1e9, 0, 0)
  private shadowR = 0
  private loading = 0
  private wall = wallMaterial()
  private leaf = treeMaterial()
  private trees = [treeGeometry(1), treeGeometry(0)]

  constructor(center: [number, number]) {
    this.origin = maplibregl.MercatorCoordinate.fromLngLat(center, 0)
    this.s = this.origin.meterInMercatorCoordinateUnits()
  }

  onAdd(map: MlMap, gl: WebGLRenderingContext | WebGL2RenderingContext) {
    this.map = map
    this.gl = gl as WebGL2RenderingContext
    this.renderer = new THREE.WebGLRenderer({ canvas: map.getCanvas(), context: this.gl, antialias: true })
    this.renderer.autoClear = false
    this.renderer.shadowMap.enabled = true
    this.renderer.shadowMap.type = THREE.PCFShadowMap
    this.renderer.shadowMap.autoUpdate = false
    const sun = this.sun
    sun.castShadow = true
    sun.shadow.mapSize.set(4096, 4096)
    sun.shadow.bias = -0.0004
    sun.shadow.normalBias = 0.25
    sun.shadow.intensity = 0.72
    this.scene.add(new THREE.HemisphereLight('#dfeaff', '#8d8a78', 2.2), sun, sun.target, this.city)
    this.scene.fog = new THREE.Fog('#c8d6e4', 1800, 9000)
  }

  onRemove() {
    this.photo?.dispose()
    this.city.traverse(o => { if (o instanceof THREE.Mesh) o.geometry.dispose() })
    this.renderer.dispose()
  }

  async load(z: number, tiles: [number, number][]) {
    // Önce haritanın ortasına yakın karolar
    const c = maplibregl.MercatorCoordinate.fromLngLat(this.map.getCenter())
    const d = ([x, y]: [number, number]) => Math.hypot((x + 0.5) / 2 ** z - c.x, (y + 0.5) / 2 ** z - c.y)
    for (const [x, y] of [...tiles].sort((a, b) => d(a) - d(b))) {
      const r = await fetch(`/api/v1/geo/3d/${z}/${x}/${y}`)
      if (!r.ok) throw new Error(`HTTP ${r.status}`)
      this.addTile(await r.json())
      this.shadowAt.x = 1e9
      this.map.triggerRepaint()
      await new Promise(f => setTimeout(f))    // harita donmasın
    }
  }

  private addTile(t: Tile) {
    const n = 2 ** t.z, { s, origin } = this
    const X = (q: number) => ((t.x + q / 65536) / n - origin.x) / s
    const Y = (q: number) => -((t.y + q / 65536) / n - origin.y) / s
    const cells = Array.from({ length: SPLIT * SPLIT }, () => ({ b: [] as Tile['b'], t: [] as number[] }))
    const cell = (x: number, y: number) => cells[Math.min(SPLIT - 1, Math.max(0, Math.floor(y / 65536 * SPLIT))) * SPLIT + Math.min(SPLIT - 1, Math.max(0, Math.floor(x / 65536 * SPLIT)))]
    for (const b of t.b) cell(b[5][0][0][0], b[5][0][0][1]).b.push(b)
    for (let i = 0; i < t.t.length; i += 5) cell(t.t[i], t.t[i + 1]).t.push(...t.t.slice(i, i + 5))
    cells.forEach((c, i) => {
      if (!c.b.length && !c.t.length) return
      const q = 65536 / SPLIT, x0 = (i % SPLIT) * q, y0 = Math.floor(i / SPLIT) * q
      const mx = (v: number) => ((t.x + v / 65536) / n * 2 - 1) * EARTH, my = (v: number) => (1 - (t.y + v / 65536) / n * 2) * EARTH
      const pad = q * 0.15     // sınırı aşan binaların çatısı da fotoğrafta kalsın
      const chunk: Chunk = { center: new THREE.Vector3(X(x0 + q / 2), Y(y0 + q / 2), (c.b[0]?.[1] ?? c.t[2]) / 100), solid: [], bounds: [mx(x0 - pad), my(y0 + q + pad), mx(x0 + q + pad), my(y0 - pad)] }
      if (c.b.length) this.addBuildings(chunk, c.b, X, Y, (x, y) => [(x - x0 + pad) / (q + 2 * pad), 1 - (y - y0 + pad) / (q + 2 * pad)])
      if (c.t.length) this.addTrees(chunk, c.t, X, Y)
      this.chunks.push(chunk)
    })
    // Gölgenin düştüğü zemin: haritanın arazisiyle aynı yükseklikler
    const g = new THREE.BufferGeometry(), pos: number[] = [], idx: number[] = []
    let e = 0
    t.g.forEach((v, i) => { e += v; pos.push(X((i % 65) * 1024), Y(Math.floor(i / 65) * 1024), e / 100 + 0.05) })
    for (let j = 0; j < 64; j++) for (let i = 0; i < 64; i++) { const a = j * 65 + i; idx.push(a, a + 65, a + 1, a + 1, a + 65, a + 66) }
    g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3))
    g.setIndex(idx)
    g.computeVertexNormals()
    const ground = new THREE.Mesh(g, groundShadow)
    ground.receiveShadow = true
    ground.renderOrder = -1
    this.city.add(ground)
  }

  private addBuildings(chunk: Chunk, list: Tile['b'], X: (q: number) => number, Y: (q: number) => number, uv: (x: number, y: number) => number[]) {
    const roof = { p: [] as number[], c: [] as number[], u: [] as number[], id: [] as number[] }
    const wall = { p: [] as number[], c: [] as number[], w: [] as number[], k: [] as number[], id: [] as number[] }
    const col = new THREE.Color(), perM = 1 / (X(1) - X(0))       // karo birimi / metre
    for (const [cls, ground, height, measured, kind, parts] of list) {
      const id = this.buildings.length, z0 = ground / 100, bottom = z0 - 3
      const first = parts[0][0], seed = rand(first[0] * 0.013 + first[1])
      let sx = 0, sy = 0, k = 0, size = 0
      for (const f of first ? parts[0] : []) for (let i = 0; i < f.length; i += 3) { sx += X(f[i]); sy += Y(f[i + 1]); k++; size = Math.max(size, Math.hypot(X(f[i]) - X(first[0]), Y(f[i + 1]) - Y(first[1]))) }
      this.buildings.push({ h: height / 100, measured: !!measured, roof: kind, cls, x: sx / k, y: sy / k })
      const office = [2, 4, 5, 6, 9].includes(cls) || size > 38
      const pick = (a: string[]) => a[Math.floor(seed * a.length)]
      const wc = col.set(cls === STAND ? '#8f979e' : cls === SCHOOL ? '#a3705a' : pick(office ? OFFICE : WALLS)).toArray() as number[]
      const rc = col.set(kind || !office ? pick(ROOFS) : pick(FLAT_ROOFS)).toArray() as number[]
      const quad = (a: number[], b: number[], za: number, zb: number, color: number[], attr: (v: number[], top: boolean) => number[]) => {
        const v = [[a[0], a[1], bottom], [b[0], b[1], bottom], [b[0], b[1], zb], [a[0], a[1], za]]
        for (const i of [0, 1, 2, 0, 2, 3]) { wall.p.push(...v[i]); wall.c.push(...color); wall.w.push(...attr(v[i], i > 1)); wall.k.push(seed, cls === STAND ? 2 : office ? 1 : 0); wall.id.push(id) }
      }
      for (const part of parts) {
        // Dış kenarlar: yalnız bir yüzeye ait olanlar. Duvar bunlardan iner, saçak bunlardan dışa taşar.
        const edges = new Map<string, number[] | null>(), key = (x: number, y: number) => `${x},${y}`
        for (const f of part) for (let i = 0; i < f.length; i += 3) {
          const j = (i + 3) % f.length, a = key(f[i], f[i + 1]), b = key(f[j], f[j + 1])
          if (a === b) continue
          if (edges.has(`${b}|${a}`)) edges.set(`${b}|${a}`, null); else edges.set(`${a}|${b}`, [f[i], f[i + 1], f[i + 2], f[j], f[j + 1], f[j + 2]])
        }
        const push = new Map<string, number[][]>()
        const outer = [...edges.values()].filter(e => e) as number[][]
        for (const [ax, ay, az, bx, by, bz] of outer) {
          const a = [X(ax), Y(ay)], b = [X(bx), Y(by)], len = Math.hypot(b[0] - a[0], b[1] - a[1])
          if (len < 0.05) continue
          const n = [(b[1] - a[1]) / len, -(b[0] - a[0]) / len], eave = Math.min(az, bz) / 100 - z0
          for (const q of [key(ax, ay), key(bx, by)]) { const l = push.get(q) ?? []; if (!l.some(o => o[0] * n[0] + o[1] * n[1] > 0.95)) l.push(n); push.set(q, l) }
          quad(a, b, az / 100, bz / 100, wc, v => [v[0] === a[0] && v[1] === a[1] ? 0 : len, v[2] - z0, len, eave])
        }
        const over = kind && !office ? 0.35 : 0
        for (const f of part) {
          const v: THREE.Vector3[] = []
          for (let i = 0; i < f.length; i += 3) v.push(new THREE.Vector3(X(f[i]), Y(f[i + 1]), f[i + 2] / 100))
          const nor = new THREE.Vector3()
          for (let i = 0; i < v.length; i++) { const a = v[i], b = v[(i + 1) % v.length]; nor.x += (a.y - b.y) * (a.z + b.z); nor.y += (a.z - b.z) * (a.x + b.x); nor.z += (a.x - b.x) * (a.y + b.y) }
          nor.normalize()
          if (over && nor.z > 0.3) v.forEach((p, i) => {
            const out = push.get(key(f[i * 3], f[i * 3 + 1]))
            if (!out || out.length > 2) return
            const dx = over * out.reduce((s, o) => s + o[0], 0), dy = over * out.reduce((s, o) => s + o[1], 0)
            p.x += dx; p.y += dy; p.z -= (nor.x * dx + nor.y * dy) / nor.z
          })
          const tri = v.length === 3 ? [[0, 1, 2]] : THREE.ShapeUtils.triangulateShape(v.map(p => new THREE.Vector2(p.x, p.y)), [])
          // Üçgenleyici yönü ters verebilir: yüzey yukarı baksın (ışık ve gölge için)
          for (const q of tri) if ((v[q[1]].x - v[q[0]].x) * (v[q[2]].y - v[q[0]].y) - (v[q[1]].y - v[q[0]].y) * (v[q[2]].x - v[q[0]].x) < 0) q.reverse()
          for (const q of tri) for (const i of q) { roof.p.push(v[i].x, v[i].y, v[i].z); roof.c.push(...rc); roof.u.push(...uv(f[i * 3] + this.lean[0] * (v[i].z - z0) * perM, f[i * 3 + 1] - this.lean[1] * (v[i].z - z0) * perM)); roof.id.push(id) }
          // Saçak alnı
          if (over) for (let i = 0; i < v.length; i++) {
            const j = (i + 1) % v.length, a = key(f[i * 3], f[i * 3 + 1]), b = key(f[j * 3], f[j * 3 + 1])
            if (!edges.get(`${a}|${b}`)) continue
            const A = v[i], B = v[j], t = 0.2
            const w = [[A.x, A.y, A.z - t], [B.x, B.y, B.z - t], [B.x, B.y, B.z], [A.x, A.y, A.z]]
            for (const h of [0, 1, 2, 0, 2, 3]) { wall.p.push(...w[h]); wall.c.push(0.86, 0.86, 0.84); wall.w.push(0, 0, 0, 0); wall.k.push(seed, 2); wall.id.push(id) }
          }
        }
      }
    }
    const make = (p: number[], c: number[], id: number[], m: THREE.Material) => {
      const g = new THREE.BufferGeometry()
      g.setAttribute('position', new THREE.Float32BufferAttribute(p, 3))
      g.setAttribute('color', new THREE.Float32BufferAttribute(c, 3))
      g.computeVertexNormals()
      const mesh = new THREE.Mesh(g, m)
      mesh.castShadow = mesh.receiveShadow = true
      mesh.userData.id = id
      this.city.add(mesh)
      chunk.solid.push(mesh)
      return g
    }
    chunk.roof = roofMaterial()
    make(roof.p, roof.c, roof.id, chunk.roof).setAttribute('uv', new THREE.Float32BufferAttribute(roof.u, 2))
    const g = make(wall.p, wall.c, wall.id, this.wall)
    g.setAttribute('aWall', new THREE.Float32BufferAttribute(wall.w, 4))
    g.setAttribute('aKind', new THREE.Float32BufferAttribute(wall.k, 2))
  }

  private addTrees(chunk: Chunk, t: number[], X: (q: number) => number, Y: (q: number) => number) {
    const n = t.length / 5, m = new THREE.Matrix4(), q = new THREE.Quaternion(), up = new THREE.Vector3(0, 0, 1), c = new THREE.Color()
    const pair = this.trees.map(g => new THREE.InstancedMesh(g, this.leaf, n))
    for (let i = 0; i < n; i++) {
      const [x, y, z, h, r] = t.slice(i * 5, i * 5 + 5), k = rand(x + y * 0.37)
      m.compose(new THREE.Vector3(X(x), Y(y), z / 100), q.setFromAxisAngle(up, k * 6.28), new THREE.Vector3(r / 100, r / 100 * (0.85 + k * 0.3), h / 100))
      c.setHSL(0.22 + k * 0.08, 0.3 + rand(x) * 0.14, 0.17 + rand(y) * 0.09)
      for (const mesh of pair) { mesh.setMatrixAt(i, m); mesh.setColorAt(i, c) }
    }
    for (const mesh of pair) { mesh.castShadow = mesh.receiveShadow = true; mesh.visible = false; mesh.computeBoundingSphere(); this.city.add(mesh) }
    ;[chunk.near, chunk.far] = pair
  }

  private roofPhoto(c: Chunk) {
    c.asked = true
    this.loading++
    const url = this.imagery!.replace('{bbox-epsg-3857}', c.bounds.join(',')).replaceAll('{size}', '1024')
    new THREE.TextureLoader().setCrossOrigin('anonymous').load(url, t => {
      this.loading--
      t.colorSpace = THREE.SRGBColorSpace
      t.anisotropy = 4
      c.roof!.map = t
      groundShadow.opacity = 0.32      // fotoğrafın kendi gölgeleri de var
      c.roof!.needsUpdate = true
      this.map.triggerRepaint()
    }, undefined, () => { this.loading-- })       // fotoğraf gelmezse temsili renk kalır
  }

  /** Haritanın matrisinden gerçek konumlu bir kamera kurar: ışık, sis ve karo seçimi doğru çalışsın. */
  private place(input: CustomRenderMethodInput) {
    const { camera, m, s, origin } = this
    m.fromArray(input.defaultProjectionData.mainMatrix as number[])
      .multiply(new THREE.Matrix4().makeTranslation(origin.x, origin.y, 0)).scale(new THREE.Vector3(s, -s, s))
    const eye = new THREE.Vector4(0, 0, 1, 0).applyMatrix4(m.clone().invert())
    const rot = new THREE.Matrix4().makeRotationZ(-this.map.getBearing() * Math.PI / 180).multiply(new THREE.Matrix4().makeRotationX(this.map.getPitch() * Math.PI / 180))
    camera.matrixAutoUpdate = false
    camera.matrix.makeTranslation(eye.x / eye.w, eye.y / eye.w, eye.z / eye.w).multiply(rot)
    camera.matrixWorld.copy(camera.matrix)
    camera.matrixWorldInverse.copy(camera.matrix).invert()
    camera.matrixWorldAutoUpdate = false
    camera.projectionMatrix.copy(m).multiply(camera.matrix)
    camera.projectionMatrix.multiplyScalar(-1 / camera.projectionMatrix.elements[11])
    camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert()
    camera.position.setFromMatrixPosition(camera.matrix)
  }

  render(gl: WebGLRenderingContext | WebGL2RenderingContext, input: CustomRenderMethodInput) {
    if (!this.on && !this.photo) return
    this.place(input)
    const { renderer, camera, sun } = this, cv = this.map.getCanvas()
    renderer.resetState()
    renderer.setViewport(0, 0, cv.width, cv.height)
    if (this.photo) {
      gl.clear(gl.DEPTH_BUFFER_BIT)       // fotoğraf yüzeyi arazinin yerine geçer
      this.photo.render(renderer, camera, [cv.width, cv.height])
      renderer.resetState()
      return
    }
    // Bakılan noktanın çevresinde ayrıntı ve gölge
    const look = this.toLocal(this.map.getCenter()), at = new THREE.Vector3(look.x, look.y, 0)
    for (const c of this.chunks) {
      const d = Math.hypot(c.center.x - camera.position.x, c.center.y - camera.position.y, c.center.z - camera.position.z)
      if (c.near) { c.near.visible = d < NEAR; c.far!.visible = d >= NEAR && d < TREES }
      if (this.imagery && c.roof && !c.asked && d < PHOTO && this.loading < 4) this.roofPhoto(c)
    }
    const r = Math.min(900, Math.max(160, camera.position.distanceTo(at) * 0.9))
    if (at.distanceTo(this.shadowAt) > this.shadowR * 0.18 || Math.abs(r - this.shadowR) > this.shadowR * 0.25) {
      const e = this.map.queryTerrainElevation(this.map.getCenter()) ?? 60
      sun.target.position.set(at.x, at.y, e)
      sun.position.copy(sun.target.position).addScaledVector(SUN, 1200)
      sun.target.updateMatrixWorld()
      const cam = sun.shadow.camera
      cam.left = cam.bottom = -r; cam.right = cam.top = r; cam.near = 100; cam.far = 2400
      cam.updateProjectionMatrix()
      renderer.shadowMap.needsUpdate = true
      this.shadowAt.copy(at)
      this.shadowR = r
    }
    renderer.render(this.scene, camera)
    renderer.resetState()
  }

  private toLocal(l: maplibregl.LngLat) {
    const c = maplibregl.MercatorCoordinate.fromLngLat(l)
    return { x: (c.x - this.origin.x) / this.s, y: -(c.y - this.origin.y) / this.s }
  }

  /** Ekran noktasındaki bina */
  pick(p: { x: number; y: number }): Picked | null {
    if (!this.on || this.photo) return null
    const el = this.map.getContainer(), nx = p.x / el.clientWidth * 2 - 1, ny = 1 - p.y / el.clientHeight * 2
    const inv = this.m.clone().invert(), eye = this.camera.position.clone()
    const dir = new THREE.Vector3(nx, ny, 0.9).applyMatrix4(inv).sub(eye).normalize()
    if (dir.dot(new THREE.Vector3(0, 0, -1).transformDirection(this.camera.matrixWorld)) < 0) dir.negate()
    const hit = new THREE.Raycaster(eye, dir, 0, 3000).intersectObjects(this.chunks.flatMap(c => c.solid), false)[0]
    if (!hit) return null
    const b = this.buildings[(hit.object.userData.id as number[])[hit.face!.a]]
    const l = new maplibregl.MercatorCoordinate(this.origin.x + b.x * this.s, this.origin.y - b.y * this.s).toLngLat()
    return { h: b.h, measured: b.measured, roof: b.roof, cls: b.cls, lng: l.lng, lat: l.lat }
  }

  /** Deneme ve hız ölçümü için */
  stats(): Any { return { ...this.renderer.info.render, chunks: this.chunks.length, buildings: this.buildings.length } }
}
