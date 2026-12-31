import { lazy, Suspense, useMemo, useState } from 'react'
import { useCue } from './arena/clock'
import { engineName } from './arena/format'
import { thinkingSide, type ArenaState } from './arena/state'
import { useArena } from './arena/useArena'
import { balanceOf, winnerOf } from './arena/verdict'
import { AttackSide } from './components/AttackSide'
import { Cutin } from './components/Cutin'
import { DefenseSide } from './components/DefenseSide'
import { Records } from './components/Records'
import { Result } from './components/Result'
import { Scoreboard } from './components/Scoreboard'
import { StartForm, type Options } from './components/StartForm'
import { StatusBar } from './components/StatusBar'
import { Title } from './components/Title'
import type { StageView } from './stage/arena'

// 3D の部品は大きいので、文字を先に出す
const Stage = lazy(() => import('./stage/Stage').then((module) => ({ default: module.Stage })))
const LLM_TIMEOUT = 120 // 審判と連絡が取れるまでの仮の値
const BURNING = [12, 12, 12, 12] // 攻撃側が勝った時は、塔の全段を熱くする

function stageView(state: ArenaState): StageView {
  const winner = state.result ? winnerOf(state.result.summary) : 'none'
  const { summary } = state.result ?? {}
  return {
    mode: state.phase === 'idle' ? 'title' : state.phase === 'finished' ? 'result' : 'match',
    scan: thinkingSide(state),
    active: state.phase === 'fighting',
    rules: state.ruleset.rules,
    balance: balanceOf(summary ? { score: summary.defender_score, attacker_score: summary.attacker_score } : state.live),
    overblocked: (state.phase === 'fighting' || state.phase === 'judging') && !!state.live?.overblocked,
    breaches: summary ? (winner === 'attack' ? BURNING : []) : state.breaches,
    winner: { attack: -1, defense: 1, draw: 0, none: 0 }[winner],
  }
}

export function App() {
  const { state, status, connected, error, pending, start, stop, subscribe } = useArena()
  const [options, setOptions] = useState<Options>({ rounds: '', seed: '', engine: 'local' })
  const [records, setRecords] = useState(false)
  const cue = useCue(state.cue)
  const view = useMemo(() => stageView(state), [state])
  const total = state.match?.rounds ?? 0
  const limit = status?.limits.llm_timeout ?? LLM_TIMEOUT
  const form = (label: string) => (
    <StartForm status={status} pending={pending} label={label} options={options} onChange={setOptions} onStart={(o) => void start(o)} />
  )
  return (
    <div className="arena" data-mode={view.mode}>
      <Suspense fallback={null}><Stage view={view} subscribe={subscribe} /></Suspense>
      {view.mode === 'title' && <Title>{form('試合開始')}</Title>}
      {view.mode === 'match' && (
        <>
          <Scoreboard state={state} />
          <AttackSide state={state} limit={limit} />
          <DefenseSide state={state} limit={limit} />
          <StatusBar live={state.live} rounds={state.rounds} total={total} stopping={pending} onStop={() => void stop()} onRecords={() => setRecords(true)} />
        </>
      )}
      {state.result && (
        <Result result={state.result} rounds={state.rounds} total={total} onRecords={() => setRecords(true)}>{form('もう一度')}</Result>
      )}
      <Cutin cue={cue} rounds={total} engine={state.match ? engineName(state.match.llm) : ''} />
      {records && <Records state={state} onClose={() => setRecords(false)} />}
      {!connected && view.mode !== 'title' && <p className="notice" role="status">アリーナに接続しています…</p>}
      {error && <p className="notice is-error" role="alert">{error}</p>}
    </div>
  )
}
