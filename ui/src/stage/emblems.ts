import { CanvasTexture, Color, Group, Mesh, PlaneGeometry, ShaderMaterial, SRGBColorSpace } from 'three'
import { ATTACK, DEFENSE, approach } from './space'
import type { Mode } from './arena'

const FONT = '"Reggae One"'
const PIXELS = 768

/** 漢字 1 文字を絵にする。文字の読み込みを待つので、最初の一瞬は何も出ない。 */
function glyph(text: string): CanvasTexture {
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = PIXELS
  const texture = new CanvasTexture(canvas)
  texture.colorSpace = SRGBColorSpace
  void document.fonts.load(`${PIXELS * 0.8}px ${FONT}`, text).finally(() => {
    const context = canvas.getContext('2d')!
    context.font = `${PIXELS * 0.82}px ${FONT}, sans-serif`
    context.textAlign = 'center'
    context.fillStyle = '#fff'
    const { actualBoundingBoxAscent: up, actualBoundingBoxDescent: down } = context.measureText(text)
    context.fillText(text, PIXELS / 2, PIXELS / 2 + (up - down) / 2)
    texture.needsUpdate = true
  })
  return texture
}

interface Place { x: number; y: number; z: number; size: number; turn: number; power: number }
const PLACES: Record<Mode, Place> = { // 右側の「防」の位置。「攻」は左右を逆にして使う
  title: { x: 8.4, y: 4.6, z: -3.5, size: 9.2, turn: -0.32, power: 1.0 },
  match: { x: 15, y: 4.6, z: -9, size: 9.2, turn: -0.6, power: 0 }, // 試合中は消して、戦場を広く見せる
  result: { x: 0, y: 6.6, z: -8, size: 15, turn: 0, power: 0.85 },
}

interface Sign { mesh: Mesh; material: ShaderMaterial; side: -1 | 1; at: Place }

/** 競技場に立つ「攻」と「防」の看板。タイトルでは両方、結果発表では勝った側だけが光る。 */
export class Emblems {
  readonly group = new Group()
  private readonly signs: Sign[]

  constructor() {
    const plane = new PlaneGeometry(1, 1)
    this.signs = ([['攻', ATTACK, -1], ['防', DEFENSE, 1]] as const).map(([text, color, side]) => {
      const material = new ShaderMaterial({
        transparent: true, depthWrite: false,
        uniforms: { uGlyph: { value: glyph(text) }, uColor: { value: new Color(color) }, uPower: { value: 0 }, uTime: { value: 0 } },
        vertexShader: 'varying vec2 vUv; void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
        fragmentShader: /* glsl */ `
          uniform sampler2D uGlyph; uniform vec3 uColor; uniform float uPower, uTime; varying vec2 vUv;
          void main() {
            float ink = texture2D(uGlyph, vUv).a;
            if (ink < 0.01) discard;
            float line = 0.78 + 0.22 * smoothstep(0.15, 0.4, abs(fract(vUv.y * 64.0) - 0.5) * 2.0);
            float sweep = exp(-abs(fract(uTime * 0.11) * 1.7 - 0.35 - vUv.y) * 11.0);   // 光の帯が、下から上へ通る
            gl_FragColor = vec4(uColor * uPower * (line + sweep * 1.3), ink * min(1.0, uPower * 3.0));
          }`,
      })
      const mesh = new Mesh(plane, material)
      this.group.add(mesh)
      return { mesh, material, side, at: { ...PLACES.title, power: 0 } }
    })
  }

  /** winner は、結果発表で大きく出す側（-1 = 攻、1 = 防、0 = どちらでもない）。 */
  update(dt: number, time: number, mode: Mode, winner: number): void {
    for (const { mesh, material, side, at } of this.signs) {
      const goal = PLACES[mode]
      const power = mode === 'result' && winner !== side ? 0 : goal.power
      for (const key of ['x', 'y', 'z', 'size', 'turn'] as const) at[key] = approach(at[key], goal[key], 2.4, dt)
      at.power = approach(at.power, power, 2.2, dt)
      mesh.position.set(at.x * side, at.y, at.z)
      mesh.scale.setScalar(at.size)
      mesh.rotation.y = at.turn * side
      mesh.visible = at.power > 0.01
      material.uniforms.uPower!.value = at.power
      material.uniforms.uTime!.value = time + (side > 0 ? 4.5 : 0)
    }
  }
}
