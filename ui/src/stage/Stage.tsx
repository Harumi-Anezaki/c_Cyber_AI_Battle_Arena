import { useEffect, useRef } from 'react'
import { LEVELS } from '../arena/levels'
import type { Traffic } from '../arena/types'
import { ArenaStage, type StageView } from './arena'

interface Props {
  view: StageView
  subscribe: (listen: (request: Traffic) => void) => () => void
}

export function Stage({ view, subscribe }: Props) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const labels = useRef<HTMLDivElement>(null)
  const stage = useRef<ArenaStage | null>(null)

  useEffect(() => {
    try {
      stage.current = new ArenaStage(canvas.current!, labels.current!, matchMedia('(prefers-reduced-motion: reduce)').matches)
    } catch {
      return // WebGL が使えない PC では、戦場なしで表示する
    }
    const stop = subscribe((request) => stage.current?.fire(request))
    return () => {
      stop()
      stage.current?.dispose()
      stage.current = null
    }
  }, [subscribe])

  useEffect(() => stage.current?.update(view), [view])

  return (
    <div className="stage" aria-hidden="true">
      <canvas ref={canvas} />
      <div className="shade" />
      <div className="stage-labels" ref={labels} data-mode={view.mode}>
        {LEVELS.map(({ name }, level) => (
          <div key={name} data-level={level} className={view.breaches[level] ? 'level is-hit' : 'level'}>
            <b>{name}</b>{view.breaches[level] ? <span>突破 {view.breaches[level]}</span> : null}
          </div>
        ))}
        {view.rules.map((rule) => <div key={rule.id} data-rule={rule.id} className="plate">{rule.id}</div>)}
      </div>
    </div>
  )
}
