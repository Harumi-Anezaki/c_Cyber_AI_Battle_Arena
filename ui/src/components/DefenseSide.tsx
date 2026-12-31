import { memo } from 'react'
import { points, tidy } from '../arena/format'
import { thinkingSide, type ArenaState, type DefenseItem, type Hits } from '../arena/state'
import type { Rule } from '../arena/types'
import { Thinking } from './Thinking'

const SHOWN = 5

const Brief = memo(function Brief({ item }: { item: DefenseItem | undefined }) {
  if (!item) return <div className="brief"><p className="brief-text">まだ守りのルールがない。第1ラウンドの通信を見てから、最初のルールを作る。</p></div>
  if (item.kind === 'overblock') {
    const { benign_total, benign_blocked, score, revoked } = item.overblock
    return (
      <div className="brief is-warn">
        <p className="brief-text">{tidy(`正常な通信 ${benign_total} 件中 ${benign_blocked} 件を止めたため、${points(score)} 点。${revoked.join('、')} を取り消し、直前のルールに戻した。`)}</p>
      </div>
    )
  }
  const { plan } = item
  return (
    <div className="brief">
      <p className="brief-text">{tidy(plan.analysis)}</p>
      {(plan.removed.length > 0 || plan.rejected.length > 0) && (
        <p className="brief-changes">
          {plan.removed.length > 0 && <span>取り下げ {plan.removed.join('、')}</span>}
          {plan.rejected.length > 0 && <span>不採用 {plan.rejected.length} 件</span>}
        </p>
      )}
      {plan.note && <p className="brief-note">LLMを使えなかった理由: {plan.note}</p>}
    </div>
  )
})

const RuleCard = memo(function RuleCard({ rule, hit, fresh }: { rule: Rule; hit: Hits | undefined; fresh: boolean }) {
  return (
    <li className={fresh ? 'is-new' : ''}>
      <span className="rule-id">{rule.id}</span>
      <p className="rule-text">{tidy(rule.text)}</p>
      <p className="rule-hits"><b key={hit?.attack}>{hit?.attack ?? 0}</b><small>件遮断</small></p>
      {!!hit?.benign && <span className="tag is-warn"><i>正常も {hit.benign} 件遮断</i></span>}
    </li>
  )
})

export function DefenseSide({ state, limit }: { state: ArenaState; limit: number }) {
  const { rules, version } = state.ruleset
  const latest = state.defenseLog[0]
  const added = latest?.kind === 'plan' ? latest.plan.added : []
  const thinking = thinkingSide(state) === 'defense'
  const fallback = !thinking && latest?.kind === 'plan' && latest.plan.source === 'fallback' && state.match?.llm.ready
  return (
    <section className="side is-defense" aria-label="防衛側の分析とルール">
      <div className={latest?.kind === 'overblock' ? 'head is-warn' : 'head'}><h2>{latest?.kind === 'overblock' ? '過剰遮断' : '分析'}</h2>{fallback && <span className="head-note">代替ロジック</span>}</div>
      {thinking
        ? <Thinking text="通信の記録を調べています" since={state.since} limit={limit} />
        : <Brief item={latest} />}
      {rules.length > 0 && (
        <div className="rules">
          <h3>WAFルール<small>{rules.length} 件・第{version}版</small></h3>
          <ul>
            {[...rules].reverse().slice(0, SHOWN).map((rule) => (
              <RuleCard key={rule.id} rule={rule} hit={state.hits[rule.id]} fresh={added.includes(rule.id)} />
            ))}
          </ul>
          {rules.length > SHOWN && <p className="rules-more">全 {rules.length} 件を「記録」で見られます</p>}
        </div>
      )}
    </section>
  )
}
