import {
  AdditiveBlending, BufferAttribute, BufferGeometry, Color, DynamicDrawUsage, InstancedMesh, LineBasicMaterial, LineSegments,
  MeshBasicMaterial, Object3D, Points, ShaderMaterial, type Texture, Vector3,
} from 'three'
import { spread } from './space'

const dynamic = (array: Float32Array, size: number) => new BufferAttribute(array, size).setUsage(DynamicDrawUsage)
const additive = { transparent: true, blending: AdditiveBlending, depthWrite: false, toneMapped: false }
const tint = new Color()

/** 火花。飛ぶ向きに伸びた線で描く。 */
export class Sparks {
  readonly mesh: LineSegments
  private readonly count = 900
  private readonly at = new Float32Array(this.count * 3)
  private readonly speed = new Float32Array(this.count * 3)
  private readonly tone = new Float32Array(this.count * 3)
  private readonly life = new Float32Array(this.count)
  private readonly span = new Float32Array(this.count).fill(1)
  private readonly points = dynamic(new Float32Array(this.count * 6), 3)
  private readonly colors = dynamic(new Float32Array(this.count * 6), 3)
  private next = 0

  constructor() {
    const geometry = new BufferGeometry()
    geometry.setAttribute('position', this.points)
    geometry.setAttribute('color', this.colors)
    this.mesh = new LineSegments(geometry, new LineBasicMaterial({ vertexColors: true, ...additive }))
    this.mesh.frustumCulled = false
  }

  /** at から、向き push を中心に飛び散らせる。 */
  burst(at: Vector3, push: Vector3, color: Color, amount: number, power: number): void {
    for (let i = 0; i < amount; i++) {
      const k = this.next
      this.next = (this.next + 1) % this.count
      this.at.set([at.x, at.y, at.z], k * 3)
      const force = power * (0.35 + Math.random() * 0.9)
      this.speed.set([push.x * force + spread(power * 0.7), push.y * force + spread(power * 0.7) + 1.4, push.z * force + spread(power * 0.7)], k * 3)
      const bright = 1.2 + Math.random() * 2.6
      this.tone.set([color.r * bright, color.g * bright, color.b * bright], k * 3)
      this.life[k] = this.span[k] = 0.25 + Math.random() * 0.55
    }
  }

  update(dt: number): void {
    const drag = Math.exp(-dt * 2.2)
    for (let k = 0; k < this.count; k++) {
      const left = (this.life[k] = Math.max(0, this.life[k]! - dt))
      const fade = (left / this.span[k]!) ** 1.5
      for (let axis = 0; axis < 3; axis++) {
        const j = k * 3 + axis
        const v = (this.speed[j] = this.speed[j]! * drag - (axis === 1 ? 9 * dt : 0))
        let p = this.at[j]! + v * dt
        if (axis === 1 && p < 0.02) { p = 0.02; this.speed[j] = -v * 0.35 }
        this.at[j] = p
        this.points.array[k * 6 + axis] = p
        this.points.array[k * 6 + 3 + axis] = p - v * 0.045
        this.colors.array[k * 6 + axis] = this.tone[j]! * fade
        this.colors.array[k * 6 + 3 + axis] = 0
      }
    }
    this.points.needsUpdate = this.colors.needsUpdate = true
  }
}

/** 光の粒。着弾の閃光と、空気中のちりに使う。 */
export class Glows {
  readonly mesh: Points
  private readonly count = 420
  private readonly points = dynamic(new Float32Array(this.count * 3), 3)
  private readonly colors = dynamic(new Float32Array(this.count * 3), 3)
  private readonly sizes = dynamic(new Float32Array(this.count), 1)
  private readonly tone = new Float32Array(this.count * 3)
  private readonly size = new Float32Array(this.count)
  private readonly life = new Float32Array(this.count)
  private readonly span = new Float32Array(this.count).fill(1)
  private next = 0

  constructor(private readonly dust: number, texture: Texture) {
    const geometry = new BufferGeometry()
    geometry.setAttribute('position', this.points)
    geometry.setAttribute('tone', this.colors)
    geometry.setAttribute('size', this.sizes)
    this.mesh = new Points(geometry, new ShaderMaterial({
      ...additive,
      uniforms: { uMap: { value: texture }, uScale: { value: 1 } },
      vertexShader: /* glsl */ `
        attribute vec3 tone; attribute float size; uniform float uScale; varying vec3 vTone;
        void main() {
          vTone = tone;
          vec4 mv = modelViewMatrix * vec4(position, 1.0);
          gl_PointSize = min(size * uScale / -mv.z, 420.0);
          gl_Position = projectionMatrix * mv;
        }`,
      fragmentShader: `uniform sampler2D uMap; varying vec3 vTone; void main() { gl_FragColor = vec4(vTone * texture2D(uMap, gl_PointCoord).a, 1.0); }`,
    }))
    this.mesh.frustumCulled = false
    for (let k = 0; k < dust; k++) {
      this.points.setXYZ(k, spread(16), Math.random() * 10, spread(12))
      this.sizes.setX(k, 0.05 + Math.random() * 0.13)
    }
    this.next = dust
  }

  /** 画面の高さに合わせて、粒の大きさの基準を決める。 */
  resize(height: number): void {
    (this.mesh.material as ShaderMaterial).uniforms.uScale!.value = height * 1.45
  }

  flash(at: Vector3, color: Color, size: number, bright: number, seconds: number): void {
    const k = this.next
    this.next = this.next + 1 < this.count ? this.next + 1 : this.dust
    this.points.setXYZ(k, at.x, at.y, at.z)
    this.tone.set([color.r * bright, color.g * bright, color.b * bright], k * 3)
    this.size[k] = size
    this.life[k] = this.span[k] = seconds
  }

  /** left と right は、左右のちりの色。border は、その境目の位置。 */
  update(dt: number, time: number, left: Color, right: Color, border: number): void {
    for (let k = 0; k < this.dust; k++) {
      const y = this.points.getY(k) + dt * (0.12 + (k % 7) * 0.03)
      this.points.setY(k, y > 10 ? 0 : y)
      const blink = 0.3 + 0.3 * Math.sin(time * 0.9 + k * 1.7)
      const air = this.points.getX(k) < border ? left : right
      this.colors.setXYZ(k, air.r * blink, air.g * blink, air.b * blink)
    }
    for (let k = this.dust; k < this.count; k++) {
      const left = (this.life[k] = Math.max(0, this.life[k]! - dt)) / this.span[k]!
      this.sizes.setX(k, this.size[k]! * (1.25 - left * 0.5))
      const fade = left * left
      this.colors.setXYZ(k, this.tone[k * 3]! * fade, this.tone[k * 3 + 1]! * fade, this.tone[k * 3 + 2]! * fade)
    }
    this.points.needsUpdate = this.colors.needsUpdate = this.sizes.needsUpdate = true
  }
}

export interface Shot {
  from: Vector3; bend: Vector3; to: Vector3; color: Color; bright: number
  seconds: number; wait: number; size: number; rush: number
  fade?: boolean // 着く前に消える（弾かれた弾）
  land?: () => void
}

/** 弾。通信 1 件が 1 発で、曲線に沿って飛び、着いたら land を呼ぶ。 */
export class Shots {
  readonly mesh: InstancedMesh
  private readonly count = 260
  private readonly flying: (Shot & { t: number })[] = []
  private readonly dummy = new Object3D()
  private readonly ahead = new Vector3()

  constructor() {
    // 先が明るく、尾が消えていく細長いひし形
    const ring = [[0.055, 0], [0, 0.055], [-0.055, 0], [0, -0.055]] as const
    const position = [0, 0, 0.3, ...ring.flatMap(([x, y]) => [x, y, 0]), 0, 0, -3.4]
    const shade = [2.2, ...ring.map(() => 1), 0].flatMap((v) => [v, v, v])
    const index = ring.flatMap((_, i) => { const a = 1 + i, b = 1 + ((i + 1) % 4); return [0, a, b, 5, b, a] })
    const geometry = new BufferGeometry()
    geometry.setAttribute('position', new BufferAttribute(new Float32Array(position), 3))
    geometry.setAttribute('color', new BufferAttribute(new Float32Array(shade), 3))
    geometry.setIndex(index)
    this.mesh = new InstancedMesh(geometry, new MeshBasicMaterial({ vertexColors: true, ...additive }), this.count)
    this.mesh.instanceMatrix.setUsage(DynamicDrawUsage)
    this.mesh.frustumCulled = false
    this.mesh.count = 0
  }

  fire(shot: Shot): void {
    if (this.flying.length < this.count) this.flying.push({ ...shot, t: -shot.wait / shot.seconds })
  }

  get busy(): boolean { return this.flying.length > 0 }

  update(dt: number): void {
    let shown = 0
    for (let i = this.flying.length - 1; i >= 0; i--) {
      const shot = this.flying[i]!
      shot.t += dt / shot.seconds
      if (shot.t >= 1) {
        this.flying.splice(i, 1)
        shot.land?.()
        continue
      }
      if (shot.t < 0) continue
      const t = shot.t ** shot.rush
      this.place(shot, t, this.dummy.position)
      this.place(shot, Math.min(1, t + 0.02), this.ahead)
      this.dummy.lookAt(this.ahead)
      this.dummy.scale.set(shot.size, shot.size, shot.size * Math.min(1, 0.25 + shot.t * 2.2))
      this.dummy.updateMatrix()
      this.mesh.setMatrixAt(shown, this.dummy.matrix)
      this.mesh.setColorAt(shown, tint.copy(shot.color).multiplyScalar(shot.fade ? shot.bright * (1 - shot.t) ** 1.5 : shot.bright))
      shown++
    }
    this.mesh.count = shown
    this.mesh.instanceMatrix.needsUpdate = true
    if (this.mesh.instanceColor) this.mesh.instanceColor.needsUpdate = true
  }

  private place({ from, bend, to }: Shot, t: number, out: Vector3): void {
    const a = (1 - t) ** 2, b = 2 * (1 - t) * t, c = t * t
    out.set(from.x * a + bend.x * b + to.x * c, from.y * a + bend.y * b + to.y * c, from.z * a + bend.z * b + to.z * c)
  }
}
