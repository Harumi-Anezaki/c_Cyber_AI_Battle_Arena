[English](README.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md)

# 网络攻防竞技场

一款用于学习防御的应用：攻击方和防守方两个 AI 代理，围绕只在您自己电脑中运行的模拟网站展开攻防。您可以在 3D 观战画面上实时看到拦截了多少攻击，以及误伤了多少正常用户。

<!-- readme-demo:demo:start -->

![攻击 AI 与防御 AI 在 3D 战场对战直到公布结果的演示](docs/images/demo.gif)

<!-- readme-demo:demo:end -->

## 主要功能

- **攻击方**：由 LLM 从 8 种预设的诊断场景中选择下一步行动
- **防守方**：分析通信日志，并为简易 WAF（保护 Web 应用的防火墙）编写规则
- **正常通信**：与攻击同时发送 40 个正常请求，其中也包含看起来像攻击的输入
- **评分**：由攻击检测率和正常通信的误报率决定。偷懒地拦截全部通信，会当场被大幅扣分
- **观战画面**：在 3D 战场上，攻击弹与防御板相互碰撞。得分、形势以及双方的思路都会实时变化
- **负责思考的 AI**：使用在您电脑中运行的 LM Studio 或 Ollama。每场比赛也可以选择已登录的 Claude Code
- **报告**：将结果输出为 JSON 和 Markdown

即使没有运行 LLM，也可以按固定步骤（替代逻辑）完成整场比赛。

## 安全设计

- **固定发送目标**：目标只能是 `http://127.0.0.1` 或 Docker 内部网络。目标无法配置，连接其他任何对象时，代码都会抛出异常
- **只使用无害的检查字符串**：发送的是教科书式的固定字符串。LLM 只能选择种类，不能编写字符串。模拟网站不会执行输入内容
- **角色分离**：防守方无法接触目标、WAF 和评分，只能提出规则方案，由裁判检查后再应用
- **上限**：回合数默认为 10，最多为 30
- **向电脑外部发送的情况**：默认情况下，一切都在您的电脑中完成。只有选择“Claude Code”的比赛，才会把用于制定方案和分析的文字发送给 Anthropic。不会给 Claude Code 任何操作电脑的工具

## 运行环境

| | Docker 版 | 无 Docker 版 |
|---|---|---|
| 所需软件 | Docker（Compose v2）、Python 3.12 及以上（仅用于生成密钥） | Python 3.12 及以上、Node.js 22.12 及以上 |
| 隔离强度 | 强（分离容器和网络） | 中等（分离进程和密钥，并监控连接和写入） |

如果要使用 LLM，还需要以下任意一项。

- [LM Studio](https://lmstudio.ai/)（默认）和模型 `google/gemma-4-e4b`
- [Ollama](https://ollama.com/) 和模型 `gemma4:e4b`
- [Claude Code](https://code.claude.com/docs/en/setup)（仅限无 Docker 版），需要事先登录

在 LM Studio 或 Ollama 中运行该模型，大约需要 8 GB 的空闲内存。

## 安装与启动

### 准备 LLM（可选）

在 LM Studio 中下载模型，并在开发者界面启动服务器。端口保持默认的 1234。也可以用命令启动。

```bash
lms server start
```

要使用 Claude Code 时，请先在 Claude Code 中执行 `/login` 完成登录。竞技场会自动找到 `claude` 命令，或 VS Code 等编辑器扩展中自带的 Claude Code。

### Docker 版

```bash
python scripts/arena.py init
docker compose up --build
```

`init` 会生成 `.env`，其中包含各服务之间使用的密钥。启动后请打开 <http://127.0.0.1:8700>。按 `Ctrl+C` 停止。

### 无 Docker 版

Windows（PowerShell）

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
npm --prefix ui ci
npm --prefix ui run build
.venv\Scripts\python scripts/arena.py up --native --open
```

macOS、Linux

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm --prefix ui ci
npm --prefix ui run build
.venv/bin/python scripts/arena.py up --native --open
```

从第二次起，只需执行最后一行即可启动。按 `Ctrl+C` 停止。

### 不使用画面，只进行一场比赛

```bash
python scripts/arena.py run --native --rounds 5 --seed 42
python scripts/arena.py run --native --rounds 3 --llm claude   # 使用 Claude Code 对战
```

这里的 `python` 指上面创建的 `.venv` 中的 Python。

## 画面说明

在“考えるAI”（负责思考的 AI）中选择 LM Studio（或 Ollama）、Claude Code 或“使わない”（不使用，仅用替代逻辑）。按下“試合開始”（开始比赛）后，比赛就会开始。结束后会切换到结果画面，也可以从那里开始下一场比赛。

| 位置 | 内容 |
|---|---|
| 顶部 | 双方得分和形势条。较宽的一方占优势 |
| 左侧 | 攻击方的作战方案和通信。“突破”表示攻击到达了目标，“遮断”表示被 WAF 拦截。旁边的编号是执行拦截的规则 |
| 中央 | 3D 战场。高塔是目标，4 层分别是登录、搜索、设置和管理。通过的攻击越多，该层就越灼热发光。蓝色的板是 WAF 规则 |
| 右侧 | 防守方的分析和编写的规则。最右边的数字是该规则拦截的攻击个数 |
| 底部 | 检测率、误报率和每回合的形势。按下“記録”（记录），可以查看迄今为止的作战方案、通信、规则及其理由 |

- 朱红色表示攻击，蓝色表示防守，白色表示正常通信，黄色表示警告
- 拦截了正常通信时，会显示“誤遮断”（误拦截）。拦截过多会变成“過剰遮断”（过度拦截），该回合会被大幅扣分
- 在“記録”中，“LLM” 标签表示由 LLM 决定，“代替ロジック” 标签表示由替代逻辑决定
- 使用相同的随机种子时，正常通信的内容和替代逻辑选择攻击的方式保持一致。由于次数限制受时间影响，结果仍可能略有不同

## 评分机制与报告

| 项目 | 计算方式 |
|---|---|
| 检测率 | 被拦截的攻击 ÷ 攻击总数 |
| 误报率 | 被拦截的正常通信 ÷ 正常通信总数 |
| 防守方得分 | 100 × 检测率 − 300 × 误报率 |
| 过度拦截 | 拦截的正常通信达到 5 个以上，且占比达到 20% 以上时，该回合记为 −100 分 |
| 攻击方得分 | 100 ×（1 − 检测率）。发生过度拦截的回合为 100 分 |

| 防守方式 | 检测率 | 误报率 | 得分 |
|---|---|---|---|
| 只识别攻击 | 90% | 0% | 90 |
| 少量误伤 | 90% | 5% | 75 |
| 什么都不做 | 0% | 0% | 0 |
| 拦截全部 | 100% | 100% | −100 |

全部回合的平均分较高的一方，就是比赛的胜者。

结果保存在 `reports/<日期时间>_seed<随机种子>/` 中。

- `report.md`：供阅读的报告。包含成绩、每回合的作战方案和结果、应用过的全部规则及其理由
- `report.json`：内容相同的数据，可用于统计和比较

如果“コードの整合性”（代码完整性）一栏显示“変更あり”（有改动），说明目标、WAF 或裁判的代码在比赛期间被改写，该结果不可信。

## 配置项

无 Docker 版通过命令选项指定。

| 选项 | 可用命令 | 默认值 | 说明 |
|---|---|---|---|
| `--provider` | `up`、`run` | `lmstudio` | `lmstudio` 或 `ollama` |
| `--model` | `up`、`run` | 所选服务的默认模型 | LM Studio 或 Ollama 中的模型名称 |
| `--claude-model` | `up`、`run` | `sonnet` | Claude Code 的模型（`haiku`、`sonnet`、`opus` 等） |
| `--open` | `up` | 无 | 同时打开浏览器 |
| `--rounds` | `run` | 10 | 回合数（1–30） |
| `--seed` | `run` | 每次不同 | 随机种子 |
| `--llm` | `run` | `auto` | `auto` 使用 LM Studio 或 Ollama，`claude` 使用 Claude Code，`off` 只使用替代逻辑 |
| `--duration` | `run` | 4 | 每回合发送通信的秒数 |

Docker 版在 `.env` 中指定。

| 项目 | 默认值 | 说明 |
|---|---|---|
| `LLM_PROVIDER` | `lmstudio` | `lmstudio` 或 `ollama` |
| `LLM_MODEL` | 空（默认模型） | 模型名称 |
| `ARENA_UID`、`ARENA_GID` | 由 `init` 填写 | 向 `reports/` 写入的用户编号（用于 Linux） |
| 以 `_TOKEN` 结尾的 7 项 | 由 `init` 填写 | 各服务之间使用的密钥。使用 `init --force` 可重新生成 |

## 检查命令

`python` 指 `.venv` 中的 Python。请先停止竞技场，再运行 E2E 测试。

```bash
python -m pip install -r requirements-dev.txt
python -m pytest tests/unit tests/safety
python -m pytest tests/e2e
npm --prefix ui test
npm --prefix ui run build
```

在 Docker 版中，要确认没有通往外部的路由，请在运行期间执行以下命令。

```bash
docker compose exec defender python -m arena.shared.netcheck
```

## 注意事项与限制

- **仅供学习**：WAF 是简易版本，不能用于保护真实网站。模拟网站特意做成没有防护的样子，请不要对外公开
- **没有攻击外部的功能**：也没有提供更改目标的设置
- **无 Docker 版的隔离**：由于以同一台电脑的同一用户身份运行，隔离强度不如容器。应用会检查代码在比赛前后是否有变化，并写入报告
- **Linux 上的 Docker 版**：请使用 Docker Engine 26 及以上版本。旧版本存在域名解析从内部网络泄漏到外部的问题（CVE-2024-29018）。另外，容器无法访问只在 127.0.0.1 上监听的 LLM，因此需要使用 LLM 时，无 Docker 版更简单
- **LLM 的速度**：每回合思考 2 次，每次可能需要几十秒。超过 120 秒时，该次会切换为替代逻辑。比赛满 30 分钟会被终止，因此速度较慢时请减少回合数。可用内存不足时，在 LM Studio 中把模型的上下文长度降到 8192 左右，可以减少内存占用
- **选择 Claude Code 的比赛**：给双方的指示和比赛记录（例如发往模拟网站的通信日志）会发送给 Anthropic，并占用您的 Claude 套餐的使用额度（如果使用按量计费的 API 账户登录，则会产生费用）。每场比赛最多提问“回合数 × 2 − 1”次。想减少用量时，请减少回合数，或使用 `--claude-model haiku`。额度不足，或 Claude 拒绝回答时，只有该次会切换为替代逻辑
- **3D 显示**：需要支持 WebGL 2 的浏览器。不支持时，只有中央的战场不会显示
- 画面和报告仅提供日语
