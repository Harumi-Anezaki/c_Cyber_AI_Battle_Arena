import { memo } from 'react'
import { actionDetail, payloadOf, tidy } from '../arena/format'
import { thinkingSide, type ArenaState } from '../arena/state'
import type { AttackPlan, Traffic } from '../arena/types'
import { Thinking } from './Thinking'

const FEED = 9

const Plan = memo(function Plan({ plan }: { plan: AttackPlan }) {
  return (
    <div className="brief" key={plan.round}>
      {plan.reason && <p className="brief-text">{tidy(plan.reason)}</p>}
      <ul className="actions">
        {plan.actions.map((action, i) => (
          <li key={i} style={{ '--i': i } as React.CSSProperties}>
            <b>{action.requests}<small>件</small></b>
            <p><strong>{action.title}</strong><small>{actionDetail(action, false)}</small></p>
          </li>
        ))}
      </ul>
      {plan.note && <p className="brief-note">LLMを使えなかった理由: {plan.note}</p>}
    </div>
  )
})

/** 通信 1 件の結果。突破 = 標的に届いた攻撃、誤遮断 = WAF が止めた正常な通信。 */
export function Verdict({ request }: { request: Traffic }) {
  if (request.sender === 'benign') return <span className="tag is-warn"><i>誤遮断</i></span>
  return request.blocked_by === null
    ? <span className="tag is-attack"><i>突破</i></span>
    : <span className="tag is-defense"><i>遮断 {request.blocked_by}</i></span>
}

const Row = memo(function Row({ request }: { request: Traffic }) {
  return (
    <li>
      <Verdict request={request} />
      <span className="feed-path">{request.path}</span>
      <code>{payloadOf(request)}</code>
    </li>
  )
})

export function AttackSide({ state, limit }: { state: ArenaState; limit: number }) {
  const plan = state.attackPlan
  const thinking = thinkingSide(state) === 'attack'
  const feed = state.attackLog.flatMap((item) => (item.kind === 'request' && item.request.round === state.round ? [item.request] : [])).slice(0, FEED)
  return (
    <section className="side is-attack" aria-label="攻撃側の作戦と通信">
      <div className="head"><h2>作戦</h2>{!thinking && plan?.source === 'fallback' && state.match?.llm.ready && <span className="head-note">代替ロジック</span>}</div>
      {thinking
        ? <Thinking text="攻め方を考えています" since={state.since} limit={limit} />
        : plan && <Plan plan={plan} />}
      <ol className="feed">{feed.map((request) => <Row key={request.id} request={request} />)}</ol>
    </section>
  )
}
