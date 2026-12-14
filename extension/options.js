(function () {
  "use strict";
  const { DEFAULTS, DEFAULT_APP_URL, normalizeAppUrl } = globalThis.IssueLens;
  const form = document.getElementById("settings");
  const customUrl = document.getElementById("custom-url");
  const showButton = document.getElementById("show-button");
  const status = document.getElementById("status");
  document.getElementById("default-url").textContent = DEFAULT_APP_URL;

  function target() { return form.querySelector("input[name='target']:checked").value; }
  function syncDisabled() { customUrl.disabled = target() !== "custom"; }
  function say(text, kind) { status.textContent = text; status.className = kind || ""; }

  chrome.storage.sync.get(DEFAULTS, (s) => {
    const isDefault = !s.appUrl || normalizeAppUrl(s.appUrl) === DEFAULT_APP_URL;
    form.querySelector(`input[name='target'][value='${isDefault ? "default" : "custom"}']`).checked = true;
    customUrl.value = isDefault ? "" : s.appUrl;
    showButton.checked = s.showButton !== false;
    syncDisabled();
  });

  form.addEventListener("change", syncDisabled);
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    let appUrl = DEFAULT_APP_URL;
    if (target() === "custom") {
      appUrl = normalizeAppUrl(customUrl.value);
      customUrl.setAttribute("aria-invalid", appUrl ? "false" : "true");
      if (!appUrl) {
        say("Enter a full https:// address (http:// is allowed only for localhost).", "error");
        customUrl.focus();
        return;
      }
      customUrl.value = appUrl;
    }
    chrome.storage.sync.set({ appUrl, showButton: showButton.checked }, () => {
      if (chrome.runtime.lastError) say(`Could not save: ${chrome.runtime.lastError.message}`, "error");
      else say("Saved.", "ok");
    });
  });
})();
