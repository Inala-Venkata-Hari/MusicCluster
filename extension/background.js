const api = globalThis.browser ?? globalThis.chrome;
api.tabs.onUpdated.addListener((tabId, change, tab) => {
  if (!change.status && !change.url) return;
  const on = tab.url?.startsWith("https://music.youtube.com/");
  api.action.setBadgeText({ tabId, text: on ? "ON" : "" });
});
