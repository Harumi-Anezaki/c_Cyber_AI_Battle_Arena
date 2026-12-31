import { percent } from '../arena/format'
import type { Score } from '../arena/types'
import { Momentum } from './Momentum'

export const OVERBLOCK_LINE = 0.2
const FALSE_SCALE = 0.4 // 誤検知率の目盛りの端。過剰遮断の線が真ん中に来る

interface RateProps { name: string; value: number; digits: number; detail: string; tone: 'defense' | 'warn'; scale?: number; line?: number }

export function Rate({ name, value, digits, detail, tone, scale = 1, line }: RateProps) {
  return (
    <div className={`rate is-${tone}${line !== undefined && value >= line ? ' is-over' : ''}`} role="meter" aria-label={name}
      aria-valuemin={0} aria-valuemax={scale * 100} aria-valuenow={Math.min(scale, value) * 100} aria-valuetext={`${percent(value, digits)}、${detail}`}>
      <p className="rate-head"><span>{name}</span><b>{(value * 100).toFixed(digits)}<small>%</small></b></p>
      <div className="rate-track">
        {line !== undefined && <i className="rate-zone" style={{ left: percent(line / scale) }} />}
        <i className="rate-fill" style={{ width: percent(Math.min(1, value / scale), 1) }} />
      </div>
      <p className="rate-foot"><span>{detail}</span>{line !== undefined && <span>{percent(line)}で過剰遮断</span>}</p>
    </div>
  )
}

export function Rates({ live }: { live: Pick<Score, 'detection' | 'false_positive' | 'attack_total' | 'attack_blocked' | 'benign_total' | 'benign_blocked'> | null }) {
  return (
    <>
      <Rate name="検知率" tone="defense" digits={0} value={live?.detection ?? 0}
        detail={`攻撃 ${live?.attack_total ?? 0} 件中 ${live?.attack_blocked ?? 0} 件を遮断`} />
      <Rate name="誤検知率" tone="warn" digits={1} value={live?.false_positive ?? 0} scale={FALSE_SCALE} line={OVERBLOCK_LINE}
        detail={`正常 ${live?.benign_total ?? 0} 件中 ${live?.benign_blocked ?? 0} 件`} />
    </>
  )
}

interface Props { live: Score | null; rounds: Score[]; total: number; stopping: boolean; onStop: () => void; onRecords: () => void }

export function StatusBar({ live, rounds, total, stopping, onStop, onRecords }: Props) {
  return (
    <footer className="status">
      <Rates live={live} />
      <Momentum rounds={rounds} total={total} />
      <div className="tools">
        <button type="button" className="tool" onClick={onRecords}>記録</button>
        <button type="button" className="tool" onClick={toggleFullscreen}>全画面</button>
        <button type="button" className="tool is-stop" onClick={onStop} disabled={stopping}>停止</button>
      </div>
    </footer>
  )
}

function toggleFullscreen() {
  void (document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen()).catch(() => {})
}
