import { points } from '../arena/format'
import type { Cue } from '../arena/state'
import { judge, leaderOf } from '../arena/verdict'

/** 画面いっぱいに出す合図。中身は得点板やログにも出るので、読み上げは過剰遮断だけにする。 */
export function Cutin({ cue, rounds, engine }: { cue: Cue | null; rounds: number; engine: string }) {
  if (!cue) return null
  switch (cue.kind) {
    case 'intro':
      return (
        <div className="cut cut-intro" aria-hidden="true">
          <div className="half is-attack"><b>攻</b><span>攻撃AI<small>{engine}</small></span></div>
          <div className="half is-defense"><b>防</b><span>防衛AI<small>{engine}</small></span></div>
          <strong>VS</strong>
        </div>
      )
    case 'round':
      return (
        <div className="cut cut-round" key={`round-${cue.round}`} aria-hidden="true">
          <div className="band"><p><span>ROUND</span><b>{cue.round}</b><i>/{rounds}</i></p></div>
        </div>
      )
    case 'fight':
      return <div className="cut cut-fight" key={`fight-${cue.at}`} aria-hidden="true"><p>交戦開始</p></div>
    case 'judge': {
      const { score } = cue
      return (
        <div className={`cut cut-judge is-${leaderOf(score)}`} key={`judge-${score.round}`} aria-hidden="true">
          <div className="band">
            <b className="is-attack"><small>攻</small>{points(score.attacker_score)}</b>
            <p><small>第{score.round}ラウンド</small>{judge(score)}</p>
            <b className="is-defense">{points(score.score)}<small>防</small></b>
          </div>
        </div>
      )
    }
    case 'overblock': {
      const { benign_total, benign_blocked, score, round } = cue.overblock
      return (
        <div className="cut cut-over" key={`over-${round}`} role="alert">
          <div className="band">
            <p>過剰遮断</p>
            <small>正常な通信 {benign_total} 件中 {benign_blocked} 件を止めた。このラウンドの防衛側は {points(score)} 点</small>
          </div>
        </div>
      )
    }
  }
}
