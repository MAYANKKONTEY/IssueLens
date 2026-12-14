// Adds an "Open guide in IssueLens" button to GitHub issue pages.
// A floating button (in a shadow root) is used on purpose: GitHub's issue header markup changes often,
// and a fixed-position element needs no selectors that can break.
(function () {
  "use strict";
  const { DEFAULTS, parseIssueUrl, buildAppLink } = globalThis.IssueLens;
  const HOST_ID = "issuelens-ext-root";
  let settings = { ...DEFAULTS };
  let lastHref = "";

  const STYLE = `
    :host { all: initial; }
    a {
      position: fixed; right: 20px; bottom: 20px; z-index: 2147483000;
      display: inline-flex; align-items: center; gap: 8px;
      padding: 10px 14px; border-radius: 999px;
      background: #0f172a; color: #f8fafc; border: 1px solid #3b82f6;
      font: 600 13px/1.2 -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;
      text-decoration: none; box-shadow: 0 6px 20px rgba(15, 23, 42, .35);
      transition: transform .12s ease, background .12s ease;
    }
    a:hover { background: #1e293b; transform: translateY(-1px); }
    a:focus-visible { outline: 3px solid #60a5fa; outline-offset: 2px; }
    img { width: 18px; height: 18px; }
    @media (prefers-reduced-motion: reduce) { a { transition: none; } a:hover { transform: none; } }
    @media print { a { display: none; } }
  `;

  function removeButton() {
    const host = document.getElementById(HOST_ID);
    if (host) host.remove();
  }

  function render() {
    lastHref = location.href;
    const issue = parseIssueUrl(location.href);
    if (!issue || !settings.showButton) { removeButton(); return; }

    let host = document.getElementById(HOST_ID);
    if (!host) {
      host = document.createElement("div");
      host.id = HOST_ID;
      const shadow = host.attachShadow({ mode: "open" });
      const style = document.createElement("style");
      style.textContent = STYLE;
      const link = document.createElement("a");
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      const icon = document.createElement("img");
      icon.alt = "";
      icon.src = chrome.runtime.getURL("icons/icon32.png");
      const label = document.createElement("span");
      label.textContent = "Open guide in IssueLens";
      link.append(icon, label);
      shadow.append(style, link);
      (document.body || document.documentElement).appendChild(host);
    }
    const link = host.shadowRoot.querySelector("a");
    link.href = buildAppLink(settings.appUrl, issue);
    link.title = `Contributor guide for ${issue.owner}/${issue.repo}#${issue.number}`;
    link.setAttribute("aria-label", `Open a contributor guide for ${issue.owner}/${issue.repo} issue ${issue.number} in IssueLens`);
  }

  function maybeRender() {
    if (location.href !== lastHref || (parseIssueUrl(location.href) && !document.getElementById(HOST_ID) && settings.showButton)) {
      render();
    }
  }

  chrome.storage.sync.get(DEFAULTS, (stored) => {
    settings = { ...DEFAULTS, ...(stored || {}) };
    render();
  });
  chrome.storage.onChanged.addListener((changes, area) => {
    if (area !== "sync") return;
    for (const [key, { newValue }] of Object.entries(changes)) {
      if (key in DEFAULTS) settings[key] = newValue === undefined ? DEFAULTS[key] : newValue;
    }
    render();
  });

  // GitHub is a single-page app (Turbo): pages change without a full load.
  for (const evt of ["turbo:load", "turbo:render", "pjax:end", "popstate"]) {
    document.addEventListener(evt, maybeRender);
    window.addEventListener(evt, maybeRender);
  }
  // Fallback for navigations that fire none of the events above (cheap string compare).
  setInterval(maybeRender, 1000);
})();
