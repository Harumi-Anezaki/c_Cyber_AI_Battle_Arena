import { expect, it } from 'vitest'
import { score } from './testData'
import type { Summary } from './types'
import { balanceOf, judge, leaderOf, shareOf, winnerOf } from './verdict'

it('形勢は、得点の差を −1〜1 に収めた値になる', () => {
  expect(balanceOf(null)).toBe(0)
  expect(balanceOf({ score: 100, attacker_score: 0 })).toBe(1)
  expect(balanceOf({ score: 40, attacker_score: 60 })).toBeCloseTo(-0.2)
  expect(balanceOf({ score: -100, attacker_score: 100 })).toBe(-1) // 過剰遮断では差が 200 点になる
  expect([shareOf(null), shareOf({ score: 75, attacker_score: 25 })]).toEqual([0.5, 0.75])
  expect([[60, 40], [40, 60], [50, 50]].map(([score = 0, attacker_score = 0]) => leaderOf({ score, attacker_score }))).toEqual(['defense', 'attack', 'draw'])
})

it('勝者は平均点の高いほう。1 ラウンドも終わっていなければ、勝敗を付けない', () => {
  const winner = (defender_score: number, attacker_score: number, rounds = 3) => winnerOf({ rounds, defender_score, attacker_score } as Summary)
  expect([winner(60, 40), winner(-10, 100), winner(50, 50), winner(0, 0, 0)]).toEqual(['defense', 'attack', 'draw', 'none'])
})

it('ラウンドの判定は、過剰遮断を最優先にする。完封は、正常な通信を 1 件も止めていない時だけ', () => {
  const points = (defender: number) => ({ score: defender, attacker_score: 100 - defender })
  expect(judge(score({ ...points(100), detection: 1, benign_blocked: 9, overblocked: true }))).toBe('過剰遮断')
  expect(judge(score({ ...points(100), detection: 1 }))).toBe('完封')
  expect(judge(score({ ...points(95), detection: 1, benign_blocked: 1 }))).toBe('防衛優勢')
  expect(judge(score(points(50)))).toBe('互角')
  expect(judge(score(points(30)))).toBe('攻撃優勢')
})
