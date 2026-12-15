"""Tests for pipeline.py - fully offline (GitHubClient and GemmaEngine are faked)."""

from __future__ import annotations

import copy
import pickle
import threading
import time
from typing import Any, Dict, List, Optional

import pytest

from issuelens import pipeline
from issuelens.ai_engine import (
    GemmaAPIError,
    GemmaEngine,
    GemmaQuotaExceededError,
    InvalidAPIKeyError,
    IssueAnalysisResult,
)
from issuelens.github_client import (
    GitHubNetworkError,
    IssueData,
    RateLimitExceededError,
    RepoMetadata,
    ResourceNotFoundError,
)
from issuelens.pipeline import AnalysisBundle, PipelineError
from issuelens.sample_data import SAMPLE_ISSUES

FILES = {
    "src/widgets/parser.py": "\n".join(
        ["import re", "", "def parse_widget(text):", "    # parse widget config", "    return text.strip()"]
        + [f"# filler line {i}" for i in range(30)]
    ),
    "tests/test_parser.py": "def test_parse_widget():\n    assert parse_widget(' a ') == 'a'\n",
    "README.md": "# Widgets\n",
}


class FakeGitHub:
    """Stand-in for github_client.GitHubClient (records instances for assertions)."""

    instances: List["FakeGitHub"] = []
    fail_repo: Optional[Exception] = None
    fail_issue: Optional[Exception] = None
    issue_overrides: Dict[str, Any] = {}
    tree: List[str] = list(FILES)
    truncated = False

    def __init__(self, token: Optional[str] = None, **kwargs: Any) -> None:
        self.token = token
        self.closed = False
        self.last_tree_truncated = False
        FakeGitHub.instances.append(self)

    def close(self) -> None:
        self.closed = True

    def fetch_repo_metadata(self, owner: str, repo: str) -> RepoMetadata:
        if FakeGitHub.fail_repo:
            raise FakeGitHub.fail_repo
        return RepoMetadata(
            owner=owner, name=repo, full_name=f"{owner}/{repo}", description="Widgets",
            default_branch="develop", language="Python", stars=42, forks=3, open_issues=7,
            html_url=f"https://github.com/{owner}/{repo}",
        )

    def fetch_issue(self, owner: str, repo: str, number: int) -> IssueData:
        if FakeGitHub.fail_issue:
            raise FakeGitHub.fail_issue
        data = dict(
            owner=owner, repo=repo, number=number, title="parse_widget strips too much",
            body="Calling `parse_widget` in parser.py removes inner spaces.", state="open",
            html_url=f"https://github.com/{owner}/{repo}/issues/{number}", author="alice",
            created_at="2024-01-01T00:00:00Z", labels=["bug", "good first issue"], comments_count=1,
            top_comments=["Confirmed."], is_pull_request=False,
        )
        data.update(FakeGitHub.issue_overrides)
        return IssueData(**data)

    def fetch_readme(self, owner: str, repo: str, max_chars: int = 8000) -> str:
        return "# Widgets"

    def fetch_file_tree(self, owner, repo, default_branch="main", branch=None, max_items=4000):
        assert default_branch == "develop", "pipeline must use the repo default branch"
        self.last_tree_truncated = FakeGitHub.truncated
        return list(FakeGitHub.tree)

    def fetch_file_content(self, owner, repo, path, ref=None, branch=None):
        return FILES.get(path)

    get_file_content = fetch_file_content

    open_issues: List[Dict[str, Any]] = []

    def list_open_issues(self, owner, repo, limit=100):
        return [dict(i) for i in FakeGitHub.open_issues]


class FakeEngine(GemmaEngine):
    """Real engine (so offline synthesis works) with a faked live call."""

    calls: List[Dict[str, Any]] = []
    error: Optional[Exception] = None

    def analyze_issue(self, repo_name, issue_meta, readme_summary, file_tree, evidence_list,
                      use_demo_fallback=False, **kwargs):
        FakeEngine.calls.append({"api_key": self.api_key, "repo": repo_name, "kwargs": kwargs})
        if FakeEngine.error:
            raise FakeEngine.error
        data = copy.deepcopy(SAMPLE_ISSUES["pallets/flask#5000"]["analysis"])
        data["issue_title"] = issue_meta["title"]
        data["raw_model_name"] = "gemma-test"
        return IssueAnalysisResult.model_validate(data)


@pytest.fixture(autouse=True)
def fakes(monkeypatch):
    FakeGitHub.instances = []
    FakeGitHub.fail_repo = None
    FakeGitHub.fail_issue = None
    FakeGitHub.issue_overrides = {}
    FakeGitHub.tree = list(FILES)
    FakeGitHub.truncated = False
    FakeGitHub.open_issues = []
    FakeEngine.calls = []
    FakeEngine.error = None
    for var in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GITHUB_TOKEN", "GEMMA_MODEL"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(pipeline, "GitHubClient", FakeGitHub)
    monkeypatch.setattr(pipeline, "GemmaEngine", FakeEngine)
    pipeline.set_ai_concurrency(4)
    yield


URL = "https://github.com/acme/widgets/issues/7"


def run(url: str = URL, **kw: Any) -> AnalysisBundle:
    kw.setdefault("gemini_api_key", "test-key")
    kw.setdefault("github_token", None)
    return pipeline.run_analysis(url, **kw)


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------


def test_live_success_bundle_shape():
    messages: List[str] = []
    b = run(progress=messages.append)
    assert b.mode == "live"
    assert b.issue_key == "acme/widgets#7"
    assert b.repo["default_branch"] == "develop"
    for k in ("title", "number", "body", "labels", "author", "state", "html_url", "is_pull_request", "comments_count"):
        assert k in b.issue
    assert b.issue["number"] == 7 and b.issue["labels"] == ["bug", "good first issue"]
    assert b.file_tree_size == len(FILES)
    assert b.tree_truncated is False
    assert b.evidence and b.evidence[0]["path"] == "src/widgets/parser.py"
    ev = b.evidence[0]
    assert ev["url"].startswith("https://github.com/acme/widgets/blob/develop/src/widgets/parser.py#L")
    assert "parse_widget" in b.keywords
    assert b.analysis.issue_title == "parse_widget strips too much"
    assert b.model_name == "gemma-test"
    assert b.cacheable is True and b.warnings == []
    assert b.elapsed_s >= 0
    assert messages and messages[-1] == "Done."
    assert FakeEngine.calls[0]["api_key"] == "test-key"
    assert all(c.closed for c in FakeGitHub.instances), "GitHub client must be closed"


def test_shorthand_reference_and_case_normalization():
    b = run("ACME/Widgets#7")
    assert b.issue_key == "acme/widgets#7"


def test_progress_callback_errors_are_ignored():
    def boom(_msg):
        raise RuntimeError("ui gone")

    assert run(progress=boom).mode == "live"


# ---------------------------------------------------------------------------
# Input validation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "   ",
        "not a url",
        "https://gitlab.com/acme/widgets/issues/1",
        "https://github.com/acme/widgets",
        "https://github.com/acme/widgets/issues/abc",
        "javascript:alert(1)",
        "https://github.com/" + "a" * 600,
    ],
)
def test_invalid_url(bad):
    with pytest.raises(PipelineError) as ei:
        run(bad)
    assert ei.value.kind == "invalid_url"
    assert ei.value.user_message and ei.value.hint
    assert not FakeGitHub.instances, "no network call for invalid input"


# ---------------------------------------------------------------------------
# GitHub failures
# ---------------------------------------------------------------------------


def test_repo_not_found():
    FakeGitHub.fail_repo = ResourceNotFoundError("nope", status_code=404)
    with pytest.raises(PipelineError) as ei:
        run()
    assert ei.value.kind == "not_found"
    assert "repository" in ei.value.user_message.lower()


def test_issue_not_found():
    FakeGitHub.fail_issue = ResourceNotFoundError("nope", status_code=404)
    with pytest.raises(PipelineError) as ei:
        run()
    assert ei.value.kind == "not_found"
    assert "#7" in ei.value.user_message


def test_rate_limit_falls_back_to_demo_for_sample_issue():
    FakeGitHub.fail_repo = RateLimitExceededError("limit", status_code=403, reset_time=int(time.time()) + 600)
    key = next(iter(SAMPLE_ISSUES))
    b = run(SAMPLE_ISSUES[key]["issue_url"])
    assert b.mode == "demo"
    assert b.cacheable is False
    assert any("GitHub could not be reached" in w for w in b.warnings)
    assert any("Demo sample (pre-computed)" in w for w in b.warnings)
    assert b.issue["title"] == SAMPLE_ISSUES[key]["title"]


def test_network_error_falls_back_to_demo_for_sample_issue():
    FakeGitHub.fail_issue = GitHubNetworkError("down")
    key = list(SAMPLE_ISSUES)[-1]
    assert run(SAMPLE_ISSUES[key]["issue_url"]).mode == "demo"


def test_rate_limit_without_fallback_raises():
    FakeGitHub.fail_repo = RateLimitExceededError("limit", status_code=429, reset_time=int(time.time()) + 300)
    with pytest.raises(PipelineError) as ei:
        run()  # not a demo sample
    assert ei.value.kind == "rate_limited"
    assert ei.value.retry_after_s is not None and ei.value.retry_after_s > 0

    key = next(iter(SAMPLE_ISSUES))
    with pytest.raises(PipelineError) as ei2:
        run(SAMPLE_ISSUES[key]["issue_url"], use_demo_fallback=False)
    assert ei2.value.kind == "rate_limited"


def test_network_error_kind():
    FakeGitHub.fail_repo = GitHubNetworkError("timeout")
    with pytest.raises(PipelineError) as ei:
        run()
    assert ei.value.kind == "network"


def test_unexpected_exception_becomes_internal_error():
    FakeGitHub.fail_repo = KeyError("weird")
    with pytest.raises(PipelineError) as ei:
        run()
    assert ei.value.kind == "internal"
    assert "weird" not in ei.value.user_message


# ---------------------------------------------------------------------------
# Warnings
# ---------------------------------------------------------------------------


def test_warnings_for_pr_empty_body_and_truncated_tree():
    FakeGitHub.issue_overrides = {"is_pull_request": True, "body": ""}
    FakeGitHub.truncated = True
    b = run(gemini_api_key=None)
    text = " ".join(b.warnings).lower()
    assert "pull request" in text
    assert "no description" in text
    assert "very large" in text
    assert b.tree_truncated is True


def test_empty_tree_warning():
    FakeGitHub.tree = []
    b = run(gemini_api_key=None)
    assert b.evidence == []
    assert any("file tree" in w for w in b.warnings)


# ---------------------------------------------------------------------------
# AI failures / offline
# ---------------------------------------------------------------------------


def test_no_key_offline_mode_never_calls_ai():
    b = run(gemini_api_key=None)
    assert b.mode == "offline"
    assert FakeEngine.calls == []
    assert isinstance(b.analysis, IssueAnalysisResult)
    assert b.cacheable is True


def test_offline_mode_ignores_env_key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "env-key-should-not-be-used")
    b = run(gemini_api_key=None)
    assert b.mode == "offline" and FakeEngine.calls == []


def test_ai_quota_error_raises_when_no_fallback():
    FakeEngine.error = GemmaQuotaExceededError("429 RESOURCE_EXHAUSTED")
    with pytest.raises(PipelineError) as ei:
        run(ai_fallback_offline=False)
    assert ei.value.kind == "ai_quota"


def test_ai_quota_error_degrades_to_offline_guide():
    FakeEngine.error = GemmaQuotaExceededError("429")
    b = run()
    assert b.mode == "offline"
    assert b.cacheable is False
    assert any("quota" in w.lower() for w in b.warnings)


def test_ai_generic_error_kind():
    FakeEngine.error = GemmaAPIError("boom secret-ish detail")
    with pytest.raises(PipelineError) as ei:
        run(ai_fallback_offline=False)
    assert ei.value.kind == "ai_error"
    assert "secret-ish" not in ei.value.user_message


def test_ai_auth_error_raises_for_a_visitors_own_key():
    FakeEngine.error = InvalidAPIKeyError("bad key")
    with pytest.raises(PipelineError) as ei:
        run()
    assert ei.value.kind == "ai_auth"


def test_rejected_server_key_falls_back_to_offline_guide():
    # Visitors cannot fix the operator's key, so they get an offline guide, not an error.
    FakeEngine.error = InvalidAPIKeyError("bad key")
    b = run(server_ai_key=True)
    assert b.mode == "offline" and b.cacheable is False
    assert any("server's Gemini key was rejected" in w for w in b.warnings)


def test_rejected_server_key_still_raises_without_offline_fallback():
    FakeEngine.error = InvalidAPIKeyError("bad key")
    with pytest.raises(PipelineError) as ei:
        run(server_ai_key=True, ai_fallback_offline=False)
    assert ei.value.kind == "ai_auth"


def test_ai_busy_when_all_slots_taken(monkeypatch):
    pipeline.set_ai_concurrency(1)
    monkeypatch.setattr(pipeline, "AI_QUEUE_TIMEOUT_S", 0.05)
    sem = pipeline.get_ai_semaphore()
    assert sem.acquire(timeout=1)
    try:
        with pytest.raises(PipelineError) as ei:
            run(ai_fallback_offline=False)
        assert ei.value.kind == "busy"
        b = run()  # with fallback: offline guide, not cached
        assert b.mode == "offline" and b.cacheable is False
    finally:
        sem.release()
    assert run().mode == "live"


# ---------------------------------------------------------------------------
# Demo bundles, serialization, export
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("key", list(SAMPLE_ISSUES))
def test_load_demo_bundle_for_every_sample(key):
    b = pipeline.load_demo_bundle(key)
    assert b.mode == "demo" and b.evidence
    assert all(pipeline.is_safe_github_url(e["url"]) for e in b.evidence)
    assert pickle.loads(pickle.dumps(b)).issue_key == b.issue_key


def test_load_demo_bundle_unknown_key():
    with pytest.raises(PipelineError):
        pipeline.load_demo_bundle("nobody/nothing#1")


def test_bundle_is_picklable_and_json_serializable():
    b = run()
    clone = pickle.loads(pickle.dumps(b))
    assert clone.analysis.issue_title == b.analysis.issue_title
    assert clone.evidence == b.evidence
    data = pipeline.bundle_to_json(b)
    assert '"issue_key": "acme/widgets#7"' in data
    err = pickle.loads(pickle.dumps(PipelineError("x", "busy", retry_after_s=3)))
    assert err.kind == "busy" and err.retry_after_s == 3


def test_markdown_export_contains_title_and_files():
    b = run()
    md = pipeline.bundle_to_markdown(b)
    assert "parse_widget strips too much" in md
    assert "src/widgets/parser.py" in md
    assert "https://github.com/acme/widgets/issues/7" in md
    assert "## Pull request checklist" in md


def test_markdown_mode_line_names_the_model_only_for_live_runs():
    b = run()
    b.mode, b.model_name = "offline", "Offline deterministic synthesis (no AI model used)"
    mode_line = next(line for line in pipeline.bundle_to_markdown(b).splitlines() if line.startswith("- Mode:"))
    assert "model `" not in mode_line
    b.mode, b.model_name = "live", "gemma-test"
    mode_line = next(line for line in pipeline.bundle_to_markdown(b).splitlines() if line.startswith("- Mode:"))
    assert mode_line.endswith("model `gemma-test`")


# ---------------------------------------------------------------------------
# Helpers: URLs, fingerprints, cache, quota
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url,ok",
    [
        ("https://github.com/a/b/issues/1", True),
        ("https://github.com/a/b/blob/main/x.py#L1-L2", True),
        ("javascript:alert(1)", False),
        ("http://github.com/a/b", False),
        ("https://github.com.evil.com/a", False),
        ('https://github.com/a/b" onmouseover="x', False),
        (None, False),
    ],
)
def test_is_safe_github_url(url, ok):
    assert pipeline.is_safe_github_url(url) is ok


def test_blob_url_quotes_path():
    url = pipeline.github_blob_url("a/b", "main", "dir/we ird#.py", 3, 9)
    assert url == "https://github.com/a/b/blob/main/dir/we%20ird%23.py#L3-L9"


def test_blob_url_keeps_slashes_in_branch_names():
    # Keep "/" so the link matches the form GitHub itself uses for such branches.
    url = pipeline.github_blob_url("a/b", "release/2.x", "src/m.py", 4)
    assert url == "https://github.com/a/b/blob/release/2.x/src/m.py#L4"
    assert pipeline.is_safe_github_url(url)


def test_key_fingerprint_hides_secret():
    fp = pipeline.key_fingerprint("AIza-super-secret")
    assert "secret" not in fp and len(fp) == 12
    assert pipeline.key_fingerprint(None) == "none"


def test_result_cache_hit_miss_and_uncacheable():
    cache = pipeline.ResultCache(ttl_seconds=60, max_entries=2)
    calls = []
    v, hit = cache.get_or_compute("k", lambda: calls.append(1) or "v1")
    assert (v, hit) == ("v1", False)
    v, hit = cache.get_or_compute("k", lambda: calls.append(1) or "v2")
    assert (v, hit) == ("v1", True) and len(calls) == 1
    v, hit = cache.get_or_compute("u", lambda: "tmp", is_cacheable=lambda _: False)
    assert hit is False and cache.get("u") is None
    cache.set("a", 1)
    cache.set("b", 2)
    assert cache.get("k") is None, "LRU eviction"
    with pytest.raises(PipelineError):
        cache.get_or_compute("e", lambda: (_ for _ in ()).throw(PipelineError("x", "busy")))
    assert cache.get("e") is None, "errors are never cached"


def test_result_cache_ttl_expiry(monkeypatch):
    cache = pipeline.ResultCache(ttl_seconds=10)
    now = [1000.0]
    monkeypatch.setattr(pipeline.time, "monotonic", lambda: now[0])
    cache.set("k", "v")
    assert cache.get("k") == "v"
    now[0] += 11
    assert cache.get("k") is None


def test_result_cache_single_flight():
    cache = pipeline.ResultCache(ttl_seconds=60)
    started = threading.Event()
    count = []

    def slow():
        count.append(1)
        started.set()
        time.sleep(0.2)
        return "value"

    results = []
    threads = [threading.Thread(target=lambda: results.append(cache.get_or_compute("k", slow))) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(count) == 1
    assert sorted(hit for _, hit in results) == [False, True, True, True, True]


def test_check_quota_sliding_window():
    ts: List[float] = []
    for i in range(3):
        allowed, _ = pipeline.check_quota(ts, 3, now=100.0 + i)
        assert allowed
        ts.append(100.0 + i)
    allowed, wait = pipeline.check_quota(ts, 3, now=200.0)
    assert not allowed and 3500 <= wait <= 3501
    allowed, _ = pipeline.check_quota(ts, 3, now=100.0 + 3600.5)
    assert allowed and len(ts) == 2


def test_engine_fallback_labels_are_not_reported_as_live(monkeypatch):
    def labelled(self, repo_name, issue_meta, *a, **kw):
        res = IssueAnalysisResult.model_validate(copy.deepcopy(SAMPLE_ISSUES["pallets/flask#5000"]["analysis"]))
        res.raw_model_name = pipeline.OFFLINE_SYNTHESIS_LABEL or "x"
        return res

    monkeypatch.setattr(FakeEngine, "analyze_issue", labelled)
    b = run()
    if pipeline.OFFLINE_SYNTHESIS_LABEL:
        assert b.mode == "offline" and b.cacheable is False


def test_files_named_in_issue_are_pinned_and_fetch_clients_closed():
    FakeGitHub.issue_overrides = {"body": "Traceback:\n  File \"tests/test_parser.py\", line 2, in test_parse_widget"}
    b = run(gemini_api_key=None)
    assert b.evidence[0]["path"] == "tests/test_parser.py"
    if "explicit_mention" in b.evidence[0]:
        assert b.evidence[0]["explicit_mention"] is True
    assert len(FakeGitHub.instances) >= 2, "evidence fetched with separate per-thread clients"
    assert all(c.closed for c in FakeGitHub.instances)


# ---------------------------------------------------------------------------
# Debug-pass regressions
# ---------------------------------------------------------------------------


def test_transferred_issue_is_followed_to_its_new_repository():
    # GitHub redirects a transferred issue; its html_url names the new home.
    FakeGitHub.issue_overrides = {"html_url": "https://github.com/neworg/newrepo/issues/3"}
    b = run()
    assert b.issue_key == "neworg/newrepo#3"
    assert b.repo["full_name"] == "neworg/newrepo"
    assert b.warnings[0].startswith("This issue was moved from acme/widgets#7 to neworg/newrepo#3")
    assert all(c.closed for c in FakeGitHub.instances)


def test_same_issue_url_in_other_case_is_not_a_move():
    FakeGitHub.issue_overrides = {"html_url": "https://github.com/ACME/Widgets/issues/7"}
    b = run()
    assert b.issue_key == "acme/widgets#7"
    assert not any("moved" in w for w in b.warnings)


@pytest.mark.parametrize("url, expected", [
    ("https://github.com/a/b/issues/1", None),
    ("https://github.com/a/c/issues/1", ("a", "c", 1)),
    ("https://github.com/x/y/pull/9", ("x", "y", 9)),
    ("https://github.com/a/b/issues/1#issuecomment-5", None),
    ("https://evil.example/a/c/issues/1", None),
    ("", None),
])
def test_moved_issue_target(url, expected):
    assert pipeline._moved_issue_target(url, "a", "b", 1) == expected


def test_issue_title_is_one_line():
    FakeGitHub.issue_overrides = {"title": "Crash on\r\nstartup\t now"}
    b = run(gemini_api_key=None)
    assert b.issue["title"] == "Crash on startup now"
    assert pipeline.bundle_to_markdown(b).splitlines()[0] == "# Crash on startup now (acme/widgets#7)"


def test_empty_repository_gets_a_specific_warning(monkeypatch):
    def empty_tree(self, owner, repo, default_branch="main", branch=None, max_items=4000):
        self.last_tree_empty = True
        return []

    monkeypatch.setattr(FakeGitHub, "fetch_file_tree", empty_tree)
    b = run(gemini_api_key=None)
    assert any("no files yet" in w for w in b.warnings)
    assert not any("could not be read" in w for w in b.warnings)


def test_rate_limit_hint_does_not_contradict_the_reset_time():
    assert "few minutes" not in pipeline._HINTS["rate_limited"]


# ---------------------------------------------------------------------------
# Issue picker for repository links
# ---------------------------------------------------------------------------


def _open_issue(n: int, *labels: str) -> Dict[str, Any]:
    return {"number": n, "title": f"Issue {n}", "labels": list(labels), "comments": 0,
            "html_url": f"https://github.com/acme/widgets/issues/{n}"}


def test_list_repo_issues_puts_beginner_issues_first_and_keeps_recency():
    FakeGitHub.open_issues = [
        _open_issue(10, "bug"), _open_issue(9, "help wanted"), _open_issue(8, "Good First Issue"),
        _open_issue(7), _open_issue(6, "good-first-issue"), _open_issue(5, "first-timers-only"),
    ]
    items = pipeline.list_repo_issues("acme", "widgets", limit=5)
    assert [i["number"] for i in items] == [8, 6, 5, 9, 10]
    assert [i["beginner"] for i in items] == [True, True, True, False, False]
    assert items[0]["key"] == "acme/widgets#8"
    assert all(c.closed for c in FakeGitHub.instances)


def test_list_repo_issues_empty_repository():
    assert pipeline.list_repo_issues("acme", "widgets") == []


def test_list_repo_issues_missing_repository_is_not_found():
    FakeGitHub.fail_repo = ResourceNotFoundError("nope", status_code=404)
    with pytest.raises(PipelineError) as info:
        pipeline.list_repo_issues("acme", "gone")
    assert info.value.kind == "not_found"


def test_list_repo_issues_refuses_private_repositories(monkeypatch):
    real = FakeGitHub.fetch_repo_metadata

    def private_meta(self, owner, repo):
        meta = real(self, owner, repo)
        meta.private = True
        return meta

    monkeypatch.setattr(FakeGitHub, "fetch_repo_metadata", private_meta)
    with pytest.raises(PipelineError, match="private repository"):
        pipeline.list_repo_issues("acme", "widgets")


def test_pull_request_url_is_analyzed_with_a_warning():
    FakeGitHub.issue_overrides = {"is_pull_request": True}
    b = run("https://github.com/acme/widgets/pull/7", gemini_api_key=None)
    assert b.issue_key == "acme/widgets#7"
    assert any("pull request" in w for w in b.warnings)
