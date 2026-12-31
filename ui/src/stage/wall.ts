import { AdditiveBlending, BoxGeometry, Color, InstancedMesh, Object3D, ShaderMaterial } from 'three'
import { ATTACK, DEFENSE, approach, deg } from './space'

const COUNT = 168
const RADIUS = 20
const HALF = 118 // 奥を中心に、左右へ何度まで並べるか

const vertexShader = /* glsl */ `
varying vec3 vTone; varying float vHeight, vTop;
void main() {
  vec4 world = modelMatrix * instanceMatrix * vec4(position, 1.0);
  vTone = instanceColor;
  vHeight = world.y;
  vTop = position.y;
  gl_Position = projectionMatrix * viewMatrix * world;
}`

// 小さな灯りを縦に積んだ柱。先端だけが強く光り、足元へ消えていく
const fragmentShader = /* glsl */ `
varying vec3 vTone; varying float vHeight, vTop;
void main() {
  float lamp = smoothstep(0.24, 0.34, fract(vHeight * 4.2));
  float glow = 0.10 + 0.5 * pow(clamp(vTop, 0.0, 1.0), 2.5) + 2.2 * smoothstep(0.94, 1.0, vTop);
  gl_FragColor = vec4(vTone * lamp * glow, 1.0);
}`

/** 競技場を囲む光の柱。左の朱と右の青の本数の比で、どちらが優勢かを見せる。 */
export class Wall {
  readonly mesh: InstancedMesh
  private readonly dummy = new Object3D()
  private readonly color = new Color()
  private readonly heights = new Float32Array(COUNT).fill(1)
  private energy = 0

  constructor() {
    this.mesh = new InstancedMesh(new BoxGeometry(0.17, 1, 0.17).translate(0, 0.5, 0), new ShaderMaterial({
      vertexShader, fragmentShader, transparent: true, blending: AdditiveBlending, depthWrite: false,
    }), COUNT)
    this.mesh.frustumCulled = false
    this.mesh.setColorAt(0, this.color) // instanceColor を、最初の描画の前に用意しておく
  }

  /** 着弾などで、柱を跳ねさせる。 */
  kick(amount: number): void {
    this.energy = Math.min(1.5, this.energy + amount)
  }

  update(dt: number, time: number, balance: number, alarm: number, warn: Color): void {
    this.energy *= Math.exp(-dt * 2.4)
    const border = -balance * 0.62
    for (let i = 0; i < COUNT; i++) {
      const place = (i / (COUNT - 1)) * 2 - 1 // -1 = 左端、1 = 右端
      const angle = deg(place * HALF)
      const noise = Math.sin(i * 12.9898) * 0.5 + 0.5
      const beat = Math.sin(time * (1.1 + noise * 2) + i * 0.45) * 0.5 + 0.5
      const near = Math.exp(-Math.abs(place - border) * 9) // 境目の近くほど激しく動く
      const goal = 0.7 + noise * 1.1 + beat * (0.9 + this.energy * 4.4) + near * (1.5 + beat * 2.6)
      const height = (this.heights[i] = approach(this.heights[i]!, goal, 8, dt))
      this.dummy.position.set(Math.sin(angle) * RADIUS, 0, -Math.cos(angle) * RADIUS)
      this.dummy.rotation.y = -angle
      this.dummy.scale.set(1, height, 1)
      this.dummy.updateMatrix()
      this.mesh.setMatrixAt(i, this.dummy.matrix)
      this.color.copy(place < border ? ATTACK : DEFENSE).lerp(warn, alarm).multiplyScalar(0.55 + near * 0.8 + this.energy * 0.5 * beat)
      this.mesh.setColorAt(i, this.color)
    }
    this.mesh.instanceMatrix.needsUpdate = true
    this.mesh.instanceColor!.needsUpdate = true
  }
}
