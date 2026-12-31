import type { ReactNode } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { expect, test } from 'vitest'
import { engineName } from '../arena/format'
import type { ArenaState } from '../arena/state'
import { attackPlan, defensePlan, event, overblock, play, rule, score, started, traffic } from '../arena/testData'
import type { Llm, MatchResult, Status } from '../arena/types'
import { AttackSide, Verdict } from './AttackSide'
import { Cutin } from './Cutin'
import { DefenseLog } from './DefenseLog'
import { DefenseSide } from './DefenseSide'
import { Momentum } from './Momentum'
import { RoundTable } from './Records'
import { Result } from './Result'
import { RulesPanel } from './RulesPanel'
import { StartForm, type Options } from './StartForm'
import { Rates } from './StatusBar'

/** 画面に出る文字だけを比べる。数と単位の間の、改行させない空白は、ふつうの空白とみなす。 */
const show = (node: ReactNode) => renderToStaticMarkup(node).replaceAll('\u00a0', ' ')
const text = (node: ReactNode) => show(node).replace(/<[^>]+>/g, '')
const defense = (state: ArenaState) => text(<DefenseSide state={state} limit={120} />)

test('過剰遮断を、合図・防衛側・誤検知率・形勢・成績表・記録のすべてで知らせる', () => {
  const over = score({ round: 2, score: -100, attacker_score: 100, overblocked: true, benign_total: 20, benign_blocked: 5, false_positive: 0.25 })
  const cutin = show(<Cutin cue={{ kind: 'overblock', overblock, at: 0 }} rounds={3} engine="" />)
  expect(cutin).toContain('role="alert"')
  expect(cutin).toContain('過剰遮断')
  expect(cutin).toContain('正常な通信 20 件中 5 件を止めた')
  const side = defense(play([started, event('defense_planned', defensePlan()), event('overblock', overblock)]))
  expect(side).toContain('過剰遮断')
  expect(side).toContain('R1 を取り消し、直前のルールに戻した')
  expect(show(<Rates live={over} />)).toContain('is-over')
  expect(show(<Rates live={score()} />)).not.toContain('is-over')
  expect(show(<Momentum rounds={[over]} total={3} />)).toContain('過剰遮断：攻撃 100点、防衛 −100点')
  expect(text(<RoundTable rounds={[over]} />)).toContain('過剰遮断')
  expect(text(<DefenseLog items={[{ kind: 'overblock', overblock }]} />)).toContain('R1 を取り消し')
})

test('防衛側の記録に、追加・取り下げ・不採用と、LLM を使えなかった理由が出る', () => {
  const plan = defensePlan({ source: 'fallback', note: '回答の JSON が壊れています' })
  const log = text(<DefenseLog items={[{ kind: 'plan', plan, added: [rule] }]} />)
  for (const part of ['＋ R1', '取り下げ', 'R0', '不採用', 'RE2 で使えない正規表現です', '回答の JSON が壊れています']) expect(log).toContain(part)
  const side = defense(play([started, event('defense_planned', plan)]))
  for (const part of ['取り下げ R0', '不採用 1 件', '代替ロジック', '回答の JSON が壊れています']) expect(side).toContain(part)
})

test('攻撃側に、作戦と LLM を使えなかった理由が出る。考えている間は、最長の秒数を示す', () => {
  const planning = [started, event('phase', { round: 1, name: 'planning' })]
  expect(text(<AttackSide state={play(planning)} limit={120} />)).toContain('最長 120 秒')
  const answered = play([...planning, event('attack_planned', attackPlan({ source: 'fallback', note: '時間切れです' }))])
  const side = text(<AttackSide state={answered} limit={120} />)
  for (const part of ['検索へのSQL風の入力', '12件', 'まず検索を試す', '代替ロジック', '時間切れです']) expect(side).toContain(part)
  expect(side).not.toContain('最長')
})

test('通信の結果を、色だけでなく言葉でも示す', () => {
  expect(text(<Verdict request={traffic()} />)).toBe('突破')
  expect(text(<Verdict request={traffic({ blocked_by: 'R1' })} />)).toBe('遮断 R1')
  expect(text(<Verdict request={traffic({ sender: 'benign', blocked_by: 'R1' })} />)).toBe('誤遮断')
})

test('正常な通信を遮断したルールは、件数で分かる', () => {
  const hits = { R1: { attack: 3, benign: 2 } }
  const panel = text(<RulesPanel ruleset={{ version: 1, rules: [rule] }} hits={hits} />)
  expect(panel).toContain('攻撃を 3 件遮断')
  expect(panel).toContain('正常も 2 件遮断')
  expect(defense({ ...play([started, event('defense_planned', defensePlan())]), hits })).toContain('正常も 2 件遮断')
})

const finish = (over: Partial<MatchResult> = {}, defender_score = 70, attacker_score = 30, rounds = 2) => {
  const summary = { ...score(), rounds, defender_score, attacker_score, overblock_rounds: [] }
  const result: MatchResult = { status: 'finished', error: '', summary, report_id: 'x', integrity: { ok: true, checked: ['waf'], changed: [] }, ...over }
  return text(<Result result={result} rounds={[]} total={3} onRecords={() => {}}>{null}</Result>)
}

test('コードの改ざんと途中の終了を、結果発表で知らせる', () => {
  const broken = finish({ status: 'error', error: 'WAF の記録が足りません', integrity: { ok: false, checked: ['waf'], changed: ['waf'] } })
  for (const part of ['エラーで中断しました', '信頼できません', 'WAF の記録が足りません']) expect(broken).toContain(part)
  expect(finish()).not.toContain('信頼できません')
})

test('勝利と呼ぶのは、最後まで戦った試合だけ', () => {
  expect(finish()).toContain('防衛AIの勝利')
  expect(finish({}, 20, 80)).toContain('攻撃AIの勝利')
  expect(finish({}, 50, 50)).toContain('引き分け')
  expect(finish({ status: 'stopped' })).toContain('防衛AIがリード')
  expect(finish({ status: 'stopped' }, 0, 0, 0)).toContain('勝敗なし')
})

const LOCAL: Llm = { provider: 'lmstudio', ready: true, label: 'LM Studio', model: 'google/m', detail: '' }
const CLAUDE: Llm = { provider: 'claude', ready: true, label: 'Claude Code', model: 'sonnet', detail: '' }
const NOT_READY: Llm = { ready: false, detail: '接続できません' }

test('選んだ考える AI と、使えない時の理由と代替ロジックを示す', () => {
  const form = (engine: Options['engine'], engines: Partial<Status['engines']> = {}, rounds = '') => {
    const limits = { default_rounds: 10, max_rounds: 30, attacks_per_round: 60, benign_per_round: 40, llm_timeout: 120 }
    const status: Status = { running: false, engines: { local: LOCAL, claude: CLAUDE, ...engines }, limits }
    return text(<StartForm status={status} pending={false} label="試合開始" options={{ rounds, seed: '', engine }} onChange={() => {}} onStart={() => {}} />)
  }
  expect(form('local')).toContain('LM Studio（google/m）が戦います')
  expect(form('local')).not.toContain('Anthropic')
  expect(form('local', { local: NOT_READY })).toContain('接続できません。代替ロジックで動きます')
  expect(form('off')).toContain('LLMを使わず')
  // PC の外へ送ることと、利用枠を使う回数を、始める前に知らせる
  expect(form('claude')).toContain('Claude Code（sonnet）が戦います。この試合で最大19回の質問を Anthropic に送り、Claude の利用枠を使います')
  expect(form('claude', {}, '3')).toContain('最大5回')
  expect(form('claude', { claude: NOT_READY })).toContain('接続できません。代替ロジックで動きます')
})

test('対戦の画面に、戦っているモデルの名前を出す', () => {
  expect(engineName(LOCAL)).toBe('m')
  expect(engineName(CLAUDE)).toBe('Claude Sonnet')
  expect(engineName({ ...CLAUDE, model: 'claude-haiku-5-5' })).toBe('claude-haiku-5-5')
  expect(engineName(NOT_READY)).toBe('代替ロジック')
})
