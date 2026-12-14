// Toolbar button: on an issue page, open its guide; anywhere else, open IssueLens itself.
importScripts("lib.js");

chrome.action.onClicked.addListener(async (tab) => {
  const { appUrl } = await chrome.storage.sync.get(IssueLens.DEFAULTS);
  const issue = tab && tab.url ? IssueLens.parseIssueUrl(tab.url) : null;
  await chrome.tabs.create({ url: IssueLens.buildAppLink(appUrl, issue), index: tab ? tab.index + 1 : undefined });
});

chrome.runtime.onInstalled.addListener(async ({ reason }) => {
  if (reason === "install") {
    const stored = await chrome.storage.sync.get(null);
    await chrome.storage.sync.set({ ...IssueLens.DEFAULTS, ...stored });
  }
});
