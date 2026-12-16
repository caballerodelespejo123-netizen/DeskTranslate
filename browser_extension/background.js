const MENU_ID = "desk-translate-selection";
const DEFAULT_PORT = 19876;

function registerContextMenu() {
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({
      id: MENU_ID,
      title: "使用 DeskTranslate 翻译「%s」",
      contexts: ["selection"],
    });
  });
}

chrome.runtime.onInstalled.addListener(registerContextMenu);
chrome.runtime.onStartup.addListener(registerContextMenu);

async function getPort() {
  return new Promise((resolve) => {
    chrome.storage.sync.get({ port: DEFAULT_PORT }, (items) => {
      resolve(Number(items.port) || DEFAULT_PORT);
    });
  });
}

chrome.contextMenus.onClicked.addListener(async (info) => {
  if (info.menuItemId !== MENU_ID) return;
  const text = (info.selectionText || "").trim();
  if (!text) return;

  const port = await getPort();
  try {
    const resp = await fetch(`http://127.0.0.1:${port}/translate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    });
    if (!resp.ok) {
      throw new Error(`HTTP ${resp.status}`);
    }
    chrome.action.setBadgeText({ text: "" });
  } catch (err) {
    chrome.action.setBadgeBackgroundColor({ color: "#EF4444" });
    chrome.action.setBadgeText({ text: "!" });
    setTimeout(() => chrome.action.setBadgeText({ text: "" }), 4000);
  }
});
