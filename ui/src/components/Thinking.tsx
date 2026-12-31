import { useElapsed } from '../arena/clock'

/** AI が考えている間の表示。長く待つことがあるので、動いていることと、最長の秒数を見せる。 */
export function Thinking({ text, since, limit }: { text: string; since: number; limit: number }) {
  const seconds = useElapsed(since)
  return (
    <div className="thinking">
      <p className="thinking-text">{text}</p>
      <p className="thinking-time"><b>{seconds}</b>秒</p>
      <div className="thinking-bar"><i style={{ width: `${Math.min(100, (seconds / limit) * 100)}%` }} /></div>
      <small>最長 {limit} 秒。間に合わなければ、代替ロジックで続けます。</small>
    </div>
  )
}
