import { engineName, points } from '../arena/format'
import { averageScore, type ArenaState, type Phase } from '../arena/state'
import { shareOf } from '../arena/verdict'

const PHASES: Record<Phase, string> = {
  idle: '開始前', planning: '攻撃AIの作戦', fighting: '交戦中', judging: '判定', analyzing: '防衛AIの分析', finished: '試合終了',
}

interface TeamProps { side: 'attack' | 'defense'; engine: string; score: number | null; average: number | null; busy: boolean }

function Team({ side, engine, score, average, busy }: TeamProps) {
  return (
    <section className={`team is-${side}${busy ? ' is-busy' : ''}`} aria-label={side === 'attack' ? '攻撃側' : '防衛側'}>
      <span className="emblem" aria-hidden="true">{side === 'attack' ? '攻' : '防'}</span>
      <p className="who"><strong>{side === 'attack' ? '攻撃AI' : '防衛AI'}</strong><small>{engine}</small></p>
      <p className="score">
        <b>{score === null ? '–' : points(score)}</b>
        <small>{average === null ? '' : `平均 ${points(average)}`}</small>
      </p>
    </section>
  )
}

/** 上端の得点板。形勢の帯は、朱（攻撃）と青（防衛）の陣取りで、床の陣地と同じ割合になる。 */
export function Scoreboard({ state }: { state: ArenaState }) {
  const { live, rounds, match, phase } = state
  const engine = match ? engineName(match.llm) : ''
  const share = live ? shareOf(live) : 0.5
  const average = (pick: 'score' | 'attacker_score') => (rounds.length ? averageScore(rounds, (s) => s[pick]) : null)
  return (
    <header className="board">
      <Team side="attack" engine={engine} score={live && live.attacker_score} average={average('attacker_score')} busy={phase === 'planning'} />
      <div className="round-plate">
        <p><small>ROUND</small><b>{state.round || 1}</b><i>/{match?.rounds ?? 0}</i></p>
        <span key={phase} className="phase" role="status">{PHASES[phase]}</span>
      </div>
      <Team side="defense" engine={engine} score={live && live.score} average={average('score')} busy={phase === 'analyzing'} />
      <div className="gauge" role="meter" aria-label="形勢（防衛側の割合）" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(share * 100)}
        style={{ '--share': share } as React.CSSProperties}>
        <i className="gauge-ghost" /><i className="gauge-fill" /><i className="gauge-edge" />
      </div>
    </header>
  )
}
