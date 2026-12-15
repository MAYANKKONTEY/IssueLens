<div align="center">

<img src="./assets/banner.svg" alt="IssueLens: paste a GitHub issue, get a contributor guide grounded in the real code. Every claim is labelled known, observed or hypothesis." width="100%">

<br>

[![CI](https://github.com/MAYANKKONTEY/IssueLens/actions/workflows/ci.yml/badge.svg)](https://github.com/MAYANKKONTEY/IssueLens/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python](https://img.shields.io/badge/Python-3.10--3.13-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Streamlit](https://img.shields.io/badge/Streamlit-1.50%2B-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io/)
[![Gemma 4](https://img.shields.io/badge/AI-Gemma%204-4285F4?logo=google&logoColor=white)](https://aistudio.google.com/apikey)
[![Benchmark](https://img.shields.io/badge/Hit%405-61%25%20on%20100%20real%20issues-22c55e)](./benchmark/RESULTS.md)

<a href="https://mayankkontey.github.io/IssueLens/"><img src="https://img.shields.io/badge/%E2%96%B6%20Try%20it%20live-in%20your%20browser-2563eb?style=for-the-badge" alt="Try it live in your browser"></a>
&nbsp;
<a href="#-quick-start"><img src="https://img.shields.io/badge/%E2%9A%A1%20Run%20it-locally-111827?style=for-the-badge" alt="Run it locally"></a>

<sub>No install, no sign-up for the browser version. Add your own free Gemini key in the sidebar for AI guides.</sub>

<p>
  <a href="#-why">Why</a> ·
  <a href="#-features">Features</a> ·
  <a href="#-use-it-everywhere">Use it everywhere</a> ·
  <a href="#-accuracy">Accuracy</a> ·
  <a href="#-quick-start">Quick start</a> ·
  <a href="#-how-it-works">How it works</a> ·
  <a href="#-deploy">Deploy</a> ·
  <a href="#-development">Development</a>
</p>

<img src="./assets/demo-result.png" alt="IssueLens showing the pre-computed pallets/flask#5000 demo sample: issue card, labels, metrics and the result tabs" width="100%">

<sub>The built-in <code>pallets/flask#5000</code> demo sample. Live analyses look the same, with real files from the repo.</sub>

</div>

## 💡 Why

You want to make your first open-source contribution. You find a `good first issue`, open it, and hit a wall: maintainer shorthand, no pointer to where the code lives, thousands of files to search.

Pasting the issue into a chatbot doesn't fix that, because the chatbot has never seen the repo. IssueLens reads the repository **first**, then writes the guide, and tells you how sure it is about each claim.

| | Generic chatbot | IssueLens |
|---|---|---|
| **What it reads** | The issue text you paste | The issue, the README, the file tree and the matching source files |
| **File paths** | Whatever sounds plausible | Only paths that exist; anything else is removed and flagged |
| **Code** | None, or paraphrased | Line-numbered snippets with deep links (`#L95-L106`) |
| **Confidence** | One tone for everything | Every claim labelled **known**, **observed** or **hypothesis** |

> **Analogy:** a generic chatbot is a tour guide who has never visited the city. IssueLens walks the streets first, takes photos, and only then gives directions, telling you which ones it checked.

## ✨ Features

- **Plain-English overview**: what the issue means, split into known / observed / hypothesis.
- **Files & evidence**: real repo files with line-numbered snippets and GitHub deep links, marked *verified* or *inferred*.
- **Roadmap**: investigation steps plus a file-by-file implementation plan.
- **Test specs**: concrete scenarios with input, expected output and the real test file they belong in (found in the repo tree, or a new file named after the project's conventions).
- **Real test commands**: detected from the repo's build files (`pytest`, `go test`, `cargo test`, `npm test`, Gradle, Maven, RSpec, `dotnet test` and more), never invented.
- **Interactive PR checklist**: files, tests, docs, regressions and PR hygiene.
- **Export & share**: download as Markdown or JSON, or share a link like `?issue=owner/repo#123`.
- **Grounding enforced in code**: made-up file paths are stripped, and issue text is fenced off against prompt injection.
- **Works without keys**: an offline mode and pre-computed demo samples need no API key at all.
- **Five ways in**: web app, in-browser build, CLI, GitHub Action bot and Chrome extension, all on one core package.

<table>
  <tr>
    <td width="50%"><img src="./assets/tab-overview.png" alt="Overview tab: summary, plain-words explanation, what is known, what is observed in the code and hypotheses"></td>
    <td width="50%"><img src="./assets/tab-evidence.png" alt="Files and Evidence tab: src/flask/config.py with a line-numbered code snippet and a View on GitHub link"></td>
  </tr>
  <tr>
    <td align="center"><sub><b>Overview</b>: known vs. observed vs. hypothesis</sub></td>
    <td align="center"><sub><b>Files & Evidence</b>: snippets with line numbers and deep links</sub></td>
  </tr>
</table>

<details>
<summary><b>See an example export</b> (Markdown, trimmed)</summary>

This is the start of the **Export → Markdown** output for the `pallets/flask#5000` demo sample:

```markdown
# Deprecate JSON_AS_ASCII config key in favor of app.json.ensure_ascii (pallets/flask#5000)

- Issue: https://github.com/pallets/flask/issues/5000
- Mode: Demo sample (pre-computed) [...]
- Labels: documentation, enhancement, good first issue

## Beginner explanation

Think of Flask's configuration like an old settings dial. [...] Your job as a contributor is to
put a 'Notice: this dial is moving' warning sign whenever someone turns the old dial, pointing
them to the new setting so their code doesn't break when Flask 3.1 releases.

## Hypotheses (unconfirmed)

- Hypothesis: Setting `app.config['JSON_AS_ASCII'] = ...` also needs a deprecation warning in
  `Config.__setitem__`, not just `__getitem__`.

## What to investigate next

Step 1: Inspect DEPRECATED_CONFIG_KEYS dictionary - Open `src/flask/config.py` [...]
Step 2: Check __setitem__ implementation [...]
Step 3: Run existing config test suite - Execute `pytest tests/test_config.py` [...]

## Files & evidence

### `src/flask/config.py` (lines 95-115) - INFERRED

https://github.com/pallets/flask/blob/main/src/flask/config.py#L95-L115
```

The full export continues with the implementation plan, test specs and PR checklist.

</details>

## 🔌 Use it everywhere

| | Best for | Get it |
|---|---|---|
| 🌐 **Web app** | Trying it, one issue at a time | [Open in your browser](https://mayankkontey.github.io/IssueLens/), or [run your own](#-quick-start) |
| ⌨️ **CLI** | Terminal users, scripts, private repos | `pipx install git+https://github.com/MAYANKKONTEY/IssueLens` |
| 🤖 **GitHub Action** | Maintainers: a guide on every good first issue, automatically | Add the workflow below |
| 🧩 **Chrome extension** | One click from any GitHub issue page | [Load it unpacked](#chrome-extension) |

### CLI

```bash
pipx install git+https://github.com/MAYANKKONTEY/IssueLens
```

```bash
issuelens analyze pallets/flask#5000 -o guide.md
```

- `issuelens analyze <issue>`: guide as Markdown (default) or `-f json`, to stdout or `-o FILE`.
- `issuelens comment <issue>`: post the guide as an issue comment, or `--dry-run` to print it. Needs `GITHUB_TOKEN`.
- Reads `GEMINI_API_KEY` and `GITHUB_TOKEN` from the environment or a `.env` file. `--offline` skips the AI.
- Private repositories need `--allow-private` (code snippets are sent to the AI provider).
- Exit codes: `0` success, `1` error (not found, rate limit, rejected Gemini key), `2` bad input. If the AI is down or out of quota, you get the offline guide instead (exit `0`, mode `offline`).

The core install is small (`pydantic`, `requests`, `python-dotenv`). Add `[ai]` for the Google SDK or `[web]` for the Streamlit UI; without the SDK, a built-in REST client talks to Gemini.

### GitHub Action

Comments a contributor guide when an issue gets a matching label, or when the issue author or a maintainer comments `/issuelens`. One guide per issue: label events skip issues that already have one, and `/issuelens` refreshes it in place.

```yaml
# .github/workflows/issuelens.yml
name: IssueLens guide
on:
  issues:
    types: [opened, labeled]
  issue_comment:
    types: [created]
permissions:
  contents: read
  issues: write
concurrency:   # one run per issue at a time, so "opened" + "labeled" can't post two guides
  group: issuelens-${{ github.event.issue.number }}
  cancel-in-progress: false
jobs:
  guide:
    if: github.event_name != 'issue_comment' || startsWith(github.event.comment.body, '/issuelens')
    runs-on: ubuntu-latest
    steps:
      - uses: MAYANKKONTEY/IssueLens@main
        with:
          gemini-api-key: ${{ secrets.GEMINI_API_KEY }}   # optional: omit for the offline guide
          labels: "good first issue,help wanted"
```

| Input | Default | Purpose |
|---|---|---|
| `gemini-api-key` | empty | Gemma 4 guide; empty = offline guide |
| `labels` | `good first issue,help wanted` | Labels that trigger a guide; empty = every opened or labeled issue |
| `allow-private` | `false` | Allow private repositories |
| `issue-number` | empty | Issue for `workflow_dispatch` runs |
| `model`, `app-url`, `python-version`, `github-token` | sensible defaults | See [`action.yml`](./action.yml) |

Outputs: `skipped`, `mode` (`live` / `offline`), `comment-id`. This repository runs the action on its own issues ([`issuelens.yml`](./.github/workflows/issuelens.yml)).

### Chrome extension

Adds an **Open guide in IssueLens** button to every GitHub issue page, plus a toolbar button. It reads only the page address, holds no keys and sends nothing anywhere: it opens IssueLens with `?issue=<url>`.

1. Download `chrome-extension` from the latest [CI run](https://github.com/MAYANKKONTEY/IssueLens/actions/workflows/ci.yml) and unzip it, or use the [`extension/`](./extension) folder of a clone.
2. Open `chrome://extensions`, turn on **Developer mode**, click **Load unpacked** and pick the folder.
3. Optional: in the extension's **Options**, point it at your own deployment (e.g. a Streamlit Cloud URL).

## 📊 Accuracy

How often does IssueLens point at the files that actually fixed an issue? Measured on **100 real issues** from 10 popular repositories (Python, JavaScript/TypeScript, Go and some Rust): for each, the merged pull request that closed it is the ground truth, and files are ranked from the issue text alone on the code as it was *before* the fix.

| Ranker | Hit@1 | Hit@3 | Hit@5 | MRR@10 |
|---|---|---|---|---|
| **IssueLens** | **45%** | **53%** | **61%** | **0.51** |
| Path-match baseline | 11% | 19% | 22% | 0.16 |

- **Hit@5**: a file the fix changed is among the 5 files IssueLens shows (95% CI 51%–71%). That's 2.8× the baseline.
- **Weak spot:** issues that name no file (Hit@5 45% vs 68% when the issue names one). Ranking uses paths, not file contents, so a bug in `lib/response.js` reported as "Disable ETag for `res.sendFile()`" is hard to place.
- **What moved the number (57% → 61%):** dependency issues now surface the package manifest, issue-template checklists no longer pin `CONTRIBUTING.md`, dotfiles and tool configs no longer outrank source, and naming `pytest` in a bug report no longer counts as "this issue is about tests". These fixes came from studying misses on the same 100 cases, so expect a little less on unseen issues.
- Per-repository results, method and caveats: **[benchmark/RESULTS.md](./benchmark/RESULTS.md)**. The [Benchmark workflow](./.github/workflows/benchmark.yml) re-scores every pull request that changes the ranker and commits the new numbers next to the code change.

## 🚀 Quick start

**Option 1: in your browser.** Open the [live version](https://mayankkontey.github.io/IssueLens/) and click a demo chip. Nothing to install.

**Option 2: on your machine** (Python 3.10–3.13).

1. Clone and enter the repo:

   ```bash
   git clone https://github.com/MAYANKKONTEY/IssueLens.git && cd IssueLens
   ```

2. Create a virtual environment and install the dependencies (on Windows, activate with `.venv\Scripts\Activate.ps1`):

   ```bash
   python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
   ```

3. Optional: add your keys. Without them, IssueLens runs in offline mode.

   ```bash
   cp .env.example .env
   ```

4. Start the app:

   ```bash
   streamlit run app.py
   ```

Open http://localhost:8501 and click a demo chip (`pallets/flask#5000`, `psf/requests#4200`, `encode/httpx#1000`) or paste any public issue URL.

**Option 3: Docker.**

```bash
make docker-build && make docker-run
```

<details>
<summary><b>Environment variables</b></summary>

| Variable | Purpose |
|---|---|
| `GEMINI_API_KEY` | Gemma 4 analysis. Free key at https://aistudio.google.com/apikey |
| `GITHUB_TOKEN` | Raises GitHub's limit from 60 to 5,000 requests/hour. **Required for a public deployment.** A fine-grained token with no scopes is enough |
| `GEMMA_MODEL` | Model id (default `gemma-4-26b-a4b-it`) |

Cache TTL, per-session limits, AI concurrency and user-supplied keys are all documented in [`.env.example`](./.env.example).

</details>

## 🧭 Usage

1. Open any issue in a public GitHub repo (try the `good first issue` label).
2. Paste the URL, or the short form `owner/repo#123`, and press **Analyze**. Links copied with extra text also work: `<url>`, `[text](url)`, a trailing `.` or `)`, `owner/repo/issues/123` without the host, and API URLs.
   Paste a repository link instead (`https://github.com/owner/repo`) and IssueLens lists its open issues, `good first issue` ones first, so you can pick one. A pull request link (`/pull/123`) is analyzed like `owner/repo#123`, with a note that it is a pull request.
3. Read the tabs left to right: **Overview → Files & Evidence → Roadmap → Tests → PR Checklist → Export**.

The UI always tells you which mode produced the guide:

| Mode | When | What you get |
|---|---|---|
| 🟢 **Live** | `GEMINI_API_KEY` is set | Full Gemma 4 guide, grounded and schema-validated |
| 🧮 **Offline** | No key, or the AI is unavailable | Deterministic guide built only from the retrieved evidence |
| 📌 **Demo** | You click a sample chip | Pre-computed guides, shown instantly |

## 🔧 How it works

```mermaid
flowchart LR
    W["Web app · CLI ·<br/>Action · extension"] --> A
    A["Issue URL"] --> B{"Cached?"}
    B -- no --> C["<b>github_client</b><br/>repo, issue,<br/>file tree"]
    C --> D["<b>analyzer</b><br/>ranked files,<br/>snippets"]
    D --> E{"Gemini<br/>key?"}
    E -- yes --> F["<b>ai_engine</b><br/>Gemma 4 +<br/>grounding"]
    E -- "no / AI down" --> H["<b>Offline</b><br/>guide"]
    F --> UI["<b>app</b><br/>tabs +<br/>export"]
    H --> UI
    B -- yes --> UI
```

`issuelens/pipeline.py` runs the steps above for every entry point. The grounding rules are enforced in code, not left to the prompt:

- A suggested file that isn't in the repo tree is **removed** and listed as an unverified hypothesis.
- A file is marked *verified* only if a retrieved snippet contains an identifier from the issue (whole-word match).
- Issue text, comments and the README are fenced off as untrusted data, so instructions hidden in an issue are not followed.

Design decisions, trade-offs and the Action's safety model: **[docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md)**.

## 🌍 Deploy

Two flavours, both covered step by step in **[DEPLOY.md](./DEPLOY.md)**:

- **Server version**: full app, shared cache, your server's Gemini key. Runs on Streamlit Community Cloud, Render ([`render.yaml`](./render.yaml)), Docker or Hugging Face Spaces.
- **In-browser version**: GitHub Pages via [`pages.yml`](./.github/workflows/pages.yml) and [`scripts/build_web.py`](./scripts/build_web.py). Free, never sleeps, visitors bring their own key. Every push to `main` redeploys it to the `gh-pages` branch; nothing to configure.

<details>
<summary><b>Built for 100–500 users on one instance</b></summary>

- **Shared result cache**: popular issues are computed once; concurrent requests for the same issue share one computation.
- **Server keys never reach the browser**; users may bring their own Gemini key for their session only.
- **Per-session limits** (10 analyses/hour by default) and a **cap on concurrent AI calls**, with a friendly "busy, retry" message.
- **Automatic retries** on GitHub and Gemini hiccups, plus a health endpoint at `/_stcore/health`.

The practical ceiling is your Gemini API quota, not the server. See the capacity notes in [DEPLOY.md](./DEPLOY.md#capacity-100500-users).

</details>

## 🧪 Development

```bash
pip install -r requirements-dev.txt
python -m pytest -q
ruff check .
```

The suite has **518 tests** (unit, integration, CLI, benchmark and Streamlit AppTest) and needs no network or API keys. The extension has its own unit tests (`node --test extension/tests/lib.test.js`). Three real-browser checks also need Playwright (`pip install playwright`):

```bash
python tests/e2e/run_e2e.py            # full app against a fake GitHub server
python tests/e2e/run_web_e2e.py        # boots the GitHub Pages build in Chromium
python tests/e2e/run_extension_e2e.py  # loads the Chrome extension against fake GitHub pages
```

To reuse a Chrome/Chromium you already have instead of `playwright install`, set `PLAYWRIGHT_CHROMIUM_EXECUTABLE=/path/to/chrome`.

CI ([`ci.yml`](./.github/workflows/ci.yml)) runs lint, tests on Python 3.10–3.13, the three browser checks, a server smoke test, a Docker build, a clean wheel install with a CLI run, the composite Action and the extension package on every push. The [benchmark](./.github/workflows/benchmark.yml) runs on pull requests that touch the ranker. A [live site check](./.github/workflows/live-check.yml) opens the deployed web app in Chromium after every deploy and once a day, so a 404 or a boot error turns a run red.

## 📁 Project structure

```
app.py                  Streamlit UI (no business logic)
issuelens/
  pipeline.py           Orchestration, shared cache, quotas, AI concurrency, export
  github_client.py      GitHub REST client (retries, rate limits, URL parsing)
  analyzer.py           Keyword extraction, file ranking, evidence snippets
  ai_engine.py          Gemma 4 prompt, retries, JSON repair, grounding enforcement
  cli.py                `issuelens` command: analyze, comment, action
  comment.py            Safe issue-comment rendering and create-or-update
  config.py             Settings from st.secrets / environment / .env
action.yml              GitHub Action (composite)
extension/              Chrome extension (Manifest V3)
benchmark/              File-localization benchmark on real issues
web/                    In-browser (stlite) build for GitHub Pages
scripts/                Web build, extension packaging, icons, architecture PDF
tests/                  Unit, integration, AppTest, e2e and load tests
docs/                   Architecture, demo script, quality report
```

<details>
<summary><b>More docs</b></summary>

- [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md): design decisions, trade-offs, Action safety, testing strategy
- [benchmark/RESULTS.md](./benchmark/RESULTS.md): full benchmark results and method
- [DEPLOY.md](./DEPLOY.md): every hosting option, capacity notes and a post-deploy checklist
- [docs/DEMO.md](./docs/DEMO.md): 60-second and 2-minute demo scripts
- [docs/QUALITY_REPORT.md](./docs/QUALITY_REPORT.md): requirement-by-requirement quality report
- [Architecture PDF](./docs/IssueLens_Codebase_and_Architecture.pdf): codebase walkthrough

</details>

## 🧰 Tech stack

**Python** · **Streamlit** · **Gemma 4** (`google-genai` or REST) · **Pydantic** · **Requests** · **stlite** (in-browser build) · **Chrome Manifest V3** · **pytest** + **Playwright** + **node:test** · **ruff** · **Docker** · **GitHub Actions**

## 🚧 Limitations

- The web app reads public repositories only; the CLI and the Action can read private ones when you opt in.
- Ranking uses paths and identifiers from the issue, so a function in an unrelated file name (e.g. `utils.py`) can be missed. The [benchmark](#-accuracy) puts a number on this.
- Very large repos are sampled: the tree is capped at 4,000 files and each file at 60 KB.
- The guide is a starting point, not a verified fix. Always read the linked code.

## 🤝 Contributing

Issues and PRs are welcome. Run `make lint` and `make test` before opening one.

## 📄 License

[MIT](./LICENSE)

---

<div align="center">
<sub>Built by <a href="https://www.linkedin.com/in/mayank-kontey-312770370/">Mayank Kontey</a> · <a href="https://github.com/MAYANKKONTEY">@MAYANKKONTEY</a></sub>
</div>
