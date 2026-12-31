# サイバー攻防アリーナ

この PC の中だけで動く模擬サイトを、攻撃役と防衛役の 2 つのエージェントが攻めて守る、防御の学習用アプリ。

## Project Core

- **種別**：通常アプリ（`standard`）。Python（FastAPI）と React（Vite）。考える AI は、同じ PC で動く LM Studio（既定）か Ollama と、選んだ試合だけで呼ぶ Claude Code の CLI。外部の API を直接は呼ばない
- **変更の前に読むもの**：仕様は `docs/SPEC.md`、設計の理由と「実装しないもの」は `docs/DECISIONS.md`、変更後の確認は `docs/VERIFY.md`

### ディレクトリ構成

```text
arena/
├─ shared/        全プロセスで共通の部品
│   ├─ topology.py       通信の宛先の正本（ポート、役割ごとの接続先）
│   ├─ locked_client.py  宛先を固定した HTTP クライアント。通信は必ずこれを使う
│   ├─ process_guard.py  許可していない接続・子プロセス・書き込みを例外にする監視
│   ├─ limits.py         上限値の正本
│   ├─ rules.py          WAF ルールの型
│   └─ messages.py       プロセス間のやり取りの型、攻撃シナリオの一覧
├─ target/        模擬サイト
├─ waf/           リバースプロキシ兼 WAF、通信の記録
├─ attacker/      攻撃役（固定カタログ catalog.py と作戦の選択）
├─ defender/      防衛役（ログの分析とルール案）
├─ referee/       審判（進行、正常な通信、採点、ルール案の検査、レポート）
├─ llm_gateway/   考える AI への中継（LM Studio・Ollama と、Claude Code の窓口）
├─ ui_proxy/      画面の配信と、審判への中継
└─ launcher/      Docker なし版の起動、画面なしの試合、.env 作り
    ├─ claude_bridge.py  Claude Code の窓口。プロセスを起動してよいのは、ここだけ
    └─ claude_cli.py     Claude Code の探し方と、呼び出し方
ui/src/           画面（arena/ = 状態と型、stage/ = 3D の戦場、components/ = 文字の部品、styles/ = 見た目）
scripts/arena.py  起動コマンド
docker/ docker-compose.yml  Docker 版
tests/            unit（部品）、safety（安全制約）、e2e（実際に起動して確認）
docs/demo/        README 用デモの録画シナリオ
docs/images/      README に載せるデモ GIF
reports/          試合結果（Git に入れない）
```

### 絶対に守ること

1. **送信先**：標的は `http://127.0.0.1` か Docker の内部ネットワーク名だけ。宛先は `topology.py` の定数で決め、設定・画面・LLM の出力から変えられるようにしない
2. **攻撃の範囲**：攻撃役が送れるのは `catalog.py` の文字列だけ。マルウェア、実際に動く攻撃コード、外部のサイトを攻める機能を作らない
3. **分離**：正解ラベル・採点・ルールの適用は審判だけが行う。防衛役に、標的や WAF に触れる手段、正解ラベル、採点の値を変える手段を渡さない
4. **上限**：ラウンド数（既定 10、最大 30）などの上限は `limits.py` で決め、外から超えられないようにする
5. **`tests/safety/` を弱めない**：失敗したら、テストではなくコードを直す
6. **秘密情報と個人パス**：キー・トークン・パスワード、PC 固有の絶対パスを、Git で管理するファイルに書かない
7. **Claude Code**：渡すのは文章だけにする。道具・利用者の設定・MCP サーバーを持たせず、ログインの情報や API キーを扱わない。断られた時に、言い方を変えて試さない
8. **Non-Goals**：`docs/DECISIONS.md` の「実装しないもの」を作らない

## Coding & UI Conventions

### 命名と書き方

| | Do | Don't |
|---|---|---|
| Python のファイル・関数 | `rule_review.py`、`build_requests` | `RuleReview.py`、`buildRequests` |
| React の部品 | `Scoreboard.tsx`、名前付き export | `score_board.tsx`、default export |
| CSS クラス | `rate-track`、状態は `is-over` | `rateTrack`、`over-yellow` |
| プロセス間の型 | `shared/messages.py` に Pydantic の型で置く | 辞書をそのまま渡す |
| ほかのサービスの機能 | `shared/` に置いて両方から使う | `defender` から `waf` を import する |
| HTTP 通信 | `LockedClient` | `httpx`・`requests`・`socket` を直接使う |

- 画面の文、エラー、コメントは日本語で書く。コメントには、コードから読み取れない理由を書く
- 1 ファイル 300 行を目安に分ける

### 状態の正本

- **試合の状態**：審判の `Match`（`referee/match.py`）。ほかのプロセスは、審判から受け取った分だけを持つ
- **画面の状態**：審判が送る出来事の列。`ui/src/arena/state.ts` の `applyEvent` だけが状態を作り、部品は受け取った値を表示する。出来事を増やす時は `types.ts` と `state.ts` を直す
- **戦場の状態**：画面の状態から `App.tsx` の `stageView` が作る。`stage/` は、受け取った値（`update`）と通信 1 件（`fire`）を絵にするだけで、試合の計算をしない
- **ブラウザの保存領域は使わない**：開き直すと、審判が出来事を最初から送り直す

### 画面のトーン

- 試合を観戦する 1 画面。対戦の中継のように、暗い会場・大きな斜めの文字・光で見せる。配色は暗い 1 種類だけ
- 朱 = 攻撃、青 = 防衛、白 = 正常な通信、黄 = 警告と過剰遮断。ほかの意味に使わない。緑は、LLM の準備ができた印だけ
- 色・書体・斜めの角度は `styles/tokens.css` の変数だけを使う。3D の色は `stage/space.ts` に同じ値を書く
- 動く物・光る物には、必ず試合の出来事を割り当てる。意味の無い飾りを足さない
- 大きさは `rem` で書く。`rem` が画面の大きさに合わせて変わり、1 画面に収まる。画面いっぱいの合図（`.cut`）だけは `--c` で書く
- 色だけで伝えない。判定には「突破」「遮断」「誤遮断」、状態には記号と文を添える
- 動きを減らす設定（`prefers-reduced-motion`）や、WebGL が使えない PC でも、内容が読めるようにする
- 外部のフォント・CDN・画像を読み込まない（CSP でも止めている）。書体は Fontsource のファイルを同梱する
