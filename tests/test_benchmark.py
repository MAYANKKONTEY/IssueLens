"""Tests for the file-localization benchmark (benchmark/bench.py). No network: a fake client."""

import json

import pytest

from benchmark import bench


class FakeClient:
    def __init__(self, routes, trees=None):
        self.routes = routes
        self.trees = trees or {}
        self.calls = []

    def get_json(self, endpoint, params=None):
        self.calls.append(endpoint)
        value = self.routes[endpoint]
        if isinstance(value, Exception):
            raise value
        return value

    def fetch_file_tree(self, owner, repo, default_branch="main", branch=None, max_items=4000):
        self.calls.append(f"tree:{owner}/{repo}@{branch}")
        return list(self.trees.get(branch, []))


SHA = "a" * 40


def search_hit(number, body, created="2025-02-01T00:00:00Z", title="Fix it"):
    return {"number": number, "title": title, "body": body, "created_at": created, "pull_request": {}}


def make_routes(extra=None):
    routes = {
        "/search/issues": {"items": [
            search_hit(10, "Fixes #5"),
            search_hit(11, "No closing keyword, see #6"),
            search_hit(12, "Closes #7 and fixes #8"),
            search_hit(13, "Resolves https://github.com/acme/widgets/issues/9"),
        ]},
        "/repos/acme/widgets/issues/5": {"number": 5, "title": "Crash in parser", "body": "parse_config fails",
                                        "labels": [{"name": "bug"}], "created_at": "2025-01-01T00:00:00Z"},
        "/repos/acme/widgets/pulls/10": {"merged_at": "2025-02-02T00:00:00Z", "changed_files": 3,
                                        "base": {"sha": SHA}},
        "/repos/acme/widgets/pulls/10/files": [
            {"filename": "src/widgets/parser.py", "status": "modified"},
            {"filename": "tests/test_parser.py", "status": "modified"},
            {"filename": "CHANGES.rst", "status": "modified"},
            {"filename": "src/widgets/new_helper.py", "status": "added"},
        ],
        # issue 9 was filed after the pull request: excluded
        "/repos/acme/widgets/issues/9": {"number": 9, "title": "x", "body": "", "labels": [],
                                        "created_at": "2025-03-01T00:00:00Z"},
    }
    routes.update(extra or {})
    return routes


def test_closing_issue_numbers_accepts_keywords_refs_and_urls_in_the_same_repo():
    text = ("Fixes #12. closes acme/widgets#13, Resolved: #14\nfix https://github.com/acme/widgets/issues/15 "
            "fixes other/repo#99 see #100 fixes #12")
    assert bench.closing_issue_numbers(text, "acme", "widgets") == [12, 13, 14, 15]
    assert bench.closing_issue_numbers("Prefix #3", "a", "b") == []
    assert bench.closing_issue_numbers("", "a", "b") == []


def test_truth_files_keeps_existing_source_files_only():
    files = [
        {"filename": "src/app.py", "status": "modified"},
        {"filename": "src/new.py", "status": "added"},
        {"filename": "src/moved.py", "previous_filename": "src/old.py", "status": "renamed"},
        {"filename": "src/gone.py", "status": "removed"},
        {"filename": "tests/test_app.py", "status": "modified"},
        {"filename": "docs/usage.md", "status": "modified"},
        {"filename": "CHANGELOG.md", "status": "modified"},
        {"filename": "changelog.d/123.bugfix", "status": "added"},
        {"filename": "node_modules/x/index.js", "status": "modified"},
        {"filename": "src/app.py", "status": "modified"},
    ]
    assert bench.truth_files(files) == ["src/app.py", "src/old.py", "src/gone.py"]


def test_collect_repo_builds_cases_from_history():
    client = FakeClient(make_routes())
    cases = bench.collect_repo(client, "acme/widgets", per_repo=5, log=lambda _m: None, pause=lambda _s: None)
    assert cases == [{
        "repo": "acme/widgets", "issue_number": 5, "pr_number": 10, "base_sha": SHA,
        "title": "Crash in parser", "body": "parse_config fails", "labels": ["bug"],
        "truth": ["src/widgets/parser.py"],
    }]
    # hits with no closing keyword or two issues never cost a request
    assert not any(c.startswith("/repos/acme/widgets/issues/6") for c in client.calls)
    assert "/repos/acme/widgets/pulls/13" not in client.calls  # issue filed after the PR: PR not fetched


def test_collect_skips_unmerged_large_and_pull_request_targets():
    routes = make_routes({
        "/search/issues": {"items": [search_hit(20, "fixes #21"), search_hit(22, "fixes #23"),
                                     search_hit(24, "fixes #25")]},
        "/repos/acme/widgets/issues/21": {"number": 21, "pull_request": {}, "created_at": "2025-01-01"},
        "/repos/acme/widgets/issues/23": {"number": 23, "title": "t", "body": "", "labels": [],
                                         "created_at": "2025-01-01"},
        "/repos/acme/widgets/pulls/22": {"merged_at": "2025-02-01", "changed_files": 500, "base": {"sha": SHA}},
        "/repos/acme/widgets/issues/25": {"number": 25, "title": "t", "body": "", "labels": [],
                                         "created_at": "2025-01-01"},
        "/repos/acme/widgets/pulls/24": {"merged_at": None, "changed_files": 1, "base": {"sha": SHA}},
    })
    assert bench.collect_repo(FakeClient(routes), "acme/widgets", log=lambda _m: None, pause=lambda _s: None) == []


def test_collect_stops_on_rate_limit():
    routes = make_routes({"/repos/acme/widgets/issues/5": bench.RateLimitExceededError("limit")})
    with pytest.raises(bench.RateLimitExceededError):
        bench.collect_repo(FakeClient(routes), "acme/widgets", log=lambda _m: None, pause=lambda _s: None)


def test_score_case_metrics():
    ranked = ["a.py", "b.py", "c.py", "d.py", "e.py", "f.py"]
    s = bench.score_case(ranked, ["c.py", "f.py"])
    assert s["hit@1"] == 0 and s["hit@3"] == 1 and s["hit@5"] == 1
    assert s["recall@5"] == 0.5 and s["mrr@10"] == pytest.approx(1 / 3) and s["first_rank"] == 3
    miss = bench.score_case(ranked, ["z.py"])
    assert miss["hit@5"] == 0 and miss["mrr@10"] == 0 and miss["first_rank"] == 0


def test_bootstrap_is_deterministic_and_bounded():
    values = [1.0, 0.0, 1.0, 1.0, 0.0, 1.0, 0.0, 1.0]
    lo, hi = bench.bootstrap_ci(values)
    assert (lo, hi) == bench.bootstrap_ci(values)
    assert 0.0 <= lo <= sum(values) / len(values) <= hi <= 1.0
    assert bench.bootstrap_ci([]) == (0.0, 0.0)


TREE = ["README.md", "src/widgets/__init__.py", "src/widgets/parser.py", "src/widgets/config.py",
        "src/widgets/cli.py", "tests/test_parser.py", "docs/index.md"]


def test_rankers_find_the_parser_file():
    case = {"title": "Crash in parser when config has tabs", "body": "`parse_config` raises in parser.py",
            "labels": ["bug"]}
    assert bench.rank_issuelens(case, TREE)[0] == "src/widgets/parser.py"
    assert "src/widgets/parser.py" in bench.rank_baseline(case, TREE)[:3]
    assert bench.rank_baseline({"title": "", "body": "", "labels": []}, TREE) == []


def test_evaluate_and_report(tmp_path):
    cases = [
        {"repo": "acme/widgets", "issue_number": 5, "pr_number": 10, "base_sha": SHA,
         "title": "Crash in parser", "body": "parse_config fails on tabs", "labels": ["bug"],
         "truth": ["src/widgets/parser.py"]},
        {"repo": "acme/widgets", "issue_number": 6, "pr_number": 11, "base_sha": SHA,
         "title": "Something vague", "body": "", "labels": [], "truth": ["src/deleted_later.py"]},
        {"repo": "acme/other", "issue_number": 1, "pr_number": 2, "base_sha": "not-a-sha",
         "title": "x", "body": "", "labels": [], "truth": ["a.py"]},
    ]
    client = FakeClient({}, trees={SHA: TREE})
    cache = bench.TreeCache(client, cache_dir=tmp_path)
    results = bench.evaluate(cases, cache, log=lambda _m: None)
    assert results["cases"] == 1
    assert {s["reason"] for s in results["skipped"]} == {"changed files not in the searchable tree",
                                                         "file tree unavailable"}
    assert results["overall"]["issuelens"]["hit@1"] == 1.0
    assert set(results["by_repo"]) == {"acme/widgets"}

    # trees are cached on disk: a second run makes no tree request
    calls_before = len(client.calls)
    assert bench.evaluate(cases[:1], bench.TreeCache(client, cache_dir=tmp_path), log=lambda _m: None)["cases"] == 1
    assert len(client.calls) == calls_before

    report = bench.render_report(results, "f" * 64)
    assert "| **IssueLens** | 100% |" in report and "acme/widgets" in report and "f" * 64 in report
    assert json.loads(json.dumps(results)) == results  # serializable, no timestamps or sets


def test_cases_file_round_trip(tmp_path):
    path = tmp_path / "cases.jsonl"
    cases = [{"repo": "b/b", "issue_number": 2, "truth": []}, {"repo": "A/a", "issue_number": 9, "truth": []}]
    bench.write_cases(cases, path)
    assert [c["repo"] for c in bench.read_cases(path)] == ["A/a", "b/b"]


def test_run_without_cases_file_explains(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(bench, "CASES_FILE", tmp_path / "missing.jsonl")
    assert bench.main(["run"]) == 1
    assert "collect" in capsys.readouterr().err
