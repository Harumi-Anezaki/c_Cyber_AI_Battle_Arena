import type { ReactNode } from 'react'
import { points } from '../arena/format'
import type { MatchResult, Score } from '../arena/types'
import { winnerOf, type Winner } from '../arena/verdict'
import { Momentum } from './Momentum'
import { Rates } from './StatusBar'

const TITLES: Record<MatchResult['status'], string> = {
  finished: '試合終了', stopped: '途中で停止しました', timeout: '時間切れで終了しました', error: 'エラーで中断しました',
}
/** 最後まで戦わなかった試合は、勝利とは呼ばない。 */
function call(winner: Winner, finished: boolean): ReactNode {
  if (winner === 'none') return '勝敗なし'
  if (winner === 'draw') return finished ? '引き分け' : '互角'
  return <><b>{winner === 'attack' ? '攻撃AI' : '防衛AI'}</b>{finished ? 'の勝利' : 'がリード'}</>
}

interface Props { result: MatchResult; rounds: Score[]; total: number; onRecords: () => void; children: ReactNode }

export function Result({ result, rounds, total, onRecords, children }: Props) {
  const { summary: s, integrity, error, status } = result
  const winner = winnerOf(s)
  return (
    <main className={`result is-${winner}`} aria-live="polite">
      <p className="result-lead">{TITLES[status]}<small>{s.rounds} / {total} ラウンド</small></p>
      <h1>{call(winner, status === 'finished')}</h1>
      <div className="final">
        <p className="is-attack"><small>攻撃側の平均</small><b>{points(s.attacker_score)}</b></p>
        <p className="is-defense"><small>防衛側の平均</small><b>{points(s.defender_score)}</b></p>
      </div>
      {!integrity.ok && <p className="warning" role="alert">コードが試合中に変更されました（{integrity.changed.join('、')}）。結果は信頼できません。</p>}
      {error && <p className="warning" role="alert">{error}</p>}
      <div className="result-data">
        <Rates live={s} />
        <Momentum rounds={rounds} total={total} />
      </div>
      {children}
      <p className="result-links">
        <button type="button" className="tool" onClick={onRecords}>記録</button>
        <a className="tool" href="/api/report.md" download>レポート（Markdown）</a>
        <a className="tool" href="/api/report.json" download>レポート（JSON）</a>
      </p>
    </main>
  )
}
