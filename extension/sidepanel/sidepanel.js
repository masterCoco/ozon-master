// sidepanel.js — Ozon 采集助手侧边栏
// 核心能力：从 chrome.storage 读取 content script 采集的数据，实时显示进货成本
// 点页面不会关闭（Side Panel 固有优势）
// 版本: v2.0 — 完整SKU卡片(四列输入+计算+AI预览) + 页面实时联动 + 反向点选

const EXT_VERSION = "v2.1.8"; // 顶栏显示，确认是否加载新版

// ====== 状态 ======
let spProduct = null;
let spSelectedImages = new Set();
let spSelectedSkus = new Set();
let spSkuInputs = {}; // skuId -> { priceEl, freightEl, qtyEl, otherEl } 引用
let currentTabId = null;     // 当前 1688 标签页 id（用于反向点选）
let lastSyncedSkuId = null;  // 最近一次被页面联动填价的卡片

// ====== 初始化 ======
document.addEventListener("DOMContentLoaded", async () => {
  try {
    console.log(`[OzonExt SP] 版本 ${EXT_VERSION} 初始化中...`);
    // 更新顶栏大红版本横幅（HTML 里默认显示"加载中…"）
    const bannerEl = document.getElementById("versionBanner");
    if (bannerEl) bannerEl.textContent = `★ ${EXT_VERSION} · 先「清空采集」再「采集当前页面」 ★`;
    // 在副标题旁也显示版本号
    const verEl = document.getElementById("pageStatus");
    if (verEl) verEl.textContent = `${EXT_VERSION} · 等待页面…`;

    bindEvents();
    // 订阅 1688 页面实时选中（详情.js 推来的 ozon_live_selection）
    if (chrome.storage && chrome.storage.onChanged) {
      chrome.storage.onChanged.addListener(onStorageChanged);
    }
    await tryLoadFromStorage();
    updatePageStatus();
    renderLiveBanner(null); // 初始空状态横幅
  } catch (e) {
    console.error("[OzonExt SP] 初始化崩溃:", e);
    // 尝试渲染错误状态到页面上，让用户能看到
    const statusEl = document.getElementById("pageStatus");
    if (statusEl) statusEl.textContent = `初始化失败: ${e.message}`;
  }
});

// ====== 进货成本：每个 SKU 独立卡片内计算（见 renderSkuList）======

// ====== 从 storage 读取 content script 采集的数据 ======
async function tryLoadFromStorage() {
  try {
    const r = await chrome.storage.local.get(["ozon_last_extract"]);
    if (r.ozon_last_extract) {
      spProduct = r.ozon_last_extract;
      onProductExtracted(spProduct);
    }
  } catch (e) {
    console.warn("[SP] storage read failed:", e);
  }
}

// 将数据写入 storage（供 side panel 读取）
async function saveToStorage(product) {
  if (product) await chrome.storage.local.set({ ozon_last_extract: product });
}

// 每个 SKU 的 AI 补充结果缓存（导入 + AI 补全后写入，渲染进卡片）
let spSkuAI = {}; // sku_id -> { title_ru, description_ru, category, price_rub, ai_status, ready }

// ====== 事件绑定 ======
function bindEvents() {
  // 采集按钮
  document.getElementById("extractBtn").addEventListener("click", handleExtract);

  // 清空采集缓存（防止显示上次的旧结果）
  const clearBtn = document.getElementById("clearBtn");
  if (clearBtn) clearBtn.addEventListener("click", handleClear);

  // 一键导入
  document.getElementById("importAllBtn").addEventListener("click", handleImportAll);

  // 图片全选/全不选
  document.getElementById("spImageSelectAll").addEventListener("click", () => {
    if (!spProduct) return;
    spProduct.images.forEach((_, i) => spSelectedImages.add(i));
    renderImageGrid();
  });
  document.getElementById("spImageSelectNone").addEventListener("click", () => {
    spSelectedImages.clear();
    renderImageGrid();
  });

  // SKU 全选/全不选
  document.getElementById("spSkuSelectAll").addEventListener("click", () => {
    if (!spProduct) return;
    spProduct.variants.forEach((v) => spSelectedSkus.add(v.sku_id));
    renderSkuList();
  });
  document.getElementById("spSkuSelectNone").addEventListener("click", () => {
    spSelectedSkus.clear();
    renderSkuList();
  });

  // 导出原始数据
  document.getElementById("spDumpRawBtn").addEventListener("click", handleDumpRaw);
}

// ====== 清空采集缓存 ======
async function handleClear() {
  try {
    await chrome.storage.local.remove([
      "ozon_last_extract",
      "ozon_cart_summary",
      "ozon_live_selection",
      "ozon_freight_tpl",
      "ozon_extract_time",
    ]);
  } catch (e) { /* ignore */ }

  // 重置内存状态
  spProduct = null;
  spSelectedSkus = new Set();
  spSelectedImages = new Set();
  spSkuInputs = {};
  spSkuAI = {};
  lastSyncedSkuId = null;

  // 重置 UI
  const ids = ["productSection", "imageSection", "skuSection", "manualFillSection", "liveSection"];
  ids.forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.classList.add("hidden");
  });
  const skuList = document.getElementById("spSkuList");
  if (skuList) skuList.innerHTML = "";
  const imgGrid = document.getElementById("spImageGrid");
  if (imgGrid) imgGrid.innerHTML = "";
  document.getElementById("importAllBtn").disabled = true;
  document.getElementById("actionHint").textContent = "已清空采集缓存，请重新点「采集当前页面」";
  updatePageStatus();
}

// ====== 采集当前页面 ======
async function handleExtract() {
  const btn = document.getElementById("extractBtn");
  btn.disabled = true;
  btn.textContent = "采集中…";

  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab || !tab.url.includes("1688.com")) {
      alert("请在 1688 商品详情页使用");
      return;
    }

    const results = await chrome.tabs.sendMessage(tab.id, { type: "EXTRACT_PRODUCT" });
    if (results && results.product) {
      spProduct = results.product;
      onProductExtracted(spProduct);

      // 存储到 storage（供刷新/重开时恢复）
      await saveToStorage(spProduct);

      document.getElementById("importAllBtn").disabled = false;
      document.getElementById("actionHint").textContent =
        `采集成功: ${spProduct.variants.length} 个 SKU, ${spProduct.images.length} 张图`;
    } else {
      document.getElementById("actionHint").textContent = "采集失败: 未获取到商品数据";
    }
  } catch (err) {
    console.error("[SP] extract error:", err);
    document.getElementById("actionHint").textContent = "采集失败: " + err.message;
  } finally {
    btn.disabled = false;
    btn.textContent = "采集当前页面";
  }
}

// ====== 采集完成渲染 ======
function onProductExtracted(p) {
  // 基本信息
  document.getElementById("productSection").classList.remove("hidden");
  document.getElementById("spTitle").textContent = (p.title || "-").substring(0, 80);
  document.getElementById("spUrl").textContent = p.url || "-";
  document.getElementById("spSkuCount").textContent = p.variants ? p.variants.length : 0;
  document.getElementById("spImgCount").textContent = p.images ? p.images.length : 0;

  // 图片
  if (p.images && p.images.length > 0) {
    document.getElementById("imageSection").classList.remove("hidden");
    p.images.forEach((img, i) => spSelectedImages.add(i));
    renderImageGrid();
  }

  // SKU
  if (p.variants && p.variants.length > 0) {
    document.getElementById("skuSection").classList.remove("hidden");
    document.getElementById("manualFillSection").classList.remove("hidden");
    p.variants.forEach(v => spSelectedSkus.add(v.sku_id));
    renderSkuList();
  }

  // 页面状态更新
  updatePageStatus();
}

// ====== 渲染图片网格 ======
function renderImageGrid() {
  const grid = document.getElementById("spImageGrid");
  if (!spProduct || !spProduct.images) return;
  grid.innerHTML = "";
  spProduct.images.forEach((img, i) => {
    const div = document.createElement("div");
    div.className = "img-item" + (spSelectedImages.has(i) ? " selected" : "");
    div.innerHTML = `
      <img src="${typeof img === "string" ? img : (img.url || "")}" alt="图${i+1}" loading="lazy">
      <div class="img-check">${spSelectedImages.has(i) ? "\u2713" : ""}</div>
    `;
    div.addEventListener("click", () => {
      if (spSelectedImages.has(i)) spSelectedImages.delete(i); else spSelectedImages.add(i);
      renderImageGrid();
    });
    grid.appendChild(div);
  });
  document.getElementById("spImageSelectCount").textContent =
    `${spSelectedImages.size}/${spProduct.images.length}`;
}

// ====== 渲染 SKU 列表（每个 SKU = 一张完整商品名片）======
function renderSkuList() {
  const list = document.getElementById("spSkuList");
  if (!spProduct || !spProduct.variants) return;
  console.log(`[OzonExt SP] renderSkuList: ${spProduct.variants.length} 个 SKU, product keys:`, Object.keys(spProduct).slice(0, 15));
  list.innerHTML = "";
  spProduct.variants.forEach((v, idx) => {
    const selected = spSelectedSkus.has(v.sku_id);
    const card = document.createElement("div");
    card.className = "sku-card" + (selected ? " selected" : "");
    card.dataset.skuId = v.sku_id;
    const thumb = v.image || "";
    const priceVal = (v.price != null && !isNaN(v.price)) ? v.price : "";
    const priceDisplay = priceVal ? parseFloat(priceVal).toFixed(2) : "";
    // 从状态恢复之前填的值（如果有）
    const prev = spSkuInputs[v.sku_id] || {};
    const freightVal = prev.freightVal != null ? prev.freightVal : "";
    const qtyVal = prev.qtyVal != null ? prev.qtyVal : 1;
    const otherVal = prev.otherVal != null ? prev.otherVal : 0;

    // 一张卡片 = 一套东西：图 + 规格 + 成本 + AI 结果 + 操作
    console.log(`[OzonExt SP] 渲染 SKU #${idx}: sku_id=${v.sku_id}, spec=${v.spec_text || v.spec}, price=${priceVal}`);
    card.innerHTML = `
      <div class="sku-card-head">
        <div class="sku-check">${selected ? "\u2713" : ""}</div>
        ${thumb ? `<img class="sku-thumb" src="${thumb}" alt="" loading="lazy">` : '<div class="sku-thumb"></div>'}
        <div class="sku-info">
          <div class="sku-spec">${v.spec_text || v.spec || v.sku_id || `SKU #${idx + 1}`}</div>
          ${priceDisplay ? `<div class="sku-price-tag">采集价<span class="price-val">${priceDisplay}</span>元</div>` : '<div class="sku-price-tag sku-no-price">未采集到价格 — 手填进价</div>'}
        </div>
      </div>
      <div class="sku-card-body" style="background:#fee2e2;border-top:3px solid #dc2622;min-height:220px;">
        <div class="sku-section-title">进货成本</div>
        <div class="sku-fields">
          <div class="sku-field">
            <label>进价(元)</label>
            <input type="number" class="sku-price-input" value="${priceVal}" placeholder="0.00" step="0.01" title="1688 进货价">
          </div>
          <div class="sku-field">
            <label>运费(元)</label>
            <input type="number" class="sku-freight-input" value="${freightVal}" placeholder="国内运费" step="0.01">
          </div>
          <div class="sku-field">
            <label>数量(件)</label>
            <input type="number" class="sku-qty-input" value="${qtyVal}" min="1" step="1">
          </div>
          <div class="sku-field sku-field-narrow">
            <label>其他(元)</label>
            <input type="number" class="sku-other-input" value="${otherVal}" placeholder="0" step="0.01">
          </div>
        </div>
        <div class="result-card sku-result-card">
          <div class="result-row"><span>进货总价</span><span class="sku-total">- 元</span></div>
          <div class="result-row"><span>单件运费</span><span class="sku-unit-freight">- 元/件</span></div>
          <div class="result-row best"><span>单件成本<small>（进价+运费摊分）</small></span><span class="sku-unit">- 元/件</span></div>
        </div>

        <div class="sku-section-title">AI 补充结果</div>
        <div class="sku-ai-preview"></div>

        <div class="sku-actions">
          <button class="btn small sku-ai-btn" data-sku-id="${v.sku_id}" type="button">AI 补充此款</button>
          <button class="btn small sku-import-btn" data-sku-id="${v.sku_id}" type="button">导入商品库</button>
        </div>
      </div>
    `;

    // 勾选（用于导入）
    card.querySelector(".sku-check").addEventListener("click", (e) => {
      e.stopPropagation();
      if (spSelectedSkus.has(v.sku_id)) spSelectedSkus.delete(v.sku_id); else spSelectedSkus.add(v.sku_id);
      card.classList.toggle("selected");
      const chk = card.querySelector(".sku-check");
      chk.textContent = spSelectedSkus.has(v.sku_id) ? "\u2713" : "";
      updateSkuSelectCount();
    });

    // 输入框引用
    const priceInput = card.querySelector(".sku-price-input");
    const freightInput = card.querySelector(".sku-freight-input");
    const qtyInput = card.querySelector(".sku-qty-input");
    const otherInput = card.querySelector(".sku-other-input");

    // 阻止事件冒泡到卡片
    [priceInput, freightInput, qtyInput, otherInput].forEach(el => {
      el.addEventListener("click", e => e.stopPropagation());
    });

    // 保存引用 + 实时计算
    spSkuInputs[v.sku_id] = { priceEl: priceInput, freightEl: freightInput, qtyEl: qtyInput, otherEl: otherInput,
                              freightVal, qtyVal, otherVal };

    const recalc = () => {
      const price = parseFloat(priceInput.value) || 0;
      const freight = parseFloat(freightInput.value) || 0;
      const qty = parseInt(qtyInput.value) || 1;
      const other = parseFloat(otherInput.value) || 0;
      spSkuInputs[v.sku_id].freightVal = freight;
      spSkuInputs[v.sku_id].qtyVal = qty;
      spSkuInputs[v.sku_id].otherVal = other;
      v.price = price;
      const total = price * qty + freight + other;
      const unit = qty > 0 ? total / qty : 0;
      const unitFreight = qty > 0 ? freight / qty : 0;
      card.querySelector(".sku-total").textContent = total > 0 ? total.toFixed(2) + " 元" : "- 元";
      card.querySelector(".sku-unit-freight").textContent = unitFreight > 0 ? unitFreight.toFixed(2) + " 元/件" : "- 元/件";
      card.querySelector(".sku-unit").textContent = unit > 0 ? unit.toFixed(2) + " 元/件" : "- 元/件";
    };

    priceInput.addEventListener("input", recalc);
    freightInput.addEventListener("input", recalc);
    qtyInput.addEventListener("input", recalc);
    otherInput.addEventListener("input", recalc);

    // AI 补充此款按钮
    const aiBtn = card.querySelector(".sku-ai-btn");
    if (aiBtn) {
      aiBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        handleAISupplement(v.sku_id);
      });
    }

    // 导入商品库按钮（单 SKU 导入）
    const importBtn = card.querySelector(".sku-import-btn");
    if (importBtn) {
      importBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        handleImportOne(v.sku_id);
      });
    }

    // AI 预览（若已有缓存）
    renderSkuAIPreview(card, v);

    // 卡片点选（输入框/按钮/勾选区除外）→ 反向在 1688 页面选中对应 SKU
    card.addEventListener("click", (e) => {
      if (e.target.closest("input, button, .sku-check")) return;
      sendFocusSku(v.spec_text || v.spec || v.sku_id);
    });

    // AI 预览区"复制俄语标题"按钮
    const aiBox = card.querySelector(".sku-ai-preview");
    if (aiBox) {
      aiBox.addEventListener("click", (e) => {
        const btn = e.target.closest(".ai-copy");
        if (btn) {
          e.stopPropagation();
          const txt = btn.getAttribute("data-copy") || "";
          navigator.clipboard.writeText(txt).then(() => {
            const old = btn.textContent; btn.textContent = "已复制";
            setTimeout(() => { btn.textContent = old; }, 1200);
          }).catch(() => {});
        }
      });
    }

    list.appendChild(card);
    recalc();
  });
  updateSkuSelectCount();
}

// 渲染单张 SKU 卡的 AI 补充预览（从 spSkuAI 缓存读取）
function renderSkuAIPreview(card, v) {
  const box = card.querySelector(".sku-ai-preview");
  if (!box) return;
  const ai = spSkuAI[v.sku_id];
  if (!ai) {
    box.className = "sku-ai-preview sku-ai-empty";
    box.textContent = "未补充 — 点「AI 补充此款」生成俄语标题 / 类目 / 建议售价";
    return;
  }
  const title = ai.title_ru || "";
  const cat = ai.category || "";
  const priceRub = ai.price_rub ? "₽" + Number(ai.price_rub).toFixed(0) : "";
  const desc = ai.description_ru
    ? (ai.description_ru.length > 120 ? ai.description_ru.slice(0, 120) + "…" : ai.description_ru)
    : "";
  const kws = Array.isArray(ai.keywords) ? ai.keywords.slice(0, 6) : [];
  const ready = ai.ready;

  box.className = "sku-ai-preview" + (ready ? " sku-ai-ready" : "");
  let html = "";
  if (title) {
    html += `<div class="sku-ai-field"><span class="k">俄语标题</span><span class="val">${escapeHtml(title)}</span><button class="ai-copy" type="button" data-copy="${escapeHtml(title)}">复制</button></div>`;
  }
  if (cat) html += `<div class="sku-ai-field"><span class="k">类目</span><span class="val">${escapeHtml(cat)}</span></div>`;
  if (priceRub) html += `<div class="sku-ai-field"><span class="k">建议售价</span><span class="val">${priceRub}</span></div>`;
  if (desc) html += `<div class="sku-ai-field col"><span class="k">描述预览</span><span class="val">${escapeHtml(desc)}</span></div>`;
  if (kws.length) {
    html += `<div class="sku-ai-kw">${kws.map((k) => `<span class="kw">${escapeHtml(k)}</span>`).join("")}</div>`;
  }
  html += `<div class="sku-ai-status ${ready ? "ok" : "pending"}">${ready ? "已就绪 · 可上架" : (ai.ai_status || "补充中…")}</div>`;
  box.innerHTML = html;
}

// ====== 1688 页面实时联动 ======

// 规格文本 → 叶子取值数组（去掉"颜色:"前缀）
function parseSpecTokens(spec) {
  if (!spec) return [];
  return String(spec)
    .split(/[\/｜|]/)
    .map((s) => s.replace(/^[^:：]*[:：]/, "").trim())
    .filter(Boolean);
}

// 存储变化回调：消费 detail.js 推来的 ozon_live_selection
function onStorageChanged(changes, area) {
  if (changes.ozon_live_selection) {
    const data = changes.ozon_live_selection.newValue;
    if (data) applyLiveSelection(data);
  }
}

// 应用页面实时选中：匹配最佳卡片 → 自动填真实进价 + 高亮
function applyLiveSelection(data) {
  renderLiveBanner(data);

  // 单 SKU 商品：只有一张卡时，只要有价格就直接填（不需要 full match）
  const isSingleSku = spProduct && spProduct.variants && spProduct.variants.length === 1;
  if (isSingleSku && data.price > 0) {
    const onlySku = spProduct.variants[0];
    fillCardFromLive(onlySku.sku_id, data);
    return;
  }

  // 多 SKU：需要精确匹配规格才填价（避免误填）
  if (!data.singleSelected || !(data.price > 0) || !data.specValues || !data.specValues.length) {
    return; // 多选/无价/无规格：只更新横幅，不自动填卡
  }

  // 在每张卡片里找与页面选中规格最匹配的。
  // 用「归一化后的精确集合匹配、顺序无关」：页面选中的规格值来自 1688 同一套 DOM，
  // 与卡片规格本应完全一致；精确匹配既能命中，又能避免 XXL 误命中 XL 这类子串陷阱。
  const norm = (s) => String(s || "").trim().toLowerCase();
  const pageTokens = (data.specValues || []).map(norm).filter(Boolean);
  let bestId = null, bestMatched = -1;
  if (spProduct && spProduct.variants && pageTokens.length) {
    for (const v of spProduct.variants) {
      const cardTokens = parseSpecTokens(v.spec_text || v.spec || "").map(norm).filter(Boolean);
      let matched = 0;
      for (const pt of pageTokens) {
        if (cardTokens.includes(pt)) matched++; // 精确集合命中
      }
      if (matched > bestMatched) { bestMatched = matched; bestId = v.sku_id; }
    }
  }
  // 要求页面每个规格 token 都精确命中卡片，才填价（避免误填到错误 SKU）
  if (bestId && bestMatched === pageTokens.length && bestMatched > 0) {
    fillCardFromLive(bestId, data);
  }
}

// 把页面真实进价写入对应卡片并打"页面同步"高亮
function fillCardFromLive(skuId, data) {
  const card = document.querySelector(`.sku-card[data-sku-id="${cssEscape(skuId)}"]`);
  if (!card) return;

  // 1) 进价（单件价格 = 总商品价 / 数量，或直接取价签单价）
  const priceInput = card.querySelector(".sku-price-input");
  if (priceInput && data.price > 0) {
    priceInput.value = Number(data.price).toFixed(2);
    priceInput.dispatchEvent(new Event("input", { bubbles: true }));
  }

  // 2) 运费
  const freightInput = card.querySelector(".sku-freight-input");
  if (freightInput && data.freight > 0) {
    freightInput.value = Number(data.freight).toFixed(2);
    freightInput.dispatchEvent(new Event("input", { bubbles: true }));
  }

  // 3) 数量
  const qtyInput = card.querySelector(".sku-qty-input");
  if (qtyInput && data.qty > 0) {
    qtyInput.value = String(data.qty);
    qtyInput.dispatchEvent(new Event("input", { bubbles: true }));
  }
  // 清除上一张同步高亮
  if (lastSyncedSkuId && lastSyncedSkuId !== skuId) {
    const prev = document.querySelector(`.sku-card[data-sku-id="${cssEscape(lastSyncedSkuId)}"]`);
    if (prev) {
      prev.classList.remove("sku-synced");
      const b = prev.querySelector(".sku-sync-badge");
      if (b) b.remove();
    }
  }
  card.classList.add("sku-synced");
  const head = card.querySelector(".sku-card-head");
  if (head && !card.querySelector(".sku-sync-badge")) {
    const badge = document.createElement("span");
    badge.className = "sku-sync-badge";
    badge.textContent = "页面同步";
    head.insertBefore(badge, head.querySelector(".sku-info"));
  }
  lastSyncedSkuId = skuId;
  card.scrollIntoView({ block: "nearest", behavior: "smooth" });
}

// 顶部"页面实时进价"横幅
function renderLiveBanner(data) {
  const sec = document.getElementById("liveSection");
  const el = document.getElementById("liveBanner");
  if (!sec || !el) return;
  sec.classList.remove("hidden");
  if (!data || (!data.hasSelection && !data.price)) {
    el.className = "live-banner idle";
    el.innerHTML = `<span class="lb-title">页面实时进价</span><span class="lb-text">在 1688 页面点选 SKU，真实进价会自动同步到对应卡片</span>`;
    return;
  }
  const spec = data.selectedSpec || (data.singleSelected ? "已选 1 款" : `已选 ${data.qty} 款`);
  el.className = "live-banner active";
  el.innerHTML = `
    <div class="lb-left">
      <span class="lb-title">页面实时进价</span>
      <span class="lb-spec">${escapeHtml(spec)}</span>
    </div>
    <div class="lb-right">
      <span class="lb-price">${data.price > 0 ? "¥" + Number(data.price).toFixed(2) : "—"}</span>
      ${data.freight ? `<span class="lb-freight">运费 ¥${Number(data.freight).toFixed(2)}</span>` : ""}
    </div>`;
}

// 反向点选：在 1688 页面选中对应的 SKU 规格
async function sendFocusSku(spec) {
  let tid = currentTabId;
  if (tid == null) {
    try { const [tab] = await chrome.tabs.query({ active: true, currentWindow: true }); tid = tab ? tab.id : null; } catch (e) {}
  }
  if (tid == null) return;
  chrome.tabs.sendMessage(tid, { type: "FOCUS_SKU", spec }).catch(() => {});
}

// 安全的 CSS 选择器转义（避免 sku_id 含特殊字符）
function cssEscape(s) {
  if (window.CSS && CSS.escape) return CSS.escape(s);
  return String(s).replace(/["\\]/g, "\\$&");
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function updateSkuSelectCount() {
  const el = document.getElementById("spSkuSelectCount");
  if (el && spProduct?.variants) el.textContent = `${spSelectedSkus.size}/${spProduct.variants.length}`;
}

// ====== 构造后端兼容的导入 payload ======
// 后端 import-from-extension 契约：
//   { products: [ { title, source_url, price_cny, weight_g, package_size, barcode, brand, category, description_cn, images, specs, variants } ] }
function buildProductPayload(v) {
  const inputRefs = spSkuInputs[v.sku_id] || {};
  const price = (inputRefs.priceEl && parseFloat(inputRefs.priceEl.value)) || v.price || 0;
  const manualWeight = parseFloat(document.getElementById("spManualWeight").value) || 0;
  const manualSize = document.getElementById("spManualSize").value || "";
  const manualBarcode = document.getElementById("spManualBarcode").value || "";
  const specText = v.spec_text || v.spec || v.sku_id || "";
  return {
    title: spProduct.title || "",
    source_url: spProduct.source_url || spProduct.url || "",
    price_cny: price,
    weight_g: manualWeight || spProduct.weight_g || 0,
    package_size: manualSize || spProduct.package_size || "",
    barcode: manualBarcode || "",
    brand: spProduct.brand || "",
    category: spProduct.category || "",
    description_cn: spProduct.description_cn || spProduct.description || "",
    supplier: spProduct.supplier || "",
    vat: spProduct.vat || "0",
    images: [...spSelectedImages].map(i => spProduct.images[i]).filter(Boolean),
    specs: { "规格": specText },
    variants: [{
      sku_id: String(v.sku_id),
      spec: specText,
      price: price,
      stock: v.stock || 0,
      image: v.image || "",
    }],
  };
}

// ====== 导入 + 可选 AI 补全（核心管线）======
// 1) 导入原始数据到商品库（draft 状态）
// 2) 若 doAI，触发 /api/products/{id}/ai-complete，让 AI 翻译/类目/标题进商品库
// 3) 读回商品真实字段（title_ru / category / price_rub / ai_status），缓存到 spSkuAI 供卡片预览
async function importAndComplete(v, { doAI = true } = {}) {
  const payload = buildProductPayload(v);
  const resp = await chrome.runtime.sendMessage({ type: "IMPORT_PRODUCT", payload: { products: [payload], trigger_ai: false } });
  if (!resp || !resp.success) {
    throw new Error((resp && resp.error) || "导入失败（无响应，确认后端 localhost:8000 已启动）");
  }
  const productId = resp.data && resp.data.product_ids && resp.data.product_ids[0];
  let aiData = null;
  if (doAI && productId) {
    try {
      const cfg = await new Promise(r => chrome.storage.local.get(["apiBase"], r));
      const apiBase = cfg.apiBase || "http://localhost:8000";
      await fetch(`${apiBase}/api/products/${productId}/ai-complete`, { method: "POST" });
      // 读回 AI 补全结果
      const pResp = await fetch(`${apiBase}/api/products/${productId}`, { method: "GET" });
      if (pResp.ok) {
        const p = await pResp.json();
        aiData = {
          title_ru: p.title_ru || "",
          description_ru: p.description_ru || "",
          category: p.category || "",
          price_rub: p.price_rub || 0,
          keywords: p.keywords || p.tags || [],
          attributes: p.attributes || {},
          ai_status: p.ai_status || "",
          ready: p.status === "ready" || p.status === "optimized" || p.status === "listed",
        };
        spSkuAI[v.sku_id] = aiData;
      }
    } catch (e) {
      showImportResult(`导入成功，但 AI 补全未触发: ${e.message}`, "fail");
    }
  }
  return { productId, ai: aiData };
}

// ====== 一键导入（全部选中 SKU，导入 + 批量 AI 补全）======
async function handleImportAll() {
  if (!spProduct) return;
  const btn = document.getElementById("importAllBtn");
  btn.disabled = true;
  const list = document.getElementById("importResultSection");
  list.classList.remove("hidden");
  document.getElementById("importResultList").innerHTML = "";

  try {
    const payloads = [];
    for (const v of spProduct.variants) {
      if (!spSelectedSkus.has(v.sku_id)) continue;
      payloads.push(buildProductPayload(v));
    }
    if (payloads.length === 0) {
      document.getElementById("importResultList").innerHTML = "<p>未选择任何 SKU</p>";
      return;
    }

    const resp = await chrome.runtime.sendMessage({ type: "IMPORT_PRODUCT", payload: { products: payloads, trigger_ai: false } });
    if (!resp || !resp.success) {
      document.getElementById("importResultList").innerHTML = `<p class="import-fail">导入失败: ${(resp && resp.error) || "无响应"}</p>`;
      return;
    }

    const ids = (resp.data && resp.data.product_ids) || [];
    showImportResult(`已导入 ${payloads.length} 个 SKU`, "ok");

    // 批量触发 AI 补全（让 AI 内容进商品库）
    const cfg = await new Promise(r => chrome.storage.local.get(["apiBase"], r));
    const apiBase = cfg.apiBase || "http://localhost:8000";
    for (const id of ids) {
      try {
        await fetch(`${apiBase}/api/products/${id}/ai-complete`, { method: "POST" });
      } catch (e) { /* 单个失败不影响其他 */ }
    }
    if (ids.length) showImportResult(`已触发 ${ids.length} 个商品的 AI 补全`, "ok");
  } catch (err) {
    document.getElementById("importResultList").innerHTML = `<p class="import-fail">导入异常: ${err.message}</p>`;
  } finally {
    btn.disabled = false;
  }
}

// ====== 单 SKU 导入商品库（导入 + AI 补全，一步到位）======
async function handleImportOne(skuId) {
  if (!spProduct) return;
  const v = spProduct.variants.find(v => v.sku_id === skuId);
  if (!v) { alert("未找到 SKU 数据"); return; }

  const btn = document.querySelector(`.sku-import-btn[data-sku-id="${skuId}"]`);
  if (btn) { btn.disabled = true; btn.textContent = "导入中…"; }

  try {
    const res = await importAndComplete(v, { doAI: true });
    if (btn) { btn.textContent = "已导入"; btn.style.borderColor = "#10b981"; btn.style.color = "#10b981"; }
    // 在卡片内渲染 AI 补充结果
    const card = btn && btn.closest(".sku-card");
    if (card) renderSkuAIPreview(card, v);
    const aiTip = res.ai ? " 并已生成 AI 俄语标题/类目" : "";
    showImportResult(`成功导入: ${v.spec_text || v.spec || skuId}${aiTip}`, "ok");
  } catch (e) {
    if (btn) { btn.disabled = false; btn.textContent = "导入商品库"; }
    showImportResult(`导入失败: ${e.message}`, "fail");
  }
}

// ====== AI 补充单个 SKU（走「导入 + AI 补全」标准管线，AI 内容直接进入商品库）======
async function handleAISupplement(skuId) {
  if (!spProduct) { alert("请先采集商品数据"); return; }
  const v = spProduct.variants.find(v => v.sku_id === skuId);
  if (!v) return;

  const btn = document.querySelector(`.sku-ai-btn[data-sku-id="${skuId}"]`);
  if (btn) { btn.disabled = true; btn.textContent = "AI 处理中…"; }

  try {
    const res = await importAndComplete(v, { doAI: true });
    if (btn) { btn.textContent = "已补充"; btn.style.background = "#10b981"; btn.style.borderColor = "#10b981"; btn.style.color = "#fff"; }
    // 在卡片内渲染 AI 补充结果
    const card = btn && btn.closest(".sku-card");
    if (card) renderSkuAIPreview(card, v);
    const aiTip = res.ai ? " AI 俄语标题/类目已生成" : "";
    showImportResult(`AI 补充完成: ${v.spec_text || v.spec || skuId}${aiTip}`, "ok");
  } catch (e) {
    if (btn) { btn.disabled = false; btn.textContent = "AI 补充此款"; }
    showImportResult(`AI 补充失败: ${e.message}\n提示：请确认后端 http://localhost:8000 已启动`, "fail");
  }
}

// ====== 显示导入/AI 操作结果（轻量 toast）======
function showImportResult(msg, type) {
  const list = document.getElementById("importResultList");
  if (!list) return;
  const section = document.getElementById("importResultSection");
  if (section) section.classList.remove("hidden");
  const div = document.createElement("p");
  div.className = type === "ok" ? "import-ok" : "import-fail";
  div.textContent = `[${new Date().toLocaleTimeString()}] ${msg}`;
  list.prepend(div);
  // 只保留最近 5 条
  while (list.children.length > 5) list.removeChild(list.lastChild);
}
async function handleDumpRaw() {
  const area = document.getElementById("spDumpArea");
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab) { area.value = "错误：无法获取当前标签页"; return; }
    if (!tab.url.includes("1688.com")) {
      area.value = "错误：当前不是 1688 页面（" + tab.url.slice(0, 60) + "…）\n请在 1688 商品详情页使用此功能";
      return;
    }
    // 发消息前先检查 tab 是否可访问
    let raw;
    try {
      raw = await chrome.tabs.sendMessage(tab.id, { type: "DUMP_RAW" });
    } catch (sendErr) {
      // 通信失败 → content script 可能未注入
      area.value = "通信失败：无法连接到页面的采集脚本\n\n可能原因：\n1. 页面还没完全加载 — 请等几秒再试\n2. 扩展刚更新 — 请点「重新加载」后刷新 1688 页面\n3. 非 1688 详情页 — 请确认 URL 含 detail.1688.com/offer/\n\n技术错误：" + sendErr.message;
      return;
    }
    area.value = JSON.stringify(raw, null, 2);
    // 也复制到剪贴板
    try {
      await navigator.clipboard.writeText(area.value);
      alert("原始数据已复制到剪贴板，可贴给开发者分析");
    } catch (e) {
      alert("数据已显示在下方文本框，请手动复制");
    }
  } catch (err) {
    area.value = "导出异常: " + err.message;
  }
}

// ====== 页面状态检测 ======
async function updatePageStatus() {
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    const el = document.getElementById("pageStatus");
    if (!tab) { el.textContent = "无活动页"; return; }
    currentTabId = tab.id;
    if (tab.url.includes("detail.1688.com")) {
      el.textContent = "1688 详情页";
      el.style.color = "var(--success)";
    } else if (tab.url.includes("1688.com")) {
      el.textContent = "1688 页面";
      el.style.color = "var(--warning)";
    } else {
      el.textContent = "非 1688";
      el.style.color = "var(--text-tertiary)";
    }
  } catch (e) {
    document.getElementById("pageStatus").textContent = "检测中…";
  }
}
