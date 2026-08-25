// popup.js — 采集预览 + 一键导入逻辑

// =====================================================================
// 运费计算引擎（与 content/extractors.js 保持一致）
// popup 滑块需实时本地计算，故在此内联一份纯函数版（无 window 依赖）。
// 解决核心诉求：1688 运费随下单数量/重量变化，卡到运费最低的批量算到手成本。
// =====================================================================
function calcFreight(opts) {
  const tpl = opts.tpl;
  if (!tpl) return { freight: 0, free: false, unitFreight: 0, reason: "未设置运费模板" };
  const totalWeightKg = opts.totalWeightKg || 0;
  const qty = opts.qty || 1;
  const amount = opts.amount || 0;
  let freight = 0, free = false, reason = "";
  if (tpl.freePostageAmount > 0 && amount >= tpl.freePostageAmount) {
    freight = 0; free = true; reason = `满¥${tpl.freePostageAmount}包邮`;
  } else if (tpl.mode === "free") {
    freight = 0; free = true; reason = "卖家包邮";
  } else if (tpl.mode === "weight") {
    const firstKg = tpl.firstWeightKg > 0 ? tpl.firstWeightKg : 1;
    const add = tpl.addFeePerKg > 0 ? tpl.addFeePerKg : 0;
    if (totalWeightKg <= firstKg) {
      freight = tpl.firstFee; reason = `首重≤${firstKg}kg`;
    } else {
      const extraKg = totalWeightKg - firstKg;
      const addUnits = Math.ceil(extraKg);
      freight = tpl.firstFee + addUnits * add; reason = `首重${firstKg}kg+续${addUnits}kg`;
    }
  } else if (tpl.mode === "piece") {
    const first = tpl.firstPiece > 0 ? tpl.firstPiece : 1;
    const add = tpl.addPieceFee > 0 ? tpl.addPieceFee : 0;
    if (qty <= first) {
      freight = tpl.firstPieceFee; reason = `首${first}件`;
    } else {
      freight = tpl.firstPieceFee + (qty - first) * add; reason = `首${first}件+续${qty - first}件`;
    }
  }
  return {
    freight: Math.round(freight * 100) / 100,
    free,
    unitFreight: qty > 0 ? Math.round((freight / qty) * 100) / 100 : 0,
    reason,
  };
}

function findBestBatch(opts) {
  const unitPrice = opts.unitPrice || 0;
  const weightKgPerUnit = opts.weightKgPerUnit || 0;
  const tpl = opts.tpl;
  const maxQty = opts.maxQty || 50;
  if (!tpl) return null;
  let best = null;
  const rows = [];
  for (let q = 1; q <= maxQty; q++) {
    const w = weightKgPerUnit * q;
    const f = calcFreight({ totalWeightKg: w, qty: q, amount: unitPrice * q, tpl });
    const total = unitPrice * q + f.freight;
    const perUnit = q > 0 ? Math.round((total / q) * 100) / 100 : 0;
    rows.push({ qty: q, freight: f.freight, perUnit, total });
    if (!best || perUnit < best.perUnit) best = { qty: q, perUnit, freight: f.freight, total };
  }
  return { best, rows };
}

let currentProduct = null;
let currentCompleteness = null;
let batchSelected = [];
let selectedImages = new Set();
let selectedSkus = new Set();
// 每个 SKU 行对应的输入框引用（sku_id -> {price, weight, size, barcode}），导入时读取用户填写的值
const skuInputs = {};

document.addEventListener("DOMContentLoaded", async () => {
  await init();
});

async function init() {
  // 先获取当前 tab
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab || !tab.url) {
    showView("unsupported");
    return;
  }

  const url = tab.url;

  // 判断页面类型
  if (/detail\.1688\.com\/offer/i.test(url)) {
    document.getElementById("pageStatus").textContent = "1688 详情页";
    showView("detail");
    await extractFromDetailPage(tab.id);
  } else if (/s\.1688\.com|www\.1688\.com\/market/i.test(url)) {
    document.getElementById("pageStatus").textContent = "1688 搜索页";
    showView("search");
    await initSearchPage(tab.id);
  } else {
    document.getElementById("pageStatus").textContent = "不支持";
    showView("unsupported");
  }

  bindEvents();
  await loadSettings();
}

function showView(name) {
  ["unsupportedView", "detailView", "searchView"].forEach((id) => {
    document.getElementById(id).classList.add("hidden");
  });
  const map = { unsupported: "unsupportedView", detail: "detailView", search: "searchView" };
  document.getElementById(map[name]).classList.remove("hidden");
}

async function extractFromDetailPage(tabId) {
  document.getElementById("productSummary").textContent = "采集中…";
  try {
    const resp = await chrome.tabs.sendMessage(tabId, { type: "EXTRACT_PRODUCT" });
    if (resp && resp.success) {
      currentProduct = resp.product;
      currentCompleteness = resp.completeness;
      renderDetailProduct(resp.product, resp.completeness);
      document.getElementById("importBtn").disabled = false;
    } else {
      document.getElementById("productSummary").textContent = "采集失败：" + (resp?.error || "未知");
    }
  } catch (err) {
    // content script 可能未注入（页面刷新后），尝试注入再重试
    try {
      await chrome.scripting.executeScript({
        target: { tabId },
        files: ["content/extractors.js", "content/detail.js"],
      });
      const resp = await chrome.tabs.sendMessage(tabId, { type: "EXTRACT_PRODUCT" });
      if (resp && resp.success) {
        currentProduct = resp.product;
        currentCompleteness = resp.completeness;
        renderDetailProduct(resp.product, resp.completeness);
        document.getElementById("importBtn").disabled = false;
      }
    } catch (e) {
      document.getElementById("productSummary").textContent = "采集失败：" + String(e);
    }
  }
}

function renderDetailProduct(product, completeness) {
  const summary = `
    <strong>${product.title || "（无标题）"}</strong><br>
    价格：¥${product.price_cny || "—"} ${product.price_ladder && product.price_ladder.length ? "（阶梯）" : ""}<br>
    重量：${product.weight_g ? product.weight_g + "g" : "—"} · 图片：${product.images?.length || 0} 张 · SKU：${product.variants?.length || 0} 个<br>
    供应商：${product.supplier || "—"}
  `;
  document.getElementById("productSummary").innerHTML = summary;

  // PM 重梳理：字段展示改中性——已采集 vs 可稍后补充，不用红色焦虑
  const grid = document.getElementById("fieldGrid");
  const okCount = completeness.checks.filter(c => c.status === "ok").length;
  const totalShown = completeness.checks.length;
  grid.innerHTML = completeness.checks
    .map((c) => {
      // 缺失项不显示红色，改灰色 + "可稍后补充"
      const cls = c.status === "miss" ? "pending" : c.status;
      const label = c.status === "miss" ? `${c.label}（可稍后补充）` : c.label;
      return `<div class="field-chip ${cls}" title="${c.hint || c.label}">${label}</div>`;
    })
    .join("");

  // 标题改中性计数，不用百分比
  const scoreBadge = document.getElementById("scoreBadge");
  scoreBadge.textContent = `已采 ${okCount}/${totalShown}`;
  scoreBadge.classList.remove("high", "mid", "low");
  scoreBadge.classList.add("neutral");

  // 有 SKU 时始终显示全局补充区（重量/尺寸/条码对所有 SKU 生效）
  const hasVariants = (product.variants && product.variants.length > 0);
  if (hasVariants) {
    document.getElementById("manualFillSection").classList.remove("hidden");
    // 如果原数据有值，预填到输入框
    if (product.weight_g > 0) document.getElementById("manualWeight").value = product.weight_g;
    if (product.barcode) document.getElementById("manualBarcode").value = product.barcode;
    if (product.package_size) document.getElementById("manualSize").value = product.package_size;
  } else {
    document.getElementById("manualFillSection").classList.add("hidden");
  }

  // PM 重梳理：采集按钮永远可点，文字固定，不带"不可上架"暗示
  const importBtn = document.getElementById("importBtn");
  importBtn.textContent = "采集到商品库";
  importBtn.disabled = false;

  // EAC 警告（保留——这是合规提醒不是采集门槛）
  if (completeness.needsEAC) {
    const eacWarn = document.createElement("div");
    eacWarn.className = "eac-warn";
    eacWarn.innerHTML = "该品类可能需要 EAC 认证证书（上架时需要，不影响采集）";
    document.getElementById("fieldGrid").appendChild(eacWarn);
  }

  // AI 补全区显示
  document.getElementById("aiSection").classList.remove("hidden");

  // 渲染可勾选图片网格（默认全选）
  renderImageSelect(product.images || []);

  // 运费模拟器：运费随数量变化，卡最优批量算单件到手成本（方案A+B）
  renderFreightSimulator(product);

  // 渲染 SKU 规格列表（每个 SKU 带属性 + 各自图片，默认全选）
  const skuSection = document.getElementById("skuSection");
  if (product.variants && product.variants.length) {
    skuSection.classList.remove("hidden");
    renderSkuList(product.variants);
  } else {
    skuSection.classList.add("hidden");
  }
}

// 运费模拟器：渲染运费模板卡 + 绑定实时重算（方案 A+B）
function renderFreightSimulator(product) {
  let section = document.getElementById("freightSection");
  if (!section) return;
  section.classList.remove("hidden");
  // 克隆替换以清除上一轮绑定的监听器，避免每次重采集重复叠加
  const fresh = section.cloneNode(true);
  section.parentNode.replaceChild(fresh, section);

  // 商品级进价（= 第一个有进价的 SKU 进价，与导入逻辑一致）；单件重量取商品级
  const defaultUnitPrice =
    product.price_cny || (product.variants && product.variants.find((v) => v.price > 0)?.price) || 0;
  const defaultWeight = product.weight_g || 0;

  // 运费模板：已采集则预填，否则空模板让用户手填
  const tpl =
    product.freight_tpl ||
    { mode: "weight", freePostageAmount: 0, firstWeightKg: 1, firstFee: 0, addFeePerKg: 0, firstPiece: 1, firstPieceFee: 0, addPieceFee: 0 };

  const $ = (id) => document.getElementById(id);
  $("frMode").value = tpl.mode || "weight";
  $("frFreeAmount").value = tpl.freePostageAmount || "";
  $("frFirstFee").value = tpl.firstFee || "";
  $("frAddFee").value = tpl.addFeePerKg || "";
  $("frFirstPieceFee").value = tpl.firstPieceFee || "";
  $("frAddPieceFee").value = tpl.addPieceFee || "";
  $("frUnitPrice").value = defaultUnitPrice || "";
  $("frUnitWeight").value = defaultWeight || "";

  // SKU 下拉：选了某个 SKU 就用它的进价
  const skuSel = $("frSkuSel");
  skuSel.innerHTML = "";
  const optAll = document.createElement("option");
  optAll.value = "__all__";
  optAll.textContent = "全部（用商品价）";
  skuSel.appendChild(optAll);
  (product.variants || []).forEach((v, i) => {
    const o = document.createElement("option");
    o.value = String(i);
    o.textContent = (v.spec || v.sku_id || `SKU${i + 1}`).slice(0, 24);
    skuSel.appendChild(o);
  });

  // 计费方式切换 → 显示对应运费行
  const syncModeRows = () => {
    const mode = $("frMode").value;
    $("frWeightRow").classList.toggle("hidden", mode !== "weight");
    $("frPieceRow").classList.toggle("hidden", mode !== "piece");
    recalcFreight();
  };
  $("frMode").onchange = syncModeRows;

  // 所有输入变动 → 重算
  ["frFreeAmount", "frFirstFee", "frAddFee", "frFirstPieceFee", "frAddPieceFee", "frUnitPrice", "frUnitWeight"].forEach(
    (id) => { const el = $(id); if (el) el.addEventListener("input", recalcFreight); }
  );

  $("frQty").addEventListener("input", () => {
    $("frQtyLabel").textContent = $("frQty").value;
    recalcFreight();
  });

  skuSel.addEventListener("change", () => {
    const val = skuSel.value;
    const priceInput = $("frUnitPrice");
    if (val === "__all__") {
      priceInput.value = defaultUnitPrice || "";
    } else {
      const v = product.variants[parseInt(val, 10)];
      if (v) priceInput.value = v.price || defaultUnitPrice || "";
    }
    recalcFreight();
  });

  syncModeRows();
}

// 读取运费模拟器当前输入，计算成本拆解 + 最优批量提示
function recalcFreight() {
  const $ = (id) => document.getElementById(id);
  const mode = $("frMode").value;
  const tpl = {
    mode,
    freePostageAmount: parseFloat($("frFreeAmount").value) || 0,
    firstWeightKg: 1,
    firstFee: parseFloat($("frFirstFee").value) || 0,
    addFeePerKg: parseFloat($("frAddFee").value) || 0,
    firstPiece: 1,
    firstPieceFee: parseFloat($("frFirstPieceFee").value) || 0,
    addPieceFee: parseFloat($("frAddPieceFee").value) || 0,
  };
  const unitPrice = parseFloat($("frUnitPrice").value) || 0;
  const unitWeightG = parseFloat($("frUnitWeight").value) || 0;
  const unitWeightKg = unitWeightG / 1000;
  const qty = parseInt($("frQty").value, 10) || 1;

  const w = unitWeightKg * qty;
  const f = calcFreight({ totalWeightKg: w, qty, amount: unitPrice * qty, tpl });
  const goods = Math.round(unitPrice * qty * 100) / 100;
  const total = Math.round((goods + f.freight) * 100) / 100;
  const perUnit = qty > 0 ? Math.round((total / qty) * 100) / 100 : 0;

  $("frFreight").textContent = "¥" + f.freight.toFixed(2) + (f.free ? " (包邮)" : "");
  $("frGoods").textContent = "¥" + goods.toFixed(2);
  $("frTotal").textContent = "¥" + total.toFixed(2);
  $("frPerUnit").textContent = "¥" + perUnit.toFixed(2);

  // 最优批量扫描
  const best = findBestBatch({ unitPrice, weightKgPerUnit: unitWeightKg, tpl, maxQty: 50 });
  const perUnitLine = $("frPerUnit").parentElement;
  perUnitLine.classList.toggle("is-best", !!best && best.best.qty === qty);
  const bestEl = $("frBest");
  if (best && best.best.qty !== qty) {
    bestEl.textContent = `最优批量：买 ${best.best.qty} 件时单件最低 ¥${best.best.perUnit.toFixed(2)}`;
  } else if (best) {
    bestEl.textContent = `当前 ${qty} 件即为最优批量`;
  } else {
    bestEl.textContent = "";
  }
}

function renderSkuList(variants) {
  const list = document.getElementById("skuList");
  const counter = document.getElementById("skuCounter");
  const toggleBtn = document.getElementById("skuSelectAllBtn");
  if (!list) return;

  list.innerHTML = "";
  selectedSkus = new Set(variants.map((v) => v.sku_id));
  // 清空上一轮的输入引用
  for (const k of Object.keys(skuInputs)) delete skuInputs[k];

  variants.forEach((v) => {
    // 紧凑单行：[勾选圆] [缩略图36px] [规格文字] [进价输入框]
    const row = document.createElement("div");
    row.className = "sku-row selected";
    row.dataset.skuId = v.sku_id || "";

    // 勾选圆圈（最左侧，视觉顺序：勾 → 图 → 文 → 价）
    const badge = document.createElement("div");
    badge.className = "check";
    badge.textContent = "选";

    // 缩略图
    const thumb = document.createElement("div");
    thumb.className = "sku-thumb";
    if (v.image) {
      const img = document.createElement("img");
      img.src = v.image;
      img.loading = "lazy";
      img.addEventListener("error", () => {
        thumb.textContent = "无";
        thumb.classList.add("broken");
      });
      thumb.appendChild(img);
    } else {
      thumb.textContent = "无";
      thumb.classList.add("broken");
    }

    // 属性信息（截断省略）
    const info = document.createElement("div");
    info.className = "sku-info";
    const specEl = document.createElement("div");
    specEl.className = "sku-spec";
    specEl.textContent = v.spec || "（无属性）";
    info.appendChild(specEl);
    if (v.price) {
      const subEl = document.createElement("div");
      subEl.className = "sku-sub";
      subEl.textContent = "采集价 ¥" + v.price;
      info.appendChild(subEl);
    }

    // 进价输入框（手填）
    const priceWrap = document.createElement("div");
    priceWrap.className = "sku-price";
    const priceInput = document.createElement("input");
    priceInput.type = "number";
    priceInput.step = "0.01";
    priceInput.min = "0";
    priceInput.placeholder = "进价";
    priceInput.value = v.price ? v.price : "";
    priceInput.title = "手动填写进货价（元），留空则用采集参考价";
    priceInput.addEventListener("click", (e) => e.stopPropagation());
    priceWrap.appendChild(priceInput);

    row.appendChild(badge);
    row.appendChild(thumb);
    row.appendChild(info);
    row.appendChild(priceWrap);

    // 记录引用，导入时读取
    skuInputs[v.sku_id] = { price: priceInput };

    row.addEventListener("click", (e) => {
      if (e.target.tagName === "INPUT") return;
      const id = v.sku_id;
      if (selectedSkus.has(id)) {
        selectedSkus.delete(id);
        row.classList.remove("selected");
      } else {
        selectedSkus.add(id);
        row.classList.add("selected");
      }
      updateSkuCounter();
    });

    list.appendChild(row);
  });

  // 全选 / 取消全选 SKU
  toggleBtn.onclick = () => {
    const total = variants.length;
    const allSelected = selectedSkus.size === total && total > 0;
    if (allSelected) {
      selectedSkus.clear();
      list.querySelectorAll(".sku-card").forEach((r) => r.classList.remove("selected"));
    } else {
      selectedSkus = new Set(variants.map((v) => v.sku_id));
      list.querySelectorAll(".sku-card").forEach((r) => r.classList.add("selected"));
    }
    updateSkuCounter();
  };

  updateSkuCounter();
}

function updateSkuCounter() {
  const total = (currentProduct?.variants || []).length;
  const counter = document.getElementById("skuCounter");
  const toggleBtn = document.getElementById("skuSelectAllBtn");
  if (!counter) return;
  counter.textContent = `已选 ${selectedSkus.size} / 共 ${total}`;
  const allSelected = selectedSkus.size === total && total > 0;
  if (toggleBtn) toggleBtn.textContent = allSelected ? "取消全选" : "全选";
}

function renderImageSelect(images) {
  const grid = document.getElementById("imgGrid");
  const counter = document.getElementById("imgCounter");
  const toggleBtn = document.getElementById("imgSelectAllBtn");
  if (!grid) return;

  grid.innerHTML = "";
  selectedImages = new Set(images); // 默认全选

  images.forEach((url) => {
    const cell = document.createElement("div");
    cell.className = "img-cell selected";
    cell.title = url;

    const img = document.createElement("img");
    img.src = url;
    img.loading = "lazy";
    img.addEventListener("error", () => cell.classList.add("dim"));

    const badge = document.createElement("div");
    badge.className = "check";
    badge.textContent = "选";

    cell.appendChild(img);
    cell.appendChild(badge);

    cell.addEventListener("click", () => {
      if (selectedImages.has(url)) {
        selectedImages.delete(url);
        cell.classList.remove("selected");
      } else {
        selectedImages.add(url);
        cell.classList.add("selected");
      }
      updateImgCounter();
    });

    grid.appendChild(cell);
  });

  // 全选 / 取消全选
  toggleBtn.onclick = () => {
    const total = images.length;
    const allSelected = selectedImages.size === total && total > 0;
    if (allSelected) {
      selectedImages.clear();
      grid.querySelectorAll(".img-cell").forEach((c) => c.classList.remove("selected"));
    } else {
      selectedImages = new Set(images);
      grid.querySelectorAll(".img-cell").forEach((c) => c.classList.add("selected"));
    }
    updateImgCounter();
  };

  updateImgCounter();
}

function updateImgCounter() {
  const total = (currentProduct?.images || []).length;
  const counter = document.getElementById("imgCounter");
  const toggleBtn = document.getElementById("imgSelectAllBtn");
  if (!counter) return;
  counter.textContent = `已选 ${selectedImages.size} / 共 ${total}`;
  const allSelected = selectedImages.size === total && total > 0;
  if (toggleBtn) toggleBtn.textContent = allSelected ? "取消全选" : "全选";
}

async function initSearchPage(tabId) {
  // 向搜索页 content script 查询当前选中的商品
  try {
    const resp = await chrome.tabs.sendMessage(tabId, { type: "GET_BATCH_SELECTED" });
    if (resp && resp.success) {
      batchSelected = resp.products || [];
      updateBatchUI();
    }
  } catch (err) {
    // content script 可能未注入，尝试注入
    try {
      await chrome.scripting.executeScript({
        target: { tabId },
        files: ["content/extractors.js", "content/search.js"],
      });
      const resp = await chrome.tabs.sendMessage(tabId, { type: "GET_BATCH_SELECTED" });
      if (resp && resp.success) {
        batchSelected = resp.products || [];
        updateBatchUI();
      }
    } catch (e) {
      console.error(e);
    }
  }

  // 监听批量选择更新（通过 storage 事件）
  chrome.storage.onChanged.addListener((changes, area) => {
    if (area === "local" && changes.batchSelected) {
      batchSelected = changes.batchSelected.newValue || [];
      updateBatchUI();
    }
  });
}

function updateBatchUI() {
  document.getElementById("batchCount").textContent = batchSelected.length;
  document.getElementById("batchInfo").textContent = `已选 ${batchSelected.length} 个商品`;
  document.getElementById("batchImportBtn").disabled = batchSelected.length === 0;
}

function bindEvents() {
  document.getElementById("importBtn").addEventListener("click", importSingle);
  document.getElementById("batchImportBtn").addEventListener("click", importBatch);
  document.getElementById("open1688").addEventListener("click", () => {
    chrome.tabs.create({ url: "https://www.1688.com/" });
  });

  // 打开侧边栏（Side Panel 不因点击页面而关闭，且自动读取已采集数据）
  const spBtn = document.getElementById("openSidePanelBtn");
  if (spBtn) {
    spBtn.addEventListener("click", async () => {
      // 经 background 打开，避免 popup 关闭竞态导致 open() 失败
      if (!chrome.sidePanel) {
        alert("您的 Chrome 版本不支持侧边栏（需 114+），请更新 Chrome，或继续用当前弹窗");
        return;
      }
      try {
        const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
        chrome.runtime.sendMessage({ type: "OPEN_SIDE_PANEL", tabId: tab.id }, () => {
          if (chrome.runtime.lastError) {
            // 兜底：直接调（某些版本可工作）
            try { chrome.sidePanel.open({ tabId: tab.id }); } catch (e) { /* ignore */ }
          }
          window.close(); // 主动关闭 popup，让 side panel 显示
        });
      } catch (e) {
        alert("打开侧边栏失败：" + e.message + "\n\n也可：右键点击插件图标 →「在侧边栏中打开」");
      }
    });
  }

  document.getElementById("settingsToggle").addEventListener("click", () => {
    document.getElementById("settingsPanel").classList.toggle("hidden");
  });
  document.getElementById("saveApiBtn").addEventListener("click", async () => {
    const val = document.getElementById("apiBaseInput").value.trim();
    if (val) {
      await chrome.runtime.sendMessage({ type: "SET_API_BASE", apiBase: val });
      document.getElementById("settingsPanel").classList.add("hidden");
    }
  });

  // 导出真实页面原始数据（调试用，供校准采集器）
  const dumpBtn = document.getElementById("dumpBtn");
  if (dumpBtn) {
    dumpBtn.addEventListener("click", async () => {
      const ta = document.getElementById("rawDump");
      const status = document.getElementById("dumpStatus");
      try {
        const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
        if (!tab) {
          status.textContent = "未找到当前标签页";
          return;
        }
        const resp = await chrome.tabs.sendMessage(tab.id, { type: "DUMP_RAW" });
        if (resp && resp.success) {
          ta.value = JSON.stringify(resp, null, 2);
          ta.classList.remove("hidden");
          ta.focus();
          ta.select();
          try {
            await navigator.clipboard.writeText(ta.value);
            status.textContent = "已复制到剪贴板，直接粘贴给开发者即可";
          } catch (e) {
            status.textContent = "已生成，请手动全选复制";
          }
        } else {
          ta.value = "导出失败：" + JSON.stringify(resp, null, 2);
          ta.classList.remove("hidden");
          status.textContent = "导出失败";
        }
      } catch (e) {
        ta.value =
          "导出出错：" +
          e.message +
          "\n（请确认当前页是 1688 商品页，且插件已点过「重新加载」）";
        ta.classList.remove("hidden");
        status.textContent = "导出出错";
      }
    });
  }
}

async function importSingle() {
  if (!currentProduct) return;
  const btn = document.getElementById("importBtn");
  const status = document.getElementById("importStatus");
  btn.disabled = true;
  btn.textContent = "导入中…";
  status.className = "import-status loading";
  status.textContent = "正在导入（仅存储原始数据，不阻塞）…";
  status.classList.remove("hidden");

  // 读取用户在 popup 里手动补的字段，合并到导入 payload
  const productToImport = { ...currentProduct };
  // 只传用户勾选的图片
  productToImport.images = (currentProduct.images || []).filter((img) => selectedImages.has(img));
  // 只传用户勾选的 SKU，并把每行手填的进价覆盖回去
  productToImport.variants = (currentProduct.variants || [])
    .filter((v) => selectedSkus.has(v.sku_id))
    .map((v) => {
      const refs = skuInputs[v.sku_id] || {};
      const filled = refs.price ? parseFloat(refs.price.value) : NaN;
      return { ...v, price: !isNaN(filled) && filled > 0 ? filled : v.price };
    });
  // 商品级进价：取第一个有进价的 SKU（若有），用于商品主价格字段
  const firstPrice = productToImport.variants.find((v) => v.price > 0)?.price;
  if (firstPrice) productToImport.price_cny = firstPrice;
  // 全局补充区：重量/尺寸/条码（对所有 SKU 生效）
  const gWeight = parseFloat(document.getElementById("manualWeight")?.value);
  const gBarcode = document.getElementById("manualBarcode")?.value?.trim();
  const gSize = document.getElementById("manualSize")?.value?.trim();
  if (!isNaN(gWeight) && gWeight > 0) productToImport.weight_g = gWeight;
  if (gBarcode) productToImport.barcode = gBarcode;
  if (gSize) productToImport.package_size = gSize;

  try {
    const resp = await chrome.runtime.sendMessage({
      type: "IMPORT_PRODUCT",
      payload: {
        products: [productToImport],
        trigger_ai: false, // B2: 不在导入时触发 AI，导入只存数据
      },
    });
    if (resp.success) {
      const result = resp.data;
      const pid = result.product_ids?.[0] || "—";
      status.className = "import-status success";
      status.innerHTML = `
        采集成功！商品 ID：${pid}<br><br>
        <a href="#" id="triggerAiLink" style="display:block;padding:6px;margin:4px 0;background:#005bff;color:white;border-radius:6px;text-align:center;text-decoration:none;">触发 AI 补全（翻译+定价+标题）</a>
        <a href="#" id="openAiWorkbenchLink" style="display:block;padding:6px;margin:4px 0;background:#6d4aff;color:white;border-radius:6px;text-align:center;text-decoration:none;">继续 AI 工作台</a>
        <a href="#" id="openProductListLink" style="display:block;padding:6px;margin:4px 0;background:#e1e5ea;color:#333;border-radius:6px;text-align:center;text-decoration:none;">打开商品库定位商品</a>
        <a href="#" id="skipLink" style="display:block;padding:6px;margin:4px 0;color:#888;text-align:center;text-decoration:underline;">稍后处理，继续采集下一个</a>
      `;
      // 绑定三个选项
      const aiLink = document.getElementById("triggerAiLink");
      if (aiLink && pid !== "—") {
        aiLink.addEventListener("click", (e) => {
          e.preventDefault();
          triggerAiComplete([pid], status);
        });
      }
      const workbenchLink = document.getElementById("openAiWorkbenchLink");
      if (workbenchLink && pid !== "—") {
        workbenchLink.addEventListener("click", (e) => {
          e.preventDefault();
          chrome.tabs.create({ url: appUrl(`/ai-workbench?pid=${encodeURIComponent(pid)}`) });
        });
      }
      const listLink = document.getElementById("openProductListLink");
      if (listLink) {
        listLink.addEventListener("click", (e) => {
          e.preventDefault();
          chrome.tabs.create({ url: appUrl(`/products?highlight=${encodeURIComponent(pid)}`) });
        });
      }
      const skipLink = document.getElementById("skipLink");
      if (skipLink) {
        skipLink.addEventListener("click", (e) => {
          e.preventDefault();
          window.close();
        });
      }
    } else {
      status.className = "import-status error";
      status.textContent = "导入失败：" + (resp.error || "未知错误");
    }
  } catch (err) {
    status.className = "import-status error";
    status.textContent = "导入失败：" + String(err);
  }
  btn.disabled = false;
  btn.textContent = "导入到商品库";
}

async function triggerAiComplete(productIds, statusEl) {
  statusEl.className = "import-status loading";
  statusEl.textContent = `正在 AI 补全（翻译+标题+标签+定价+类目匹配）…`;
  try {
    const config = await chrome.runtime.sendMessage({ type: "GET_CONFIG" });
    const url = config.apiBase + "/api/products/" + productIds[0] + "/ai-complete";
    const resp = await fetch(url, { method: "POST", signal: AbortSignal.timeout(120000) });
    const data = await resp.json();
    if (data.success) {
      const steps = data.steps || [];
      const okCount = steps.filter(s => s.success).length;
      statusEl.className = "import-status success";
      statusEl.innerHTML = `AI 补全完成！${okCount}/${steps.length} 步成功（状态：${data.ai_status}）`;
    } else {
      statusEl.className = "import-status error";
      statusEl.textContent = "AI 补全失败：" + (data.error || "未知");
    }
  } catch (err) {
    statusEl.className = "import-status error";
    statusEl.textContent = "AI 补全失败：" + String(err);
  }
}

async function importBatch() {
  if (!batchSelected.length) return;
  const btn = document.getElementById("batchImportBtn");
  const status = document.getElementById("batchStatus");
  btn.disabled = true;
  btn.textContent = "导入中…";
  status.className = "import-status loading";
  status.textContent = `正在导入 ${batchSelected.length} 个商品（仅存储，不阻塞）…`;
  status.classList.remove("hidden");

  try {
    const resp = await chrome.runtime.sendMessage({
      type: "IMPORT_PRODUCT",
      payload: {
        products: batchSelected,
        trigger_ai: false, // B2: 导入不触发 AI
      },
    });
    if (resp.success) {
      const result = resp.data;
      const pids = result.product_ids || [];
      status.className = "import-status success";
      status.innerHTML = `批量导入完成！${result.success_count}/${result.total} 个（待 AI）<br>
        <a href="#" id="batchAiLink" style="color:#005bff;text-decoration:underline;">点此批量 AI 补全</a>
        ${pids.length ? `<br><a href="#" id="batchProductsLink" style="color:#005bff;text-decoration:underline;">打开商品库定位首个商品</a>` : ""}`;
      const aiLink = document.getElementById("batchAiLink");
      if (aiLink && pids.length) {
        aiLink.addEventListener("click", (e) => {
          e.preventDefault();
          triggerBatchAi(pids, status);
        });
      }
      const productsLink = document.getElementById("batchProductsLink");
      if (productsLink && pids.length) {
        productsLink.addEventListener("click", (e) => {
          e.preventDefault();
          chrome.tabs.create({ url: appUrl(`/products?highlight=${encodeURIComponent(pids[0])}`) });
        });
      }
    } else {
      status.className = "import-status error";
      status.textContent = "批量导入失败：" + (resp.error || "未知错误");
    }
  } catch (err) {
    status.className = "import-status error";
    status.textContent = "批量导入失败：" + String(err);
  }
  btn.disabled = false;
  btn.textContent = `批量导入 (${batchSelected.length})`;
}

function appUrl(path) {
  return `http://localhost:5173/#${path}`;
}

async function triggerBatchAi(productIds, statusEl) {
  statusEl.className = "import-status loading";
  statusEl.textContent = `正在批量 AI 补全 ${productIds.length} 个商品…`;
  try {
    const config = await chrome.runtime.sendMessage({ type: "GET_CONFIG" });
    const url = config.apiBase + "/api/products/batch-ai-complete";
    const resp = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ product_ids: productIds }),
      signal: AbortSignal.timeout(600000),
    });
    const data = await resp.json();
    if (data.success) {
      statusEl.className = "import-status success";
      statusEl.innerHTML = `批量 AI 补全完成！${data.success_count}/${data.total} 个成功`;
    } else {
      statusEl.className = "import-status error";
      statusEl.textContent = "批量 AI 补全失败：" + (data.error || "未知");
    }
  } catch (err) {
    statusEl.className = "import-status error";
    statusEl.textContent = "批量 AI 补全失败：" + String(err);
  }
}

async function loadSettings() {
  const resp = await chrome.runtime.sendMessage({ type: "GET_CONFIG" });
  if (resp && resp.apiBase) {
    document.getElementById("apiBaseInput").value = resp.apiBase;
  }
}
