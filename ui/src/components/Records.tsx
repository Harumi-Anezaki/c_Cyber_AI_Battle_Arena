import { useEffect, useRef } from 'react'
import { percent, points } from '../arena/format'
import type { ArenaState } from '../arena/state'
import type { Score } from '../arena/types'
import { judge } from '../arena/verdict'
import { AttackLog } from './AttackLog'
import { DefenseLog } from './DefenseLog'
import { RulesPanel } from './RulesPanel'

export function RoundTable({ rounds }: { rounds: Score[] }) {
  return (
    <section className="card">
      <h3>ラウンドごとの成績</h3>
      {rounds.length === 0 && <p className="empty">終わったラウンドはまだありません。</p>}
      {rounds.length > 0 && (
        <table>
          <thead><tr><th scope="col">回</th><th scope="col">判定</th><th scope="col">攻撃側</th><th scope="col">防衛側</th><th scope="col">検知率</th><th scope="col">誤検知率</th></tr></thead>
          <tbody>
            {rounds.map((s) => (
              <tr key={s.round}>
                <th scope="row">{s.round}</th><td>{judge(s)}</td><td>{points(s.attacker_score)}</td><td>{points(s.score)}</td>
                <td>{percent(s.detection)}<small>{s.attack_blocked}/{s.attack_total}</small></td>
                <td>{percent(s.false_positive, 1)}<small>{s.benign_blocked}/{s.benign_total}</small></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}

/** すべての作戦・通信・分析・ルールを読める一覧。試合中でも開ける。 */
export function Records({ state, onClose }: { state: ArenaState; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => dialog.current?.showModal(), [])
  return (
    <dialog className="records" ref={dialog} onClose={onClose} aria-labelledby="records-title">
      <header>
        <h2 id="records-title">試合の記録</h2>
        <button type="button" className="tool" onClick={() => dialog.current?.close()}>閉じる</button>
      </header>
      <div className="records-body">
        <AttackLog items={state.attackLog} />
        <div className="records-center"><RoundTable rounds={state.rounds} /><RulesPanel ruleset={state.ruleset} hits={state.hits} /></div>
        <DefenseLog items={state.defenseLog} />
      </div>
    </dialog>
  )
}
