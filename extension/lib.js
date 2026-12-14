// Shared helpers for the content script, the service worker and the options page.
// Plain script (no modules) so it loads the same way in all three contexts.
(function (root) {
  "use strict";

  const DEFAULT_APP_URL = "https://mayankkontey.github.io/IssueLens/";
  const DEFAULTS = Object.freeze({ appUrl: DEFAULT_APP_URL, showButton: true });

  // GitHub owner: letters, digits and single hyphens. Repo: letters, digits, ".", "_" and "-".
  const ISSUE_PATH = /^\/([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))\/([A-Za-z0-9._-]{1,100})\/issues\/(\d{1,9})(?:\/|$)/;
  const RESERVED_OWNERS = new Set(["orgs", "settings", "marketplace", "topics", "collections", "search",
    "notifications", "explore", "sponsors", "login", "apps", "features", "enterprise", "pulls", "issues"]);

  /** Return {owner, repo, number} for a github.com issue page, else null. */
  function parseIssueUrl(href) {
    let url;
    try { url = new URL(href); } catch (_) { return null; }
    if (url.protocol !== "https:" || url.hostname !== "github.com") return null;
    const m = ISSUE_PATH.exec(url.pathname);
    if (!m || RESERVED_OWNERS.has(m[1].toLowerCase()) || m[2] === "." || m[2] === "..") return null;
    const number = Number(m[3]);
    if (!Number.isSafeInteger(number) || number < 1) return null;
    return { owner: m[1], repo: m[2], number };
  }

  /** Validate an app URL: https anywhere, http only on this machine. Returns the normalized URL or null. */
  function normalizeAppUrl(value) {
    let url;
    try { url = new URL(String(value || "").trim()); } catch (_) { return null; }
    const local = url.hostname === "localhost" || url.hostname === "127.0.0.1" || url.hostname === "[::1]";
    if (!(url.protocol === "https:" || (url.protocol === "http:" && local))) return null;
    if (url.username || url.password) return null;
    url.hash = "";
    url.search = "";
    return url.toString();
  }

  /** Link that opens IssueLens and analyzes the issue straight away. */
  function buildAppLink(appUrl, issue) {
    const base = normalizeAppUrl(appUrl) || DEFAULT_APP_URL;
    const url = new URL(base);
    if (issue) {
      url.searchParams.set("issue", `https://github.com/${issue.owner}/${issue.repo}/issues/${issue.number}`);
    }
    return url.toString();
  }

  root.IssueLens = Object.freeze({ DEFAULT_APP_URL, DEFAULTS, parseIssueUrl, normalizeAppUrl, buildAppLink });
})(typeof globalThis !== "undefined" ? globalThis : self);
