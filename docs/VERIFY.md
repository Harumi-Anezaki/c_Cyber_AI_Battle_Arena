# 変更後の確認

コマンドはリポジトリの直下で実行する。`python` は、`.venv` の Python を指す（Windows: `.venv\Scripts\python`、macOS・Linux: `.venv/bin/python`）。

## 1. 自動テスト

```bash
python -m pip install -r requirements-dev.txt   # 初回だけ

python -m pytest tests/unit tests/safety        # 部品と安全制約（アリーナは起動しない）
python -m pytest tests/e2e                      # 実際に起動して試合をする
npm --prefix ui test                            # 画面の状態の組み立てと、表示する内容
npm --prefix ui run build                       # 型の検査とビルド
```

- E2E はポート 8700〜8708 を使う。起動中のアリーナを止めてから実行する。2 つ同時に動かさない
- LLM の経路のテスト（`test_llm_path.py`）は、LM Studio の代わりのサーバーを 1234 番に立てる。LM Studio のサーバーが動いている間は飛ばされる
- `tests/safety/` が失敗したら、テストではなくコードを直す

## 2. 画面

`python scripts/arena.py up --native --open` で起動し、ラウンド数 3 で試合をする。

- [ ] 「考えるAI」を選ぶと、下の文が変わる。矢印キーでも選べる
- [ ] 「試合開始」を押すと、対戦の紹介が出て、試合の画面に変わる
- [ ] 攻撃が弾になって塔へ飛び、通ると塔の段に「突破」の件数が出る。ルールができると、塔の前に青い板が立って攻撃を弾く
- [ ] 上の得点と形勢の帯、下の検知率・誤検知率が動き、右のルールに遮断した件数が出る
- [ ] 「記録」で、これまでの作戦・通信・分析・ルールを読める。`Esc` で閉じる
- [ ] 終わると結果発表に変わり、Markdown と JSON のレポートを保存できる。「もう一度」で次の試合が始まる
- [ ] 画面を開き直しても、同じ内容が出る
- [ ] 画面を開いたままアリーナを起動し直しても、「試合開始」から次の試合ができる
- [ ] ブラウザの開発者ツールに、エラーが出ていない（CSP に止められた物が無い）
- [ ] 1 画面に収まる。幅を狭くすると、戦場が上に来て縦に並ぶ
- [ ] OS の「アニメーション効果」を切っても、内容が読める
- [ ] 終了した後に、ポート 8700〜8708 を使うプロセスが残っていない

## 3. 考える AI

LM Studio のサーバーを起動し、「試合開始」の下に「✓ LM Studio」と出ることを確かめて、試合をする。

- [ ] 考えている間、秒数が進む。「記録」の作戦と分析に「LLM」の札が付く
- [ ] 「LLMを使えなかった理由」が出た時は、その文で原因が分かる
- [ ] LM Studio を止めても、代替ロジックで最後まで進む

Claude Code を呼ぶ部分（`launcher/claude_cli.py`、`claude_bridge.py`、エージェントへの指示文）を変えた時は、本物でも 1 試合を行う。3 回の質問の分だけ、Claude の利用枠を使う。

```bash
python scripts/arena.py run --native --llm claude --rounds 2
```

- [ ] 攻撃と防衛の両方に「[LLM]」と出る。「[代替ロジック]」なら、添えてある理由を確かめる
- [ ] 終わった後に、一時フォルダの `arena-claude-…` が残っていない

## 4. Docker 版

```bash
python scripts/arena.py init
docker compose config --quiet
docker compose up --build --wait
docker compose exec defender python -m arena.shared.netcheck   # OK: 外部への経路はありません
docker compose exec attacker python -m arena.shared.netcheck
docker compose exec target python -m arena.shared.netcheck
docker compose down
```

## 5. 公開の前

```bash
python "$HOME/.gemini/config/scripts/check_secrets.py" --all
git status --short
```

- [ ] 秘密情報が見つからない
- [ ] `.env`、`reports/` の試合結果、`node_modules/`、`.venv/` が `git status` に出ていない
- [ ] PC 固有の絶対パスが入っていない
