import type { FormEvent } from 'react'
import type { Status } from '../arena/types'
import type { StartOptions } from '../arena/useArena'

export interface Options { rounds: string; seed: string; useLlm: boolean }

interface Props {
  status: Status | null
  pending: boolean
  label: string
  options: Options
  onChange: (options: Options) => void
  onStart: (options: StartOptions) => void
}

function LlmState({ status, useLlm }: { status: Status | null; useLlm: boolean }) {
  if (!status) return <p className="llm">アリーナに接続しています…</p>
  const { llm } = status
  if (!useLlm) return <p className="llm">LLMを使わず、決まった手順（代替ロジック）どうしで戦います。</p>
  return llm.ready
    ? <p className="llm"><i className="lamp is-good" aria-hidden="true">✓</i>{llm.label}（{llm.model}）が戦います。1ラウンドに2回考え、1回は最長{status.limits.llm_timeout}秒です。</p>
    : <p className="llm"><i className="lamp is-warn" aria-hidden="true">!</i>{llm.detail}。代替ロジックで動きます。</p>
}

export function StartForm({ status, pending, label, options, onChange, onStart }: Props) {
  const { rounds, seed, useLlm } = options
  const limits = status?.limits
  const submit = (event: FormEvent) => {
    event.preventDefault()
    onStart({ rounds: Number(rounds || limits?.default_rounds || 10), seed: seed === '' ? null : Number(seed), use_llm: useLlm })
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
        <label className="switch">LLMを使う
          <input type="checkbox" checked={useLlm} onChange={(e) => onChange({ ...options, useLlm: e.target.checked })} />
        </label>
        <button type="submit" className="go" disabled={!status || pending}><span>{label}</span></button>
      </div>
      <LlmState status={status} useLlm={useLlm} />
    </form>
  )
}
