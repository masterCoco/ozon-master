// background service worker — 管理插件状态 + 与后端通信

// 全局异常兜底：防止任何未捕获错误导致 SW 挂红
self.addEventListener("error", (e) => {
  console.error("[OzonExt SW] 未捕获错误:", e.message, e.filename, e.lineno);
});
self.addEventListener("unhandledrejection", (e) => {
  console.error("[OzonExt SW] 未捕获 Promise 拒绝:", e.reason);
  e.preventDefault(); // 防止 SW 挂红
});

// 默认配置（可被 chrome.storage 覆盖）
const DEFAULTS = {
  API_BASE: "http://localhost:8001",
  IMPORT_ENDPOINT: "/api/products/import-from-extension",
  TIMEOUT: 60000,
};

// 监听插件安装
chrome.runtime.onInstalled.addListener(() => {
  try {
    chrome.storage.local.get(["apiBase"], (result) => {
      if (!result.apiBase) {
        chrome.storage.local.set({ apiBase: DEFAULTS.API_BASE });
      } else if (result.apiBase === "http://localhost:8000" || result.apiBase === "http://127.0.0.1:8000") {
        // 旧端口迁移：后端当前运行在 8001，自动升级避免连不上
        chrome.storage.local.set({ apiBase: DEFAULTS.API_BASE });
      }
    });
    // 点击扩展图标直接打开侧边栏（Chrome 114+）。
    // 关键：Chrome 规定 —— 若同时定义了 action.default_popup，右键菜单的
    // 「在侧边栏中打开」不会出现，且 setPanelBehavior 会与 popup 冲突。
    // 因此已移除 default_popup，让「图标点击」和「右键菜单」都直接指向侧边栏。
    if (chrome.sidePanel && chrome.sidePanel.setPanelBehavior) {
      chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch(() => {});
    }
  } catch (e) {
    console.warn("[OzonExt SW] onInstalled 异常（已忽略）:", e);
  }
});

// 接收 content script / popup 的消息
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  try {
    if (msg.type === "IMPORT_PRODUCT") {
    importProduct(msg.payload)
      .then((data) => sendResponse({ success: true, data }))
      .catch((err) => sendResponse({ success: false, error: String(err) }));
    return true; // 保持 channel 开启等异步响应
  }

  if (msg.type === "GET_CONFIG") {
    chrome.storage.local.get(["apiBase"], (result) => {
      sendResponse({
        apiBase: result.apiBase || DEFAULTS.API_BASE,
        importEndpoint: DEFAULTS.IMPORT_ENDPOINT,
      });
    });
    return true;
  }

  if (msg.type === "SET_API_BASE") {
    chrome.storage.local.set({ apiBase: msg.apiBase }, () => {
      sendResponse({ success: true });
    });
    return true;
  }

  // 从 background 打开侧边栏（避免 popup 关闭竞态导致 open() 失败）
  if (msg.type === "OPEN_SIDE_PANEL") {
    const target = {};
    if (msg.tabId) target.tabId = msg.tabId;
    else if (msg.windowId) target.windowId = msg.windowId;
    if (chrome.sidePanel && chrome.sidePanel.open) {
      chrome.sidePanel
        .open(target)
        .then(() => sendResponse({ ok: true }))
        .catch((e) => sendResponse({ ok: false, error: String(e) }));
    } else {
      sendResponse({ ok: false, error: "sidePanel API 不可用，请更新 Chrome 到 114+" });
    }
    return true; // 异步响应
  }
  } catch (e) {
    console.error("[OzonExt SW] onMessage 异常:", e);
    try { sendResponse({ success: false, error: "SW internal: " + String(e) }); } catch (_) {}
  }
});

// 实际导入请求
async function importProduct(payload) {
  const config = await new Promise((resolve) => {
    chrome.storage.local.get(["apiBase"], (r) => {
      resolve({
        apiBase: r.apiBase || DEFAULTS.API_BASE,
        importEndpoint: DEFAULTS.IMPORT_ENDPOINT,
      });
    });
  });

  const url = config.apiBase + config.importEndpoint;

  // 强制转数字（防止 chrome.storage 取出来是字符串导致异常）
  const timeoutMs = Number(config.TIMEOUT) || 60000;

  // 兼容超时：AbortSignal.timeout() 在部分 Chrome 版本 SW 中可能不可用
  // 改用 AbortController + setTimeout 的经典模式（全版本兼容）
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  let resp;
  try {
    resp = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal: controller.signal,
    });
  } finally {
    clearTimeout(timer);
  }

  if (!resp.ok) {
    const text = await resp.text().catch(() => "");
    throw new Error(`HTTP ${resp.status}: ${text.slice(0, 200)}`);
  }

  return resp.json();
}
