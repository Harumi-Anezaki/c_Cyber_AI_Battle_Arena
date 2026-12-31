import { useCallback, useEffect, useReducer, useRef, useState } from 'react'
import { applyEvent, initialState, type ArenaState } from './state'
import type { ArenaEvent, Engine, Status, Traffic } from './types'

const FLUSH_MS = 60
const RETRY_MS = 2_000
const STATUS_MS = 10_000
const FRESH_SEC = 3 // これより前の通信は、開き直した時に届く昔の分なので、弾として飛ばさない
// 観戦用の進め方。通信を流す秒数と、作戦・判定・ルールを見せる間（秒）
const PACE = { duration: 6, pause: 2 }

export interface StartOptions {
  rounds: number
  seed: number | null
  use_llm: boolean
  engine: Engine
}

async function post(path: string, body: unknown = {}): Promise<string> {
  try {
    const response = await fetch(path, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    })
    if (response.ok) return ''
    const detail = ((await response.json()) as { detail?: unknown }).detail
    return typeof detail === 'string' ? detail : '入力した値を確かめてください'
  } catch {
    return 'アリーナと通信できません。起動しているか確認してください'
  }
}

const RESET = 'reset'
type Queued = ArenaEvent | typeof RESET

const reduce = (current: ArenaState, items: Queued[]) =>
  items.reduce<ArenaState>((state, item) => (item === RESET ? initialState : applyEvent(state, item)), current)

export function useArena() {
  const [state, dispatch] = useReducer(reduce, initialState)
  const [status, setStatus] = useState<Status | null>(null)
  const [connected, setConnected] = useState(false)
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false) // 開始・停止の返事を待っている間
  const queue = useRef<Queued[]>([])
  const listeners = useRef(new Set<(request: Traffic) => void>())

  useEffect(() => {
    let source: EventSource
    let retry: ReturnType<typeof setTimeout>
    const connect = () => {
      source = new EventSource('/api/events')
      source.onopen = () => {
        // 審判は、いまの試合の出来事を最初から送る。アリーナが再起動していても、古い表示が残らない
        queue.current = [RESET]
        setConnected(true)
      }
      source.onmessage = (message: MessageEvent<string>) => {
        const event = JSON.parse(message.data) as ArenaEvent
        queue.current.push(event)
        if (event.type === 'traffic' && Date.now() / 1000 - event.ts < FRESH_SEC) for (const listen of listeners.current) listen(event.data)
      }
      source.onerror = () => {
        source.close()
        setConnected(false)
        retry = setTimeout(connect, RETRY_MS)
      }
    }
    connect()
    // 1 件ずつ描き直すと重いので、少しためてからまとめて反映する
    const timer = setInterval(() => {
      if (queue.current.length) dispatch(queue.current.splice(0))
    }, FLUSH_MS)
    return () => {
      source.close()
      clearTimeout(retry)
      clearInterval(timer)
    }
  }, [])

  const refresh = useCallback(async () => {
    try {
      const response = await fetch('/api/status')
      setStatus(response.ok ? ((await response.json()) as Status) : null)
    } catch {
      setStatus(null)
    }
  }, [])

  useEffect(() => {
    void refresh()
    const timer = setInterval(() => void refresh(), STATUS_MS)
    return () => clearInterval(timer)
  }, [refresh, state.phase, connected])

  /** 届いたばかりの通信を 1 件ずつ受け取る。戦場で弾を飛ばすのに使う。 */
  const subscribe = useCallback((listen: (request: Traffic) => void) => {
    listeners.current.add(listen)
    return () => void listeners.current.delete(listen)
  }, [])

  const order = useCallback(async (path: string, body?: object) => {
    setPending(true)
    setError(await post(path, body))
    await refresh()
    setPending(false)
  }, [refresh])
  const start = useCallback((options: StartOptions) => order('/api/match', { ...options, ...PACE }), [order])
  const stop = useCallback(() => order('/api/match/stop'), [order])

  return { state, status, connected, error, pending, start, stop, subscribe }
}
