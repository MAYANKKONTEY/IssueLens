# IssueLens architecture

**In one line:** IssueLens reads a GitHub repository *before* it writes anything, so a beginner gets a guide that points at real files, quotes real code and says how sure it is about each claim.

**Analogy:** a librarian who first pulls the right books off the shelf and bookmarks the pages, and only then explains them to you. The language model is the explainer, not the librarian.

## One core, five entry points

```mermaid
flowchart TB
    subgraph entry["Entry points (thin)"]
        WEB["Web app<br/><code>app.py</code> (Streamlit)"]
        PAGES["In-browser build<br/>stlite / Pyodide on GitHub Pages"]
        CLI["CLI<br/><code>issuelens analyze</code>"]
        ACT["GitHub Action<br/><code>action.yml</code>"]
        EXT["Chrome extension<br/>deep link only"]
    end
    subgraph core["issuelens package (all logic)"]
        PIPE["pipeline<br/>orchestration, cache, quotas"]
        GH["github_client<br/>REST, retries, rate limits"]
        AN["analyzer<br/>keywords, file ranking, snippets"]
        AI["ai_engine<br/>Gemma 4, JSON repair, grounding"]
        CM["comment<br/>safe Markdown for issues"]
    end
    EXT -- "?issue=URL" --> PAGES
    EXT -- "?issue=URL" --> WEB
    WEB --> PIPE
    PAGES --> PIPE
    CLI --> PIPE
    ACT --> CLI
    CLI --> CM
    PIPE --> GH
    PIPE --> AN
    PIPE --> AI
```

Every entry point calls `pipeline.run_analysis`. The extension holds no logic at all: it builds a link. That keeps one behaviour to test and one place to fix bugs.

## The analysis pipeline

1. **Parse the link.** Accepts URLs, `owner/repo#123`, Markdown links, API URLs and pasted text around them. Follows issues that were transferred to another repository. A repository link raises `RepoLinkError` (carrying owner and repo); the web app and CLI then call `list_repo_issues` to offer that repository's open issues, newcomer-labeled ones first.
2. **Fetch** the repository metadata, the issue (title, body, labels, a few top comments), the README and the full file tree (capped at 4,000 paths, shallow paths first).
3. **Rank files** (`analyzer.rank_relevant_files`). Keywords come from the issue: identifiers, file names, stack-trace frames, labels. Paths named in the issue are pinned first. No embeddings: ranking is a deterministic score over paths. Tests, docs, examples, tooling (dotfiles, tool configs, `scripts/`) and vendored or generated code are demoted unless the issue is about them; issue-template checklists are ignored; a title about dependencies ("Bump qs to 6.15.2") puts the package manifest first.
4. **Collect evidence.** The top 5 files are downloaded (bounded size, concurrently on a server, sequentially in Pyodide) and line-numbered snippets around keyword hits are cut out, with deep links.
5. **Explain.** With a Gemini key, Gemma 4 gets the issue, README excerpt, tree summary and evidence, and must answer in a fixed JSON schema. Without a key, or if the AI fails, an offline guide is built from the same evidence.
6. **Enforce grounding in code**, whatever the model said:
   - a file path that is not in the tree is removed and listed as an unverified hypothesis;
   - a file is "verified" only if its snippet contains an identifier from the issue (whole-word match);
   - issue text, comments and the README are fenced as untrusted data in the prompt.

## Design decisions and trade-offs

| Decision | Why | Cost |
|---|---|---|
| Path-based ranking, no embeddings | Deterministic, no index to build, runs in the browser, easy to test and to benchmark | Misses files whose names don't match the issue's words. The benchmark measures this. |
| Retrieval before generation | The model can only cite what was retrieved; hallucinated paths are filtered out | A wrong retrieval means a weak guide; the guide says so instead of inventing |
| Offline mode as a first-class path | The tool works with no key, no quota and no outage risk; CI needs no secrets | The offline guide is template-like |
| In-browser build (stlite) | Free hosting that never sleeps; visitors bring their own key, so no shared quota | Slow first load (Pyodide); no threads; GitHub's 60 requests/hour anonymous limit per visitor |
| Server build with shared cache | Popular issues are computed once; concurrent requests share one computation; AI calls are capped | Needs a host and a server key |
| Extension is a deep link | No permissions beyond storage, reads no page content, holds no keys | Opens a new tab instead of rendering inline |

## GitHub Action: safety choices

- **One comment per issue.** The comment carries a hidden marker (`<!-- issuelens:guide -->`); reruns edit it instead of posting again.
- **Who can trigger it.** Labels from the `labels` input, or `/issuelens` from the issue author or a repository owner, member, collaborator or contributor. Anyone else is ignored, so strangers can't spend your AI quota.
- **Output is escaped.** No raw HTML from issue text or model output, `@mentions` are neutralized (no pings), links go only to github.com or the configured app, and the comment is capped below GitHub's size limit.
- **No duplicate posts.** Comment creation is never retried (a retried POST could post twice); reads are retried.
- **No script injection.** Inputs reach the shell only through environment variables, never through `${{ }}` inside `run:`.
- **Private repositories are opt-in** (`allow-private: true`), because code snippets are sent to the AI provider.

## Accuracy benchmark

`benchmark/` measures step 3 (file ranking) on real history:

- **Cases:** merged pull requests in popular repositories whose description closes exactly one issue that was filed before the pull request.
- **Ground truth:** the source files that pull request changed and that existed before it (tests, docs, changelogs and new files removed).
- **No leakage:** files are ranked on the tree at the pull request's *base* commit, from the issue's title, body and labels only.
- **Metrics:** Hit@1/3/5, Recall@5, MRR@10, with a bootstrap 95% interval, against a naive path-match baseline.
- **Reproducible:** cases are frozen in `benchmark/cases.jsonl`; results contain no timestamps; a pull request that changes the ranker gets its new scores committed next to the code change.

Results: [benchmark/RESULTS.md](../benchmark/RESULTS.md).

## Testing strategy

| Layer | What | Where |
|---|---|---|
| Unit + integration | Parsing, ranking, grounding, AI JSON repair, client retries, CLI, comment escaping, benchmark maths | `tests/` (pytest, no network) |
| UI | Streamlit AppTest for the main flows and error states | `tests/test_app.py` |
| Browser | Full app against a fake GitHub; in-browser build boot + deep link; extension loaded in Chromium | `tests/e2e/` (Playwright) |
| Packaging | Wheel installed into an empty venv, CLI run outside the checkout | CI `package` job |
| Action | Composite action runs and skips on non-issue events | CI `action` job |
| Accuracy | Real-issue benchmark | `benchmark/`, Benchmark workflow |
