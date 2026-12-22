// Gerçekçi 3B görünümün yüzeyleri. Pencere ve kaplama deseni gölgelendiricide çizilir; doku dosyası gerekmez.
import * as THREE from 'three'

// Saydam sayılmaz ki binalardan önce çizilsin; yoksa derinlik denemesi olmadığından binaları da karartır
export const groundShadow = new THREE.ShadowMaterial({ color: '#0b1220', opacity: 0.5, depthTest: false, depthWrite: false, transparent: false, blending: THREE.CustomBlending, blendSrc: THREE.SrcAlphaFactor, blendDst: THREE.OneMinusSrcAlphaFactor })

/** Duvar: aWall = duvar boyunca m, yerden m, duvar uzunluğu, saçak yüksekliği; aKind = tohum, tür (0 ev, 1 büyük yapı, 2 düz) */
export function wallMaterial() {
  const m = new THREE.MeshLambertMaterial({ vertexColors: true, side: THREE.DoubleSide })
  m.onBeforeCompile = s => {
    s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nattribute vec4 aWall; attribute vec2 aKind; varying vec4 vWall; varying vec2 vKind;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvWall = aWall; vKind = aKind;')
    s.fragmentShader = s.fragmentShader.replace('#include <common>', `#include <common>
      varying vec4 vWall; varying vec2 vKind;
      float edge(float d, float w) { return 1.0 - smoothstep(-w, w, d); }
      float box(vec2 p, vec2 h) { vec2 w = max(fwidth(p), vec2(0.004)); vec2 d = abs(p) - h; return edge(d.x, w.x) * edge(d.y, w.y); }`)
      .replace('#include <color_fragment>', `#include <color_fragment>
      if (vKind.y < 1.5 && vWall.y > 0.0) {
        bool big = vKind.y > 0.5;
        float fl = big ? 3.7 : 2.75, unit = big ? 3.4 : 2.9;
        // kaplama: evlerde yatay ahşap çizgisi, büyük yapılarda kat silmesi
        float lines = big ? smoothstep(0.93, 0.97, fract(vWall.y / fl)) : fract(vWall.y / 0.2);
        diffuseColor.rgb *= 1.0 - 0.13 * lines * (1.0 - smoothstep(0.03, 0.12, fwidth(vWall.y)));
        diffuseColor.rgb *= 0.82 + 0.18 * smoothstep(0.0, 0.7, vWall.y);
        float n = floor((vWall.z - 0.6) / unit);
        if (n >= 1.0) {
          float w = vWall.z / n, k = floor((vWall.y - 0.25) / fl), col = floor(vWall.x / w);
          float x = mod(vWall.x, w) - w * 0.5, y = vWall.y - 0.25 - k * fl;
          float r = fract(sin(dot(vec3(col, k, vKind.x * 91.0), vec3(12.99, 78.23, 37.72))) * 43758.54);
          if (vWall.y > 0.25 && (k + 1.0) * fl < vWall.w + 0.75 && (big || r > 0.18)) {
            vec2 half_ = big ? vec2(w * 0.40, 1.05) : vec2(0.42 + 0.35 * step(0.7, r), 0.66), p = vec2(x, y - (big ? 1.75 : 1.5));
            float frame = big ? 0.0 : box(p, half_ + 0.11), glass = box(p, half_);
            float bar = big ? 1.0 - box(vec2(mod(p.x + 0.6, 1.2) - 0.6, 0.0), vec2(0.57, 1.0)) : max(box(vec2(p.x, 0.0), vec2(0.025, 1.0)), box(vec2(0.0, p.y), vec2(1.0, 0.03)));
            diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.82), frame * 0.9);
            vec3 pane = mix(vec3(0.035, 0.05, 0.065), vec3(0.22, 0.31, 0.4), smoothstep(-half_.y, half_.y, p.y) * (0.45 + 0.4 * r));
            diffuseColor.rgb = mix(diffuseColor.rgb, mix(pane, vec3(big ? 0.25 : 0.7), bar * 0.8), glass);
          }
        }
      }`)
  }
  return m
}

/** Çatı: fotoğraf gelene kadar şıngıl desenli renk, sonra gerçek hava fotoğrafı */
export function roofMaterial() {
  const m = new THREE.MeshLambertMaterial({ vertexColors: true, side: THREE.DoubleSide })
  m.onBeforeCompile = s => {
    s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vP;').replace('#include <begin_vertex>', '#include <begin_vertex>\nvP = position;')
    s.fragmentShader = s.fragmentShader.replace('#include <common>', `#include <common>
      varying vec3 vP;
      float h2(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }`)
      .replace('#include <map_fragment>', `
      #ifdef USE_MAP
        diffuseColor.rgb = texture2D(map, vMapUv).rgb * 0.72;
      #endif`)
      .replace('#include <color_fragment>', `
      #ifndef USE_MAP
        diffuseColor.rgb *= vColor.rgb;
        float f = 1.0 - smoothstep(0.1, 0.5, fwidth(vP.x) + fwidth(vP.y));
        diffuseColor.rgb *= 1.0 + f * (0.22 * h2(floor(vec2(vP.x + vP.y, vP.z * 3.0) * vec2(2.5, 1.8))) - 0.11);
      #endif`)
  }
  return m
}

export function treeMaterial() {
  const m = new THREE.MeshLambertMaterial({ vertexColors: true })
  m.onBeforeCompile = s => {
    s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vT; varying float vUp;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvT = (instanceMatrix * vec4(position, 1.0)).xyz; vUp = position.z;')
    s.fragmentShader = s.fragmentShader.replace('#include <common>', `#include <common>
      varying vec3 vT; varying float vUp;
      float h3(vec3 p) { return fract(sin(dot(p, vec3(12.9898, 78.233, 37.719))) * 43758.5453); }`)
      .replace('#include <color_fragment>', `#include <color_fragment>
      float near = 1.0 - smoothstep(0.08, 0.5, length(fwidth(vT)));
      diffuseColor.rgb *= (0.62 + 0.55 * smoothstep(0.2, 0.95, vUp)) * (1.0 + near * (0.55 * h3(floor(vT * 3.2)) - 0.28));`)
  }
  return m
}

/** Birim ağaç: yarıçap 1, yükseklik 1; örnek başına ölçeklenir */
export function treeGeometry(detail: number) {
  const out: number[] = [], col: number[] = [], nor: number[] = []
  const add = (g: THREE.BufferGeometry, c: [number, number, number]) => {
    const q = g.index ? g.toNonIndexed() : g, p = q.getAttribute('position'), n = q.getAttribute('normal')
    for (let i = 0; i < p.count; i++) {
      nor.push(n.getX(i), n.getY(i), n.getZ(i)); out.push(p.getX(i), p.getY(i), p.getZ(i)); col.push(...c) }
  }
  const blob = (r: number, x: number, y: number, z: number, h: number, d: number) => {
    const g = new THREE.IcosahedronGeometry(1, d), p = g.getAttribute('position')
    for (let i = 0; i < p.count; i++) {
      const a = p.getX(i), b = p.getY(i), c = p.getZ(i), k = 1 + 0.24 * Math.sin(a * 5.1 + z * 9 + x * 4) * Math.cos(b * 4.3 + c * 3.7 + y * 5)
      p.setXYZ(i, x + a * r * k, y + b * r * k, z + c * h * k)
    }
    add(g, [1, 1, 1])
  }
  if (detail) { blob(0.72, 0.05, 0, 0.67, 0.31, 1); blob(0.58, 0.44, 0.2, 0.44, 0.24, 1); blob(0.55, -0.4, 0.34, 0.5, 0.25, 1); blob(0.55, -0.12, -0.48, 0.4, 0.23, 1); blob(0.4, 0.3, -0.35, 0.62, 0.2, 1) }
  else blob(0.95, 0, 0, 0.57, 0.41, 1)
  const trunk = new THREE.CylinderGeometry(0.05, 0.075, 0.5, 5, 1, true)
  trunk.rotateX(Math.PI / 2); trunk.translate(0, 0, 0.18)
  add(trunk, [0.95, 0.62, 0.5])
  const g = new THREE.BufferGeometry()
  g.setAttribute('position', new THREE.Float32BufferAttribute(out, 3))
  g.setAttribute('color', new THREE.Float32BufferAttribute(col, 3))
  g.setAttribute('normal', new THREE.Float32BufferAttribute(nor, 3))
  return g
}
