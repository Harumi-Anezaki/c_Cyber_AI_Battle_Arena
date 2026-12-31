import type { ReactNode } from 'react'

export function Title({ children }: { children: ReactNode }) {
  return (
    <main className="title">
      <h1 aria-label="サイバー攻防アリーナ">
        <span aria-hidden="true">サイバー<b className="is-attack">攻</b><b className="is-defense">防</b>アリーナ</span>
      </h1>
      <p className="tagline">このPCの中だけで動く模擬サイトを、2つのAIが攻めて守る。</p>
      {children}
    </main>
  )
}
