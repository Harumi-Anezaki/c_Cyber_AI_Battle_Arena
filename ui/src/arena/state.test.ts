import { describe, expect, it } from 'vitest'
import { levelOf } from './levels'
import { applyEvent, averageScore, initialState, thinkingSide } from './state'
import { attackPlan, defensePlan, event, overblock, play, rule, score, started, traffic } from './testData'

const fighting = [started, event('phase', { round: 1, name: 'planning' }), event('attack_planned', attackPlan()), event('round_started', { round: 1, ruleset_version: 0 })]

describe('applyEvent', () => {
  it('攻撃と、止められた正常な通信だけをログに載せ、ルールごとの遮断件数は両方を数える', () => {
    const state = play([
      started, event('round_started', { round: 1, ruleset_version: 0 }), event('traffic', traffic({ sender: 'benign' })),
      event('traffic', traffic()), event('traffic', traffic({ blocked_by: 'R1' })), event('traffic', traffic({ sender: 'benign', blocked_by: 'R1' })),
    ])
    expect(state.attackLog.map((item) => item.kind === 'request' && [item.request.sender, item.request.blocked_by]))
      .toEqual([['benign', 'R1'], ['attack', 'R1'], ['attack', null]])
    expect(state.hits).toEqual({ R1: { attack: 1, benign: 1 } })
    expect(state.phase).toBe('fighting')
  })

  it('通った攻撃だけを、標的の機能ごとに数える。次のラウンドで 0 に戻す', () => {
    const state = play([
      ...fighting, event('traffic', traffic()), event('traffic', traffic({ path: '/admin/users' })), event('traffic', traffic({ path: '/admin/users' })),
      event('traffic', traffic({ blocked_by: 'R1' })), event('traffic', traffic({ sender: 'benign' })), event('traffic', traffic({ path: '/unknown' })),
    ])
    expect(state.breaches).toEqual([0, 1, 0, 2])
    expect(play([event('round_started', { round: 2, ruleset_version: 1 })], state).breaches).toEqual([0, 0, 0, 0])
  })

  it('過剰遮断では、その場でルールを差し替えて防衛ログに残す', () => {
    const state = play([started, event('defense_planned', defensePlan()), event('overblock', overblock)])
    expect(state.ruleset).toEqual({ version: 2, rules: [] })
    expect(state.defenseLog.map((item) => item.kind)).toEqual(['overblock', 'plan'])
  })

  it('新しい試合が始まると、前の試合の表示を消す', () => {
    const state = play([started, event('traffic', traffic()), event('round_finished', score()), event('match_finished', {}), started])
    expect([state.attackLog, state.rounds, state.result]).toEqual([[], [], null])
    expect(state.breaches).toEqual([0, 0, 0, 0])
  })

  it('ログは増え続けない', () => {
    const many = Array.from({ length: 900 }, () => event('traffic', traffic()))
    expect(play([started, ...many]).attackLog.length).toBe(300)
  })

  it('知らない種類の出来事では、状態を変えない', () => {
    expect(applyEvent(initialState, event('future_event', {}))).toBe(initialState)
  })
})

it('段階と、画面いっぱいの合図は、試合の流れの順に変わる', () => {
  const steps: [string, unknown, string, string | undefined][] = [
    ['match_started', started.data, 'planning', 'intro'],
    ['phase', { round: 1, name: 'planning' }, 'planning', 'intro'], // 対戦の紹介に、第1ラウンドの合図を重ねない
    ['round_started', { round: 1, ruleset_version: 0 }, 'fighting', 'fight'],
    ['overblock', overblock, 'fighting', 'overblock'],
    ['round_finished', score(), 'judging', 'judge'],
    ['phase', { round: 1, name: 'analyzing' }, 'analyzing', 'judge'],
    ['phase', { round: 2, name: 'planning' }, 'planning', 'round'],
    ['match_finished', {}, 'finished', undefined],
  ]
  let state = initialState
  for (const [type, data, phase, cue] of steps) {
    state = applyEvent(state, event(type, data))
    expect([type, state.phase, state.cue?.kind]).toEqual([type, phase, cue])
  }
})

it('考えている側は、答えが届くまでのあいだだけ示す', () => {
  const planning = play(fighting.slice(0, 2))
  expect(thinkingSide(planning)).toBe('attack')
  expect(thinkingSide(play(fighting.slice(2, 3), planning))).toBeNull()
  const analyzing = play([...fighting, event('round_finished', score()), event('phase', { round: 1, name: 'analyzing' })])
  expect(thinkingSide(analyzing)).toBe('defense')
  const answered = play([event('defense_planned', defensePlan({ ruleset: { version: 1, rules: [rule] } }))], analyzing)
  expect(thinkingSide(answered)).toBeNull()
  expect(thinkingSide(play([event('phase', { round: 2, name: 'planning' })], answered))).toBe('attack') // 前のラウンドの答えと取り違えない
})

it('平均点は、終わったラウンドだけで計算する', () => {
  expect(averageScore([], (s) => s.score)).toBe(0)
  expect(averageScore([score({ score: 50 }), score({ score: -100 })], (s) => s.score)).toBe(-25)
})

it('通信の宛先から、標的の機能を決める', () => {
  expect(['/api/login', '/api/search', '/api/settings', '/admin', '/admin/users', '/administrator', '/'].map(levelOf)).toEqual([0, 1, 2, 3, 3, -1, -1])
})
