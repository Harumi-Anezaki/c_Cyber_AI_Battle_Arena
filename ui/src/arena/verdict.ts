import type { Score, Summary } from './types'

export type Winner = 'attack' | 'defense' | 'draw' | 'none'
type Points = Pick<Score, 'score' | 'attacker_score'>

/** 形勢。-1 = 攻撃側が圧倒、0 = 互角、1 = 防衛側が圧倒。得点の差から決める（採点には使わない）。 */
export const balanceOf = (points: Points | null) =>
  (points ? Math.max(-1, Math.min(1, (points.score - points.attacker_score) / 100)) : 0)

/** 防衛側の陣地の割合（0〜1）。 */
export const shareOf = (points: Points | null) => (balanceOf(points) + 1) / 2

/** そのラウンドで優勢だった側。 */
export function leaderOf(points: Points): Exclude<Winner, 'none'> {
  const balance = balanceOf(points)
  if (balance === 0) return 'draw'
  return balance > 0 ? 'defense' : 'attack'
}

/** 試合の勝者。平均点の高いほうとする。 */
export function winnerOf({ rounds, defender_score, attacker_score }: Summary): Winner {
  if (!rounds) return 'none'
  if (defender_score === attacker_score) return 'draw'
  return defender_score > attacker_score ? 'defense' : 'attack'
}

/** 1 ラウンドの判定を、ひとことで表す。 */
export function judge(score: Score): string {
  if (score.overblocked) return '過剰遮断'
  if (score.detection === 1 && score.benign_blocked === 0) return '完封'
  return { attack: '攻撃優勢', defense: '防衛優勢', draw: '互角' }[leaderOf(score)]
}
