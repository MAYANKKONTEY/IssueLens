// Unit tests for extension/lib.js. Run: node --test extension/tests/lib.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
require("../lib.js");

const { parseIssueUrl, normalizeAppUrl, buildAppLink, DEFAULT_APP_URL } = globalThis.IssueLens;

test("parses issue pages, with or without extra path, query or hash", () => {
  const want = { owner: "pallets", repo: "flask", number: 5000 };
  for (const href of [
    "https://github.com/pallets/flask/issues/5000",
    "https://github.com/pallets/flask/issues/5000/",
    "https://github.com/pallets/flask/issues/5000#issuecomment-1",
    "https://github.com/pallets/flask/issues/5000?q=x",
    "https://github.com/pallets/flask/issues/5000/linked_closing_reference",
  ]) {
    assert.deepEqual(parseIssueUrl(href), want, href);
  }
  assert.deepEqual(parseIssueUrl("https://github.com/a-b/my.repo_x/issues/1"), { owner: "a-b", repo: "my.repo_x", number: 1 });
});

test("ignores everything that is not a single issue page", () => {
  for (const href of [
    "https://github.com/pallets/flask/issues",
    "https://github.com/pallets/flask/issues/new",
    "https://github.com/pallets/flask/pull/5000",
    "https://github.com/pallets/flask/issues/0",
    "https://github.com/pallets/flask/issues/12abc",
    "https://github.com/orgs/acme/issues/3",
    "https://github.com/pallets/../issues/3",
    "http://github.com/pallets/flask/issues/1",
    "https://gist.github.com/pallets/flask/issues/1",
    "https://github.com.evil.example/pallets/flask/issues/1",
    "https://github.com/-bad/flask/issues/1",
    "not a url",
    "",
  ]) {
    assert.equal(parseIssueUrl(href), null, href);
  }
});

test("app URLs: https anywhere, http only on localhost, no credentials", () => {
  assert.equal(normalizeAppUrl("https://x.streamlit.app"), "https://x.streamlit.app/");
  assert.equal(normalizeAppUrl("  https://x.streamlit.app/?a=1#b "), "https://x.streamlit.app/");
  assert.equal(normalizeAppUrl("http://localhost:8501"), "http://localhost:8501/");
  assert.equal(normalizeAppUrl("http://127.0.0.1:8501/app/"), "http://127.0.0.1:8501/app/");
  for (const bad of ["http://example.com", "javascript:alert(1)", "data:text/html,hi", "ftp://x.org",
    "https://user:pw@x.org", "x.streamlit.app", "", null, undefined]) {
    assert.equal(normalizeAppUrl(bad), null, String(bad));
  }
});

test("builds a deep link that the app reads from ?issue=", () => {
  const issue = { owner: "pallets", repo: "flask", number: 5000 };
  const link = new URL(buildAppLink("https://x.streamlit.app/", issue));
  assert.equal(link.origin, "https://x.streamlit.app");
  assert.equal(link.searchParams.get("issue"), "https://github.com/pallets/flask/issues/5000");
  assert.equal(buildAppLink("javascript:alert(1)", null), DEFAULT_APP_URL);
  assert.ok(buildAppLink(undefined, issue).startsWith(DEFAULT_APP_URL + "?issue="));
});
