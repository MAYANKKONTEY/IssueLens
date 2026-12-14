"""File-localization benchmark: does IssueLens point at the files that actually fixed the issue?

Ground truth comes from real history. For each repository we take merged pull requests whose
description closes exactly one issue ("Fixes #123"), and record the source files that pull request
changed (tests, docs, changelogs and new files are left out: a guide cannot point at a file that
does not exist yet). We then rank the repository's file tree *at the pull request's base commit*
using only the issue's title, body and labels, exactly as the app does, and check where the
changed files land.

Two commands (both need network access to api.github.com; GITHUB_TOKEN raises the rate limit):

    python -m benchmark collect   # freeze cases into benchmark/cases.jsonl
    python -m benchmark run       # rank, score, write benchmark/results.json and RESULTS.md

Results are deterministic for a given cases file and code: no timestamps, fixed bootstrap seed.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import random
import re
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from issuelens import analyzer
from issuelens.github_client import GitHubAPIError, GitHubClient, RateLimitExceededError

HERE = Path(__file__).resolve().parent
CASES_FILE = HERE / "cases.jsonl"
RESULTS_FILE = HERE / "results.json"
REPORT_FILE = HERE / "RESULTS.md"
CACHE_DIR = HERE.parent / ".bench-cache"

# A spread of languages, sizes and project styles. Edit and re-run `collect` to change the set.
REPOS: Tuple[str, ...] = (
    "pallets/click",
    "pallets/flask",
    "psf/requests",
    "pytest-dev/pytest",
    "pydantic/pydantic",
    "encode/httpx",
    "cli/cli",
    "prettier/prettier",
    "vitejs/vite",
    "expressjs/express",
)
MERGED_BEFORE = "2026-12-01"   # fixed cut-off so a re-collect finds the same pull requests
CASES_PER_REPO = 10
MAX_PRS_CHECKED_PER_REPO = 40
MAX_CHANGED_FILES = 30         # skip sweeping refactors
MAX_TRUTH_FILES = 5
TREE_MAX_ITEMS = 4000          # same cap as the app (pipeline.TREE_MAX_ITEMS)
TOP_K = 10
BOOTSTRAP_SAMPLES = 2000
SEARCH_PAUSE_S = 2.5
SEED = 1234

_CLOSING = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s*:?\s+"
    r"(?:(?P<url>https://github\.com/(?P<uo>[\w.-]+)/(?P<ur>[\w.-]+)/issues/(?P<un>\d+))"
    r"|(?:(?P<o>[\w.-]+)/(?P<r>[\w.-]+))?#(?P<n>\d+))",
    re.IGNORECASE,
)
_DOC_EXT = (".md", ".mdx", ".rst", ".txt", ".adoc")
_DOC_DIRS = ("docs/", "doc/", "documentation/", "changelog.d/", "changes/", ".changeset/", "newsfragments/",
             ".github/", "site/", "website/", "examples/", "example/")
_DOC_NAMES = ("changelog", "changes", "history", "news", "release-notes", "authors", "contributors")


# ---------------------------------------------------------------------------
# collection
# ---------------------------------------------------------------------------

def closing_issue_numbers(text: str, owner: str, repo: str) -> List[int]:
    """Issue numbers in ``owner/repo`` that ``text`` closes with a GitHub closing keyword."""
    found: List[int] = []
    for m in _CLOSING.finditer(text or ""):
        if m.group("url"):
            o, r, n = m.group("uo"), m.group("ur"), m.group("un")
        else:
            o, r, n = m.group("o") or owner, m.group("r") or repo, m.group("n")
        if o.lower() == owner.lower() and r.lower() == repo.lower():
            num = int(n)
            if num > 0 and num not in found:
                found.append(num)
    return found


def is_docs_path(path: str) -> bool:
    low = path.lower()
    name = low.rsplit("/", 1)[-1]
    stem = name.split(".", 1)[0]
    return low.endswith(_DOC_EXT) or low.startswith(_DOC_DIRS) or stem in _DOC_NAMES


def truth_files(pr_files: Iterable[Dict[str, Any]]) -> List[str]:
    """Source files a fix changed that existed before it (what a guide could have pointed at)."""
    out: List[str] = []
    for f in pr_files:
        status = f.get("status")
        path = f.get("previous_filename") if status == "renamed" else f.get("filename")
        if status not in ("modified", "removed", "renamed", "changed") or not isinstance(path, str):
            continue
        if analyzer.is_test_path(path) or analyzer.is_ignored_path(path) or is_docs_path(path) or path in out:
            continue
        out.append(path)
    return out


def _labels(issue: Dict[str, Any]) -> List[str]:
    return [str(lb.get("name")) for lb in issue.get("labels") or [] if isinstance(lb, dict) and lb.get("name")]


def collect_repo(client: Any, full_name: str, per_repo: int = CASES_PER_REPO,
                 log: Callable[[str], None] = print,
                 pause: Callable[[float], None] = time.sleep) -> List[Dict[str, Any]]:
    owner, repo = full_name.split("/", 1)
    query = f"repo:{full_name} is:pr is:merged linked:issue merged:<{MERGED_BEFORE}"
    cases: List[Dict[str, Any]] = []
    checked = 0
    seen_issues: set = set()
    page = 1
    while len(cases) < per_repo and checked < MAX_PRS_CHECKED_PER_REPO and page <= 3:
        pause(SEARCH_PAUSE_S)  # the search API allows 30 requests a minute
        found = client.get_json("/search/issues", {"q": query, "sort": "created", "order": "desc",
                                                   "per_page": 50, "page": page})
        items = (found or {}).get("items") or []
        if not items:
            break
        for item in items:
            if len(cases) >= per_repo or checked >= MAX_PRS_CHECKED_PER_REPO:
                break
            checked += 1
            try:
                case = _case_from_pr(client, owner, repo, item, seen_issues)
            except RateLimitExceededError:
                raise
            except GitHubAPIError as exc:
                log(f"  {full_name}#{item.get('number')}: skipped ({exc})")
                continue
            if case:
                seen_issues.add(case["issue_number"])
                cases.append(case)
        page += 1
    log(f"{full_name}: {len(cases)} case(s) from {checked} pull request(s)")
    return cases


def _case_from_pr(client: Any, owner: str, repo: str, item: Dict[str, Any],
                  seen_issues: set) -> Optional[Dict[str, Any]]:
    """Build a case from one search hit, or None. Cheap checks first: the search hit already has the text."""
    number = int(item.get("number") or 0)
    issues = closing_issue_numbers(f"{item.get('title') or ''}\n{item.get('body') or ''}", owner, repo)
    if number <= 0 or len(issues) != 1 or issues[0] in seen_issues:
        return None
    base = f"/repos/{owner}/{repo}"
    issue = client.get_json(f"{base}/issues/{issues[0]}")
    if not isinstance(issue, dict) or issue.get("pull_request") is not None:
        return None
    if str(issue.get("created_at") or "") > str(item.get("created_at") or ""):
        return None  # issue filed after the fix: it would describe the answer
    pr = client.get_json(f"{base}/pulls/{number}")
    if not isinstance(pr, dict) or not pr.get("merged_at") or int(pr.get("changed_files") or 0) > MAX_CHANGED_FILES:
        return None
    files = client.get_json(f"{base}/pulls/{number}/files", {"per_page": 100})
    truth = truth_files(files if isinstance(files, list) else [])
    if not truth or len(truth) > MAX_TRUTH_FILES:
        return None
    return {
        "repo": f"{owner}/{repo}",
        "issue_number": int(issue["number"]),
        "pr_number": number,
        "base_sha": str((pr.get("base") or {}).get("sha") or ""),
        "title": str(issue.get("title") or ""),
        "body": str(issue.get("body") or ""),
        "labels": _labels(issue),
        "truth": truth,
    }


def write_cases(cases: Sequence[Dict[str, Any]], path: Path = CASES_FILE) -> None:
    ordered = sorted(cases, key=lambda c: (c["repo"].lower(), c["issue_number"]))
    path.write_text("".join(json.dumps(c, ensure_ascii=False, sort_keys=True) + "\n" for c in ordered),
                    encoding="utf-8")


def read_cases(path: Path = CASES_FILE) -> List[Dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


# ---------------------------------------------------------------------------
# ranking
# ---------------------------------------------------------------------------

def rank_issuelens(case: Dict[str, Any], tree: List[str], k: int = TOP_K) -> List[str]:
    """Exactly what the app does (pipeline.run_analysis): keywords, then path ranking."""
    keywords = analyzer.extract_keywords(case["title"], case["body"], case["labels"])
    ranked = analyzer.rank_relevant_files(tree, keywords, top_n=k, issue_text=f"{case['title']}\n{case['body']}")
    return [r["path"] for r in ranked]


_WORD = re.compile(r"[A-Za-z][A-Za-z0-9]{2,}")
_STOP = frozenset("the and for with this that from when not are but was can have has you its use using into "
                  "should would could there their what which will does doesn don't been also then than only "
                  "error issue bug fix get set add new file files code like just one two".split())


def _tokens(text: str) -> set:
    out = set()
    for w in _WORD.findall(text):
        for part in re.findall(r"[A-Z]?[a-z0-9]+|[A-Z]+(?![a-z])", w) or [w]:
            low = part.lower()
            if len(low) >= 3 and low not in _STOP:
                out.add(low)
    return out


def rank_baseline(case: Dict[str, Any], tree: List[str], k: int = TOP_K) -> List[str]:
    """Naive baseline: count issue words that appear in the file path (what a quick search would find)."""
    words = _tokens(f"{case['title']} {case['body']}")
    scored = []
    for path in tree:
        if analyzer.is_ignored_path(path):
            continue
        hits = len(words & _tokens(path.replace("/", " ").replace("_", " ").replace("-", " ").replace(".", " ")))
        if hits:
            scored.append((-hits, path.count("/"), len(path), path))
    scored.sort()
    return [s[3] for s in scored[:k]]


RANKERS: Dict[str, Callable[[Dict[str, Any], List[str], int], List[str]]] = {
    "issuelens": rank_issuelens,
    "baseline_path_match": rank_baseline,
}


# ---------------------------------------------------------------------------
# scoring
# ---------------------------------------------------------------------------

def score_case(ranked: Sequence[str], truth: Sequence[str]) -> Dict[str, float]:
    truth_set = set(truth)
    first = next((i for i, p in enumerate(ranked) if p in truth_set), None)
    return {
        "hit@1": float(first is not None and first < 1),
        "hit@3": float(first is not None and first < 3),
        "hit@5": float(first is not None and first < 5),
        "recall@5": len(truth_set & set(ranked[:5])) / len(truth_set) if truth_set else 0.0,
        "mrr@10": 1.0 / (first + 1) if first is not None and first < 10 else 0.0,
        "first_rank": float(first + 1) if first is not None else 0.0,
    }


METRICS = ("hit@1", "hit@3", "hit@5", "recall@5", "mrr@10")


def aggregate(rows: Sequence[Dict[str, float]]) -> Dict[str, float]:
    if not rows:
        return {m: 0.0 for m in METRICS}
    return {m: round(sum(r[m] for r in rows) / len(rows), 4) for m in METRICS}


def bootstrap_ci(values: Sequence[float], samples: int = BOOTSTRAP_SAMPLES, seed: int = SEED) -> Tuple[float, float]:
    """95% percentile bootstrap interval for the mean (deterministic seed)."""
    if not values:
        return (0.0, 0.0)
    rng = random.Random(seed)
    n = len(values)
    means = sorted(sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(samples))
    return (round(means[int(0.025 * samples)], 4), round(means[int(0.975 * samples) - 1], 4))


def evaluate(cases: Sequence[Dict[str, Any]], tree_for: Callable[[Dict[str, Any]], Optional[List[str]]],
             log: Callable[[str], None] = print) -> Dict[str, Any]:
    per_case: List[Dict[str, Any]] = []
    skipped: List[Dict[str, str]] = []
    for case in cases:
        tree = tree_for(case)
        cid = f"{case['repo']}#{case['issue_number']}"
        if not tree:
            skipped.append({"case": cid, "reason": "file tree unavailable"})
            continue
        in_tree = set(tree)
        truth = [p for p in case["truth"] if p in in_tree]
        if not truth:
            skipped.append({"case": cid, "reason": "changed files not in the searchable tree"})
            continue
        row: Dict[str, Any] = {"case": cid, "repo": case["repo"], "pr": case["pr_number"], "truth": truth,
                               "issue_names_file": bool(analyzer.extract_path_candidates(
                                   f"{case['title']}\n{case['body']}"))}
        for name, ranker in RANKERS.items():
            ranked = ranker(case, tree, TOP_K)
            row[name] = {"top5": ranked[:5], **score_case(ranked, truth)}
        per_case.append(row)
        log(f"{cid}: issuelens rank {row['issuelens']['first_rank'] or '-'}, "
            f"baseline rank {row['baseline_path_match']['first_rank'] or '-'}")

    overall: Dict[str, Any] = {}
    for name in RANKERS:
        rows = [r[name] for r in per_case]
        overall[name] = aggregate(rows)
        overall[name]["hit@5_ci95"] = list(bootstrap_ci([r["hit@5"] for r in rows]))
        overall[name]["mrr@10_ci95"] = list(bootstrap_ci([r["mrr@10"] for r in rows]))
    by_repo = {}
    for repo in sorted({r["repo"] for r in per_case}, key=str.lower):
        rows = [r for r in per_case if r["repo"] == repo]
        by_repo[repo] = {"cases": len(rows), **{n: aggregate([r[n] for r in rows]) for n in RANKERS}}
    return {"cases": len(per_case), "skipped": skipped, "overall": overall, "by_repo": by_repo,
            "per_case": per_case}


# ---------------------------------------------------------------------------
# I/O: trees (cached), report
# ---------------------------------------------------------------------------

class TreeCache:
    """File trees by (repo, commit), cached on disk as gzip JSON so re-runs make no tree requests."""

    def __init__(self, client: Any, cache_dir: Path = CACHE_DIR):
        self.client = client
        self.cache_dir = cache_dir

    def __call__(self, case: Dict[str, Any]) -> Optional[List[str]]:
        sha = case.get("base_sha") or ""
        if not re.fullmatch(r"[0-9a-f]{40}", sha):
            return None
        path = self.cache_dir / case["repo"].replace("/", "__") / f"{sha}.json.gz"
        if path.is_file():
            return json.loads(gzip.decompress(path.read_bytes()))
        owner, repo = case["repo"].split("/", 1)
        tree = self.client.fetch_file_tree(owner, repo, default_branch=sha, branch=sha, max_items=TREE_MAX_ITEMS)
        if tree:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(gzip.compress(json.dumps(tree).encode()))
        return tree or None


def _pct(x: float) -> str:
    return f"{100 * x:.0f}%"


def render_report(results: Dict[str, Any], cases_sha: str) -> str:
    o = results["overall"]
    il, bl = o["issuelens"], o["baseline_path_match"]
    lines = [
        "# IssueLens file-localization benchmark",
        "",
        "<!-- Generated by `python -m benchmark run`. Do not edit by hand. -->",
        "",
        f"**{results['cases']} real issues** from {len(results['by_repo'])} open-source repositories. For each one, "
        "the ground truth is the set of existing source files changed by the merged pull request that closed it. "
        "Files are ranked from the issue text alone, on the repository as it was before the fix.",
        "",
        "| Ranker | Hit@1 | Hit@3 | Hit@5 | Recall@5 | MRR@10 |",
        "|---|---|---|---|---|---|",
    ]
    for label, m in (("**IssueLens**", il), ("Path-match baseline", bl)):
        lines.append(f"| {label} | {_pct(m['hit@1'])} | {_pct(m['hit@3'])} | {_pct(m['hit@5'])} | "
                     f"{_pct(m['recall@5'])} | {m['mrr@10']:.2f} |")
    lo, hi = il["hit@5_ci95"]
    lines += [
        "",
        f"Hit@5 = at least one fixed file is in the top 5 suggestions (IssueLens 95% CI: {_pct(lo)}-{_pct(hi)}, "
        "bootstrap). Recall@5 = share of the fixed files found in the top 5. MRR@10 = mean of 1/rank of the first "
        "fixed file (0 if not in the top 10).",
        "",
        "## By repository",
        "",
        "| Repository | Cases | IssueLens Hit@5 | Baseline Hit@5 | IssueLens MRR@10 |",
        "|---|---|---|---|---|",
    ]
    for repo, r in results["by_repo"].items():
        lines.append(f"| [{repo}](https://github.com/{repo}) | {r['cases']} | {_pct(r['issuelens']['hit@5'])} | "
                     f"{_pct(r['baseline_path_match']['hit@5'])} | {r['issuelens']['mrr@10']:.2f} |")
    named = [r for r in results["per_case"] if r["issue_names_file"]]
    unnamed = [r for r in results["per_case"] if not r["issue_names_file"]]
    lines += [
        "",
        "## Where it struggles",
        "",
        f"- Issues that name a file or path: {len(named)} cases, Hit@5 "
        f"{_pct(aggregate([r['issuelens'] for r in named])['hit@5'])}.",
        f"- Issues that name no file: {len(unnamed)} cases, Hit@5 "
        f"{_pct(aggregate([r['issuelens'] for r in unnamed])['hit@5'])}. The ranker only sees paths, not file "
        "contents, so vague bug reports are the hard part.",
        f"- {len(results['skipped'])} collected case(s) were skipped (tree unavailable or fixed files outside "
        "the searchable tree).",
        "",
        "## Method",
        "",
        "- Cases: merged pull requests found with `linked:issue`, merged before "
        f"{MERGED_BEFORE}, whose description closes exactly one issue filed before the pull request. Pull requests "
        f"touching more than {MAX_CHANGED_FILES} files, or more than {MAX_TRUTH_FILES} source files, are left out.",
        "- Ground truth: changed files that existed before the fix, minus tests, docs, changelogs and build files.",
        "- IssueLens: `analyzer.extract_keywords` + `analyzer.rank_relevant_files`, the same calls the app makes, "
        f"on the tree at the pull request's base commit (capped at {TREE_MAX_ITEMS} files, as in the app).",
        "- Baseline: rank paths by how many issue words appear in them.",
        "- Caveats: one fix per issue (other valid places to change are counted as misses); issue text may have "
        "been edited after the fix; the AI step is not part of this score (it only explains files ranked here). "
        "Ranking fixes were found by studying misses on these same cases, so expect somewhat lower numbers on "
        "issues the ranker has never seen.",
        "",
        f"Cases file SHA-256: `{cases_sha}`. Reproduce: `python -m benchmark run` "
        "(needs network; set `GITHUB_TOKEN` for a higher rate limit).",
        "",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m benchmark", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect", help="freeze benchmark cases from GitHub history")
    c.add_argument("--repos", nargs="*", default=list(REPOS))
    c.add_argument("--per-repo", type=int, default=CASES_PER_REPO)
    r = sub.add_parser("run", help="rank and score the frozen cases")
    r.add_argument("--summary", default="", help="also append the report to this file (e.g. $GITHUB_STEP_SUMMARY)")
    args = ap.parse_args(argv)

    client = GitHubClient()
    try:
        if args.cmd == "collect":
            cases: List[Dict[str, Any]] = []
            for full_name in args.repos:
                try:
                    cases += collect_repo(client, full_name, args.per_repo)
                except RateLimitExceededError as exc:
                    print(f"GitHub rate limit reached during {full_name}: {exc}. Nothing written; "
                          "retry after the reset (a partial set would skew the per-repository mix).", file=sys.stderr)
                    return 1
                except GitHubAPIError as exc:
                    print(f"{full_name}: skipped ({exc})", file=sys.stderr)
            if not cases:
                print("No cases collected.", file=sys.stderr)
                return 1
            write_cases(cases)
            print(f"Wrote {len(cases)} cases to {CASES_FILE}")
            return 0

        if not CASES_FILE.is_file():
            print(f"{CASES_FILE} not found; run `python -m benchmark collect` first.", file=sys.stderr)
            return 1
        try:
            results = evaluate(read_cases(), TreeCache(client))
        except RateLimitExceededError as exc:
            print(f"GitHub rate limit reached: {exc}. Trees fetched so far are cached; re-run after the reset.",
                  file=sys.stderr)
            return 1
        if not results["cases"]:
            print("No case could be scored.", file=sys.stderr)
            return 1
        cases_sha = hashlib.sha256(CASES_FILE.read_bytes()).hexdigest()
        results["cases_sha256"] = cases_sha
        RESULTS_FILE.write_text(json.dumps(results, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        report = render_report(results, cases_sha)
        REPORT_FILE.write_text(report, encoding="utf-8")
        if args.summary:
            with open(args.summary, "a", encoding="utf-8") as fh:
                fh.write(report)
        il = results["overall"]["issuelens"]
        print(f"\n{results['cases']} cases: Hit@5 {_pct(il['hit@5'])}, MRR@10 {il['mrr@10']:.2f}")
        return 0
    finally:
        client.close()
