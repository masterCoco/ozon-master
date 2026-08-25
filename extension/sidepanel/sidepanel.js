// sidepanel.js — Ozon 采集助手侧边栏
// 核心能力：从 chrome.storage 读取 content script 采集的数据，实时显示进货成本
// 点页面不会关闭（Side Panel 固有优势）
// 版本: v2.0 — 完整SKU卡片(四列输入+计算+AI预览) + 页面实时联动 + 反向点选

const EXT_VERSION = "v2.1.8"; // 顶栏显示，确认是否加载新版

// ====== 状态 ======
let spProduct = null;
let spSelectedImages = new Set();
let spSelectedSkus = new Set();
let spSkuAI = {}; // skuId -> 最近一次 AI 补全结果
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
    const r = await chrome.storage.local.get(["ozon_last_extract", "ozon_live_selection"]);
    if (r.ozon_last_extract) {
      spProduct = r.ozon_last_extract;
      onProductExtracted(spProduct);
    }
    // sidepanel 重开时，若 1688 页面已推来过实时选中数据，立即回填
    if (r.ozon_live_selection) {
      applyLiveSelection(r.ozon_live_selection);
    }
  } catch (e) {
    console.warn("[SP] storage read failed:", e);
  }
}

// 将数据写入 storage（供 side panel 读取）
async function saveToStorage(product) {
  if (product) await chrome.storage.local.set({ ozon_last_extract: product });
}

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
  lastSyncedSkuId = null;

  // 重置 UI
  const ids = ["productSection", "imageSection", "skuSection", "liveSection"];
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
    p.variants.forEach(v => spSelectedSkus.add(v.sku_id));
    renderSkuList();
  }

  // 页面状态更新
  updatePageStatus();
  // 采集质量横幅（校验兜底可视化）
  renderQualityBanner(p);
}

// 根据 product._validation 渲染采集质量横幅
function renderQualityBanner(product) {
  const sec = document.getElementById("skuSection");
  const list = document.getElementById("spSkuList");
  let banner = document.getElementById("qualityBanner");
  if (!banner) {
    banner = document.createElement("div");
    banner.id = "qualityBanner";
    banner.className = "quality-banner hidden";
    if (sec && list) sec.insertBefore(banner, list);
  }
  const val = product && product._validation;
  if (!val) { banner.classList.add("hidden"); return; }
  banner.classList.remove("hidden");
  const skuN = (product.variants || []).length;
  if (val.level === "error") {
    banner.className = "quality-banner qb-error";
    banner.innerHTML = `✗ 采集失败：${(val.errors || []).join("；") || "数据缺失"}`;
  } else if (val.level === "warn") {
    banner.className = "quality-banner qb-warn";
    const wc = (val.warnings || []).length;
    banner.innerHTML = `⚠ 采集基本完成，但有 ${wc} 处待确认（已标红，请核对后手动修正）<span class="qb-detail">${(val.warnings || []).slice(0, 3).join("；")}${(wc > 3) ? "…" : ""}</span>`;
  } else {
    banner.className = "quality-banner qb-ok";
    banner.innerHTML = `✓ 采集正常：${skuN} 个 SKU 均含进价与克重`;
  }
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
    // 从校验结果取可疑字段（price/weight/stock），渲染时标红 + 不盲填
    const sus = new Set(v._suspicious || []);
    const priceVal = (v.price != null && !isNaN(v.price)) ? v.price : "";
    const priceDisplay = (!sus.has("price") && priceVal) ? parseFloat(priceVal).toFixed(2) : "";
    const weightVal = (v.weight != null && !isNaN(v.weight)) ? v.weight : "";
    // 从状态恢复之前填的值（如果有）；否则用商品级运费作为默认值
    // 注意：旧缓存可能是 ""，视为未填写，仍需fallback到默认值
    const prev = spSkuInputs[v.sku_id] || {};
    const defaultFreight = (spProduct && spProduct.freight > 0) ? spProduct.freight : 0;
    const prevFreight = (prev.freightVal != null && prev.freightVal !== "") ? prev.freightVal : null;
    const freightVal = prevFreight != null ? prevFreight : (defaultFreight > 0 ? defaultFreight : "");
    const prevQty = (prev.qtyVal != null && prev.qtyVal !== "") ? prev.qtyVal : null;
    const qtyVal = prevQty != null ? prevQty : 1;
    const otherVal = (prev.otherVal != null && prev.otherVal !== "") ? prev.otherVal : 0;

    // 一张卡片 = 一套东西：图 + 规格 + 成本 + AI 结果 + 操作
    console.log(`[OzonExt SP] 渲染 SKU #${idx}: sku_id=${v.sku_id}, spec=${v.spec_text || v.spec}, price=${priceVal}, weight=${weightVal}`);

    card.innerHTML = `
      <div class="sku-card-head">
        <div class="sku-check">${selected ? "\u2713" : ""}</div>
        ${thumb ? `<img class="sku-thumb" src="${thumb}" alt="" loading="lazy">` : '<div class="sku-thumb"></div>'}
        <div class="sku-info">
          <div class="sku-spec">${v.spec_text || v.spec || v.sku_id || `SKU #${idx + 1}`}</div>
          ${priceDisplay ? `<div class="sku-price-tag">采集价<span class="price-val">${priceDisplay}</span>元</div>` : '<div class="sku-price-tag sku-no-price">未采集到价格 — 手填进价</div>'}
        </div>
      </div>
      <div class="sku-card-body" style="background:#fee2e2;border-top:3px solid #dc2622;">
        <div class="sku-section-title">SKU 基础信息</div>
        <div class="sku-fields">
          <div class="sku-field">
            <label>重量(g)</label>
            <input type="number" class="sku-weight-input${sus.has('weight') ? ' suspicious' : ''}" value="${sus.has('weight') ? '' : weightVal}" placeholder="克重" step="0.1" title="从 1688 SKU 表格采集的重量">
          </div>
          <div class="sku-field">
            <label>库存(件)</label>
            <input type="number" class="sku-stock-input${sus.has('stock') ? ' suspicious' : ''}" value="${v.stock || 0}" placeholder="库存" step="1" readonly title="从 1688 采集的库存">
          </div>
          <div class="sku-field">
            <label>进价(元)</label>
            <input type="number" class="sku-price-input${sus.has('price') ? ' suspicious' : ''}" value="${sus.has('price') ? '' : priceVal}" placeholder="0.00" step="0.01" title="1688 进货价">
          </div>
        </div>

        <div class="sku-section-title">进货成本</div>
        <div class="sku-fields">
          <div class="sku-field">
            <label>运费(元)</label>
            <input type="number" class="sku-freight-input" value="${freightVal}" placeholder="国内运费" step="0.01">
          </div>
          <div class="sku-field">
            <label>数量(件)</label>
            <input type="number" class="sku-qty-input" value="${qtyVal}" min="1" step="1">
          </div>
          <div class="sku-field">
            <label>其他(元)</label>
            <input type="number" class="sku-other-input" value="${otherVal}" placeholder="0" step="0.01">
          </div>
        </div>
        <div class="result-card sku-result-card">
          <div class="result-row"><span>进货总价</span><span class="sku-total">- 元</span></div>
          <div class="result-row"><span>单件运费</span><span class="sku-unit-freight">- 元/件</span></div>
          <div class="result-row best"><span>单件成本<small>（进价+运费摊分）</small></span><span class="sku-unit">- 元/件</span></div>
        </div>

        ${sus.size ? `<div class="sku-warn">⚠ 待确认：${[...sus].map(f => ({ price: "进价", weight: "克重", stock: "库存" }[f])).filter(Boolean).join("、")}</div>` : ""}
        <div class="sku-actions">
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
    const weightInput = card.querySelector(".sku-weight-input");
    const stockInput = card.querySelector(".sku-stock-input");

    // 阻止事件冒泡到卡片
    [priceInput, freightInput, qtyInput, otherInput, weightInput, stockInput].forEach(el => {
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
      const inp = spSkuInputs[v.sku_id];
      if (inp) {
        inp.freightVal = freight;
        inp.qtyVal = qty;
        inp.otherVal = other;
      }
      v.price = price;
      const total = price * qty + freight + other;
      const unit = qty > 0 ? total / qty : 0;
      const unitFreight = qty > 0 ? freight / qty : 0;
      card.querySelector(".sku-total").textContent = total > 0 ? total.toFixed(2) + " 元" : "- 元";
      card.querySelector(".sku-unit-freight").textContent = unitFreight > 0 ? unitFreight.toFixed(2) + " 元/件" : "- 元/件";
      card.querySelector(".sku-unit").textContent = unit > 0 ? unit.toFixed(2) + " 元/件" : "- 元/件";
    };
    spSkuInputs[v.sku_id].recalc = recalc;

    priceInput.addEventListener("input", recalc);
    freightInput.addEventListener("input", recalc);
    qtyInput.addEventListener("input", recalc);
    otherInput.addEventListener("input", recalc);

    // 导入商品库按钮（单 SKU 导入，不再触发 AI 补充）
    const importBtn = card.querySelector(".sku-import-btn");
    if (importBtn) {
      importBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        handleImportOne(v.sku_id);
      });
    }

    // 卡片头部点击：在 1688 页面高亮对应 SKU（展开视图尺码行）
    const head = card.querySelector(".sku-card-head");
    if (head) {
      head.addEventListener("click", (e) => {
        if (e.target.closest(".sku-check, input, button")) return;
        sendFocusSku(v.spec_text || v.spec || v.sku_id);
      });
    }

    list.appendChild(card);
    recalc();
  });
  updateSkuSelectCount();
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
  if (!(data.price > 0) || !data.specValues || !data.specValues.length) {
    return; // 无价/无规格：只更新横幅，不自动填卡
  }

  // 在每张卡片里找与页面选中规格最匹配的。
  // 1688 页面规格通常包含颜色+尺码，卡片 spec 可能只含尺码；因此用「卡片 tokens 全部命中页面 tokens」的 subset 匹配，
  // 而不是要求页面 tokens 全部命中卡片。这样既能跨颜色匹配，又能避免 XXL 误命中 XL 这类子串陷阱。
  const norm = (s) => String(s || "").trim().toLowerCase().replace(/[\s/|｜]+/g, "");
  const pageTokens = (data.specValues || []).map(norm).filter(Boolean);
  if (!pageTokens.length) return;

  let bestId = null, bestScore = -1;
  if (spProduct && spProduct.variants) {
    for (const v of spProduct.variants) {
      const cardTokens = parseSpecTokens(v.spec_text || v.spec || "").map(norm).filter(Boolean);
      if (!cardTokens.length) continue;
      let matched = 0;
      for (const ct of cardTokens) {
        // 每个卡片 token 找一个页面 token 能包含它或相等
        if (pageTokens.some((pt) => pt === ct || pt.includes(ct) || ct.includes(pt))) matched++;
      }
      const score = matched; // 命中卡片 token 的数量
      if (score > bestScore) { bestScore = score; bestId = v.sku_id; }
    }
  }
  // 只有卡片的每个规格 token 都能在页面选中里找到对应，才填价（避免误填）
  if (bestId && bestScore > 0) {
    const bestVar = spProduct.variants.find((v) => v.sku_id === bestId);
    const bestCardTokens = bestVar
      ? parseSpecTokens(bestVar.spec_text || bestVar.spec || "").map(norm).filter(Boolean)
      : [];
    if (bestCardTokens.length > 0 && bestScore === bestCardTokens.length) {
      fillCardFromLive(bestId, data);
    }
  }
}

// 把页面真实进价写入对应卡片并打"页面同步"高亮
function fillCardFromLive(skuId, data) {
  const card = document.querySelector(`.sku-card[data-sku-id="${cssEscape(skuId)}"]`);
  if (!card) return;

  const inp = spSkuInputs[skuId];
  const recalc = inp && inp.recalc;

  // 1) 进价（单件价格 = 总商品价 / 数量，或直接取价签单价）
  const priceInput = card.querySelector(".sku-price-input");
  if (priceInput) {
    if (data.price > 0 && !data.suspiciousPrice) {
      priceInput.value = Number(data.price).toFixed(2);
      priceInput.classList.remove("suspicious");
      priceInput.dispatchEvent(new Event("input", { bubbles: true }));
    } else if (data.suspiciousPrice) {
      priceInput.classList.add("suspicious");
      priceInput.title = "页面进价异常，请手动确认";
    }
  }

  // 2) 运费
  const freightInput = card.querySelector(".sku-freight-input");
  if (freightInput) {
    if (data.freight > 0 && !data.suspiciousFreight) {
      freightInput.value = Number(data.freight).toFixed(2);
      freightInput.classList.remove("suspicious");
      freightInput.dispatchEvent(new Event("input", { bubbles: true }));
    } else if (data.suspiciousFreight) {
      freightInput.classList.add("suspicious");
      freightInput.title = "页面运费异常，请手动确认";
    }
  }

  // 3) 数量
  const qtyInput = card.querySelector(".sku-qty-input");
  if (qtyInput && data.qty > 0) {
    qtyInput.value = String(data.qty);
    qtyInput.dispatchEvent(new Event("input", { bubbles: true }));
  }

  // 兜底：如果 input 事件没触发 recalc（例如事件被吞），直接调用保存的 recalc
  if (typeof recalc === "function") {
    try { recalc(); } catch (e) { console.warn("[SP] recalc error:", e); }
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
  const weight = (inputRefs.weightEl && parseFloat(inputRefs.weightEl.value)) || v.weight || spProduct.weight_g || 0;
  const specText = v.spec_text || v.spec || v.sku_id || "";
  return {
    title: spProduct.title || "",
    source_url: spProduct.source_url || spProduct.url || "",
    price_cny: price,
    weight_g: weight,
    package_size: spProduct.package_size || "",
    barcode: spProduct.barcode || "",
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
    throw new Error((resp && resp.error) || "导入失败（无响应，确认后端 localhost:8001 已启动）");
  }
  const productId = resp.data && resp.data.product_ids && resp.data.product_ids[0];
  let aiData = null;
  if (doAI && productId) {
    try {
      const cfg = await new Promise(r => chrome.storage.local.get(["apiBase"], r));
      const apiBase = cfg.apiBase || "http://localhost:8001";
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

    const result = resp.data || {};
    const ids = result.product_ids || [];
    const total = Number(result.total || payloads.length);
    const successCount = Number(result.success_count ?? ids.length);
    const failedCount = Math.max(0, total - successCount);
    showImportResult(
      `批量导入完成：成功 ${successCount}，失败 ${failedCount}，待 AI ${ids.length}`,
      failedCount ? "fail" : "ok",
      { productIds: ids, batchTotal: total }
    );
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
    const res = await importAndComplete(v, { doAI: false });
    if (btn) { btn.textContent = "已导入"; btn.style.borderColor = "#10b981"; btn.style.color = "#10b981"; }
    showImportResult(`成功导入: ${v.spec_text || v.spec || skuId}（待 AI）`, "ok", {
      productId: res.productId,
    });
  } catch (e) {
    if (btn) { btn.disabled = false; btn.textContent = "导入商品库"; }
    showImportResult(`导入失败: ${e.message}`, "fail");
  }
}

// ====== 显示导入/AI 操作结果（轻量 toast）======
function appUrl(path) {
  return `http://localhost:5173/#${path}`;
}

function openAppPath(path) {
  try {
    const result = chrome.tabs.create({ url: appUrl(path) });
    if (result && typeof result.catch === "function") result.catch(() => {});
  } catch (_) { /* ignore navigation failures */ }
}

function renderWorkflowLinks({ productId = null, productIds = [] } = {}) {
  const wrap = document.createElement("div");
  wrap.className = "workflow-links";

  const firstId = productId || productIds[0];
  if (firstId) {
    const aiLink = document.createElement("a");
    aiLink.href = appUrl(`/ai-workbench?pid=${encodeURIComponent(firstId)}`);
    aiLink.textContent = "继续 AI 工作台";
    aiLink.addEventListener("click", (e) => {
      e.preventDefault();
      openAppPath(`/ai-workbench?pid=${encodeURIComponent(firstId)}`);
    });
    wrap.appendChild(aiLink);

    const productsLink = document.createElement("a");
    productsLink.href = appUrl(`/products?highlight=${encodeURIComponent(firstId)}`);
    productsLink.textContent = "打开商品库定位商品";
    productsLink.addEventListener("click", (e) => {
      e.preventDefault();
      openAppPath(`/products?highlight=${encodeURIComponent(firstId)}`);
    });
    wrap.appendChild(productsLink);
  }

  if (productIds.length > 0) {
    const batchLink = document.createElement("a");
    batchLink.href = appUrl("/products");
    batchLink.textContent = "批量 AI 补全";
    batchLink.addEventListener("click", (e) => {
      e.preventDefault();
      triggerBatchAi(productIds, wrap.parentElement);
    });
    wrap.appendChild(batchLink);
  }

  const later = document.createElement("span");
  later.className = "workflow-later";
  later.textContent = "稍后处理";
  wrap.appendChild(later);
  return wrap;
}

function showImportResult(msg, type, options = {}) {
  const list = document.getElementById("importResultList");
  if (!list) return;
  const section = document.getElementById("importResultSection");
  if (section) section.classList.remove("hidden");
  const div = document.createElement("div");
  div.className = type === "ok" ? "import-ok" : "import-fail";
  const message = document.createElement("p");
  message.textContent = `[${new Date().toLocaleTimeString()}] ${msg}`;
  div.appendChild(message);
  if (options.productId || (options.productIds && options.productIds.length)) {
    div.appendChild(renderWorkflowLinks(options));
  }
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
