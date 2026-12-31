import { AdditiveBlending, CylinderGeometry, DoubleSide, Group, Mesh, ShaderMaterial, Vector2, type Vector3 } from 'three'
import { LEVELS, levelOf } from '../arena/levels'
import type { Rule } from '../arena/types'
import { DEFENSE, SHIELD_RADIUS, WARN, approach, around, deg, slabY } from './space'

const CENTER = -56 // 盾の中心の向き。攻撃が来る左手前を守る
const RANGE = 128
const MAX_STEP = 33

const vertexShader = `varying vec2 vUv; void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`
const fragmentShader = /* glsl */ `
uniform float uTime, uBuild, uHit, uAge, uBroken;
uniform vec2 uSize, uPoint;           // uPoint = 最後に当たった所
uniform vec3 uColor, uWarn;
varying vec2 vUv;

float hash(vec2 p) { return fract(sin(dot(p, vec2(41.3, 289.1))) * 43758.5453); }

// 六角形のマス目。x = 縁までの距離、yz = マスの番号
vec3 hexCell(vec2 p) {
  const vec2 s = vec2(1.0, 1.7320508);
  vec4 c = floor(vec4(p, p - vec2(0.5, 1.0)) / s.xyxy) + 0.5;
  vec4 h = vec4(p - c.xy * s, p - (c.zw + 0.5) * s);
  bool first = dot(h.xy, h.xy) < dot(h.zw, h.zw);
  vec2 q = abs(first ? h.xy : h.zw);
  return vec3(0.5 - max(dot(q, s * 0.5), q.x), first ? c.xy : c.zw + 0.5);
}

void main() {
  if (vUv.y > uBuild) discard;
  vec2 p = vUv * uSize;
  vec3 cell = hexCell(p * 2.7);
  if (hash(cell.yz) < uBroken * 1.15) discard;               // 壊れる時は、マスごとに欠けていく

  vec2 m = min(p, uSize - p);
  float border = 1.0 - smoothstep(0.025, 0.06, min(m.x, m.y));
  float line = 1.0 - smoothstep(0.02, 0.075, cell.x);
  float lit = step(0.80, hash(cell.yz + floor(uTime * 2.2)));
  float tip = exp(-(uBuild - vUv.y) * 26.0) * step(uBuild, 1.0);
  vec3 tone = mix(uColor, uWarn, uBroken);
  vec3 color = tone * (0.075 + line * 0.20 + lit * 0.09 + border * 1.5);
  float far = length(p - uPoint);
  float ripple = exp(-abs(far - uAge * 5.0) * 6.0) * exp(-uAge * 3.5);
  color += tone * (ripple * (0.6 + line * 3.0) + uHit * (0.10 + border * 1.6 + exp(-far * 3.2) * (0.8 + line * 2.4)));
  color += mix(tone, vec3(1.0), 0.5) * tip * 3.0;
  gl_FragColor = vec4(color, 1.0);
}`

interface Plate {
  mesh: Mesh; material: ShaderMaterial; angle: number; target: number; width: number; low: number; high: number
  build: number; building: boolean; hit: number; age: number; broken: number; leaving: boolean
}

/** WAF。ルール 1 つが板 1 枚で、守る機能の高さに立つ。 */
export class Shield {
  readonly group = new Group()
  private readonly plates = new Map<string, Plate>()

  /** 新しいルールの板を置く。組み立ては build が呼ばれてから始まる。戻り値は、増えたルールの番号。 */
  setRules(rules: Rule[]): string[] {
    const ids = new Set(rules.map((rule) => rule.id))
    for (const [id, plate] of this.plates) if (!ids.has(id)) plate.leaving = true
    const step = Math.min(MAX_STEP, RANGE / Math.max(1, rules.length))
    const added: string[] = []
    rules.forEach((rule, i) => {
      const target = deg(CENTER + (i - (rules.length - 1) / 2) * step)
      const width = deg(step * 0.78)
      const known = this.plates.get(rule.id)
      if (known && Math.abs(known.width - width) < 0.001) {
        known.target = target
        return
      }
      if (known) this.discard(rule.id, known)
      this.plates.set(rule.id, this.make(rule, known?.angle ?? target, target, width, known))
      if (!known) added.push(rule.id)
    })
    return added
  }

  private make(rule: Rule, angle: number, target: number, width: number, before?: Plate): Plate {
    const level = levelOf(rule.spec?.path_prefix ?? '/')
    const low = level < 0 ? slabY(LEVELS.length - 1) - 0.62 : slabY(level) - 0.5
    const high = level < 0 ? slabY(0) + 0.62 : slabY(level) + 0.5
    const geometry = new CylinderGeometry(SHIELD_RADIUS, SHIELD_RADIUS, high - low, 14, 1, true, -width / 2, width)
    const material = new ShaderMaterial({
      vertexShader, fragmentShader, transparent: true, blending: AdditiveBlending, depthWrite: false, side: DoubleSide,
      uniforms: {
        uTime: { value: 0 }, uBuild: { value: 0 }, uHit: { value: 0 }, uAge: { value: 99 }, uBroken: { value: 0 },
        uSize: { value: new Vector2(width * SHIELD_RADIUS, high - low) }, uPoint: { value: new Vector2() }, uColor: { value: DEFENSE }, uWarn: { value: WARN },
      },
    })
    const mesh = new Mesh(geometry, material)
    mesh.position.y = (low + high) / 2
    this.group.add(mesh)
    return { mesh, material, angle, target, width, low, high, build: before?.build ?? 0, building: before?.building ?? false, hit: 0, age: 99, broken: 0, leaving: false }
  }

  private discard(id: string, plate: Plate): void {
    this.group.remove(plate.mesh)
    plate.mesh.geometry.dispose()
    plate.material.dispose()
    if (this.plates.get(id) === plate) this.plates.delete(id)
  }

  build(id: string): void {
    const plate = this.plates.get(id)
    if (plate) plate.building = true
  }

  hit(id: string, at: Vector3): void {
    const plate = this.plates.get(id)
    if (!plate) return
    plate.hit = Math.min(1.3, plate.hit + 0.75)
    plate.age = 0
    const across = Math.atan2(at.x, at.z) - plate.angle + plate.width / 2
    ;(plate.material.uniforms.uPoint!.value as Vector2).set(across * SHIELD_RADIUS, at.y - plate.low)
  }

  /** 板の上の 1 点。level の高さが板に無ければ、板の中央にする。 */
  pointOn(id: string, level: number): Vector3 | null {
    const plate = this.plates.get(id)
    if (!plate) return null
    const y = level < 0 ? (plate.low + plate.high) / 2 : Math.min(plate.high - 0.15, Math.max(plate.low + 0.15, slabY(level)))
    return around(plate.angle + (Math.random() - 0.5) * plate.width * 0.7, SHIELD_RADIUS, y)
  }

  /** 番号の札を付ける位置。 */
  topOf(id: string): Vector3 | null {
    const plate = this.plates.get(id)
    return plate && plate.build > 0.6 && !plate.leaving ? around(plate.angle, SHIELD_RADIUS, plate.high + 0.22) : null
  }

  /** 板と板の隙間を抜ける向き。 */
  gapAngle(): number {
    for (let i = 0; i < 12; i++) {
      const angle = deg(CENTER) + (Math.random() - 0.5) * deg(RANGE)
      if (![...this.plates.values()].some((p) => p.build > 0.3 && Math.abs(p.angle - angle) < p.width / 2 + 0.03)) return angle
    }
    return deg(CENTER)
  }

  update(dt: number, time: number): void {
    for (const [id, plate] of this.plates) {
      plate.angle = approach(plate.angle, plate.target, 5, dt)
      plate.mesh.rotation.y = plate.angle
      plate.hit *= Math.exp(-dt * 7)
      plate.age += dt
      if (plate.building) plate.build = Math.min(1.05, plate.build + dt * 1.5)
      if (plate.leaving) plate.broken += dt * 1.3
      const { uTime, uBuild, uHit, uAge, uBroken } = plate.material.uniforms
      uTime!.value = time
      uBuild!.value = plate.build
      uHit!.value = plate.hit
      uAge!.value = plate.age
      uBroken!.value = plate.broken
      if (plate.broken >= 1) this.discard(id, plate)
    }
  }
}
