import { AdditiveBlending, BoxGeometry, CylinderGeometry, DoubleSide, Group, Mesh, ShaderMaterial, type Vector3 } from 'three'
import { LEVELS } from '../arena/levels'
import { ATTACK, DEFENSE, SLAB, WARN, slabY, spread } from './space'

const vertexShader = /* glsl */ `
varying vec2 vUv;
varying vec3 vNormal2, vView;
varying float vTop;
void main() {
  vUv = uv;
  vTop = step(0.5, abs(normal.y));
  vec4 mv = modelViewMatrix * vec4(position, 1.0);
  vNormal2 = normalize(normalMatrix * normal);
  vView = normalize(-mv.xyz);
  gl_Position = projectionMatrix * mv;
}`

const fragmentShader = /* glsl */ `
uniform float uTime, uHeat, uPulse, uSeed;
varying vec2 vUv;
varying vec3 vNormal2, vView;
varying float vTop;

float hash(vec2 p) { return fract(sin(dot(p + uSeed, vec2(41.3, 289.1))) * 43758.5453); }

void main() {
  vec2 size = mix(vec2(${SLAB.width}, ${SLAB.height}), vec2(${SLAB.width}), vTop);
  vec2 m = min(vUv, 1.0 - vUv) * size;
  float edge = min(m.x, m.y);
  float rim = 1.0 - smoothstep(0.014, 0.034, edge);

  // 青を消してから朱を強める。混ぜると桃色に濁る
  float hot = clamp(uHeat * 1.25, 0.0, 1.0), lit = smoothstep(0.0, 0.3, hot);
  vec3 tone = vec3(0.30, 0.62, 1.0) * (1.0 - lit) + vec3(1.35, 0.20, 0.022) * (0.4 + 0.6 * hot) * lit;
  float fresnel = pow(1.0 - clamp(dot(vNormal2, vView), 0.0, 1.0), 2.5);
  vec3 color = vec3(0.004, 0.006, 0.011) + tone * (fresnel * 0.10 + uHeat * 0.05);

  // 側面: サーバーの表示灯
  vec2 grid = vUv * vec2(18.0, 4.0);
  vec2 cell = floor(grid), f = fract(grid);
  float lamp = step(0.14, f.x) * step(f.x, 0.8) * step(0.34, f.y) * step(f.y, 0.62) * step(0.10, edge);
  float speed = 1.5 + hash(cell) * 3.5 + uHeat * 9.0;
  float on = step(0.42, hash(cell + floor(uTime * speed)));
  color += tone * lamp * mix(0.05, 0.75 + uPulse * 1.6 + uHeat * 0.8, on) * (1.0 - vTop);

  // 上面: 四角い線が中心へ重なる
  float square = abs(fract(edge * 2.6) - 0.5);
  color += tone * smoothstep(0.44, 0.5, square) * (0.10 + uHeat * 0.25) * vTop;

  color += tone * rim * (1.15 + uPulse * 0.5 + uHeat * 2.6);
  gl_FragColor = vec4(color, 1.0);
}`

interface Slab { mesh: Mesh; material: ShaderMaterial; heat: number; pulse: number; x: number; vx: number; tilt: number; vt: number }

/** 標的サーバー。4 つの機能を 1 段ずつ積んだ塔で、攻撃が当たった段が熱を持って弾かれる。 */
export class Tower {
  readonly group = new Group()
  heat = 0 // 塔全体の熱（0〜1）
  private readonly slabs: Slab[]
  private readonly beam: ShaderMaterial

  constructor() {
    const box = new BoxGeometry(SLAB.width, SLAB.height, SLAB.width)
    this.slabs = LEVELS.map((_, level) => {
      const material = new ShaderMaterial({
        vertexShader, fragmentShader,
        uniforms: { uTime: { value: 0 }, uHeat: { value: 0 }, uPulse: { value: 0 }, uSeed: { value: level * 7.7 } },
      })
      const mesh = new Mesh(box, material)
      mesh.position.y = slabY(level)
      mesh.rotation.y = level * 0.5
      this.group.add(mesh)
      return { mesh, material, heat: 0, pulse: 0, x: 0, vx: 0, tilt: 0, vt: 0 }
    })
    this.beam = new ShaderMaterial({
      transparent: true, blending: AdditiveBlending, depthWrite: false, side: DoubleSide,
      uniforms: { uHeat: { value: 0 }, uTime: { value: 0 }, uCool: { value: DEFENSE }, uHot: { value: ATTACK.clone().lerp(WARN, 0.12) } },
      vertexShader: 'varying vec2 vUv; varying float vFace; void main() { vUv = uv; vFace = abs(normalize(normalMatrix * normal).z); gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
      fragmentShader: /* glsl */ `
        uniform float uHeat, uTime; uniform vec3 uCool, uHot; varying vec2 vUv; varying float vFace;
        void main() {
          float flow = 0.75 + 0.25 * sin(vUv.y * 60.0 - uTime * 5.0);
          vec3 tone = uCool * (1.0 - smoothstep(0.0, 0.25, uHeat)) + uHot * uHeat;
          gl_FragColor = vec4(tone * flow * pow(min(vFace, 1.0), 5.0) * (0.5 + uHeat * 0.9) * pow(clamp(1.0 - vUv.y, 0.0, 1.0), 2.4), 1.0);
        }`,
    })
    const beam = new Mesh(new CylinderGeometry(0.34, 0.34, 26, 20, 1, true), this.beam)
    beam.position.y = 13
    this.group.add(beam)
  }

  /** 攻撃が当たった。from は飛んできた向き。 */
  hit(level: number, from: Vector3): void {
    const slab = this.slabs[level]!
    slab.heat = Math.min(1.4, slab.heat + 0.42)
    slab.vx += from.x > 0 ? -2.6 : 2.6
    slab.vt += spread(2.4)
  }

  /** 正常な通信に応答した。 */
  serve(level: number): void {
    this.slabs[level]!.pulse = Math.min(1, this.slabs[level]!.pulse + 0.45)
  }

  /** floors は、このラウンドで突破された度合い（段ごとに 0〜1）。熱が下がりきらない下限になる。 */
  update(dt: number, time: number, floors: number[]): void {
    let total = 0
    this.slabs.forEach((slab, level) => {
      const floor = (floors[level] ?? 0) * 0.75
      slab.heat = floor + (slab.heat - floor) * Math.exp(-dt * 1.5)
      slab.pulse *= Math.exp(-dt * 5)
      // ばねで元の位置へ戻る
      slab.vx += (-120 * slab.x - 9 * slab.vx) * dt
      slab.x += slab.vx * dt
      slab.vt += (-60 * slab.tilt - 6 * slab.vt) * dt
      slab.tilt += slab.vt * dt
      slab.mesh.position.x = slab.x
      slab.mesh.rotation.z = slab.tilt * 0.06
      slab.mesh.rotation.y += dt * (level % 2 ? -0.16 : 0.16) * (1 + slab.heat * 2)
      slab.material.uniforms.uTime!.value = time
      slab.material.uniforms.uHeat!.value = slab.heat
      slab.material.uniforms.uPulse!.value = slab.pulse
      total += slab.heat / this.slabs.length
    })
    this.heat = Math.min(1, total)
    this.beam.uniforms.uHeat!.value = this.heat
    this.beam.uniforms.uTime!.value = time
  }
}
