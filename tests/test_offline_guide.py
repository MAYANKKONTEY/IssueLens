"""Offline (no-AI) guide quality: real test files and commands, the issue's own words, no invented text."""

from __future__ import annotations

import pytest

from issuelens import ai_engine
from issuelens.ai_engine import GemmaEngine, IssueAnalysisResult
from issuelens.analyzer import (
    detect_test_commands,
    extract_evidence_snippets,
    find_related_tests,
    is_test_path,
    suggest_test_commands,
    suggest_test_location,
)

PY_TREE = [
    "README.md",
    "CONTRIBUTING.md",
    "pyproject.toml",
    "src/widgets/__init__.py",
    "src/widgets/config.py",
    "src/widgets/render.py",
    "src/widgets/latest.py",
    "tests/test_config.py",
    "tests/widgets/test_config.py",
    "docs/usage.md",
]


# ---------------------------------------------------------------------------
# Test discovery helpers
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "tree,expected",
    [
        (PY_TREE, ["python -m pytest"]),
        (["package.json", "src/a.js"], ["npm test"]),
        (["package.json", "pnpm-lock.yaml"], ["pnpm test"]),
        (["go.mod", "pkg/a.go"], ["go test ./..."]),
        (["Cargo.toml", "src/lib.rs"], ["cargo test"]),
        (["pom.xml"], ["mvn test"]),
        (["build.gradle", "gradlew"], ["./gradlew test"]),
        (["build.gradle.kts"], ["gradle test"]),
        (["Gemfile", "spec/a_spec.rb"], ["bundle exec rspec"]),
        (["App.sln"], ["dotnet test"]),
        (["pyproject.toml", "package.json", "tests/test_a.py"], ["python -m pytest", "npm test"]),
        (["README.md", "src/main.c"], []),
        ([], []),
    ],
)
def test_detect_test_commands(tree, expected):
    assert detect_test_commands(tree) == expected


def test_nested_manifests_do_not_count_as_root():
    assert detect_test_commands(["examples/go.mod", "examples/main.go"]) == []


@pytest.mark.parametrize(
    "tree,source,expected",
    [
        (PY_TREE, "src/widgets/config.py", ["tests/widgets/test_config.py", "tests/test_config.py"]),
        (["src/utils/format.ts", "src/utils/__tests__/format.test.ts"], "src/utils/format.ts",
         ["src/utils/__tests__/format.test.ts"]),
        (["pkg/server/handler.go", "pkg/server/handler_test.go"], "pkg/server/handler.go",
         ["pkg/server/handler_test.go"]),
        (["src/main/java/x/Config.java", "src/test/java/x/ConfigTest.java"], "src/main/java/x/Config.java",
         ["src/test/java/x/ConfigTest.java"]),
        (["lib/parser.rb", "spec/parser_spec.rb"], "lib/parser.rb", ["spec/parser_spec.rb"]),
        # words that merely end in "test" are not test markers
        (PY_TREE + ["tests/test_latest.py"], "src/widgets/latest.py", ["tests/test_latest.py"]),
        (["src/contest.py", "tests/test_con.py"], "src/contest.py", []),
        # a test file has no "related tests"
        (PY_TREE, "tests/test_config.py", []),
    ],
)
def test_find_related_tests(tree, source, expected):
    assert find_related_tests(tree, source) == expected


def test_suggest_test_location_existing_and_new():
    assert suggest_test_location(PY_TREE, "src/widgets/config.py") == ("tests/widgets/test_config.py", True)
    assert suggest_test_location(PY_TREE, "src/widgets/render.py") == ("tests/test_render.py", False)
    assert suggest_test_location(PY_TREE, "src/widgets/__init__.py") == ("tests/test_widgets.py", False)
    assert suggest_test_location(["test/a.spec.js", "src/index.ts"], "src/index.ts") == ("test/index.test.ts", False)
    assert suggest_test_location(["go.mod", "x/y_test.go", "cmd/main.go"], "cmd/main.go") == ("cmd/main_test.go", False)
    assert suggest_test_location(["src/a.py"], "src/a.py") == ("", False)  # no test folder at all


def test_suggest_test_commands_targets_one_file_first():
    assert suggest_test_commands(PY_TREE, "tests/test_config.py") == [
        "python -m pytest tests/test_config.py", "python -m pytest"]
    assert suggest_test_commands(["go.mod", "pkg/a_test.go"], "pkg/a_test.go") == ["go test ./pkg/...", "go test ./..."]
    assert suggest_test_commands(["package.json"], "x.test.js") == ["npm test"]


def test_is_test_path():
    assert is_test_path("tests/test_config.py") and is_test_path("src/a.spec.ts")
    assert not is_test_path("src/widgets/latest.py")


def test_focus_line_prefers_the_definition():
    content = "import json\n\n\ndef helper():\n    return json\n\n\ndef parse_config(path):\n    return json.load(path)\n"
    snippets = extract_evidence_snippets(content, ["json", "parse_config"])
    assert snippets[0]["focus_line"] == 8


# ---------------------------------------------------------------------------
# Issue text facts
# ---------------------------------------------------------------------------


def test_issue_excerpt_skips_code_comments_and_templates():
    body = (
        "<!-- Please fill the template -->\n## Describe the bug\n"
        "Calling `parse_config` on an empty file crashes. It should not.\n"
        "```\nTraceback (most recent call last):\n  ValueError: nope\n```\n"
        "- [ ] I searched existing issues\n| a | b |\n"
    )
    excerpt = ai_engine._issue_excerpt(body)
    assert excerpt.startswith("Calling `parse_config` on an empty file crashes.")
    assert "Traceback" not in excerpt and "template" not in excerpt and "searched" not in excerpt


@pytest.mark.parametrize(
    "body,expected",
    [
        ("It breaks.\nExpected: return the defaults.", "return the defaults."),
        ("**Expected behavior:** no crash", "no crash"),
        ("### Expected behaviour\n\nThe page loads.\n", "The page loads."),
        ("I expected it to work", ""),
        ("```\nExpected: inside code\n```", ""),
        ("", ""),
    ],
)
def test_issue_expected_behavior(body, expected):
    assert ai_engine._issue_expected_behavior(body) == expected


def test_issue_error_names():
    assert ai_engine._issue_error_names("KeyError in x", "raises ValueError and KeyError; Error") == [
        "KeyError", "ValueError"]


@pytest.mark.parametrize(
    "title,labels,errors,feature",
    [
        ("Add widget themes", [], [], True),
        ("[Feature] Support YAML configs", [], [], True),
        ("feat(cli): allow --dry-run", [], [], True),
        ("Dark mode", ["enhancement"], [], True),
        ("Add a fix for crash", ["bug"], [], False),
        ("Add widget themes", [], ["KeyError"], False),
        ("parse_config crashes", [], [], False),
    ],
)
def test_feature_request_detection(title, labels, errors, feature):
    assert ai_engine._is_feature_request(title, labels, errors) is feature


# ---------------------------------------------------------------------------
# The offline guide itself
# ---------------------------------------------------------------------------

ISSUE = {
    "number": 7,
    "title": "parse_config crashes on empty config file",
    "body": "Calling `parse_config` on an empty file raises `JSONDecodeError`.\n\nExpected: return the DEFAULTS.",
    "labels": ["bug"],
    "state": "open",
    "author": "octo",
}
EVIDENCE = [
    {"path": "tests/test_config.py", "has_content": True, "start_line": 1, "end_line": 5,
     "confidence_type": "verified", "verified_keywords": ["parse_config"], "match_lines": [1], "focus_line": 1,
     "snippet": "1 | from widgets.config import parse_config"},
    {"path": "src/widgets/config.py", "has_content": True, "start_line": 6, "end_line": 12,
     "confidence_type": "verified", "verified_keywords": ["parse_config", "json"], "match_lines": [2, 8],
     "focus_line": 8, "snippet": "8 | def parse_config(path):", "explicit_mention": True},
    {"path": "src/widgets/render.py", "has_content": True, "start_line": 1, "end_line": 2,
     "confidence_type": "inferred", "snippet": "1 | def render(w):"},
]


def synth(issue=None, evidence=None, tree=None) -> IssueAnalysisResult:
    return GemmaEngine(api_key="")._synthesize_grounded_analysis(
        "acme/widgets", dict(issue or ISSUE), list(EVIDENCE if evidence is None else evidence),
        file_tree=list(PY_TREE if tree is None else tree),
    )


def test_offline_guide_quotes_the_issue():
    r = synth()
    assert "raises `JSONDecodeError`" in r.issue_summary
    assert "Error(s) mentioned: `JSONDecodeError`" in r.what_is_known
    assert "Expected behavior (from the issue): return the DEFAULTS." in r.what_is_known
    assert "return the DEFAULTS.." not in r.beginner_explanation  # no doubled period
    assert r.suggested_tests[0].expected_behavior == "return the DEFAULTS."


def test_offline_guide_picks_source_file_over_test_file_and_points_at_definition():
    r = synth()
    assert r.implementation_plan[0].target_file == "src/widgets/config.py"
    assert "around line 8" in r.implementation_plan[0].description
    assert "`JSONDecodeError` is raised by code in `src/widgets/config.py`" in r.problem_hypotheses[0]


def test_offline_guide_uses_real_test_file_and_commands():
    r = synth()
    assert r.suggested_tests[0].test_location == "tests/widgets/test_config.py"
    assert r.implementation_plan[1].target_file == "tests/widgets/test_config.py"
    assert r.tests_to_run == ["python -m pytest tests/widgets/test_config.py", "python -m pytest"]
    assert any(c.task == "Run python -m pytest" for c in r.contribution_checklist)
    assert any(c.task == "Read CONTRIBUTING.md" for c in r.contribution_checklist)
    assert all("Undiscoverable" not in t for t in r.tests_to_run)


def test_offline_guide_new_test_file_is_labelled_as_new():
    evidence = [dict(EVIDENCE[2], confidence_type="verified", verified_keywords=["render"], focus_line=1)]
    r = synth(issue={**ISSUE, "title": "render is slow", "body": "Rendering takes seconds.", "labels": []},
              evidence=evidence)
    assert r.suggested_tests[0].test_location == "(new file) tests/test_render.py"
    assert r.implementation_plan[1].target_file == "(new file) tests/test_render.py"


def test_offline_guide_without_tree_invents_no_commands_or_paths():
    r = synth(tree=[])
    assert r.tests_to_run == []
    assert r.suggested_tests[0].test_location.startswith("No matching test folder")
    assert {s.target_file for s in r.implementation_plan} <= {e["path"] for e in EVIDENCE}
    assert any(c.task == "Run the test suite and linter" for c in r.contribution_checklist)


def test_offline_guide_feature_request_wording():
    r = synth(issue={**ISSUE, "title": "Add widget themes", "body": "", "labels": ["enhancement"]})
    assert r.beginner_explanation.startswith("Someone asked for a change")
    assert r.implementation_plan[0].description.startswith("Implement the requested change")
    assert r.investigation_steps[1].action == "Try the current behavior"
    assert "fix" not in r.problem_hypotheses[0].lower()


def test_result_model_never_fabricates_test_commands():
    r = IssueAnalysisResult.model_validate({
        "issue_summary": "s",
        "suggested_tests": [{"expected_behavior": "works", "test_location": "tests/test_x.py"}],
    })
    assert r.tests_to_run == []
    assert any(c.category == "Tests to Run" and c.task == "Run the project's test suite" for c in r.contribution_checklist)


def test_live_result_gets_test_commands_and_location_from_tree():
    r = IssueAnalysisResult.model_validate({
        "issue_summary": "s",
        "suggested_tests": [
            {"expected_behavior": "a", "test_location": "Undiscoverable in repository tree - check tests/"},
            {"expected_behavior": "b", "test_location": "Undiscoverable in repository tree (suggested: tests/test_new.py)"},
        ],
    })
    out = GemmaEngine._fill_tests_from_tree(r, PY_TREE, EVIDENCE)
    assert out.suggested_tests[0].test_location == "tests/widgets/test_config.py"
    assert "suggested: tests/test_new.py" in out.suggested_tests[1].test_location  # model's own idea kept
    assert out.tests_to_run == ["python -m pytest tests/widgets/test_config.py", "python -m pytest"]


def test_prompt_mentions_detected_test_command():
    prompt = GemmaEngine(api_key="k").build_prompt("acme/widgets", ISSUE, "", PY_TREE, EVIDENCE)
    assert "Test command(s) detected from the repository's build files: python -m pytest" in prompt


def test_short_description_is_quoted_not_called_empty():
    r = synth(issue={**ISSUE, "body": "render is slow"})
    assert "render is slow" in r.issue_summary
    assert "no description beyond its title" not in r.issue_summary
    assert "The issue says: render is slow" in r.what_is_known
    assert "only a very short description" in r.what_is_known


def test_missing_description_is_reported_as_missing():
    r = synth(issue={**ISSUE, "body": ""})
    assert "no description beyond its title" in r.issue_summary
    assert "The issue has no description" in r.what_is_known
    assert "The issue says" not in r.what_is_known


def test_untouched_template_is_not_quoted():
    body = "<!-- Describe the bug -->\n### Steps to reproduce\n\n### Expected behaviour\n"
    r = synth(issue={**ISSUE, "body": body})
    assert "The issue says" not in r.what_is_known
