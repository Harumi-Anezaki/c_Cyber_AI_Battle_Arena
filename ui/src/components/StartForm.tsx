import type { FormEvent } from 'react'
import type { Engine, Status } from '../arena/types'
import type { StartOptions } from '../arena/useArena'

type Choice = Engine | 'off'
export interface Options { rounds: string; seed: string; engine: Choice }

interface Props {
  status: Status | null
  pending: boolean
  label: string
  options: Options
  onChange: (options: Options) => void
  onStart: (options: StartOptions) => void
}

function EngineState({ status, engine, rounds }: { status: Status | null; engine: Choice; rounds: number }) {
  if (!status) return <p className="llm">アリーナに接続しています…</p>
  if (engine === 'off') return <p className="llm">LLMを使わず、決まった手順（代替ロジック）どうしで戦います。</p>
  const { ready, label, model, detail } = status.engines[engine]
  if (!ready) return <p className="llm"><i className="lamp is-warn" aria-hidden="true">!</i>{detail}。代替ロジックで動きます。</p>
  // 最後のラウンドの後は分析しないので、考える回数はラウンド数の 2 倍より 1 回少ない
  const note = engine === 'claude'
    ? `この試合で最大${rounds * 2 - 1}回の質問を Anthropic に送り、Claude の利用枠を使います。`
    : `1ラウンドに2回考え、1回は最長${status.limits.llm_timeout}秒です。`
  return <p className="llm"><i className="lamp is-good" aria-hidden="true">✓</i>{label}（{model}）が戦います。{note}</p>
}

export function StartForm({ status, pending, label, options, onChange, onStart }: Props) {
  const { rounds, seed, engine } = options
  const limits = status?.limits
  const count = Number(rounds || limits?.default_rounds || 10)
  const choices: [Choice, string][] = [['local', status?.engines.local.label ?? 'LM Studio'], ['claude', 'Claude Code'], ['off', '使わない']]
  const submit = (event: FormEvent) => {
    event.preventDefault()
    onStart({ rounds: count, seed: seed === '' ? null : Number(seed), use_llm: engine !== 'off', engine: engine === 'claude' ? 'claude' : 'local' })
  }
  return (
    <form className="start" onSubmit={submit}>
      <div className="start-row">
        <label className="field">ラウンド数
          <input type="number" min={1} max={limits?.max_rounds ?? 30} placeholder={String(limits?.default_rounds ?? 10)}
            value={rounds} onChange={(e) => onChange({ ...options, rounds: e.target.value })} />
        </label>
        <label className="field">乱数シード
          <input type="number" min={0} max={2147483647} placeholder="自動" value={seed} onChange={(e) => onChange({ ...options, seed: e.target.value })} />
        </label>
        <div className="engine" role="radiogroup" aria-labelledby="engine-label">
          <span id="engine-label">考えるAI</span>
          <div className="engine-choices">
            {choices.map(([value, name]) => (
              <label key={value}>{name}
                <input type="radio" name="engine" value={value} checked={engine === value} onChange={() => onChange({ ...options, engine: value })} />
              </label>
            ))}
          </div>
        </div>
        <button type="submit" className="go" disabled={!status || pending}><span>{label}</span></button>
      </div>
      <EngineState status={status} engine={engine} rounds={Math.max(1, count)} />
    </form>
  )
}
