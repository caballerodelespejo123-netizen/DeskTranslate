const DEFAULT_PORT = 19876;
const statusEl = document.getElementById("status");
const portInput = document.getElementById("port");
const saveBtn = document.getElementById("save");

async function checkHealth(port) {
  statusEl.textContent = "正在检测桌面端连接...";
  try {
    const resp = await fetch(`http://127.0.0.1:${port}/health`);
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const data = await resp.json();
    statusEl.innerHTML =
      `<span class="ok">● 已连接桌面端</span><br>` +
      `当前翻译源：<b>${data.provider || "google"}</b>`;
  } catch (err) {
    statusEl.innerHTML =
      `<span class="err">○ 未连接到桌面端</span><br>` +
      `请先启动 <code>python3 main.py</code>`;
  }
}

chrome.storage.sync.get({ port: DEFAULT_PORT }, (items) => {
  const port = Number(items.port) || DEFAULT_PORT;
  portInput.value = port;
  checkHealth(port);
});

saveBtn.addEventListener("click", () => {
  const port = Number(portInput.value) || DEFAULT_PORT;
  chrome.storage.sync.set({ port }, () => checkHealth(port));
});
