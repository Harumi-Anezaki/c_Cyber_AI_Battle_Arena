[English](README.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md)

# サイバー攻防アリーナ

自分の PC の中だけで動く模擬サイトを、攻撃役と防衛役の 2 つの AI エージェントが攻めて守る、防御の学習用アプリです。攻撃をどれだけ見つけたかと、正常な利用者をどれだけ巻き込んだかを、3D の観戦画面でリアルタイムに見られます。

<!-- readme-demo:demo:start -->

![攻撃AIと防衛AIが 3D の戦場で戦い、結果発表になるまでのデモ](docs/images/demo.gif)

<!-- readme-demo:demo:end -->

## 主な機能

- **攻撃役**：あらかじめ用意した 8 種類の診断シナリオから、LLM が次の作戦を選ぶ
- **防衛役**：通信ログを分析し、簡易 WAF（Web アプリを守る防御壁）のルールを作る
- **正常な通信**：攻撃と同時に 40 件が流れる。攻撃と見分けにくい入力も混ざる
- **採点**：攻撃の検知率と、正常な通信の誤検知率で決まる。全部を遮断する手抜きは、その場で大きく減点される
- **観戦画面**：3D の戦場で、攻撃の弾と防御の板がぶつかる。得点と形勢、両方の考えが、リアルタイムで動く
- **考える AI**：PC の中で動く LM Studio か Ollama を使う。試合ごとに、ログイン済みの Claude Code も選べる
- **レポート**：結果を JSON と Markdown に書き出す

LLM が動いていなくても、決まった手順（代替ロジック）で最後まで試合ができます。

## 安全設計

- **送信先の固定**：標的は `http://127.0.0.1` か Docker の内部ネットワークだけです。宛先は設定できず、ほかの相手への接続はコードが例外にします
- **無害な検査文字列だけ**：送るのは、教科書に載っている形を集めた固定の文字列です。LLM は種類を選ぶだけで、文字列は書けません。模擬サイトは入力を実行しません
- **役割の分離**：防衛役は、標的・WAF・採点のどれにも触れません。返せるのはルール案だけで、審判が検査してから適用します
- **上限**：ラウンド数は既定で 10、最大で 30 です
- **PC の外へ送る場合**：既定では、すべてが PC の中で完結します。「Claude Code」を選んだ試合だけ、作戦と分析のための文章を Anthropic に送ります。Claude Code には、PC を操作する道具を渡しません

## 動作環境

| | Docker 版 | Docker なし版 |
|---|---|---|
| 必要なもの | Docker（Compose v2）、Python 3.12 以上（鍵を作る時だけ） | Python 3.12 以上、Node.js 22.12 以上 |
| 分離の強さ | 強い（コンテナとネットワークを分ける） | 中くらい（プロセスと鍵を分け、接続と書き込みを監視する） |

LLM を使う場合は、次のどれかも要ります。

- [LM Studio](https://lmstudio.ai/)（既定）とモデル `google/gemma-4-e4b`
- [Ollama](https://ollama.com/) とモデル `gemma4:e4b`
- [Claude Code](https://code.claude.com/docs/en/setup)（Docker なし版だけ）。先にログインしておく

LM Studio と Ollama でこのモデルを動かすには、8 GB ほどの空きメモリが要ります。

## セットアップと起動

### LLM の準備（使う場合）

LM Studio でモデルをダウンロードし、開発者向けの画面でサーバーを起動します。ポートは既定の 1234 のまま使います。コマンドでも起動できます。

```bash
lms server start
```

Claude Code を使う場合は、Claude Code で `/login` を実行し、ログインしておきます。アリーナは、`claude` コマンドか、VS Code などの拡張機能に入っている Claude Code を、自動で見つけます。

### Docker 版

```bash
python scripts/arena.py init
docker compose up --build
```

`init` は、サービスどうしの鍵を入れた `.env` を作ります。起動したら <http://127.0.0.1:8700> を開きます。止めるには `Ctrl+C` を押します。

### Docker なし版

Windows（PowerShell）

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
npm --prefix ui ci
npm --prefix ui run build
.venv\Scripts\python scripts/arena.py up --native --open
```

macOS・Linux

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm --prefix ui ci
npm --prefix ui run build
.venv/bin/python scripts/arena.py up --native --open
```

2 回目からは、最後の 1 行だけで起動できます。止めるには `Ctrl+C` を押します。

### 画面なしで 1 試合だけ行う

```bash
python scripts/arena.py run --native --rounds 5 --seed 42
python scripts/arena.py run --native --rounds 3 --llm claude   # Claude Code で戦う
```

`python` は、上で作った `.venv` の Python を指します。

## 画面の見方

「考えるAI」で、LM Studio（または Ollama）、Claude Code、「使わない」（代替ロジックだけ）のどれかを選びます。「試合開始」を押すと、試合が始まります。終わると結果発表に変わり、そこから次の試合も始められます。

| 場所 | 内容 |
|---|---|
| 上 | 両方の得点と、形勢の帯。帯の広いほうが優勢 |
| 左 | 攻撃側の作戦と通信。「突破」は標的まで届いた攻撃、「遮断」は WAF が止めた攻撃。横の番号は、止めたルール |
| 中央 | 3D の戦場。塔が標的で、4 つの段はログイン・検索・設定・管理。攻撃が通るほど、その段が熱く光る。青い板は WAF のルール |
| 右 | 防衛側の分析と、作ったルール。右端の数は、止めた攻撃の件数 |
| 下 | 検知率、誤検知率、ラウンドごとの形勢。「記録」を押すと、これまでの作戦・通信・ルールと、その理由を読める |

- 朱色は攻撃、青は防衛、白は正常な通信、黄色は警告です
- 正常な通信を止めると「誤遮断」と出ます。止めすぎると「過剰遮断」になり、そのラウンドは大きく減点されます
- 「記録」の「LLM」の札は LLM が決めたこと、「代替ロジック」の札は決まった手順で決めたことを表します
- 乱数シードを同じにすると、正常な通信の内容と、代替ロジックの作戦の選び方がそろいます。回数の制限は時刻に左右されるため、結果は少し変わることがあります

## 採点の仕組みとレポートの読み方

| 項目 | 計算 |
|---|---|
| 検知率 | 遮断した攻撃 ÷ 攻撃の件数 |
| 誤検知率 | 遮断した正常な通信 ÷ 正常な通信の件数 |
| 防衛側の得点 | 100 × 検知率 − 300 × 誤検知率 |
| 過剰遮断 | 正常な通信を 5 件以上、かつ 20% 以上遮断すると、そのラウンドは −100 点 |
| 攻撃側の得点 | 100 ×（1 − 検知率）。過剰遮断のラウンドは 100 点 |

| 防衛のしかた | 検知率 | 誤検知率 | 得点 |
|---|---|---|---|
| 攻撃だけを見分ける | 90% | 0% | 90 |
| 少し巻き込む | 90% | 5% | 75 |
| 何もしない | 0% | 0% | 0 |
| 全部を遮断する | 100% | 100% | −100 |

全ラウンドの平均点が高いほうが、試合の勝者です。

結果は `reports/<日時>_seed<乱数シード>/` に入ります。

- `report.md`：読むためのレポート。成績、ラウンドごとの作戦と結果、適用した全ルールとその理由
- `report.json`：同じ内容のデータ。集計や比較に使えます

「コードの整合性」が「変更あり」なら、試合中に標的・WAF・審判のコードが書き換えられています。その結果は信頼できません。

## 設定項目

Docker なし版は、コマンドのオプションで指定します。

| オプション | 使えるコマンド | 既定 | 内容 |
|---|---|---|---|
| `--provider` | `up`、`run` | `lmstudio` | `lmstudio` か `ollama` |
| `--model` | `up`、`run` | 接続先ごとの既定のモデル | LM Studio か Ollama のモデル名 |
| `--claude-model` | `up`、`run` | `sonnet` | Claude Code のモデル（`haiku`、`sonnet`、`opus` など） |
| `--open` | `up` | なし | ブラウザも開く |
| `--rounds` | `run` | 10 | ラウンド数（1〜30） |
| `--seed` | `run` | 毎回変わる | 乱数シード |
| `--llm` | `run` | `auto` | `auto` は LM Studio か Ollama、`claude` は Claude Code、`off` は代替ロジックだけで動かす |
| `--duration` | `run` | 4 | 1 ラウンドの通信を流す秒数 |

Docker 版は `.env` で指定します。

| 項目 | 既定 | 内容 |
|---|---|---|
| `LLM_PROVIDER` | `lmstudio` | `lmstudio` か `ollama` |
| `LLM_MODEL` | 空（既定のモデル） | モデル名 |
| `ARENA_UID`、`ARENA_GID` | `init` が入れる | `reports/` に書き込む利用者の番号（Linux 用） |
| 末尾が `_TOKEN` の 7 項目 | `init` が入れる | サービスどうしの鍵。作り直すには `init --force` を使う |

## 動作確認コマンド

`python` は `.venv` の Python を指します。E2E テストは、アリーナを止めてから実行します。

```bash
python -m pip install -r requirements-dev.txt
python -m pytest tests/unit tests/safety
python -m pytest tests/e2e
npm --prefix ui test
npm --prefix ui run build
```

Docker 版で、外部への経路が無いことを確かめるには、起動中に次を実行します。

```bash
docker compose exec defender python -m arena.shared.netcheck
```

## 注意事項と制限

- **学習専用です**：WAF は簡易なもので、本物のサイトの防御には使えません。模擬サイトはわざと守られていない作りなので、外部に公開しないでください
- **外部を攻める機能はありません**：標的を変える設定も用意していません
- **Docker なし版の分離**：同じ PC のユーザーとして動くため、コンテナほど強い分離ではありません。試合の前後でコードが変わっていないかを調べ、レポートに書きます
- **Linux の Docker 版**：Docker Engine 26 以上を使ってください。古い版には、内部ネットワークから外へ名前解決が漏れる問題（CVE-2024-29018）があります。また、127.0.0.1 だけで待ち受ける LLM にはコンテナから届かないため、LLM を使う時は Docker なし版が簡単です
- **LLM の速さ**：1 ラウンドに 2 回考え、1 回に数十秒かかることがあります。120 秒を超えると、その回は代替ロジックに切り替わります。試合は 30 分で打ち切るので、遅い時はラウンド数を減らしてください。空きメモリが足りない時は、LM Studio でモデルのコンテキスト長を 8192 ほどに下げると、使うメモリが減ります
- **Claude Code を選んだ試合**：両方の役への指示文と、試合の記録（模擬サイトへの通信のログなど）が Anthropic に送られ、あなたの Claude のプランの利用枠を使います（従量課金の API アカウントでログインしている時は、料金がかかります）。質問は、1 試合で多くて「ラウンド数 × 2 − 1」回です。減らしたい時は、ラウンド数を下げるか、`--claude-model haiku` を使います。利用枠が足りない時や、Claude に回答を断られた時は、その回だけ代替ロジックに切り替わります
- **3D の表示**：WebGL 2 が使えるブラウザが要ります。使えない場合は、中央の戦場だけが出ません
- 画面とレポートの言葉は、日本語だけです
