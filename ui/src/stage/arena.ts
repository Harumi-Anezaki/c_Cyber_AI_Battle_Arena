import {
  AdditiveBlending, Color, CylinderGeometry, DoubleSide, Mesh, PerspectiveCamera, Scene, ShaderMaterial, Sprite, SpriteMaterial, Vector3,
  WebGLRenderer,
} from 'three'
import { LEVELS, levelOf } from '../arena/levels'
import type { Rule, Traffic } from '../arena/types'
import { Emblems } from './emblems'
import { Floor } from './floor'
import { Glows, Shots, Sparks } from './particles'
import { Post } from './post'
import { Shield } from './shield'
import { ATTACK, BENIGN, DEFENSE, SLAB, WARN, approach, around, deg, glowTexture, slabY, spread } from './space'
import { Tower } from './tower'
import { Wall } from './wall'

export type Mode = 'title' | 'match' | 'result'
export interface StageView {
  mode: Mode
  scan: 'attack' | 'defense' | null // どちらの AI が考えているか
  active: boolean // 通信が流れているか
  rules: Rule[]
  balance: number // -1 = 攻が圧倒、1 = 防が圧倒
  overblocked: boolean
  breaches: number[] // 段ごとに、このラウンドで突破された件数
  winner: number // 結果発表で大きく出す側（-1 = 攻、1 = 防、0 = なし）
}

// side は、塔を画面の右へ寄せる量
const CAMERA: Record<Mode, { radius: number; y: number; look: number; side: number; sway: number }> = {
  title: { radius: 18.5, y: 2.9, look: 1.45, side: 0, sway: 0.1 },
  match: { radius: 15.6, y: 5.6, look: 2.15, side: 0, sway: 0.13 },
  result: { radius: 15.5, y: 2.8, look: 3.6, side: -4.2, sway: 0.1 },
}
// AI が考えている間は、近くから塔の周りを大きく回り込む
const WATCH: (typeof CAMERA)['match'] = { radius: 14.6, y: 4.3, look: 2.75, side: 0, sway: 0.62 }
const SOURCE = new Vector3(-24, 3, -3)

/** 3D の戦場。React からは update と fire だけを呼ぶ。 */
export class ArenaStage {
  private readonly renderer: WebGLRenderer
  private readonly post = new Post()
  private readonly scene = new Scene()
  private readonly camera = new PerspectiveCamera(36, 1, 0.1, 120)
  private readonly floor = new Floor()
  private readonly tower = new Tower()
  private readonly shield = new Shield()
  private readonly wall = new Wall()
  private readonly emblems = new Emblems()
  private readonly sparks = new Sparks()
  private readonly shots = new Shots()
  private readonly glows: Glows
  private readonly scanner: Mesh<CylinderGeometry, ShaderMaterial>
  private readonly haze: { attack: Sprite; defense: Sprite }
  private readonly look = new Vector3(0, 2, 0)
  private view: StageView = { mode: 'title', scan: null, active: false, rules: [], balance: 0, overblocked: false, breaches: [], winner: 0 }
  private balance = 0
  private alarm = 0
  private shock = 0
  private orbit = { radius: 26, y: 6, look: 2.4, side: 0, sway: 0.1 }
  private last = 0
  private time = 0
  private ratio = Math.min(devicePixelRatio, 1.5)
  private slow = 0
  private frame = 0
  private readonly observer: ResizeObserver

  constructor(private readonly canvas: HTMLCanvasElement, private readonly labels: HTMLElement, private readonly calm: boolean) {
    this.renderer = new WebGLRenderer({ canvas, antialias: false })
    this.scene.background = new Color('#020306')
    const glow = glowTexture()
    this.glows = new Glows(calm ? 60 : 150, glow)

    const haze = (color: Color, x: number) => {
      const sprite = new Sprite(new SpriteMaterial({ map: glow, color, transparent: true, blending: AdditiveBlending, depthWrite: false }))
      sprite.position.set(x, 5, -13)
      sprite.scale.set(34, 26, 1)
      return sprite
    }
    this.haze = { attack: haze(ATTACK, -17), defense: haze(DEFENSE, 17) }
    this.scanner = new Mesh(new CylinderGeometry(2.6, 2.6, 0.7, 48, 1, true), new ShaderMaterial({
      transparent: true, blending: AdditiveBlending, depthWrite: false, side: DoubleSide,
      uniforms: { uColor: { value: new Color() }, uAlpha: { value: 0 }, uTime: { value: 0 } },
      vertexShader: 'varying vec2 vUv; void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
      fragmentShader: /* glsl */ `
        uniform vec3 uColor; uniform float uAlpha, uTime; varying vec2 vUv;
        void main() {
          float line = exp(-abs(vUv.y - 0.5) * 40.0) * 2.4 + exp(-abs(vUv.y - 0.5) * 7.0) * 0.35;
          float tick = step(0.5, fract(vUv.x * 48.0 + uTime * 0.6)) * step(abs(vUv.y - 0.5), 0.16) * 0.7;
          gl_FragColor = vec4(uColor * (line + tick) * uAlpha, 1.0);
        }`,
    }))

    this.scene.add(this.floor.mesh, this.wall.mesh, this.emblems.group, this.haze.attack, this.haze.defense, this.tower.group, this.scanner,
      this.shield.group, this.shots.mesh, this.sparks.mesh, this.glows.mesh)

    this.observer = new ResizeObserver(() => this.resize())
    this.observer.observe(canvas)
    this.resize()
    this.renderer.setAnimationLoop((now) => this.tick(now))
  }

  update(view: StageView): void {
    const before = this.view
    this.view = view
    if (view.rules !== before.rules) {
      for (const [i, id] of this.shield.setRules(view.rules).entries()) this.deploy(id, i)
    }
    if (view.overblocked && !before.overblocked) {
      this.shock = 1
      this.wall.kick(1.6)
      for (let level = 0; level < LEVELS.length; level++) {
        this.sparks.burst(new Vector3(0, slabY(level), 2), new Vector3(0, 0.4, 0.6), WARN, 46, 7)
      }
    }
  }

  /** 防衛側から光を飛ばし、着いた所から板を組み立てる。 */
  private deploy(id: string, order: number): void {
    const to = this.shield.pointOn(id, -1)!
    this.shots.fire({
      from: new Vector3(22, 5, 2), bend: new Vector3(4, 11, 7), to, color: DEFENSE, bright: 3.2, seconds: 0.9, wait: 0.15 + order * 0.22, size: 2.1, rush: 1.5,
      land: () => {
        this.shield.build(id)
        this.glows.flash(to, DEFENSE, 5, 2.4, 0.5)
        this.sparks.burst(to, to.clone().normalize(), DEFENSE, 34, 5)
        this.floor.wave(to, DEFENSE, 1.1)
      },
    })
  }

  /** 通信 1 件を弾にして飛ばす。 */
  fire(request: Traffic): void {
    const level = levelOf(request.path)
    const y = level < 0 ? slabY(1.5) : slabY(level)
    const attack = request.sender === 'attack'
    const plate = request.blocked_by ? this.shield.pointOn(request.blocked_by, level) : null
    const angle = plate ? Math.atan2(plate.x, plate.z) : attack ? this.shield.gapAngle() : deg(18 + spread(30))
    const to = plate ?? around(angle, SLAB.width * 0.56, y + spread(0.2))
    const from = attack
      ? new Vector3(SOURCE.x, SOURCE.y + spread(3), SOURCE.z + spread(8))
      : new Vector3(9 + spread(4), 0.2, 12)
    const bend = around(angle, attack ? 11 : 8, y + (attack ? spread(2.6) + 1 : 1.4))
    const tone = attack ? ATTACK : BENIGN
    this.shots.fire({
      from, bend, to, color: tone, bright: attack ? 4.5 : 0.8, seconds: attack ? 0.75 + Math.random() * 0.2 : 1.05 + Math.random() * 0.25,
      wait: Math.random() * 0.16, size: attack ? 1.1 : 0.62, rush: attack ? 1.55 : 1.1,
      land: () => (plate ? this.blocked(request, plate, attack) : this.arrived(level, to, attack)),
    })
  }

  private blocked(request: Traffic, at: Vector3, attack: boolean): void {
    const out = at.clone().setY(0).normalize()
    this.shield.hit(request.blocked_by!, at)
    this.wall.kick(0.06)
    if (attack) {
      this.sparks.burst(at, out, DEFENSE, 14, 6)
      this.glows.flash(at, DEFENSE, 1.6, 2.2, 0.2)
      const away = at.clone().addScaledVector(out, 9).add(new Vector3(spread(5), 3 + spread(3), spread(5)))
      this.shots.fire({
        from: at, bend: at.clone().lerp(away, 0.5).setY(at.y + 2.6), to: away, color: ATTACK, bright: 2.6,
        seconds: 0.55, wait: 0, size: 0.8, rush: 0.7, fade: true,
      })
    } else { // 正常な通信を止めてしまった
      this.sparks.burst(at, out, WARN, 26, 5)
      this.glows.flash(at, WARN, 2.8, 2.2, 0.45)
      this.floor.wave(at, WARN, 0.8)
    }
  }

  private arrived(level: number, at: Vector3, attack: boolean): void {
    if (level < 0) return
    if (!attack) {
      this.tower.serve(level)
      this.glows.flash(at, BENIGN, 0.6, 0.6, 0.18)
      return
    }
    this.tower.hit(level, at)
    this.wall.kick(0.1)
    this.shock = Math.min(0.5, this.shock + 0.085)
    this.sparks.burst(at, at.clone().setY(0).normalize(), ATTACK, 24, 7)
    this.glows.flash(at, ATTACK, 1.9, 3.2, 0.22)
    this.floor.wave(new Vector3(), ATTACK, 0.3)
  }

  private tick(now: number): void {
    const dt = (now - this.last) / 1000
    // 動きの少ない場面は 30 コマに落とし、PC 内の LLM に GPU を譲る
    const busy = this.view.active || this.shots.busy || this.alarm > 0.05
    if (dt < (busy ? 0.012 : 0.031)) return
    this.last = now
    this.tune(dt, busy)
    this.advance(Math.min(0.05, dt))
    this.post.render(this.renderer, this.scene, this.camera, this.time, this.calm ? 0 : this.shock)
    this.placeLabels()
  }

  private advance(dt: number): void {
    const { view } = this
    const time = (this.time += dt)
    this.balance = approach(this.balance, view.balance, 1.6, dt)
    this.alarm = approach(this.alarm, view.overblocked ? 1 : 0, 5, dt)
    this.shock *= Math.exp(-dt * 4.5)

    const most = Math.max(12, ...view.breaches)
    this.tower.update(dt, time, view.breaches.map((count) => (count ? 0.35 + (0.65 * count) / most : 0)))
    this.floor.update(dt, time, this.balance, this.alarm, this.tower.heat)
    this.wall.update(dt, time, this.balance, this.alarm * 0.85, WARN)
    this.emblems.update(dt, time, view.mode, view.winner)
    this.shield.update(dt, time)
    this.shots.update(dt)
    this.sparks.update(dt)
    this.glows.update(dt, time, ATTACK, DEFENSE, -this.balance * 9)
    this.haze.attack.material.opacity = 0.05 - this.balance * 0.04
    this.haze.defense.material.opacity = 0.05 + this.balance * 0.04

    const { uColor, uAlpha, uTime } = this.scanner.material.uniforms
    if (view.scan) uColor!.value.copy(view.scan === 'attack' ? ATTACK : DEFENSE)
    uAlpha!.value = approach(uAlpha!.value, view.scan ? 1 : 0, 6, dt)
    uTime!.value = time
    this.scanner.position.y = 2.75 + Math.sin(time * 1.15) * 2.3

    const goal = view.scan ? WATCH : CAMERA[view.mode]
    for (const key of ['radius', 'y', 'look', 'side', 'sway'] as const) this.orbit[key] = approach(this.orbit[key], goal[key], view.scan ? 0.7 : 1.7, dt)
    const swing = this.calm ? 0 : Math.sin(time * 0.17) * this.orbit.sway
    const jolt = this.calm ? 0 : this.shock ** 2 * 0.9
    this.camera.position.set(Math.sin(swing) * this.orbit.radius + spread(jolt), this.orbit.y + spread(jolt), Math.cos(swing) * this.orbit.radius)
    this.camera.lookAt(this.look.set(this.orbit.side, this.orbit.look, 0))
  }

  /** 描画が追いつかない PC では、解像度を下げる。 */
  private tune(dt: number, busy: boolean): void {
    if (!busy || dt > 0.25) return
    this.slow = this.slow * 0.95 + (dt > 0.026 ? 0.05 : 0)
    if (++this.frame > 90 && this.slow > 0.6 && this.ratio > 0.6) {
      this.ratio *= 0.8
      this.frame = 0
      this.resize()
    }
  }

  private resize(): void {
    const { clientWidth: width, clientHeight: height } = this.canvas
    if (!width || !height) return
    this.renderer.setPixelRatio(this.ratio)
    this.renderer.setSize(width, height, false)
    this.post.resize(Math.round(width * this.ratio), Math.round(height * this.ratio))
    this.camera.aspect = width / height
    // 縦長の画面では、塔が切れないように引く
    this.camera.fov = 36 * Math.max(1, Math.min(1.7, 1.25 / this.camera.aspect))
    this.camera.updateProjectionMatrix()
    this.glows.resize(height * this.ratio)
  }

  /** 塔の段の名前と、板の番号を、3D の位置に合わせる。 */
  private placeLabels(): void {
    for (const label of this.labels.children) {
      const { level, rule } = (label as HTMLElement).dataset
      const at = rule ? this.shield.topOf(rule) : this.camera.localToWorld(new Vector3(SLAB.width * 0.8, 0, 0)).sub(this.camera.position).setY(slabY(Number(level)))
      this.pin(label as HTMLElement, at)
    }
  }

  private pin(label: HTMLElement, at: Vector3 | null): void {
    label.style.opacity = at ? '1' : '0'
    if (!at) return
    at.project(this.camera)
    const x = (at.x * 0.5 + 0.5) * this.canvas.clientWidth
    const y = (0.5 - at.y * 0.5) * this.canvas.clientHeight
    label.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`
  }

  dispose(): void {
    this.renderer.setAnimationLoop(null)
    this.observer.disconnect()
    this.floor.dispose()
    this.post.dispose()
    this.renderer.dispose()
  }
}
