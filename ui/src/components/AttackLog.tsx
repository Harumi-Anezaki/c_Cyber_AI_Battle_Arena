import { memo } from 'react'
import { actionDetail, payloadOf, sourceLabel } from '../arena/format'
import type { AttackItem } from '../arena/state'
import type { AttackPlan, Traffic } from '../arena/types'
import { Verdict } from './AttackSide'

const PlanRow = memo(function PlanRow({ plan }: { plan: AttackPlan }) {
  return (
    <li className="plan-row">
      <p className="plan-title">第{plan.round}ラウンドの作戦 <span className="tag">{sourceLabel(plan.source)}</span></p>
      {plan.reason && <p className="plan-reason">{plan.reason}</p>}
      <ul className="plan-actions">
        {plan.actions.map((action, i) => <li key={i}><strong>{action.title}</strong><br />{actionDetail(action)}</li>)}
      </ul>
      {plan.note && <p className="plan-note">LLMを使えなかった理由: {plan.note}</p>}
    </li>
  )
})

const RequestRow = memo(function RequestRow({ request }: { request: Traffic }) {
  return (
    <li className="request-row">
      <Verdict request={request} />
      <span className="request-path">{request.method} {request.path}{request.sender === 'benign' && `（${request.blocked_by} が正常な通信を遮断）`}</span>
      <code title={payloadOf(request)}>{payloadOf(request)}</code>
    </li>
  )
})

export function AttackLog({ items }: { items: AttackItem[] }) {
  return (
    <section className="card log-card">
      <h3><i className="key is-attack" aria-hidden="true" />攻撃側の記録</h3>
      {items.length === 0 && <p className="empty">試合を始めると、攻撃側の作戦と通信がここに流れます。</p>}
      <ol className="log" tabIndex={0} aria-label="攻撃側の記録（新しい順）">
        {items.map((item) => (item.kind === 'plan'
          ? <PlanRow key={`plan-${item.plan.round}`} plan={item.plan} />
          : <RequestRow key={item.request.id} request={item.request} />))}
      </ol>
    </section>
  )
}
