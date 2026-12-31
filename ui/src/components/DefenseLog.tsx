import { memo } from 'react'
import { points, sourceLabel } from '../arena/format'
import type { DefenseItem } from '../arena/state'

type PlanItem = Extract<DefenseItem, { kind: 'plan' }>
type OverblockItem = Extract<DefenseItem, { kind: 'overblock' }>

const PlanRow = memo(function PlanRow({ item: { plan, added } }: { item: PlanItem }) {
  const nothing = added.length === 0 && plan.removed.length === 0 && plan.rejected.length === 0
  return (
    <li className="plan-row">
      <p className="plan-title">第{plan.round}ラウンドの分析 <span className="tag">{sourceLabel(plan.source)}</span></p>
      <p className="plan-reason">{plan.analysis}</p>
      <ul className="changes">
        {added.map((rule) => (
          <li key={rule.id}><strong>＋ {rule.id}</strong> <code>{rule.text}</code>
            {rule.reason && <span className="why">{rule.reason}</span>}</li>
        ))}
        {plan.removed.length > 0 && <li><strong>－ 取り下げ</strong> {plan.removed.join('、')}</li>}
        {plan.rejected.map((item, i) => (
          <li key={i}><strong>× 不採用</strong> <code>{String(item.draft.pattern ?? item.draft.type ?? '')}</code>
            <span className="why">{item.why}</span></li>
        ))}
        {nothing && <li>ルールの変更なし</li>}
      </ul>
      {plan.note && <p className="plan-note">LLMを使えなかった理由: {plan.note}</p>}
    </li>
  )
})

function OverblockRow({ item: { overblock: o } }: { item: OverblockItem }) {
  return (
    <li className="plan-row is-critical">
      <p className="plan-title">✕ 第{o.round}ラウンドで過剰遮断</p>
      <p className="plan-reason">
        正常な通信 {o.benign_total} 件中 {o.benign_blocked} 件を遮断したため、{points(o.score)} 点に確定。
        {o.revoked.join('、')} を取り消し、直前のルールに戻した。
      </p>
    </li>
  )
}

export function DefenseLog({ items }: { items: DefenseItem[] }) {
  return (
    <section className="card log-card">
      <h3><i className="key is-defense" aria-hidden="true" />防衛側の記録</h3>
      {items.length === 0 && <p className="empty">ラウンドが終わるたびに、防衛側の分析と新しいルールがここに並びます。</p>}
      <ol className="log" tabIndex={0} aria-label="防衛側の記録（新しい順）">
        {items.map((item) => (item.kind === 'plan'
          ? <PlanRow key={`plan-${item.plan.round}`} item={item} />
          : <OverblockRow key={`over-${item.overblock.round}`} item={item} />))}
      </ol>
    </section>
  )
}
