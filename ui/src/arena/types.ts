// 審判が送ってくる出来事の型。Python 側の arena/referee/match.py と対応している。

export type Side = 'attack' | 'benign'
export type Source = 'llm' | 'fallback'

export interface Score {
  round: number
  score: number
  attacker_score: number
  detection: number
  false_positive: number
  attack_total: number
  attack_blocked: number
  benign_total: number
  benign_blocked: number
  overblocked: boolean
  overblock_at: number | null
}

export interface Rule {
  id: string
  type: string
  text: string
  reason: string
  source: Source
  added_round: number
  spec?: { path_prefix?: string } // 守る機能。盾の高さを決める
}

export interface Ruleset {
  version: number
  rules: Rule[]
}

/** 考える AI。local は、この PC の中で動く LLM */
export type Engine = 'local' | 'claude'

export interface Llm {
  provider?: string
  ready: boolean
  label?: string
  model?: string
  detail: string
}

export interface AttackAction {
  scenario: string
  title: string
  encoding: string
  requests: number
  source: string
  ip_spread: number
  client: string
}

export interface AttackPlan {
  round: number
  source: Source
  note: string
  reason: string
  actions: AttackAction[]
}

export interface Traffic {
  id: string
  round: number
  sender: Side
  at: number
  client_ip: string
  method: string
  path: string
  query: string
  body: string
  status: number
  blocked_by: string | null
  signals: string[]
  score: Score
}

export interface DefensePlan {
  round: number
  source: Source
  note: string
  analysis: string
  added: string[]
  removed: string[]
  rejected: { draft: Record<string, unknown>; why: string }[]
  ruleset: Ruleset
}

export interface Overblock {
  round: number
  benign_total: number
  benign_blocked: number
  score: number
  revoked: string[]
  ruleset: Ruleset
}

export interface Summary {
  rounds: number
  defender_score: number
  attacker_score: number
  detection: number
  false_positive: number
  attack_total: number
  attack_blocked: number
  benign_total: number
  benign_blocked: number
  overblock_rounds: number[]
}

export interface MatchResult {
  status: 'finished' | 'stopped' | 'timeout' | 'error'
  error: string
  summary: Summary
  integrity: { ok: boolean; checked: string[]; changed: string[] }
  report_id: string
}

interface Payloads {
  match_started: { match_id: string; rounds: number; seed: number; llm: Llm }
  phase: { round: number; name: 'planning' | 'analyzing' }
  attack_planned: AttackPlan
  round_started: { round: number; ruleset_version: number }
  traffic: Traffic
  overblock: Overblock
  round_finished: Score
  defense_planned: DefensePlan
  match_finished: MatchResult
}

export type ArenaEvent = {
  [K in keyof Payloads]: { id: number; ts: number; type: K; data: Payloads[K] }
}[keyof Payloads]

export interface Status {
  running: boolean
  engines: Record<Engine, Llm>
  limits: { default_rounds: number; max_rounds: number; attacks_per_round: number; benign_per_round: number; llm_timeout: number }
}
