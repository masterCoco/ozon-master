// detail.js — 注入到 detail.1688.com/offer/*.html
// 当用户打开 popup 时，会向 content script 请求当前页商品数据

// ====== 安全 API 包装（防止 "Extension context invalidated" 崩溃）======
// 扩展重载后，已注入的 content script 会失去扩展上下文，再调 chrome.* 就炸
// 所有 chrome 调用必须经过此包装，静默吞掉上下文失效错误
let _extContextValid = true;
function _safeStorageSet(data) {
  if (!_extContextValid) return Promise.resolve();
  try {
    return chrome.storage.local.set(data).catch((e) => {
      if (e && (e.message || "").includes("context invalidated")) {
        _extContextValid = false;
        console.warn("[OzonExt detail] 扩展上下文已失效（可能被重载），停止写入 storage");
      }
    });
  } catch (e) {
    if ((e.message || "").includes("context invalidated")) {
      _extContextValid = false;
    }
    return Promise.resolve();
  }
}
function _safeSendMessage(msg) {
  if (!_extContextValid) return Promise.reject(new Error("context invalid"));
  try {
    return chrome.runtime.sendMessage(msg).catch((e) => {
      if (e && (e.message || "").includes("context invalidated")) {
        _extContextValid = false;
      }
    });
  } catch (e) {
    if ((e.message || "").includes("context invalidated")) _extContextValid = false;
    return Promise.resolve();
  }
}

// 监听 popup 发来的"采集请求"
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg.type === "EXTRACT_PRODUCT") {
    try {
      const product = window.__OzonExtractor.extractFullProduct();
      const completeness = window.__OzonExtractor.checkOzonReadiness(product);

      // 存储到 storage：side panel 打开时自动读取，无需重新采集
      // 这是"页面采集 ↔ 插件联动"的核心桥梁
      _safeStorageSet({
        ozon_last_extract: product,
        ozon_freight_tpl: product.freight_tpl || null,
        ozon_extract_time: Date.now(),
      });

      sendResponse({
        success: true,
        product,
        completeness,
        pageType: "detail",
        url: location.href,
      });
    } catch (err) {
      sendResponse({
        success: false,
        error: String(err),
        url: location.href,
      });
    }
    return true;
  }

  // 导出真实页面原始数据，供校准采集器使用
  if (msg.type === "DUMP_RAW") {
    console.log("[OzonExt] 收到 DUMP_RAW 请求，开始导出...");
    try {
      const result = dumpRaw();
      console.log("[OzonExt] DUMP_RAW 导出成功，数据大小:", JSON.stringify(result).length);
      sendResponse({ success: true, ...result });
    } catch (err) {
      sendResponse({ success: false, error: String(err), url: location.href });
    }
    return true;
  }

  // 侧边栏点选 SKU 卡片 → 在 1688 页面反向选中对应规格
  if (msg.type === "FOCUS_SKU") {
    try {
      const ok = focusSkuOnPage(msg.spec || "");
      // 点选后稍等页面价签更新，再推一次实时选中
      setTimeout(pushLiveSelection, 200);
      sendResponse({ success: true, focused: ok });
    } catch (err) {
      sendResponse({ success: false, error: String(err) });
    }
    return true;
  }
});

// 抓取页面真实结构，返回给 popup 供开发者校准采集器
function dumpRaw() {
  const out = {
    url: location.href,
    title: document.title,
  };

  // 1) window 全局里跟 sku/image/offer 相关的键名
  const gkeys = [];
  for (const k of Object.keys(window)) {
    if (/sku|image|offer|detail|model|state|desc|price|prop|freight|deliver|ship|logist/i.test(k)) gkeys.push(k);
  }
  out.globalKeys = gkeys.slice(0, 50);

  // 1.5) 专项扫描运费/物流相关全局键名（方案B校准用：确认运费模板藏在哪个变量）
  const fkeys = [];
  for (const k of Object.keys(window)) {
    if (/freight|deliver|ship|logist|transit|postage|邮费|运费/i.test(k)) fkeys.push(k);
  }
  out.freightKeys = fkeys.slice(0, 30);

  // 2) 尝试读取常见全局数据对象（1688 常把 SKU/图片塞在全局变量里）
  const tryRead = (name) => {
    try {
      const v = window[name];
      if (v == null) return undefined;
      const s = JSON.stringify(v);
      return s && s.length < 150000 ? s : s.slice(0, 150000) + "...[truncated]";
    } catch (e) {
      return "ERR:" + e.message;
    }
  };
  out.skuModel = tryRead("skuModel");
  out.mainImage = tryRead("mainImage");
  out.mainImageList = tryRead("mainImageList");
  out.__INITIAL_STATE__ = tryRead("__INITIAL_STATE__");
  // 运费模板相关：尝试直接读常见全局变量，以及 runParams/iData 下的 freight 子节点
  out.freightModel = tryRead("freightModel");
  out.delivery = tryRead("delivery");
  try {
    const rp = window.runParams;
    if (rp && rp.offer && rp.offer.freightModel) {
      out.runParamsFreight = JSON.stringify(rp.offer.freightModel);
    }
  } catch (e) { /* ignore */ }
  try {
    const id = window.iData;
    if (id && id.offer && id.offer.freightModel) {
      out.iDataFreight = JSON.stringify(id.offer.freightModel);
    }
  } catch (e) { /* ignore */ }

  // 3) SKU 表格候选：多种选择器，返回 outerHTML 前 6000 字符
  const tableSelectors = [
    "table.table-sku",
    ".sku-table",
    "[class*='sku'] table",
    ".offer-detail-table",
    "[class*='spec']",
    "[class*='prop']",
    "table",
  ];
  out.candidateTables = [];
  for (const sel of tableSelectors) {
    const els = document.querySelectorAll(sel);
    if (!els.length) continue;
    const el = els[0];
    let html = el.outerHTML || "";
    if (html.length > 6000) html = html.slice(0, 6000) + "...[truncated]";
    out.candidateTables.push({ selector: sel, count: els.length, html });
  }

  // 4) 所有商品图候选（alicdn / 主流图床 / 常见图片后缀）
  const imgs = [];
  document.querySelectorAll("img").forEach((img) => {
    const src =
      img.src ||
      img.getAttribute("data-src") ||
      img.getAttribute("data-lazyload-src") ||
      "";
    if (src && /alicdn|1688|taobao|img\.|\.jpg|\.png|\.webp/i.test(src)) {
      imgs.push({
        src,
        w: img.naturalWidth || img.width,
        h: img.naturalHeight || img.height,
        cls: img.className,
      });
    }
  });
  out.imgCandidates = imgs.slice(0, 40);
  out.imgTotal = document.images.length;

  // 5) 购物栏/底部汇总区候选（进货成本核心：找"商品价格"+"另需运费"所在容器）
  const cartSelectors = [
    ".sku-item-wrapper .sku-summary",
    ".sku-summary-wrapper",
    "[class*='sku'] [class*='summary']",
    "[class*='sku'] [class*='total']",
    "[class*='cart'] [class*='summary']",
    "[class*='cart'] [class*='bar']",
    "[class*='bottom'] [class*='bar']",
    ".offer-bottom-bar",
    "#J_SkuSummary",
    ".module-sku .sku-info-summary",
  ];
  out.cartCandidates = [];
  for (const sel of cartSelectors) {
    try {
      const els = document.querySelectorAll(sel);
      els.forEach(el => {
        const t = (el.textContent || "").slice(0, 300);
        if (/商品价格|另需运费|已选|总价/i.test(t)) {
          out.cartCandidates.push({ selector: sel, text: t, html: (el.outerHTML || "").slice(0, 2000) });
        }
      });
    } catch (e) {}
  }

  // 6) Ant Design Table 的 React Fiber dataSource（虚拟滚动表格的真实全部 SKU）
  // 即便 DOM 里 tbody 为空，这里也能拿到完整行数据，供校准采集器
  try {
    const ds = window.__OzonExtractor._extractAntTableDataSource();
    if (ds && ds.rows) {
      // 只导出列名 + 前 3 行（避免 dump 过大），足够看清字段结构
      const colTitles = (ds.columns || []).map(c => String(c.title != null ? c.title : c.dataIndex));
      out.antTableFiber = {
        rowCount: ds.rows.length,
        columns: colTitles,
        sampleRows: ds.rows.slice(0, 3).map(r => {
          const o = {};
          for (const k of Object.keys(r)) {
            let v = r[k];
            if (v != null && typeof v === "object") v = "[obj]";
            o[k] = String(v).slice(0, 80);
          }
          return o;
        }),
      };
    }
  } catch (e) { out.antTableFiberError = String(e); }

  return out;
}

// 页面加载完成后通知 background：当前是详情页可采集
// 防护：顶层代码在注入时立即执行，任何异常都会导致扩展报错
try {
  _safeSendMessage({
    type: "PAGE_READY",
    pageType: "detail",
    url: location.href,
    title: document.title || "",
  });
} catch (e) {
  console.warn("[OzonExt detail] PAGE_READY 发送失败（已忽略）:", e);
}

// ====== 实时监听 1688 底部购物栏（进货成本核心）======
// 用户在页面右侧选 SKU / 点 +/- 调数量时，底部栏实时显示：
//   "已选X款 | 商品价格: ¥XX.XX | 另需运费(预估): ¥Y"
// 我们要抓这两个数 → 算 单件真实进货成本 = (商品价 + 运费) / 数量

let _lastCartData = null; // 防重复写 storage

/**
 * 从 1688 页面 DOM 中提取底部购物栏数据
 * 多路径尝试（评分制，取最佳匹配）
 * 返回: { itemCount, productPrice, freightPrice } 或 null
 */
function extractCartSummary() {
  const candidates = [];

  // 路径1：常见 1688 底部购物栏选择器（按新版优先排序）
  const selectors = [
    // 新版 1688 — 底部固定购物栏（截图实测结构）
    "[class*='sku-info-summary']",           // sku 信息汇总区
    "[class*='sku-summary']",                // sku 汇总
    "[class*='sku-bar']",                    // sku 底部栏
    "[class*='bottom-bar'] [class*='info']", // 底部栏信息区
    "[class*='bottom-bar'] [class*='price']",// 底部栏价格区
    "[class*='cart-bar']",                   // 购物车栏
    "[class*='trade-bar']",                  // 交易栏
    "[class*='order-bar']",                  // 下单栏
    // 通用匹配
    ".sku-item-wrapper .sku-summary",
    ".sku-summary-wrapper",
    "[class*='sku'] [class*='summary']",
    "[class*='sku'] [class*='total']",
    "[class*='cart'] [class*='summary']",
    "[class*='cart'] [class*='bar']",
    "[class*='bottom'] [class*='bar']",
    ".offer-bottom-bar",
    "#J_SkuSummary",
    ".module-sku .sku-info-summary",
    // 新增：直接匹配包含"已选"文字的容器
    "[class*='selected-info']",
    "[class*='choose-info']",
    "[class*='select-result']",
  ];

  for (const sel of selectors) {
    try {
      const els = document.querySelectorAll(sel);
      for (const el of els) {
        const text = el.textContent || "";
        if (/商品价格|另需运费|已选.*款|已选.*双|总价/i.test(text)) {
          candidates.push({ el, text: text.slice(0, 500), selector: sel });
        }
      }
    } catch (e) { /* 选择器可能无效 */ }
  }

  // 路径2：更宽泛的属性扫描——找任何包含"商品价格"或"另需运费"的直接子元素
  try {
    const allEls = document.querySelectorAll("*");
    for (const el of allEls) {
      if (el.children.length > 5) continue; // 太大的容器跳过
      const text = (el.textContent || "").trim();
      if (/商品价格[：:\s]*¥|另需运费[（(]*预估[）)]?[：:\s]*¥/.test(text)
          && text.length < 500 && text.length > 10) {
        // 避免重复添加同一元素
        const already = candidates.some(c => c.el === el);
        if (!already) candidates.push({ el, text, selector: "attr-scan" });
      }
    }
  } catch (e) {}

  // 兜底：TreeWalker 全文档搜（最慢但最可靠）
  if (candidates.length === 0) {
    try {
      const walker = document.createTreeWalker(
        document.body,
        NodeFilter.SHOW_TEXT,
        { acceptNode: (n) => /商品价格|另需运费/.test(n.textContent) ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT }
      );
      while (walker.nextNode()) {
        const parent = walker.currentNode.parentElement;
        if (parent && parent.textContent.length < 1000) {
          candidates.push({ el: parent, text: parent.textContent.slice(0, 500), selector: "tree-walker" });
        }
      }
    } catch (e) {}
  }

  // 从候选中解析数据（取第一个成功解析的）
  for (const c of candidates) {
    const result = parseCartText(c.text);
    if (result) return result;
  }

  return null;
}

/**
 * 从文本中解析购物栏三个值：
 *   "已选1款7双 | 商品价格: ¥72.10 | 另需运费(预估): ¥5"
 *   "已选1款2双   商品价格：¥20.60   另需运费(预估)：¥5"
 * 返回: { itemCount, productPrice, freightPrice } 或 null
 */
function parseCartText(text) {
  if (!text || typeof text !== "string") return null;

  // 标准化空白符（1688 常用各种空格/换行分隔）
  const t = text.replace(/\s+/g, " ").trim();

  // 已选数量 — 匹配 "已选X款Y双" 或 "已选X件" 等
  const countMatch = t.match(/已选[\d]*款?[\s]*(\d+)[\s]*(?:双|件|个|套)?/)
    || t.match(/已选[\s]*(\d+)/);
  const itemCount = countMatch ? parseInt(countMatch[1]) : 0;

  // 商品价格 — 更宽松匹配（中英文冒号、可选空格、可选 ¥ 符号）
  const priceMatch = t.match(/商品价格\s*[：:]\s*[¥￥]?\s*([\d.]+(?:~[\d.]+)?)/)
    || t.match(/商品价\s*[：:]?\s*[¥￥]?\s*([\d.]+)/);
  // 如果是区间价（如 "5.10 ~ 16.50"），取第一个值
  const priceStr = priceMatch ? (priceMatch[1].split("~")[0] || priceMatch[1]) : "";
  const productPrice = priceStr ? parseFloat(priceStr) : 0;

  // 另需运费 — 多种写法兼容
  const freightMatch = t.match(/另需运费\s*[(（]?\s*预估\s*[)）]?\s*[：:]\s*[¥￥]?\s*([\d.]+)/)
    || t.match(/另需运费\s*[（(]*预估[）)]?\s*[：:]\s*[¥￥]?([\d.]+)/)
    || t.match(/运费\s*[(（]?\s*预估\s*[)）]?\s*[：:]\s*[¥￥]?\s*([\d.]+)/)
    || t.match(/运费[（(]*预估[）)]?[：:\s]*[¥￥]?\s*([\d.]+)/)
    || t.match(/运费\s*[¥￥]?\s*[：:]\s*([\d.]+)/)
    || t.match(/运费\s*(\d+(?:\.\d+)?)/);  // 最宽松兜底
  const freightPrice = freightMatch ? parseFloat(freightMatch[1]) : 0;

  if (productPrice > 0 && itemCount > 0) {
    return { itemCount, productPrice, freightPrice };
  }
  return null;
}

/**
 * 将购物栏数据写入 storage（供 side panel 实时读取）
 * 防抖：500ms 内不重复写相同数据
 */
function pushCartToStorage(data) {
  const key = JSON.stringify(data);
  if (key === _lastCartData) return; // 数据没变，跳过
  _lastCartData = key;

  _safeStorageSet({
    ozon_cart_summary: {
      ...data,
      unitCost: data.itemCount > 0 ? ((data.productPrice + data.freightPrice) / data.itemCount) : 0,
      timestamp: Date.now(),
      url: location.href,
    },
  });
}

// ====== 实时联动：抓取 1688 页面「当前选中款」的真实进价 ======
// 用户点选/切换 SKU 时，1688 页面会：
//   1) 在 SKU 选择区把被点中的规格按钮标记为 selected/active
//   2) 价签区域显示当前选中款的单价
//   3) 底部购物栏更新 商品价格 / 另需运费 / 已选N款N件
// 我们把这三者合成一份 ozon_live_selection 推给侧边栏，
// 侧边栏据此把真实进价自动填入对应 SKU 卡片。

// 规格文本 → 叶子取值数组（去掉"颜色:"这类前缀）
function parseSpecTokens(spec) {
  if (!spec) return [];
  return String(spec)
    .split(/[\/｜|]/)
    .map((s) => s.replace(/^[^:：]*[:：]/, "").trim())
    .filter(Boolean);
}

// 找到 1688 的 SKU 选择区根容器
function _findSkuRoot() {
  const sels = [
    "[class*='sku-item-wrapper']",
    "[class*='sku-prop']",
    "[class*='SkuProps']",
    "[class*='offer-sku']",
    "[class*='module-od-sku']",
    ".sku-property",
    "#J_DivSKUProp",
    "[class*='sku-attr']",
  ];
  for (const sel of sels) {
    const el = document.querySelector(sel);
    if (el) return el;
  }
  return null;
}

// 读取页面当前"被选中"的规格值（如 ["红色","XL"]）
function readSelectedSpecValues() {
  const values = [];

  // 1) 直接命中带 data-sku-id 的选中行（部分 1688 新版）
  try {
    const skuRows = document.querySelectorAll("[data-sku-id]");
    for (const r of skuRows) {
      const cls = (r.className || "").toString();
      if (/selected|active|checked|cur/.test(cls)) {
        const t = (r.getAttribute("data-sku-id") || r.textContent || "").trim();
        if (t && t.length <= 30 && !values.includes(t)) values.push(t);
      }
    }
  } catch (e) {}

  // 2) 通用：遍历每个"属性行"，取其中 selected/active 的按钮文本
  const root = _findSkuRoot();
  if (root) {
    const rows = root.querySelectorAll(
      "[class*='prop-item'], [class*='propItem'], [class*='attr-row'], [class*='sku-attr-item'], li[data-prop], .prop-row, [class*='property']"
    );
    const rowList = rows.length ? [...rows] : [root];
    for (const row of rowList) {
      const items = row.querySelectorAll("[class*='item'], [class*='value'], li, span, [class*='sku-attr']");
      if (!items.length) continue;
      for (const it of items) {
        const cls = (it.className || "").toString();
        const sel =
          /selected|active|checked|cur|on/.test(cls) ||
          it.getAttribute("aria-checked") === "true" ||
          it.getAttribute("aria-selected") === "true" ||
          it.hasAttribute("checked");
        if (sel) {
          const txt = (it.getAttribute("data-value") || it.textContent || "").trim();
          if (txt && txt.length <= 30 && !values.includes(txt)) values.push(txt);
          break; // 每行只取一个选中项
        }
      }
    }
  }
  return values;
}

// 读取页面价签区域显示的"当前选中款单价"
function readCurrentPrice() {
  const sels = [
    ".price-content .value",
    ".mod-detail-price .value",
    "[class*='detail-price'] .value",
    ".price .value",
    "[class*='sku-price']",
    "[class*='price-now']",
    "[class*='price'] [class*='value']",
  ];
  for (const sel of sels) {
    try {
      const el = document.querySelector(sel);
      if (el) {
        const t = el.textContent || "";
        const m = t.match(/¥\s*([\d.]+)/) || t.match(/([\d.]+)/);
        if (m) return parseFloat(m[1]);
      }
    } catch (e) {}
  }
  return 0;
}

// 合成一份"页面实时选中"数据
function extractLiveSelection() {
  const specValues = readSelectedSpecValues();
  const price = readCurrentPrice();
  const cart = extractCartSummary();
  const single = !!(cart && cart.itemCount === 1);

  // 单选时，真实进价 = 价签单价（优先）或 购物车商品价格
  let unitPrice = 0;
  if (single) {
    unitPrice = price > 0 ? price : (cart ? cart.productPrice : 0);
  }

  return {
    selectedSpec: specValues.join(" / "),
    specValues,
    price: unitPrice,           // 单件真实进价（单选时有效）
    freight: cart ? cart.freightPrice : 0,
    qty: cart ? cart.itemCount : 0,
    singleSelected: single,
    hasSelection: specValues.length > 0,
    url: location.href,
    timestamp: Date.now(),
  };
}

// 写入 storage（侧边栏通过 onChanged 订阅），防抖避免重复写
let _lastLiveKey = null;
function pushLiveSelection() {
  const data = extractLiveSelection();
  const key = JSON.stringify(data);
  if (key === _lastLiveKey) return;
  _lastLiveKey = key;
  _safeStorageSet({ ozon_live_selection: data });
  // 同时保留旧购物车字段的兼容
  if (data.freight || data.price) {
    _safeStorageSet({
      ozon_cart_summary: {
        itemCount: data.qty,
        productPrice: data.price * Math.max(data.qty, 1),
        freightPrice: data.freight,
        unitCost: data.qty > 0 ? (data.price * data.qty + data.freight) / data.qty : 0,
        timestamp: data.timestamp,
        url: data.url,
      },
    });
  }
}

// 从侧边栏反向点选：把卡片规格同步到 1688 页面（点中对应按钮）
function focusSkuOnPage(spec) {
  const tokens = parseSpecTokens(spec);
  if (!tokens.length) return false;
  const root = _findSkuRoot();
  if (!root) return false;
  let clicked = 0;
  const rows = root.querySelectorAll(
    "[class*='prop-item'], [class*='propItem'], [class*='attr-row'], [class*='sku-attr-item'], li[data-prop], .prop-row, [class*='property']"
  );
  const rowList = rows.length ? [...rows] : [root];
  for (const row of rowList) {
    const items = row.querySelectorAll("[class*='item'], [class*='value'], li, span, [class*='sku-attr']");
    if (!items.length) continue;
    for (const it of items) {
      const txt = (it.getAttribute("data-value") || it.textContent || "").trim();
      if (!txt) continue;
      const hit = tokens.some((t) => t && (txt.includes(t) || t.includes(txt)));
      if (hit) {
        try { it.click(); clicked++; } catch (e) {}
        break;
      }
    }
  }
  return clicked > 0;
}

// 启动轮询监听（MutationObserver + 定时双保险）
function startCartObserver() {
  // 策略1：MutationObserver 监听 DOM 变化
  let debounceTimer = null;
  const observer = new MutationObserver(() => {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(() => {
      const data = extractCartSummary();
      if (data) pushCartToStorage(data);
      pushLiveSelection(); // 联动：实时抓取选中款进价
    }, 300); // 300ms 防抖
  });

  // 尽早开始观察（等 DOM 稳定后）
  setTimeout(() => {
    try {
      observer.observe(document.body, { childList: true, subtree: true, characterData: true });
      console.log("[OzonExt] 购物栏 MutationObserver 已启动");
    } catch (e) {
      console.warn("[OzonExt] Observer 启动失败:", e);
    }
  }, 2000);

  // 策略2：定时轮询（兜底，某些框架更新不走 MutationEvent）
  setInterval(() => {
    const data = extractCartSummary();
    if (data) pushCartToStorage(data);
    pushLiveSelection();
  }, 800); // 从 1.5s 提升到 800ms，用户点 SKU 后更快响应

  // 首次立即尝试（多个时间点，确保页面渲染完）
  [500, 1500, 3000].forEach((delay) => {
    setTimeout(() => {
      const data = extractCartSummary();
      if (data) pushCartToStorage(data);
      pushLiveSelection();
    }, delay);
  });

  // 监听 1688 页面的自定义 selectionchange（部分新版在切换 SKU 时派发）
  document.addEventListener("click", () => {
    setTimeout(pushLiveSelection, 120);
  }, true);
}

// 页面空闲时启动监听
if (document.readyState === "complete") {
  startCartObserver();
} else {
  window.addEventListener("load", startCartObserver);
}
