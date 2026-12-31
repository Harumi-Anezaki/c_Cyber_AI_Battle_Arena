// テストだけで使う見本
import { applyEvent, initialState, type ArenaState } from './state'
import type { ArenaEvent, AttackPlan, DefensePlan, Overblock, Rule, Score, Traffic } from './types'

export const score = (changes: Partial<Score> = {}): Score => ({
  round: 1, score: 50, attacker_score: 50, detection: 0.5, false_positive: 0, attack_total: 10, attack_blocked: 5,
  benign_total: 40, benign_blocked: 0, overblocked: false, overblock_at: null, ...changes,
})

export const traffic = (changes: Partial<Traffic> = {}): Traffic => ({
  id: 'a', round: 1, sender: 'attack', at: 0, client_ip: '203.0.113.10', method: 'GET', path: '/api/search', query: 'q=x',
  body: '', status: 200, blocked_by: null, signals: [], score: score(), ...changes,
})

export const rule: Rule = { id: 'R1', type: 'ip_block', text: '0.0.0.0/0 からの通信を遮断', reason: '全部止める', source: 'llm', added_round: 1 }

export const attackPlan = (changes: Partial<AttackPlan> = {}): AttackPlan => ({
  round: 1, source: 'llm', note: '', reason: 'まず検索を試す', actions: [
    { scenario: 'sqli', title: '検索へのSQL風の入力', encoding: 'plain', requests: 12, source: 'spread', ip_spread: 3, client: 'browser' },
  ], ...changes,
})

export const defensePlan = (changes: Partial<DefensePlan> = {}): DefensePlan => ({
  round: 1, source: 'llm', note: '', analysis: '分析の文', added: ['R1'], removed: ['R0'],
  rejected: [{ draft: { type: 'regex', pattern: '(?=x)' }, why: 'RE2 で使えない正規表現です' }], ruleset: { version: 1, rules: [rule] }, ...changes,
})

export const overblock: Overblock = { round: 2, benign_total: 20, benign_blocked: 5, score: -100, revoked: ['R1'], ruleset: { version: 2, rules: [] } }

let id = 0
export const event = (type: string, data: unknown, ts = 0) => ({ id: ++id, ts, type, data }) as unknown as ArenaEvent
export const started = event('match_started', { match_id: 'm', rounds: 3, seed: 1, llm: { ready: true, label: 'LM Studio', model: 'google/m', detail: '' } })
export const play = (events: ArenaEvent[], from: ArenaState = initialState) => events.reduce(applyEvent, from)
