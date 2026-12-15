"""Command-line interface: ``issuelens analyze``, ``issuelens comment`` and ``issuelens action``.

Keys come from the environment (or a ``.env`` file in the working directory):

    GEMINI_API_KEY   optional - without it the guide is built offline (no AI)
    GITHUB_TOKEN     optional for reading public repos (raises the rate limit);
                     required for ``comment`` / ``action`` (needs issues: write)
    GEMMA_MODEL      optional model override
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional, Sequence, TextIO, Tuple

from . import __version__
from .config import get_raw, get_secret

EXIT_OK, EXIT_ERROR, EXIT_USAGE = 0, 1, 2
PRIVATE_HINT = ("Private repositories are off by default because code snippets are sent to the AI model. "
                "Pass --allow-private (CLI) or `allow-private: true` (GitHub Action) to opt in.")
# The web app's "not found" hint says private repositories are unsupported; here they are.
NOT_FOUND_HINT = ("Check the spelling. For a private repository, set GITHUB_TOKEN to a token that can read it "
                  "and pass --allow-private (CLI) or `allow-private: true` (GitHub Action).")


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _keys(offline: bool = False) -> Dict[str, Optional[str]]:
    return {
        "gemini_api_key": None if offline else get_secret("GEMINI_API_KEY", "GOOGLE_API_KEY"),
        "github_token": get_secret("GITHUB_TOKEN", "GH_TOKEN"),
        "model": get_raw("GEMMA_MODEL"),
    }


def _progress(quiet: bool, stream: TextIO):
    if quiet:
        return None
    return lambda msg: print(f"  {msg}", file=stream, flush=True)


def _report_error(exc: Exception, stream: TextIO) -> int:
    from .pipeline import PipelineError

    if isinstance(exc, PipelineError):
        print(f"error: {exc.user_message}", file=stream)
        if "private repository" in exc.user_message:
            hint = PRIVATE_HINT
        elif exc.kind == "not_found":
            hint = NOT_FOUND_HINT
        else:
            hint = exc.hint
        if hint:
            print(f"hint: {hint}", file=stream)
        return EXIT_USAGE if exc.kind == "invalid_url" else EXIT_ERROR
    print(f"error: {type(exc).__name__}: {exc}", file=stream)
    return EXIT_ERROR


def _suggest_issues(exc: Exception, stream: TextIO, allow_private: bool = False, limit: int = 8) -> None:
    """After a repository link, print that repository's open issues to pick from."""
    from .pipeline import PipelineError, RepoLinkError, list_repo_issues

    if not isinstance(exc, RepoLinkError):
        return
    try:
        issues = list_repo_issues(exc.owner, exc.repo, github_token=_keys()["github_token"],
                                  limit=limit, allow_private=allow_private)
    except PipelineError as err:
        print(f"(could not list the open issues of {exc.owner}/{exc.repo}: {err.user_message})", file=stream)
        return
    if not issues:
        print(f"{exc.owner}/{exc.repo} has no open issues right now.", file=stream)
        return
    print(f"Open issues in {exc.owner}/{exc.repo} (* = labeled for newcomers):", file=stream)
    for item in issues:
        print(f"  {'*' if item['beginner'] else ' '} {item['key']}  {item['title']}", file=stream)
    print(f"Analyze one with: issuelens analyze {issues[0]['key']}", file=stream)


def _analyze(issue: str, *, offline: bool, allow_private: bool, quiet: bool, stream: TextIO,
             gemini_api_key: Optional[str] = None, github_token: Optional[str] = None, model: Optional[str] = None):
    from .pipeline import run_analysis

    keys = _keys(offline)
    return run_analysis(
        issue,
        gemini_api_key=None if offline else (gemini_api_key or keys["gemini_api_key"]),
        github_token=github_token or keys["github_token"],
        model=model or keys["model"],
        use_demo_fallback=False,
        allow_private=allow_private,
        progress=_progress(quiet, stream),
    )


# ---------------------------------------------------------------------------
# commands
# ---------------------------------------------------------------------------


def cmd_analyze(args: argparse.Namespace) -> int:
    from .pipeline import bundle_to_json, bundle_to_markdown

    try:
        bundle = _analyze(args.issue, offline=args.offline, allow_private=args.allow_private, quiet=args.quiet,
                          stream=sys.stderr, model=args.model)
    except Exception as exc:  # noqa: BLE001 - reported to the user, never a traceback
        code = _report_error(exc, sys.stderr)
        _suggest_issues(exc, sys.stderr, allow_private=args.allow_private)
        return code
    text = bundle_to_json(bundle) if args.format == "json" else bundle_to_markdown(bundle)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(text if text.endswith("\n") else text + "\n")
        if not args.quiet:
            print(f"Saved the guide to {args.output} ({bundle.mode} mode).", file=sys.stderr)
    else:
        sys.stdout.write(text if text.endswith("\n") else text + "\n")
    return EXIT_OK


def cmd_comment(args: argparse.Namespace) -> int:
    from .comment import render_comment, upsert_guide_comment
    from .github_client import GitHubClient
    from .pipeline import parse_issue_ref

    try:
        owner, repo, number = parse_issue_ref(args.issue)
        bundle = _analyze(args.issue, offline=args.offline, allow_private=args.allow_private, quiet=args.quiet,
                          stream=sys.stderr, model=args.model)
    except Exception as exc:  # noqa: BLE001
        return _report_error(exc, sys.stderr)
    body = render_comment(bundle, app_url=args.app_url)
    if args.dry_run:
        sys.stdout.write(body + "\n")
        return EXIT_OK
    token = _keys()["github_token"]
    if not token:
        print("error: posting a comment needs GITHUB_TOKEN (with issues: write).", file=sys.stderr)
        return EXIT_USAGE
    try:
        with GitHubClient(token=token) as client:
            action, comment_id = upsert_guide_comment(client, owner, repo, number, body)
    except Exception as exc:  # noqa: BLE001
        return _report_error(exc, sys.stderr)
    print(f"{action.capitalize()} the IssueLens comment on {owner}/{repo}#{number} (id {comment_id}).", file=sys.stderr)
    return EXIT_OK


# ---------------------------------------------------------------------------
# GitHub Action entry point
# ---------------------------------------------------------------------------

# Who may refresh the guide with a "/issuelens" comment (besides the issue's author).
TRUSTED_ASSOCIATIONS = {"OWNER", "MEMBER", "COLLABORATOR", "CONTRIBUTOR"}


def _input(env: Dict[str, str], name: str, default: str = "") -> str:
    return (env.get(f"INPUT_{name.upper().replace('-', '_')}") or env.get(name.upper().replace("-", "_")) or default).strip()


def select_issue(event_name: str, event: Dict[str, Any], labels: List[str],
                 manual_number: str = "") -> Tuple[Optional[int], str]:
    """Decide whether this event should produce a guide. Returns (issue number or None, reason)."""
    wanted = {lab.strip().lower() for lab in labels if lab.strip()}
    if event_name == "workflow_dispatch":
        raw = str((event.get("inputs") or {}).get("issue-number") or manual_number or "").strip().lstrip("#")
        return (int(raw), "manual run") if raw.isdigit() and int(raw) > 0 else (None, "no issue-number given")
    issue = event.get("issue") or {}
    if not isinstance(issue, dict) or not issue.get("number"):
        return None, f"event '{event_name}' has no issue"
    if issue.get("pull_request"):
        return None, "pull requests are skipped"
    number = int(issue["number"])
    if event_name == "issues":
        action = event.get("action")
        if action == "labeled":
            label = str((event.get("label") or {}).get("name") or "").lower()
            if wanted and label not in wanted:
                return None, f"label '{label}' is not one of {sorted(wanted)}"
            return number, f"labeled '{label}'"
        if action in ("opened", "reopened"):
            have = {str(lab.get("name") if isinstance(lab, dict) else lab).lower() for lab in issue.get("labels") or []}
            if wanted and not (have & wanted):
                return None, f"issue has none of the labels {sorted(wanted)}"
            return number, f"issue {action}"
        return None, f"issues.{action} is not handled"
    if event_name == "issue_comment":
        comment = event.get("comment") or {}
        if event.get("action") != "created" or not str(comment.get("body") or "").strip().lower().startswith("/issuelens"):
            return None, "comment is not a /issuelens command"
        author = str((comment.get("user") or {}).get("login") or "")
        trusted = str(comment.get("author_association") or "").upper() in TRUSTED_ASSOCIATIONS
        if not trusted and author != str((issue.get("user") or {}).get("login") or ""):
            return None, f"@{author} may not run /issuelens here (only the issue author and repository members)"
        return number, f"/issuelens from @{author}"
    return None, f"event '{event_name}' is not handled"


def _set_output(env: Dict[str, str], **values: Any) -> None:
    path = env.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            for k, v in values.items():
                fh.write(f"{k}={v}\n")


def _summary(env: Dict[str, str], text: str) -> None:
    path = env.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")


def cmd_action(args: argparse.Namespace, env: Optional[Dict[str, str]] = None) -> int:
    """Run inside GitHub Actions: analyze the event's issue and post/update the guide comment."""
    from .comment import DEFAULT_APP_URL, render_comment, upsert_guide_comment
    from .github_client import GitHubClient

    env = dict(os.environ if env is None else env)
    event_name = env.get("GITHUB_EVENT_NAME", "")
    try:
        with open(env.get("GITHUB_EVENT_PATH", ""), encoding="utf-8") as fh:
            event = json.load(fh)
    except (OSError, ValueError):
        print("::error::IssueLens must run inside GitHub Actions (GITHUB_EVENT_PATH is missing or unreadable).")
        return EXIT_USAGE
    labels = _input(env, "labels", "good first issue").split(",")
    number, reason = select_issue(event_name, event, labels, _input(env, "issue-number"))
    if number is None:
        print(f"::notice::IssueLens skipped: {reason}.")
        _set_output(env, skipped="true", reason=reason)
        return EXIT_OK

    full_name = env.get("GITHUB_REPOSITORY", "")
    if full_name.count("/") != 1:
        print("::error::GITHUB_REPOSITORY is not set.")
        return EXIT_USAGE
    owner, repo = full_name.split("/")
    token = _input(env, "github-token") or env.get("GITHUB_TOKEN", "")
    if not token:
        print("::error::A GitHub token with issues: write is required (input github-token).")
        return EXIT_USAGE
    allow_private = _input(env, "allow-private", "false").lower() in ("1", "true", "yes", "on")
    if event_name == "issues":
        # An issue opened with a matching label fires both "opened" and "labeled", and a second
        # matching label fires "labeled" again. Only the first run writes the guide; "/issuelens"
        # or a manual run refreshes it.
        from .comment import find_guide_comment
        try:
            with GitHubClient(token=token) as client:
                existing = find_guide_comment(client.list_issue_comments(owner, repo, number))
        except Exception as exc:  # noqa: BLE001 - the upsert below reports real problems
            print(f"::warning::Could not check for an existing guide: {type(exc).__name__}")
            existing = None
        if existing:
            reason = "a guide is already posted (comment /issuelens to refresh it)"
            print(f"::notice::IssueLens skipped: {reason}.")
            _set_output(env, skipped="true", reason=reason, comment_id=existing["id"])
            return EXIT_OK
    print(f"IssueLens: analyzing {full_name}#{number} ({reason})")
    try:
        bundle = _analyze(f"{full_name}#{number}", offline=False, allow_private=allow_private, quiet=False,
                          stream=sys.stdout, gemini_api_key=_input(env, "gemini-api-key") or None,
                          github_token=token, model=_input(env, "model") or None)
        body = render_comment(bundle, app_url=_input(env, "app-url", DEFAULT_APP_URL))
        with GitHubClient(token=token) as client:
            action, comment_id = upsert_guide_comment(client, owner, repo, number, body)
    except Exception as exc:  # noqa: BLE001
        code = _report_error(exc, sys.stdout)
        print("::error::IssueLens could not post a guide. See the log above.")
        return code
    print(f"{action.capitalize()} the guide comment (id {comment_id}) in {bundle.mode} mode.")
    _set_output(env, skipped="false", mode=bundle.mode, comment_id=comment_id)
    _summary(env, f"### IssueLens\n{action.capitalize()} the contributor guide on #{number} ({bundle.mode} mode).")
    return EXIT_OK


# ---------------------------------------------------------------------------
# argument parsing
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="issuelens",
        description="Turn a GitHub issue into a contributor guide grounded in the repository's real code.",
        epilog="Set GEMINI_API_KEY for an AI-written guide; without it the guide is built offline. "
               "GITHUB_TOKEN raises GitHub's rate limit and is needed to post comments.",
    )
    p.add_argument("--version", action="version", version=f"issuelens {__version__}")
    sub = p.add_subparsers(dest="command", metavar="command")

    def common(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("issue", help="issue URL or owner/repo#123")
        sp.add_argument("--offline", action="store_true", help="never call the AI, even if GEMINI_API_KEY is set")
        sp.add_argument("--model", help="Gemma model id (default: gemma-4-26b-a4b-it)")
        sp.add_argument("--allow-private", action="store_true",
                        help="analyze private repositories (their code snippets are sent to the AI model)")
        sp.add_argument("-q", "--quiet", action="store_true", help="no progress messages")

    a = sub.add_parser("analyze", help="print or save the contributor guide")
    common(a)
    a.add_argument("-f", "--format", choices=("markdown", "json"), default="markdown")
    a.add_argument("-o", "--output", help="write to this file instead of stdout")
    a.set_defaults(func=cmd_analyze)

    c = sub.add_parser("comment", help="post (or update) the guide as a comment on the issue")
    common(c)
    c.add_argument("--dry-run", action="store_true", help="print the comment instead of posting it")
    c.add_argument("--app-url", default="https://mayankkontey.github.io/IssueLens/",
                   help="web app linked from the comment")
    c.set_defaults(func=cmd_comment)

    act = sub.add_parser("action", help="entry point for the IssueLens GitHub Action")
    act.set_defaults(func=cmd_action)
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return EXIT_USAGE
    try:
        return int(args.func(args) or 0)
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
