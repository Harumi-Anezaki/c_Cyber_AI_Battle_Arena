import { LEVELS, levelOf } from './levels'
import type {
  ArenaEvent, AttackPlan, DefensePlan, Llm, MatchResult, Overblock, Rule, Ruleset, Score, Traffic,
} from './types'

export type Phase = 'idle' | 'planning' | 'fighting' | 'judging' | 'analyzing' | 'finished'
export type AttackItem = { kind: 'plan'; plan: AttackPlan } | { kind: 'request'; request: Traffic }
export type DefenseItem =
  | { kind: 'plan'; plan: DefensePlan; added: Rule[] }
  | { kind: 'overblock'; overblock: Overblock }
export interface Hits { attack: number; benign: number }

/** 画面いっぱいに出す合図。at は、そのきっかけになった出来事の時刻（秒）。 */
export type Cue = { at: number } & (
  | { kind: 'intro' | 'fight' }
  | { kind: 'round'; round: number }
  | { kind: 'judge'; score: Score }
  | { kind: 'overblock'; overblock: Overblock }
)

export interface ArenaState {
  match: { id: string; rounds: number; seed: number; llm: Llm } | null
  phase: Phase
  since: number // いまの段階が始まった時刻（秒）
  round: number
  live: Score | null // いま進行中か、直前に終わったラウンドの成績
  rounds: Score[] // 終わったラウンド
  breaches: number[] // このラウンドで攻撃が通った件数。標的の機能ごと
  attackPlan: AttackPlan | null // 最新の作戦
  attackLog: AttackItem[] // 新しい順。攻撃のほか、止められた正常な通信も載せる
  defenseLog: DefenseItem[] // 新しい順
  ruleset: Ruleset
  hits: Record<string, Hits>
  cue: Cue | null
  result: MatchResult | null
}

const LOG_LIMIT = 300
const NO_BREACH = LEVELS.map(() => 0)

export const initialState: ArenaState = {
  match: null, phase: 'idle', since: 0, round: 0, live: null, rounds: [], breaches: NO_BREACH, attackPlan: null,
  attackLog: [], defenseLog: [], ruleset: { version: 0, rules: [] }, hits: {}, cue: null, result: null,
}

function addTraffic(state: ArenaState, request: Traffic): ArenaState {
  const { blocked_by: rule, sender } = request
  const before = (rule && state.hits[rule]) || { attack: 0, benign: 0 }
  const level = sender === 'attack' && !rule ? levelOf(request.path) : -1
  return {
    ...state,
    live: request.score,
    hits: rule ? { ...state.hits, [rule]: { ...before, [sender]: before[sender] + 1 } } : state.hits,
    breaches: level < 0 ? state.breaches : state.breaches.map((count, i) => (i === level ? count + 1 : count)),
    attackLog: sender === 'attack' || rule
      ? [{ kind: 'request' as const, request }, ...state.attackLog].slice(0, LOG_LIMIT)
      : state.attackLog,
  }
}

export function applyEvent(state: ArenaState, event: ArenaEvent): ArenaState {
  const at = event.ts
  switch (event.type) {
    case 'match_started': {
      const { match_id, rounds, seed, llm } = event.data
      return { ...initialState, match: { id: match_id, rounds, seed, llm }, phase: 'planning', since: at, cue: { kind: 'intro', at } }
    }
    case 'phase': {
      const { name: phase, round } = event.data
      const next = { ...state, phase, round, since: at }
      // 第1ラウンドの頭は、対戦の紹介と重なるので出さない
      return phase === 'planning' && round > 1 ? { ...next, cue: { kind: 'round', round, at } } : next
    }
    case 'attack_planned':
      return {
        ...state, attackPlan: event.data,
        attackLog: [{ kind: 'plan' as const, plan: event.data }, ...state.attackLog].slice(0, LOG_LIMIT),
      }
    case 'round_started':
      return { ...state, phase: 'fighting', since: at, round: event.data.round, live: null, breaches: NO_BREACH, cue: { kind: 'fight', at } }
    case 'traffic':
      return addTraffic(state, event.data)
    case 'overblock':
      return {
        ...state,
        ruleset: event.data.ruleset,
        defenseLog: [{ kind: 'overblock', overblock: event.data }, ...state.defenseLog],
        cue: { kind: 'overblock', overblock: event.data, at },
      }
    case 'round_finished':
      return { ...state, phase: 'judging', since: at, live: event.data, rounds: [...state.rounds, event.data], cue: { kind: 'judge', score: event.data, at } }
    case 'defense_planned': {
      const added = event.data.ruleset.rules.filter((rule) => event.data.added.includes(rule.id))
      return {
        ...state,
        ruleset: event.data.ruleset,
        defenseLog: [{ kind: 'plan', plan: event.data, added }, ...state.defenseLog],
      }
    }
    case 'match_finished':
      return { ...state, phase: 'finished', since: at, cue: null, result: event.data }
    default:
      return state // 新しい種類の出来事が増えても、画面は止めない
  }
}

/** どちらの AI が考えているところか。答えが出たら null。 */
export function thinkingSide(state: ArenaState): 'attack' | 'defense' | null {
  if (state.phase === 'planning') return state.attackPlan?.round === state.round ? null : 'attack'
  if (state.phase !== 'analyzing') return null
  const latest = state.defenseLog[0]
  return latest?.kind === 'plan' && latest.plan.round === state.round ? null : 'defense'
}

export function averageScore(rounds: Score[], pick: (score: Score) => number): number {
  return rounds.length ? rounds.reduce((sum, score) => sum + pick(score), 0) / rounds.length : 0
}
