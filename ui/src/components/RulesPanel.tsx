import { sourceLabel } from '../arena/format'
import type { Hits } from '../arena/state'
import type { Ruleset } from '../arena/types'

export function RulesPanel({ ruleset, hits }: { ruleset: Ruleset; hits: Record<string, Hits> }) {
  return (
    <section className="card">
      <div className="card-head">
        <h3>適用中のWAFルール</h3>
        <span>第{ruleset.version}版・{ruleset.rules.length}件</span>
      </div>
      {ruleset.rules.length === 0 && <p className="empty">まだルールはありません。すべての通信が標的に届きます。</p>}
      <ul className="rule-list">
        {ruleset.rules.map((rule) => {
          const hit = hits[rule.id] ?? { attack: 0, benign: 0 }
          return (
            <li key={rule.id}>
              <span className="rule-id">{rule.id}</span>
              <div>
                <code>{rule.text}</code>
                <p className="rule-meta">
                  {sourceLabel(rule.source)}・第{rule.added_round}ラウンドの後に追加・攻撃を {hit.attack} 件遮断
                  {hit.benign > 0 && <strong className="hurt">　! 正常も {hit.benign} 件遮断</strong>}
                </p>
              </div>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
