import { CanvasTexture, Color, Vector3 } from 'three'

// 色は styles/tokens.css とそろえる
export const ATTACK = new Color('#ff4d1a')
export const DEFENSE = new Color('#2a8cff')
export const BENIGN = new Color('#d9eeff')
export const WARN = new Color('#ffd21f')

// 塔（標的サーバー）と、それを囲む盾（WAF）の大きさ
export const SLAB = { width: 2.7, height: 0.68 }
export const SHIELD_RADIUS = 4.1
export const slabY = (level: number) => 4.5 - level * 1.12

/** 塔の周りの位置。angle は手前（カメラ側）が 0、左が −90 度。 */
export const around = (angle: number, radius: number, y: number) => new Vector3(Math.sin(angle) * radius, y, Math.cos(angle) * radius)
export const deg = (value: number) => (value * Math.PI) / 180
export const spread = (range: number) => (Math.random() * 2 - 1) * range
/** フレームの長さによらず、同じ速さで目標に近づく。 */
export const approach = (from: number, to: number, speed: number, dt: number) => to + (from - to) * Math.exp(-speed * dt)

/** 中心が明るく、外へ消えていく光の粒。 */
export function glowTexture(): CanvasTexture {
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = 128
  const context = canvas.getContext('2d')!
  const gradient = context.createRadialGradient(64, 64, 0, 64, 64, 64)
  for (const [at, alpha] of [[0, 1], [0.18, 0.62], [0.42, 0.2], [0.7, 0.05], [1, 0]] as const) {
    gradient.addColorStop(at, `rgba(255,255,255,${alpha})`)
  }
  context.fillStyle = gradient
  context.fillRect(0, 0, 128, 128)
  return new CanvasTexture(canvas)
}
