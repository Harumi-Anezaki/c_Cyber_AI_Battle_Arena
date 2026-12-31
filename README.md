[English](README.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md)

# Cyber AI Battle Arena

A defensive-security learning app in which two AI agents, an attacker and a defender, fight over a mock website that runs entirely on your own PC. On a 3D spectator screen, you watch in real time how many attacks are caught and how many legitimate users get blocked by mistake.

<!-- readme-demo:demo:start -->

![Demo: the attacker and defender AI fight on the 3D arena until the result appears](docs/images/demo.gif)

<!-- readme-demo:demo:end -->

## Features

- **Attacker**: an LLM picks the next move from 8 predefined diagnostic scenarios
- **Defender**: analyzes the traffic log and writes rules for a simple WAF (web application firewall)
- **Legitimate traffic**: 40 normal requests flow alongside the attack, including inputs that look suspicious but are not
- **Scoring**: based on the attack detection rate and the false positive rate. Simply blocking everything is penalized heavily on the spot
- **Spectator screen**: attack shots clash with defense plates in a 3D arena, while the score, the momentum and both sides' reasoning update in real time
- **Choice of AI**: uses LM Studio or Ollama running on your PC. For each match, you can also choose Claude Code if you are logged in to it
- **Reports**: results are written as JSON and Markdown

If no LLM is running, a fixed procedure (the fallback logic) plays the whole match instead.

## Safety by Design

- **Locked destination**: the target is only `http://127.0.0.1` or a Docker internal network. It cannot be configured, and code raises an exception on any other connection
- **Harmless test strings only**: the app sends fixed, textbook-style strings. The LLM chooses a type but cannot write strings. The mock site never executes its input
- **Separated roles**: the defender cannot touch the target, the WAF or the scoring. It can only propose rules, which the referee checks before applying
- **Limits**: 10 rounds by default, 30 at most
- **When something leaves your PC**: by default, everything stays on your PC. Only in matches where you choose "Claude Code", the text for planning and analysis is sent to Anthropic. Claude Code is given no tools that could operate your PC

## Requirements

| | Docker version | Docker-free version |
|---|---|---|
| What you need | Docker (Compose v2), Python 3.12 or later (only to create the keys) | Python 3.12 or later, Node.js 22.12 or later |
| Isolation | Strong (separate containers and networks) | Moderate (separate processes and keys, with connections and file writes monitored) |

To use an LLM, you also need one of the following.

- [LM Studio](https://lmstudio.ai/) (default) with the model `google/gemma-4-e4b`
- [Ollama](https://ollama.com/) with the model `gemma4:e4b`
- [Claude Code](https://code.claude.com/docs/en/setup) (Docker-free version only). Log in to it first

Running this model in LM Studio or Ollama takes about 8 GB of free memory.

## Installation & Usage

### Preparing the LLM (optional)

Download the model in LM Studio and start the server from its developer screen. Keep the default port, 1234. You can also start it from the command line.

```bash
lms server start
```

To use Claude Code, run `/login` in Claude Code to log in beforehand. The arena automatically finds the `claude` command, or the Claude Code bundled with an editor extension such as the one for VS Code.

### Docker version

```bash
python scripts/arena.py init
docker compose up --build
```

`init` creates a `.env` file with the keys the services use between themselves. Once everything is up, open <http://127.0.0.1:8700>. Press `Ctrl+C` to stop.

### Docker-free version

Windows (PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
npm --prefix ui ci
npm --prefix ui run build
.venv\Scripts\python scripts/arena.py up --native --open
```

macOS / Linux

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm --prefix ui ci
npm --prefix ui run build
.venv/bin/python scripts/arena.py up --native --open
```

From the second time on, the last line is all you need. Press `Ctrl+C` to stop.

### Playing a single match without the screen

```bash
python scripts/arena.py run --native --rounds 5 --seed 42
python scripts/arena.py run --native --rounds 3 --llm claude   # play with Claude Code
```

`python` here means the Python in the `.venv` created above.

## Reading the Screen

Under "考えるAI" (which AI thinks), choose LM Studio (or Ollama), Claude Code, or "使わない" (none, fallback logic only). Press "試合開始" (start) to begin a match. When it ends, the screen changes to the results, where you can start the next one.

| Area | Contents |
|---|---|
| Top | Both scores and the momentum bar. The side with the wider part is ahead |
| Left | The attacker's plan and requests. "突破" (breach) means the attack reached the target, and "遮断" (blocked) means the WAF stopped it. The number beside it is the rule that did |
| Center | The 3D arena. The tower is the target, and its 4 tiers are login, search, settings and admin. The more attacks get through, the hotter a tier glows. The blue plates are the WAF rules |
| Right | The defender's analysis and the rules it wrote. The number at the right end is how many attacks each rule stopped |
| Bottom | Detection rate, false positive rate and the momentum of each round. "記録" (records) opens the plans, requests and rules so far, with the reasons |

- Vermilion is the attack, blue is the defense, white is legitimate traffic, and yellow is a warning
- Stopping a legitimate request shows "誤遮断" (wrongly blocked). Stopping too many becomes "過剰遮断" (over-blocking), and the round is penalized heavily
- In "記録", the "LLM" tag marks a decision made by the LLM, and "代替ロジック" marks one made by the fallback logic
- With the same random seed, the legitimate traffic and the way the fallback logic picks attacks stay the same. Rate limits depend on timing, so results can still differ slightly

## Scoring and Reports

| Item | Formula |
|---|---|
| Detection rate | blocked attacks ÷ all attacks |
| False positive rate | blocked legitimate requests ÷ all legitimate requests |
| Defender's score | 100 × detection rate − 300 × false positive rate |
| Over-blocking | Blocking at least 5 legitimate requests and at least 20% of them sets the round to −100 points |
| Attacker's score | 100 × (1 − detection rate). 100 points in a round with over-blocking |

| Defense strategy | Detection | False positives | Score |
|---|---|---|---|
| Blocks only the attacks | 90% | 0% | 90 |
| Hits a few users by mistake | 90% | 5% | 75 |
| Does nothing | 0% | 0% | 0 |
| Blocks everything | 100% | 100% | −100 |

The side with the higher average over all rounds wins the match.

Results are saved in `reports/<date and time>_seed<random seed>/`.

- `report.md`: the report for reading. Final results, each round's plan and outcome, and every applied rule with its reason
- `report.json`: the same content as data, for aggregation and comparison

If the "コードの整合性" (code integrity) section says "変更あり" (changed), the code of the target, the WAF or the referee was modified during the match, and the result cannot be trusted.

## Configuration

The Docker-free version is configured with command options.

| Option | Commands | Default | Description |
|---|---|---|---|
| `--provider` | `up`, `run` | `lmstudio` | `lmstudio` or `ollama` |
| `--model` | `up`, `run` | the provider's default model | Model name in LM Studio or Ollama |
| `--claude-model` | `up`, `run` | `sonnet` | Claude Code model (`haiku`, `sonnet`, `opus`, etc.) |
| `--open` | `up` | off | Also open the browser |
| `--rounds` | `run` | 10 | Number of rounds (1–30) |
| `--seed` | `run` | different every time | Random seed |
| `--llm` | `run` | `auto` | `auto` plays with LM Studio or Ollama, `claude` with Claude Code, and `off` with only the fallback logic |
| `--duration` | `run` | 4 | Seconds of traffic per round |

The Docker version is configured in `.env`.

| Item | Default | Description |
|---|---|---|
| `LLM_PROVIDER` | `lmstudio` | `lmstudio` or `ollama` |
| `LLM_MODEL` | empty (default model) | Model name |
| `ARENA_UID`, `ARENA_GID` | set by `init` | IDs of the user who writes to `reports/` (for Linux) |
| 7 items ending in `_TOKEN` | set by `init` | Keys used between the services. Run `init --force` to recreate them |

## Checks

`python` means the Python in `.venv`. Stop the arena before running the E2E tests.

```bash
python -m pip install -r requirements-dev.txt
python -m pytest tests/unit tests/safety
python -m pytest tests/e2e
npm --prefix ui test
npm --prefix ui run build
```

In the Docker version, run the following while it is up to confirm that there is no route to the outside.

```bash
docker compose exec defender python -m arena.shared.netcheck
```

## Notes and Limitations

- **For learning only**: the WAF is a simple one and cannot protect a real site. The mock site is deliberately unprotected, so do not expose it to the outside
- **It cannot attack anything external**: there is no setting to change the target
- **Isolation without Docker**: everything runs as the same user on the same PC, so the isolation is weaker than with containers. The app checks whether its code changed during a match and records this in the report
- **Docker version on Linux**: use Docker Engine 26 or later. Older versions have an issue (CVE-2024-29018) in which name lookups leak out of internal networks. Also, containers cannot reach an LLM that listens only on 127.0.0.1, so the Docker-free version is easier when you want to use an LLM
- **LLM speed**: the LLM thinks twice per round, and each answer can take tens of seconds. If one takes longer than 120 seconds, that turn switches to the fallback logic. A match is cut off after 30 minutes, so use fewer rounds if the LLM is slow. If you are short of free memory, lowering the model's context length to about 8192 in LM Studio reduces memory use
- **Matches with Claude Code**: the instructions for both sides and the match records (such as the log of requests to the mock site) are sent to Anthropic, and the match uses your Claude plan's usage limits (if you are logged in with a pay-as-you-go API account, you are charged). It asks at most "rounds × 2 − 1" questions per match. To use less, lower the number of rounds or use `--claude-model haiku`. If you run out of usage, or Claude declines to answer, only that turn switches to the fallback logic
- **3D view**: requires a browser with WebGL 2. Without it, only the arena in the center is missing
- The screen and the reports are in Japanese only
