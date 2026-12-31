import { Color, LinearMipmapLinearFilter, Matrix4, PlaneGeometry, type ShaderMaterial, Vector3 } from 'three'
import { Reflector } from 'three/addons/objects/Reflector.js'
import { ATTACK, DEFENSE, SHIELD_RADIUS, WARN } from './space'

const WAVES = 10

const vertexShader = /* glsl */ `
uniform mat4 textureMatrix;
varying vec2 vPos;
varying vec4 vMirror;
void main() {
  vec4 world = modelMatrix * vec4(position, 1.0);
  vPos = world.xz;
  vMirror = textureMatrix * vec4(position, 1.0);
  gl_Position = projectionMatrix * viewMatrix * world;
}`

const fragmentShader = /* glsl */ `
uniform sampler2D tDiffuse;
uniform vec3 color;                  // Reflector が必ず渡してくる値（使わない）
uniform float uTime, uBalance, uAlarm, uHeat;
uniform vec3 uAttack, uDefense, uWarn;
uniform vec3 uWaves[${WAVES}];       // x, z, 経った秒数
uniform vec3 uWaveColors[${WAVES}];
varying vec2 vPos;
varying vec4 vMirror;

float hash(vec2 p) { return fract(sin(dot(p, vec2(41.3, 289.1))) * 43758.5453); }

void main() {
  float r = length(vPos);
  float a = atan(vPos.y, vPos.x);
  float px = fwidth(r);

  // 陣地: 左が攻、右が防。優勢な側へ、境目が動く
  float row = floor(vPos.y * 1.8);
  float jag = (hash(vec2(row, 3.0)) - 0.5) * 1.8 + sin(row * 0.6 + uTime * 0.5) * 0.4;
  float gap = vPos.x + vPos.y * 0.3 + uBalance * 9.0 + jag;
  float sharp = fwidth(gap) + 0.02;
  vec3 team = mix(uAttack, uDefense, smoothstep(-sharp, sharp, gap));

  vec2 tile = vec2(floor(r / 2.6), floor((a + 3.1416) * 5.7296));
  float ring = abs(fract(r / 2.6 - 0.5) - 0.5) * 2.6;
  float rings = 1.0 - smoothstep(px * 0.5, px * 1.6, ring);
  float spoke = abs(sin(a * 18.0)) * r / 18.0;
  float spokes = (1.0 - smoothstep(px * 0.4, px * 1.4, spoke)) * smoothstep(5.0, 8.0, r);
  float matte = hash(tile);
  vec3 lit = team * (0.012 + 0.03 * matte * matte + rings * 0.26 + spokes * 0.09);
  lit += team * exp(-abs(gap) * 12.0) * 1.1 * smoothstep(${(SHIELD_RADIUS + 0.4).toFixed(1)}, 6.5, r);

  // 磨いた床への映り込み。タイルごとに、にじみ方を変える
  vec2 uv = vMirror.xy / vMirror.w;
  float blur = 0.35 + matte * 0.65;
  vec3 mirror = vec3(0.0);
  for (int i = -3; i <= 3; i++) {
    float k = float(i);
    mirror += min(textureLod(tDiffuse, uv + vec2(0.0, k * blur * 0.009), 0.6 + blur * 1.9).rgb, 4.0) * (0.25 - abs(k) * 0.0535);
  }
  lit += mirror * (0.66 - matte * 0.36);

  // WAF の線。盾の板が立つ場所
  float gate = abs(r - ${SHIELD_RADIUS.toFixed(1)});
  float dash = step(0.35, fract(a * 11.459 + uTime * 0.12));
  lit += uDefense * (1.0 - smoothstep(px, px * 2.6, gate)) * dash * 1.1;

  // 塔の足元の照り返し
  lit += mix(vec3(0.25, 0.55, 1.0), uAttack * 1.6, uHeat) * exp(-r * 1.15) * (0.28 + uHeat * 0.8);

  // 過剰遮断: 警戒色の帯が、塔の周りを回る
  float band = smoothstep(0.0, px * 1.5, r - 4.7) * smoothstep(0.0, px * 1.5, 5.9 - r);
  float stripe = smoothstep(0.0, 0.03, abs(fract(a * 5.7296 + r * 0.6 - uTime * 0.3) - 0.5) - 0.25);
  lit = mix(lit, uWarn * (0.02 + stripe * 1.25), band * uAlarm);

  for (int i = 0; i < ${WAVES}; i++) {
    float age = uWaves[i].z;
    float d = abs(length(vPos - uWaves[i].xy) - age * 11.0);
    lit += uWaveColors[i] * exp(-d * 5.0) * exp(-age * 3.6);
  }

  gl_FragColor = vec4(lit * exp(-r * r * 0.0042), 1.0);
}`

/** 競技場の床。陣地の境目、WAF の線、着弾の波を描き、上にあるものを映す。 */
export class Floor {
  readonly mesh: Reflector
  private readonly waves = Array.from({ length: WAVES }, () => new Vector3(0, 0, 99))
  private readonly waveColors = Array.from({ length: WAVES }, () => new Color(0))
  private next = 0

  constructor() {
    this.mesh = new Reflector(new PlaneGeometry(90, 90), {
      textureWidth: 640, textureHeight: 360, clipBias: 0.002, multisample: 0,
      shader: {
        name: 'floor', vertexShader, fragmentShader,
        uniforms: {
          color: { value: null }, tDiffuse: { value: null }, textureMatrix: { value: new Matrix4() },
          uTime: { value: 0 }, uBalance: { value: 0 }, uAlarm: { value: 0 }, uHeat: { value: 0 },
          uAttack: { value: ATTACK }, uDefense: { value: DEFENSE }, uWarn: { value: WARN },
          uWaves: { value: this.waves }, uWaveColors: { value: this.waveColors },
        },
      },
    })
    this.mesh.rotation.x = -Math.PI / 2
    const { texture } = this.mesh.getRenderTarget()
    texture.generateMipmaps = true
    texture.minFilter = LinearMipmapLinearFilter
  }

  wave(at: Vector3, color: Color, strength: number): void {
    this.waves[this.next]!.set(at.x, at.z, 0)
    this.waveColors[this.next]!.copy(color).multiplyScalar(strength)
    this.next = (this.next + 1) % WAVES
  }

  update(dt: number, time: number, balance: number, alarm: number, heat: number): void {
    for (const wave of this.waves) wave.z += dt
    const { uTime, uBalance, uAlarm, uHeat } = (this.mesh.material as ShaderMaterial).uniforms
    uTime!.value = time
    uBalance!.value = balance
    uAlarm!.value = alarm
    uHeat!.value = heat
  }

  dispose(): void {
    this.mesh.dispose()
  }
}
