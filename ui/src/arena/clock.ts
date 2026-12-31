import { useEffect, useState } from 'react'
import type { Cue } from './state'

const now = () => Date.now() / 1000

/** 合図を出しておく秒数。 */
const SECONDS: Record<Cue['kind'], number> = { intro: 2.3, round: 1.4, fight: 0.9, judge: 1.9, overblock: 2.8 }

/** いま出すべき合図。時間が過ぎた合図（画面を開き直した時に届く昔の分）は出さない。 */
export function useCue(cue: Cue | null): Cue | null {
  const [shown, setShown] = useState<Cue | null>(null)
  useEffect(() => {
    const left = cue ? SECONDS[cue.kind] - (now() - cue.at) : 0
    if (left < 0.3) return setShown(null)
    setShown(cue)
    const timer = setTimeout(() => setShown(null), left * 1000)
    return () => clearTimeout(timer)
  }, [cue])
  return shown
}

/** since からの秒数。考えている間の表示に使う。 */
export function useElapsed(since: number): number {
  const [time, setTime] = useState(now)
  useEffect(() => {
    const timer = setInterval(() => setTime(now()), 250)
    return () => clearInterval(timer)
  }, [])
  return Math.max(0, Math.floor(time - since))
}
