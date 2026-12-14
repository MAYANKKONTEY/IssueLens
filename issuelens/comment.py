"""Render an analysis as one GitHub issue comment, and create or update that comment.

Used by the GitHub Action and ``issuelens comment``. The comment carries a hidden
marker so that re-running IssueLens on the same issue edits its comment instead of
posting a new one.

Everything that comes from the issue or the model is treated as untrusted text:
``@mentions`` are neutralised (a bot comment must not ping people the issue or the
model happened to name), HTML is escaped outside code, and links only ever point at
github.com files of the analysed repository.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

from .pipeline import AnalysisBundle, bundle_to_markdown, github_blob_url, is_safe_github_url

MARKER = "<!-- issuelens:guide -->"
DEFAULT_APP_URL = "https://mayankkontey.github.io/IssueLens/"
REPO_URL = "https://github.com/MAYANKKONTEY/IssueLens"
MAX_COMMENT_CHARS = 60_000  # GitHub's hard limit is 65,536
REFRESH_COMMAND = "/issuelens"

_MENTION_RE = re.compile(r"(^|[^\w`])@(?=[A-Za-z0-9])")
_MODE_TEXT = {
    "live": "🤖 Written by Gemma 4 from the issue and the code snippets below",
    "offline": "🧮 Offline guide: built from the issue and keyword-matched code, no AI involved",
    "demo": "📌 Pre-computed demo sample",
}


def neutralize_mentions(text: str) -> str:
    """Stop ``@user`` / ``@org/team`` from notifying anyone (inserts a word joiner)."""
    return _MENTION_RE.sub(lambda m: f"{m.group(1)}@⁠", text or "")


_CODE_SPAN_RE = re.compile(r"(`+)(?:(?!\1).)+?\1")
_FENCE_RE = re.compile(r"^\s{0,3}(```+|~~~+)")


def _escape_html(text: str) -> str:
    """Escape '<' outside inline code, so untrusted text cannot open or close HTML tags."""
    out, last = [], 0
    for m in _CODE_SPAN_RE.finditer(text):
        out.append(text[last:m.start()].replace("<", "&lt;"))
        out.append(m.group(0))
        last = m.end()
    out.append(text[last:].replace("<", "&lt;"))
    return "".join(out)


def escape_html_outside_code(markdown: str) -> str:
    """Escape '<' in prose lines of a Markdown document; fenced code blocks are left alone."""
    lines, fence = [], ""
    for line in markdown.split("\n"):
        m = _FENCE_RE.match(line)
        if m and (not fence or m.group(1)[0] == fence[0]):
            fence = "" if fence else m.group(1)
            lines.append(line)
            continue
        lines.append(line if fence else _escape_html(line))
    return "\n".join(lines)


def _inline(value: Any, limit: int = 400) -> str:
    """One line of untrusted text, safe inside Markdown prose and table cells."""
    text = " ".join(str(value or "").split())
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return neutralize_mentions(_escape_html(text).replace("|", "\\|"))


def _code(value: Any, limit: int = 160) -> str:
    """Inline code span that cannot be broken out of (backticks become quotes)."""
    return "`" + " ".join(str(value or "").split())[:limit].replace("`", "'") + "`"


def _g(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _file_link(bundle: AnalysisBundle, path: str) -> str:
    """Link to ``path`` in the analysed repository, anchored at the evidence lines when known."""
    for ev in bundle.evidence or []:
        if ev.get("path") == path and is_safe_github_url(ev.get("url")):
            return f"[{_code(path)}]({ev['url']})"
    repo = bundle.repo or {}
    url = github_blob_url(str(repo.get("full_name") or ""), str(repo.get("default_branch") or "HEAD"), path)
    return f"[{_code(path)}]({url})" if is_safe_github_url(url) else _code(path)


def app_link(issue_url: str, app_url: str = DEFAULT_APP_URL) -> str:
    base = app_url if app_url.endswith("/") else app_url + "/"
    return f"{base}?issue={quote(issue_url, safe='')}"


def render_comment(bundle: AnalysisBundle, app_url: str = DEFAULT_APP_URL, max_files: int = 5) -> str:
    """The guide as a compact issue comment, with the full guide folded in a <details> block."""
    a = bundle.analysis
    issue = bundle.issue or {}
    out: List[str] = [MARKER, "### 🔎 IssueLens contributor guide", ""]
    out.append("> A starting point generated from this issue and the repository's code - "
               "not a verified fix. Check the linked code before changing anything.")
    out.append("")
    for w in bundle.warnings or []:
        out.append(f"> ⚠️ {_inline(w, 300)}")
    if bundle.warnings:
        out.append("")

    summary = _g(a, "issue_summary") or _g(a, "beginner_explanation")
    if summary:
        out += [f"**What this issue is about:** {_inline(summary, 700)}", ""]

    files = [f for f in (_g(a, "relevant_files") or []) if _g(f, "file_path")][:max_files]
    if files:
        out += ["**Where to look**", "", "| File | Why | Evidence |", "|---|---|---|"]
        for f in files:
            kind = "✅ verified in code" if _g(f, "confidence_type") == "verified" else "🔍 inferred"
            out.append(f"| {_file_link(bundle, str(_g(f, 'file_path')))} | {_inline(_g(f, 'why_relevant'), 220)} | {kind} |")
        out.append("")

    steps = [s for s in (_g(a, "implementation_plan") or []) if _g(s, "description")][:5]
    if steps:
        out.append("**Suggested plan**")
        out.append("")
        for i, s in enumerate(steps, 1):
            target = str(_g(s, "target_file") or "").strip()
            where = f"{_code(target)} - " if target else ""
            out.append(f"{i}. {where}{_inline(_g(s, 'description'), 300)}")
        out.append("")

    commands = [str(c).strip() for c in (_g(a, "tests_to_run") or []) if str(c).strip()][:4]
    if commands:
        fence = "```"
        body = "\n".join(c.replace("```", "'''")[:200] for c in commands)
        out += ["**Run the tests**", "", f"{fence}bash", body, fence, ""]

    full = neutralize_mentions(escape_html_outside_code(bundle_to_markdown(bundle)))
    budget = MAX_COMMENT_CHARS - sum(len(x) + 1 for x in out) - 1500
    if len(full) > budget:
        full = full[: max(0, budget)].rstrip() + "\n\n…(truncated - open the web app for the full guide)"
    out += ["<details>", "<summary>Full guide: investigation steps, test ideas and PR checklist</summary>", "", full, "",
            "</details>", ""]

    mode = _MODE_TEXT.get(bundle.mode, bundle.mode)
    link = app_link(str(issue.get("html_url") or ""), app_url) if is_safe_github_url(issue.get("html_url")) else app_url
    out.append(f"<sub>{mode} · [Open in the IssueLens web app]({link}) · Comment `{REFRESH_COMMAND}` to refresh · "
               f"Generated by [IssueLens]({REPO_URL})</sub>")
    return "\n".join(out)


# Who may have posted the guide: the Actions bot (or another app), or a maintainer whose personal
# token the workflow uses. Anyone else could paste the marker to make IssueLens overwrite their
# comment, or to stop the guide from being posted.
_TRUSTED_AUTHOR_ASSOCIATIONS = {"OWNER", "MEMBER", "COLLABORATOR"}


def _is_trusted_author(c: Dict[str, Any]) -> bool:
    login = str(c.get("user") or "")
    return (str(c.get("user_type") or "") == "Bot" or login.endswith("[bot]")
            or str(c.get("author_association") or "").upper() in _TRUSTED_AUTHOR_ASSOCIATIONS)


def find_guide_comment(comments: List[Dict[str, Any]], bot_login: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """The newest IssueLens guide: a comment that starts with the marker, from ``bot_login`` when given,
    otherwise from a bot or a repository owner, member or collaborator."""
    for c in reversed(comments):
        if not str(c.get("body") or "").lstrip().startswith(MARKER):
            continue
        if (c.get("user") == bot_login) if bot_login else _is_trusted_author(c):
            return c
    return None


def upsert_guide_comment(client: Any, owner: str, repo: str, number: int, body: str,
                         bot_login: Optional[str] = None) -> Tuple[str, int]:
    """Edit IssueLens's existing comment on the issue, or post a new one. Returns (action, comment id)."""
    existing = find_guide_comment(client.list_issue_comments(owner, repo, number), bot_login)
    if existing:
        data = client.update_issue_comment(owner, repo, existing["id"], body)
        return "updated", int(data.get("id") or existing["id"])
    data = client.create_issue_comment(owner, repo, number, body)
    return "created", int(data.get("id") or 0)
