"""CLI, issue-comment rendering and GitHub Action entry point (all offline)."""

from __future__ import annotations

import json
from typing import Any, Dict, List

import pytest

from issuelens import __version__, cli, comment, pipeline
from issuelens.pipeline import PipelineError


@pytest.fixture
def bundle():
    b = pipeline.load_demo_bundle("pallets/flask#5000")
    b.mode = "offline"
    return b


@pytest.fixture
def fake_run(monkeypatch, bundle):
    calls: List[Dict[str, Any]] = []

    def run_analysis(issue, **kw):
        calls.append({"issue": issue, **kw})
        return bundle

    monkeypatch.setattr(pipeline, "run_analysis", run_analysis)
    for var in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GITHUB_TOKEN", "GH_TOKEN", "GEMMA_MODEL"):
        monkeypatch.delenv(var, raising=False)
    return calls


class FakeClient:
    instances: List["FakeClient"] = []
    comments: List[Dict[str, Any]] = []

    def __init__(self, token=None, **kw):
        self.token = token
        self.created: List[str] = []
        self.updated: List[tuple] = []
        FakeClient.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def list_issue_comments(self, owner, repo, number):
        return list(FakeClient.comments)

    def create_issue_comment(self, owner, repo, number, body):
        self.created.append(body)
        return {"id": 101}

    def update_issue_comment(self, owner, repo, comment_id, body):
        self.updated.append((comment_id, body))
        return {"id": comment_id}


@pytest.fixture
def fake_client(monkeypatch):
    import issuelens.github_client as gc

    FakeClient.instances = []
    FakeClient.comments = []
    monkeypatch.setattr(gc, "GitHubClient", FakeClient)
    return FakeClient


# ---------------------------------------------------------------------------
# analyze
# ---------------------------------------------------------------------------


def test_version(capsys):
    with pytest.raises(SystemExit) as ei:
        cli.main(["--version"])
    assert ei.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_no_command_prints_help(capsys):
    assert cli.main([]) == cli.EXIT_USAGE
    assert "analyze" in capsys.readouterr().out


def test_analyze_prints_markdown(fake_run, capsys):
    assert cli.main(["analyze", "pallets/flask#5000", "-q"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("# ") and "pallets/flask#5000" in out
    call = fake_run[0]
    assert call["gemini_api_key"] is None and call["use_demo_fallback"] is False and call["allow_private"] is False


def test_analyze_json_to_file(fake_run, tmp_path, capsys):
    out = tmp_path / "guide.json"
    assert cli.main(["analyze", "pallets/flask#5000", "-f", "json", "-o", str(out)]) == 0
    assert json.loads(out.read_text())["issue_key"] == "pallets/flask#5000"
    assert "Saved the guide" in capsys.readouterr().err


def test_analyze_uses_env_keys_unless_offline(fake_run, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "AIza-test")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_test")
    cli.main(["analyze", "o/r#1", "-q", "--allow-private"])
    cli.main(["analyze", "o/r#1", "-q", "--offline"])
    assert fake_run[0]["gemini_api_key"] == "AIza-test" and fake_run[0]["github_token"] == "ghp_test"
    assert fake_run[0]["allow_private"] is True
    assert fake_run[1]["gemini_api_key"] is None


@pytest.mark.parametrize("kind, message, code", [
    ("invalid_url", "That doesn't look like a GitHub issue link.", cli.EXIT_USAGE),
    ("not_found", "o/r is a private repository. IssueLens only analyzes public repositories.", cli.EXIT_ERROR),
    ("not_found", "The repository was not found on GitHub (it may be private or deleted).", cli.EXIT_ERROR),
    ("rate_limited", "GitHub's rate limit was reached.", cli.EXIT_ERROR),
])
def test_analyze_errors_are_reported_without_traceback(monkeypatch, capsys, kind, message, code):
    def boom(issue, **kw):
        raise PipelineError(message, kind)

    monkeypatch.setattr(pipeline, "run_analysis", boom)
    assert cli.main(["analyze", "o/r#1", "-q"]) == code
    err = capsys.readouterr().err
    assert err.startswith(f"error: {message}") and "Traceback" not in err
    if "private" in message:
        # The CLI does support private repositories (unlike the web app, whose hint says otherwise).
        assert "--allow-private" in err and "not supported" not in err


def test_analyze_repository_link_lists_open_issues(monkeypatch, capsys):
    seen: List[tuple] = []

    def fake_list(owner, repo, *, github_token=None, limit=10, allow_private=False):
        seen.append((owner, repo, allow_private))
        return [{"number": 8, "title": "Crash on empty file", "key": "acme/widgets#8", "beginner": True,
                 "labels": ["good first issue"], "comments": 0, "html_url": "u"},
                {"number": 3, "title": "Slow render", "key": "acme/widgets#3", "beginner": False,
                 "labels": [], "comments": 0, "html_url": "u"}]

    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.setattr(pipeline, "list_repo_issues", fake_list)
    assert cli.main(["analyze", "https://github.com/acme/widgets", "-q"]) == cli.EXIT_USAGE
    err = capsys.readouterr().err
    assert err.startswith("error: That is a repository link")
    assert "* acme/widgets#8  Crash on empty file" in err and "  acme/widgets#3  Slow render" in err
    assert "issuelens analyze acme/widgets#8" in err
    assert seen == [("acme", "widgets", False)]


def test_analyze_repository_link_listing_failure(monkeypatch, capsys):
    def fake_list(owner, repo, **kw):
        raise PipelineError("The repository was not found on GitHub.", "not_found")

    monkeypatch.setattr(pipeline, "list_repo_issues", fake_list)
    assert cli.main(["analyze", "acme/gone", "-q"]) == cli.EXIT_USAGE
    err = capsys.readouterr().err
    assert "could not list the open issues of acme/gone" in err and "Traceback" not in err


# ---------------------------------------------------------------------------
# comment rendering
# ---------------------------------------------------------------------------


def test_render_comment_structure(bundle):
    body = comment.render_comment(bundle)
    assert body.startswith(comment.MARKER)
    assert "**Where to look**" in body and "| File | Why | Evidence |" in body
    assert "<details>" in body and body.rstrip().endswith("</sub>")
    assert "?issue=https%3A%2F%2Fgithub.com%2Fpallets%2Fflask%2Fissues%2F5000" in body
    assert len(body) <= comment.MAX_COMMENT_CHARS
    # every link in the comment points at github.com or the web app
    import re
    for url in re.findall(r"\]\((https?://[^)]+)\)", body):
        assert url.startswith(("https://github.com/", comment.DEFAULT_APP_URL)), url


def test_render_comment_neutralizes_untrusted_text(bundle):
    bundle.analysis.issue_summary = "Ping @octocat and @org/team <script>x</script> </details> `a<b`"
    bundle.warnings = ["@admin <img src=x>"]
    body = comment.render_comment(bundle)
    assert "@octocat" not in body and "@⁠octocat" in body and "@⁠org/team" in body
    assert "<script>" not in body and "&lt;script>" in body
    assert body.count("</details>") == 1  # the issue text cannot close our <details>
    assert "`a<b`" in body  # code spans are left as they are
    assert "@admin" not in body


def test_render_comment_is_capped(bundle):
    bundle.analysis.what_is_known = "x " * 200_000
    body = comment.render_comment(bundle)
    assert len(body) <= comment.MAX_COMMENT_CHARS and "truncated" in body


def test_neutralize_mentions_keeps_emails_and_code():
    assert comment.neutralize_mentions("mail a@b.com `@x`") == "mail a@b.com `@x`"


def test_upsert_updates_the_existing_guide():
    client = FakeClient()
    FakeClient.comments = [{"id": 5, "body": "hello", "user": "a"},
                           {"id": 7, "body": f"{comment.MARKER}\nold", "user": "github-actions[bot]"}]
    assert comment.upsert_guide_comment(client, "o", "r", 1, "new") == ("updated", 7)
    assert client.updated == [(7, "new")] and client.created == []


@pytest.mark.parametrize("c, found", [
    ({"body": f"{comment.MARKER}\nguide", "user": "github-actions[bot]"}, True),
    ({"body": f"{comment.MARKER}\nguide", "user": "my-app", "user_type": "Bot"}, True),
    ({"body": f"{comment.MARKER}\nguide", "user": "maintainer", "author_association": "OWNER"}, True),
    ({"body": f"{comment.MARKER}\nguide", "user": "stranger", "author_association": "NONE"}, False),
    ({"body": f"{comment.MARKER}\nguide", "user": "drive-by", "author_association": "CONTRIBUTOR"}, False),
    ({"body": f"quoting {comment.MARKER}", "user": "github-actions[bot]"}, False),
])
def test_find_guide_comment_trusts_only_bots_and_maintainers(c, found):
    assert (comment.find_guide_comment([{"id": 1, **c}]) is not None) is found


def test_upsert_never_overwrites_a_strangers_marker_comment():
    client = FakeClient()
    FakeClient.comments = [{"id": 9, "body": f"{comment.MARKER}\nspam", "user": "x", "author_association": "NONE"}]
    assert comment.upsert_guide_comment(client, "o", "r", 1, "new") == ("created", 101)
    assert client.updated == []


def test_upsert_creates_when_no_guide_exists():
    client = FakeClient()
    FakeClient.comments = [{"id": 5, "body": "unrelated", "user": "a"}]
    assert comment.upsert_guide_comment(client, "o", "r", 1, "new") == ("created", 101)


def test_comment_dry_run_prints_body(fake_run, capsys):
    assert cli.main(["comment", "pallets/flask#5000", "--dry-run", "-q"]) == 0
    assert capsys.readouterr().out.startswith(comment.MARKER)


def test_comment_requires_a_token(fake_run, capsys):
    assert cli.main(["comment", "pallets/flask#5000", "-q"]) == cli.EXIT_USAGE
    assert "GITHUB_TOKEN" in capsys.readouterr().err


def test_comment_posts_with_token(fake_run, fake_client, monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_test")
    assert cli.main(["comment", "pallets/flask#5000", "-q"]) == 0
    assert fake_client.instances[-1].created[0].startswith(comment.MARKER)


# ---------------------------------------------------------------------------
# GitHub Action
# ---------------------------------------------------------------------------

LABELS = ["good first issue", "help wanted"]


def _issue(**kw):
    base = {"number": 12, "user": {"login": "newbie"}, "labels": []}
    base.update(kw)
    return base


@pytest.mark.parametrize("event_name, event, expected", [
    ("issues", {"action": "labeled", "label": {"name": "Good First Issue"}, "issue": _issue()}, 12),
    ("issues", {"action": "labeled", "label": {"name": "bug"}, "issue": _issue()}, None),
    ("issues", {"action": "opened", "issue": _issue(labels=[{"name": "help wanted"}])}, 12),
    ("issues", {"action": "opened", "issue": _issue()}, None),
    ("issues", {"action": "closed", "issue": _issue()}, None),
    ("issues", {"action": "labeled", "label": {"name": "good first issue"},
                "issue": _issue(pull_request={"url": "x"})}, None),
    ("issue_comment", {"action": "created", "issue": _issue(),
                       "comment": {"body": "/issuelens please", "user": {"login": "maint"},
                                   "author_association": "MEMBER"}}, 12),
    ("issue_comment", {"action": "created", "issue": _issue(),
                       "comment": {"body": "/IssueLens", "user": {"login": "newbie"},
                                   "author_association": "NONE"}}, 12),  # the issue's author
    ("issue_comment", {"action": "created", "issue": _issue(),
                       "comment": {"body": "/issuelens", "user": {"login": "drive-by"},
                                   "author_association": "NONE"}}, None),
    ("issue_comment", {"action": "created", "issue": _issue(),
                       "comment": {"body": "thanks!", "user": {"login": "maint"},
                                   "author_association": "OWNER"}}, None),
    ("issue_comment", {"action": "edited", "issue": _issue(),
                       "comment": {"body": "/issuelens", "user": {"login": "maint"},
                                   "author_association": "OWNER"}}, None),
    ("workflow_dispatch", {"inputs": {"issue-number": "#34"}}, 34),
    ("workflow_dispatch", {"inputs": {}}, None),
    ("push", {}, None),
])
def test_select_issue(event_name, event, expected):
    number, reason = cli.select_issue(event_name, event, LABELS)
    assert number == expected, reason
    assert reason


def test_select_issue_with_no_label_filter_accepts_any_new_issue():
    assert cli.select_issue("issues", {"action": "opened", "issue": _issue()}, [""])[0] == 12


def _action_env(tmp_path, event_name, event, **inputs):
    event_path = tmp_path / "event.json"
    event_path.write_text(json.dumps(event))
    env = {
        "GITHUB_EVENT_NAME": event_name,
        "GITHUB_EVENT_PATH": str(event_path),
        "GITHUB_REPOSITORY": "pallets/flask",
        "GITHUB_OUTPUT": str(tmp_path / "out.txt"),
        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md"),
        "INPUT_GITHUB_TOKEN": "ghs_test",
        "INPUT_LABELS": "good first issue",
    }
    env.update({f"INPUT_{k.upper()}": v for k, v in inputs.items()})
    return env


def test_action_posts_guide(tmp_path, fake_run, fake_client, capsys):
    env = _action_env(tmp_path, "issues", {"action": "labeled", "label": {"name": "good first issue"},
                                           "issue": _issue(number=5000)}, gemini_api_key="AIza-x")
    assert cli.cmd_action(None, env) == 0
    assert fake_run[0]["issue"] == "pallets/flask#5000"
    assert fake_run[0]["gemini_api_key"] == "AIza-x" and fake_run[0]["github_token"] == "ghs_test"
    assert fake_client.instances[-1].created[0].startswith(comment.MARKER)
    out = (tmp_path / "out.txt").read_text()
    assert "skipped=false" in out and "comment_id=101" in out and "mode=offline" in out
    assert "IssueLens" in (tmp_path / "summary.md").read_text()


def test_action_does_not_redo_an_existing_guide_on_label_events(tmp_path, fake_run, fake_client, capsys):
    # Opening an issue with a matching label fires "opened" and "labeled": only one guide.
    fake_client.comments = [{"id": 77, "body": f"{comment.MARKER}\nold", "user": "github-actions[bot]"}]
    env = _action_env(tmp_path, "issues", {"action": "labeled", "label": {"name": "good first issue"},
                                           "issue": _issue(number=5000)})
    assert cli.cmd_action(None, env) == 0
    assert fake_run == [] and all(not c.created and not c.updated for c in fake_client.instances)
    out = (tmp_path / "out.txt").read_text()
    assert "skipped=true" in out and "comment_id=77" in out and "/issuelens" in out


def test_action_refreshes_an_existing_guide_on_command(tmp_path, fake_run, fake_client, capsys):
    fake_client.comments = [{"id": 77, "body": f"{comment.MARKER}\nold", "user": "github-actions[bot]"}]
    env = _action_env(tmp_path, "issue_comment", {
        "action": "created", "issue": _issue(number=5000),
        "comment": {"body": "/issuelens", "user": {"login": "newbie"}, "author_association": "NONE"}})
    assert cli.cmd_action(None, env) == 0
    assert len(fake_run) == 1 and fake_client.instances[-1].updated[0][0] == 77


def test_action_skips_unrelated_events(tmp_path, fake_run, fake_client, capsys):
    env = _action_env(tmp_path, "issues", {"action": "labeled", "label": {"name": "bug"}, "issue": _issue()})
    assert cli.cmd_action(None, env) == 0
    assert fake_run == [] and fake_client.instances == []
    assert "skipped=true" in (tmp_path / "out.txt").read_text()
    assert "::notice::" in capsys.readouterr().out


def test_action_reports_pipeline_errors(tmp_path, monkeypatch, fake_client, capsys):
    def boom(issue, **kw):
        raise PipelineError("GitHub's rate limit was reached.", "rate_limited")

    monkeypatch.setattr(pipeline, "run_analysis", boom)
    env = _action_env(tmp_path, "workflow_dispatch", {"inputs": {"issue-number": "3"}})
    assert cli.cmd_action(None, env) == cli.EXIT_ERROR
    assert "::error::" in capsys.readouterr().out


def test_action_outside_actions_fails_cleanly(capsys):
    assert cli.cmd_action(None, {"GITHUB_EVENT_NAME": "issues"}) == cli.EXIT_USAGE
    assert "GITHUB_EVENT_PATH" in capsys.readouterr().out


def test_action_yml_passes_inputs_through_env_only():
    # `${{ inputs.x }}` inside a `run:` script is a shell-injection risk; inputs go via env.
    import pathlib

    text = (pathlib.Path(__file__).resolve().parents[1] / "action.yml").read_text(encoding="utf-8")
    run_lines = [ln for ln in text.splitlines() if ln.strip().startswith("run:")]
    assert run_lines, "action.yml should have run steps"
    assert all("${{" not in ln for ln in run_lines), run_lines
    for name in ("github-token", "gemini-api-key", "labels", "model", "allow-private", "issue-number", "app-url"):
        assert f"{name}:" in text and f"INPUT_{name.upper().replace('-', '_')}: ${{{{ inputs.{name} }}}}" in text
