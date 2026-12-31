import { percent, points } from '../arena/format'
import type { Score } from '../arena/types'
import { judge, shareOf } from '../arena/verdict'

const describe = (s: Score) =>
  `第${s.round}ラウンド ${judge(s)}：攻撃 ${points(s.attacker_score)}点、防衛 ${points(s.score)}点、検知率 ${percent(s.detection)}、誤検知率 ${percent(s.false_positive, 1)}`

function Tip({ score: s }: { score: Score }) {
  return (
    <span className="tooltip" role="tooltip">
      <strong>第{s.round}ラウンド　{judge(s)}</strong>
      <span><i className="key is-attack" />攻撃 {points(s.attacker_score)}点</span>
      <span><i className="key is-defense" />防衛 {points(s.score)}点</span>
      <span>検知率 {percent(s.detection)}　誤検知率 {percent(s.false_positive, 1)}</span>
    </span>
  )
}

/** ラウンドごとの形勢。1 本が 1 ラウンドで、下の青が防衛側、上の朱が攻撃側の陣地。 */
export function Momentum({ rounds, total }: { rounds: Score[]; total: number }) {
  const slots = Array.from({ length: Math.max(total, rounds.length) }, (_, i) => rounds[i])
  return (
    <figure className="momentum">
      <figcaption>形勢の推移<span className="legend"><i className="key is-attack" />攻撃<i className="key is-defense" />防衛</span></figcaption>
      <ol style={{ gridTemplateColumns: `repeat(${slots.length}, minmax(0, 5.5rem))` }}>
        {slots.map((s, i) => (
          <li key={i} tabIndex={s ? 0 : -1} aria-label={s ? describe(s) : `第${i + 1}ラウンドはまだです`}>
            <span className={s ? 'column' : 'column is-empty'} aria-hidden="true">
              {s && shareOf(s) < 1 && <i className="is-attack" style={{ flexGrow: 1 - shareOf(s) }} />}
              {s && shareOf(s) > 0 && <i className="is-defense" style={{ flexGrow: shareOf(s) }} />}
              {s?.overblocked && <em>過</em>}
            </span>
            <span className="column-name" aria-hidden="true">{i + 1}</span>
            {s && <Tip score={s} />}
          </li>
        ))}
      </ol>
    </figure>
  )
}
