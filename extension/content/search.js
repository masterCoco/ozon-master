// search.js — 注入到 s.1688.com 搜索页
// 在每个商品卡片上添加复选框，浮动采集栏显示选中数量

// ====== 安全 API 包装（防止 "Extension context invalidated" 崩溃）======
let _searchExtValid = true;
function _ss(data) {
  if (!_searchExtValid) return Promise.resolve();
  try {
    return chrome.storage.local.set(data).catch((e) => {
      if (e && (e.message || "").includes("context invalidated")) _searchExtValid = false;
    });
  } catch (e) {
    if ((e.message || "").includes("context invalidated")) _searchExtValid = false;
    return Promise.resolve();
  }
}
function _sm(msg) {
  if (!_searchExtValid) return Promise.resolve();
  try { return chrome.runtime.sendMessage(msg).catch(() => {}); }
  catch (e) { if ((e.message || "").includes("context invalidated")) _searchExtValid = false; return Promise.resolve(); }
}

let selectedOffers = new Map(); // offerId → product summary

// 监听 popup 的消息
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg.type === "GET_BATCH_SELECTED") {
    sendResponse({
      success: true,
      products: Array.from(selectedOffers.values()),
    });
    return true;
  }

  if (msg.type === "CLEAR_SELECTION") {
    selectedOffers.clear();
    updateAllCheckboxes();
    syncToStorage();
    sendResponse({ success: true });
    return true;
  }
});

// 初始化：在搜索结果每个商品卡片上注入复选框
function initBatchSelection() {
  // 1688 搜索结果商品卡片选择器（多种结构兼容）
  const cardSelectors = [
    ".sm-offer-item",
    ".offer-list-item",
    ".offer-item",
    "[class*='offer-item']",
    ".offer_container",
    "[data-offer-id]",
    ".sm-offerphoto",
    "div[class*='card']",
  ];

  let cards = [];
  for (const sel of cardSelectors) {
    const found = document.querySelectorAll(sel);
    if (found.length >= 3) {
      cards = Array.from(found);
      break;
    }
  }

  // 兜底：找所有带 offer 链接的容器
  if (cards.length < 3) {
    const offerLinks = document.querySelectorAll('a[href*="detail.1688.com/offer/"], a[href*="/offer/"]');
    const seen = new Set();
    cards = [];
    offerLinks.forEach((a) => {
      const m = a.href.match(/offer\/(\d+)/);
      if (!m) return;
      const offerId = m[1];
      if (seen.has(offerId)) return;
      seen.add(offerId);
      // 找最近的卡片容器
      let card = a.closest("[class*='offer'], [class*='card'], [class*='item'], li, div");
      while (card && card.querySelector && !card.querySelector("[data-ozon-checkbox]")) {
        if (card.offsetWidth > 100 && card.offsetHeight > 80) break;
        card = card.parentElement;
      }
      if (card && !card.querySelector("[data-ozon-checkbox]")) {
        cards.push(card);
      }
    });
  }

  cards.forEach((card) => {
    if (card.querySelector("[data-ozon-checkbox]")) return; // 已注入
    injectCheckbox(card);
  });

  // 注入浮动采集栏
  injectFloatingBar();
}

function injectCheckbox(card) {
  const checkbox = document.createElement("input");
  checkbox.type = "checkbox";
  checkbox.setAttribute("data-ozon-checkbox", "true");
  checkbox.style.cssText = `
    position: absolute;
    top: 6px;
    right: 6px;
    width: 18px;
    height: 18px;
    cursor: pointer;
    z-index: 9999;
    accent-color: #005bff;
  `;

  // 确保卡片有定位
  if (getComputedStyle(card).position === "static") {
    card.style.position = "relative";
  }

  checkbox.addEventListener("change", (e) => {
    e.stopPropagation();
    if (checkbox.checked) {
      const product = extractCardSummary(card);
      if (product) {
        selectedOffers.set(product.offer_id, product);
      }
    } else {
      // 取消选中：找到对应 offer_id 移除
      const summary = extractCardSummary(card);
      if (summary) {
        selectedOffers.delete(summary.offer_id);
      }
    }
    syncToStorage();
    updateFloatingBar();
  });

  card.appendChild(checkbox);
}

function extractCardSummary(card) {
  // 提取 offer_id
  const link = card.querySelector('a[href*="offer/"], a[href*="detail.1688.com"]');
  const href = link?.href || "";
  const m = href.match(/offer\/(\d+)/);
  if (!m) return null;
  const offerId = m[1];

  // 标题
  const titleEl =
    card.querySelector("a[title]") ||
    card.querySelector(".title, .offer-title, .sm-offer-title-text, h3, h4");
  const title = titleEl?.getAttribute("title") || titleEl?.textContent?.trim() || "";

  // 价格
  const priceEl = card.querySelector(".price, .offer-price, .sm-offer-price-txt, [class*='price']");
  const priceText = priceEl?.textContent || "0";
  const priceMatch = priceText.match(/(\d+(?:\.\d+)?)/);
  const price = priceMatch ? parseFloat(priceMatch[1]) : 0;

  // 图片
  const imgEl = card.querySelector("img");
  let image = imgEl?.getAttribute("src") || imgEl?.getAttribute("data-src") || "";
  if (image.startsWith("//")) image = "https:" + image;

  // 供应商
  const supplierEl = card.querySelector(".supplier, .company, [class*='shop']");
  const supplier = supplierEl?.textContent?.trim() || "";

  return {
    offer_id: offerId,
    title,
    source_url: href.startsWith("http") ? href : "https:" + href,
    source_platform: "1688",
    price_cny: price,
    images: image ? [image] : [],
    supplier,
    _source: "search-card",
  };
}

function injectFloatingBar() {
  if (document.getElementById("ozon-floating-bar")) return;

  const bar = document.createElement("div");
  bar.id = "ozon-floating-bar";
  bar.style.cssText = `
    position: fixed;
    bottom: 20px;
    right: 20px;
    background: #005bff;
    color: white;
    padding: 10px 20px;
    border-radius: 24px;
    font-size: 13px;
    font-weight: 600;
    z-index: 999999;
    box-shadow: 0 4px 12px rgba(0,91,255,0.3);
    cursor: pointer;
    font-family: -apple-system, "Microsoft YaHei", sans-serif;
  `;
  bar.textContent = "Ozon 采集：已选 0 个";

  bar.addEventListener("click", () => {
    // 打开 popup（通过通知 background）
    _sm({ type: "OPEN_POPUP_HINT" });
  });

  document.body.appendChild(bar);
  updateFloatingBar();
}

function updateFloatingBar() {
  const bar = document.getElementById("ozon-floating-bar");
  if (bar) {
    bar.textContent = `Ozon 采集：已选 ${selectedOffers.size} 个`;
    if (selectedOffers.size > 0) {
      bar.style.background = "#005bff";
    } else {
      bar.style.background = "#6c757d";
    }
  }
}

function updateAllCheckboxes() {
  document.querySelectorAll("[data-ozon-checkbox]").forEach((cb) => {
    cb.checked = false;
  });
}

function syncToStorage() {
  // 通过 background 同步到 chrome.storage，popup 可监听
  _ss({
    batchSelected: Array.from(selectedOffers.values()),
  });
}

// 从 storage 恢复选中状态
function restoreFromStorage() {
  try {
    chrome.storage.local.get(["batchSelected"], (result) => {
      if (result.batchSelected) {
        result.batchSelected.forEach((p) => {
          selectedOffers.set(p.offer_id, p);
        });
        updateFloatingBar();
      }
    });
  } catch (e) { /* context invalidated */ }
}

// 监听 DOM 变化，动态加载的商品也要注入复选框
try {
  const observer = new MutationObserver(() => {
    clearTimeout(window.__ozonDebounce);
    window.__ozonDebounce = setTimeout(initBatchSelection, 500);
  });
  if (document.body) {
    observer.observe(document.body, { childList: true, subtree: true });
  } else {
    document.addEventListener("DOMContentLoaded", () => {
      observer.observe(document.body, { childList: true, subtree: true });
    });
  }
} catch (e) {
  console.warn("[OzonExt search] MutationObserver 启动失败（已忽略）:", e);
}

// 启动
try { restoreFromStorage(); } catch (e) { console.warn("[OzonExt search] restoreFromStorage 失败:", e); }
try { setTimeout(initBatchSelection, 1500); } catch (e) {} // 等搜索结果加载完

// 通知 background 搜索页已就绪
try {
  _sm({
    type: "PAGE_READY",
    pageType: "search",
    url: location.href,
  });
} catch (e) {
  console.warn("[OzonExt search] PAGE_READY 发送失败（已忽略）:", e);
}
