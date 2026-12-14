"""Issue-link normalization: what people actually paste into the box."""

from __future__ import annotations

import pytest

from issuelens import pipeline
from issuelens.pipeline import PipelineError


@pytest.mark.parametrize(
    "text",
    [
        "https://github.com/acme/widgets/issues/5",
        "http://github.com/acme/widgets/issues/5",
        "github.com/acme/widgets/issues/5",
        "www.github.com/acme/widgets/issues/5",
        "https://github.com/acme/widgets/issues/5/",
        "https://github.com/acme/widgets/issues/5#issuecomment-123",
        "https://github.com/acme/widgets/issues/5?utm_source=x",
        "  https://github.com/Acme/Widgets/issues/5  ",
        # copy-paste noise
        "<https://github.com/acme/widgets/issues/5>",
        "`https://github.com/acme/widgets/issues/5`",
        '"https://github.com/acme/widgets/issues/5"',
        "https://github.com/acme/widgets/issues/5.",
        "https://github.com/acme/widgets/issues/5),",
        "`<https://github.com/acme/widgets/issues/5>`.",
        "[#5](https://github.com/acme/widgets/issues/5)",
        # shorthand variants
        "acme/widgets#5",
        "acme/widgets #5",
        "acme/widgets # 5",
        "(acme/widgets#5),",
        "acme/widgets/issues/5",
        "acme/widgets/issues/5/",
        # REST API URL
        "https://api.github.com/repos/acme/widgets/issues/5",
    ],
)
def test_accepts_common_issue_reference_forms(text):
    assert pipeline.normalize_issue_input(text) == "acme/widgets#5"


@pytest.mark.parametrize(
    "text,needle",
    [
        ("https://github.com/acme/widgets/discussions/5", "Discussion"),
        ("https://github.com/acme/widgets/blob/main/src/x.py", "file in the repository"),
        ("https://github.com/acme/widgets/tree/main/src", "folder or branch"),
        ("https://github.com/acme/widgets/commit/abc123", "commit"),
        ("https://github.com/acme/widgets/issues", "issue list"),
        ("https://github.com/acme/widgets/issues/new", "'new issue' page"),
        ("https://github.com/acme/widgets", "repository link"),
        ("acme/widgets", "repository link"),
        ("https://github.com/acme/widgets/pull/5", "pull request"),
        ("acme/widgets/pull/5", "pull request"),
        ("hello world", "doesn't look like a GitHub issue link"),
        ("acme/widgets#5 please", "doesn't look like a GitHub issue link"),
        ("javascript:alert(1)", "doesn't look like a GitHub issue link"),
        ("https://gitlab.com/acme/widgets/issues/5", "Invalid host 'gitlab.com'"),
        ("evil.com/acme/widgets/issues/5", "Invalid host 'evil.com'"),
        ("acme/widgets#0", "Invalid issue number"),
    ],
)
def test_non_issue_links_get_a_specific_message(text, needle):
    with pytest.raises(PipelineError) as info:
        pipeline.normalize_issue_input(text)
    assert info.value.kind == "invalid_url"
    assert needle in info.value.user_message


def test_overlong_input_is_rejected_before_parsing():
    with pytest.raises(PipelineError, match="too long"):
        pipeline.normalize_issue_input("https://github.com/a/b/issues/1" + "x" * 600)
