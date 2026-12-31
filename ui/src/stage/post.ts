import {
  AdditiveBlending, type Camera, HalfFloatType, NoBlending, type Scene, ShaderMaterial, type Texture, Vector2, type WebGLRenderer, WebGLRenderTarget,
} from 'three'
import { FullScreenQuad } from 'three/addons/postprocessing/Pass.js'

const LEVELS = 6

const vertexShader = 'varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }'
const sampler = /* glsl */ `
uniform sampler2D tSource; uniform vec2 uTexel; varying vec2 vUv;
vec3 at(float x, float y) { return texture2D(tSource, vUv + vec2(x, y) * uTexel).rgb; }`

const shrink = /* glsl */ `${sampler}
uniform float uFirst;
void main() {
  vec3 color = at(0.0, 0.0) * 0.125
    + (at(-1.0, -1.0) + at(1.0, -1.0) + at(-1.0, 1.0) + at(1.0, 1.0)) * 0.125
    + (at(-2.0, 0.0) + at(2.0, 0.0) + at(0.0, -2.0) + at(0.0, 2.0)) * 0.0625
    + (at(-2.0, -2.0) + at(2.0, -2.0) + at(-2.0, 2.0) + at(2.0, 2.0)) * 0.03125;
  // 明るい所だけをにじませる。暗い所は黒いまま残す
  float peak = max(color.r, max(color.g, color.b));
  color *= mix(1.0, smoothstep(0.35, 1.3, peak), uFirst);
  gl_FragColor = vec4(min(color, 24.0), 1.0);
}`

const grow = /* glsl */ `${sampler}
void main() {
  vec3 color = at(0.0, 0.0) * 0.25
    + (at(-1.0, 0.0) + at(1.0, 0.0) + at(0.0, -1.0) + at(0.0, 1.0)) * 0.125
    + (at(-1.0, -1.0) + at(1.0, -1.0) + at(-1.0, 1.0) + at(1.0, 1.0)) * 0.0625;
  gl_FragColor = vec4(color, 1.0);
}`

const finish = /* glsl */ `
uniform sampler2D tScene, tGlow; uniform float uTime, uShock, uGlow; varying vec2 vUv;
float hash(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
vec3 look(vec2 uv) { return texture2D(tScene, uv).rgb + texture2D(tGlow, uv).rgb * uGlow; }
void main() {
  vec2 c = vUv - 0.5;
  vec2 shift = c * (0.0012 + uShock * 0.012);   // 着弾の衝撃で、端の色がずれる
  vec3 color = vec3(look(vUv + shift).r, look(vUv).g, look(vUv - shift).b);
  color *= 1.0 - dot(c, c) * 1.1;
  // 明るさを画面に収める。成分ごとに頭打ちにして、朱は黄へ、青は水色へ抜けるようにする
  color = 1.0 - exp(-max(color, 0.0) * 1.75);
  color = mix(color * 12.92, 1.055 * pow(color, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, color));
  color += (hash(vUv * 900.0 + fract(uTime)) - 0.5) * 0.02;
  gl_FragColor = vec4(color, 1.0);
}`

const quad = (fragmentShader: string, uniforms: ShaderMaterial['uniforms'], blending: typeof NoBlending | typeof AdditiveBlending = NoBlending) =>
  new FullScreenQuad(new ShaderMaterial({ vertexShader, fragmentShader, uniforms, blending, depthTest: false, depthWrite: false }))

/** 3D の絵に、光のにじみ・色ずれ・周辺の暗がりを足して画面へ出す。 */
export class Post {
  private readonly scene = new WebGLRenderTarget(1, 1, { type: HalfFloatType, samples: 4 })
  private readonly mips = Array.from({ length: LEVELS }, () => new WebGLRenderTarget(1, 1, { type: HalfFloatType, depthBuffer: false }))
  private readonly source = { tSource: { value: null as Texture | null }, uTexel: { value: new Vector2() }, uFirst: { value: 0 } }
  private readonly last = { tScene: { value: this.scene.texture }, tGlow: { value: this.mips[0]!.texture }, uTime: { value: 0 }, uShock: { value: 0 }, uGlow: { value: 0.3 } }
  private readonly shrink = quad(shrink, this.source)
  private readonly grow = quad(grow, this.source, AdditiveBlending)
  private readonly finish = quad(finish, this.last)

  resize(width: number, height: number): void {
    this.scene.setSize(width, height)
    this.mips.forEach((mip, i) => mip.setSize(Math.max(1, width >> (i + 1)), Math.max(1, height >> (i + 1))))
  }

  render(renderer: WebGLRenderer, scene: Scene, camera: Camera, time: number, shock: number): void {
    renderer.autoClear = true
    renderer.setRenderTarget(this.scene)
    renderer.render(scene, camera)

    renderer.autoClear = false
    this.mips.forEach((mip, i) => this.pass(renderer, this.shrink, i ? this.mips[i - 1]! : this.scene, mip, i ? 0 : 1))
    for (let i = LEVELS - 1; i > 0; i--) this.pass(renderer, this.grow, this.mips[i]!, this.mips[i - 1]!, 0)

    this.last.uTime.value = time
    this.last.uShock.value = shock
    renderer.setRenderTarget(null)
    this.finish.render(renderer)
  }

  private pass(renderer: WebGLRenderer, screen: FullScreenQuad, from: WebGLRenderTarget, to: WebGLRenderTarget, first: number): void {
    this.source.tSource.value = from.texture
    this.source.uTexel.value.set(1 / from.width, 1 / from.height)
    this.source.uFirst.value = first
    renderer.setRenderTarget(to)
    screen.render(renderer)
  }

  dispose(): void {
    for (const target of [this.scene, ...this.mips]) target.dispose()
    for (const screen of [this.shrink, this.grow, this.finish]) {
      ;(screen.material as ShaderMaterial).dispose()
      screen.dispose()
    }
  }
}
