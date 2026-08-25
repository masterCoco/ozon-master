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

  // 6.5) Fiber 全树扫描诊断（工业品 industry-pro 页面定位真实 SKU 数据）
  // 沿每个含 __reactFiber$ 元素的 return 链往上，收集所有「数组类型」props
  // （dataSource/skuList/variants/options 等），输出字段名+长度+首行字段名，
  // 用于精确判断工业品频道的 SKU 数据藏在哪个组件 props 里。
  try {
    const scan = [];
    const allEls = document.querySelectorAll("*");
    let scanned = 0;
    for (const el of allEls) {
      if (scanned >= 500) break;
      const fk = Object.keys(el).find((k) => k.startsWith("__reactFiber$") || k.startsWith("__reactInternalInstance$"));
      if (!fk) continue;
      let node = el[fk];
      let depth = 0;
      while (node && depth < 50) {
        const props = node.memoizedProps || node.props;
        if (props) {
          for (const key of Object.keys(props)) {
            const val = props[key];
            if (Array.isArray(val) && val.length > 0) {
              const s0 = val[0];
              const sampleKeys = (s0 && typeof s0 === "object") ? Object.keys(s0).slice(0, 14) : [];
              const dup = scan.some((s) => s.key === key && s.len === val.length && JSON.stringify(s.sampleKeys) === JSON.stringify(sampleKeys));
              if (!dup) scan.push({ key, len: val.length, sampleKeys });
            }
          }
        }
        node = node.return;
        depth++;
      }
      scanned++;
    }
    out.fiberScan = scan;
  } catch (e) { out.fiberScanError = String(e); }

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
    // 工业品频道专属（必须放最前）
    "[class*='industry-pro'] [class*='bar']",
    "[class*='industry-pro'] [class*='cart']",
    "[class*='industry-pro'] [class*='trade']",
    "[class*='industry-pro'] [class*='order']",
    "[class*='industry-pro'] [class*='bottom']",
    ".industry-pro-sku-selection [class*='summary']",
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

  // 终极兜底：直接从 body 全文正则提取（工业品频道 DOM 结构特殊时救命用）
  try {
    const bodyText = document.body.innerText || "";
    if (/已选.*款|商品价格|另需运费/.test(bodyText)) {
      // 找到包含关键词的最小文本块（取前后 200 字符窗口）
      const idx = Math.max(0, bodyText.search(/已选/));
      const snippet = bodyText.slice(idx, idx + 300);
      const result = parseCartText(snippet);
      if (result) {
        console.log("[OzonExt] extractCartSummary: 终极兜底命中 →", result);
        return result;
      }
    }
  } catch (e) {}

  return null;
}

/**
 * 从文本中解析购物栏三个值：
 *   "已选1款7双 | 商品价格: ¥72.10 | 另需运费(预估): ¥5"
 *   "已选1款2双   商品价格：¥20.60   另需运费(预估)：¥5"
 *   "已选1款6双  商品价格：¥100.80  另需运费(预估)：¥5"
 * 返回: { itemCount, productPrice, freightPrice } 或 null
 *
 * itemCount 语义：用户选择的「件/双/个」数量（用于计算单件成本）
 * 注："已选X款Y双" → itemCount=Y（数量），不是 X（款式数）
 */
function parseCartText(text) {
  if (!text || typeof text !== "string") return null;

  // 标准化空白符（1688 常用各种空格/换行分隔）
  const t = text.replace(/\s+/g, " ").trim();

  // 已选数量 — 匹配 "已选X款Y双" 或 "已选X件" 等
  // 优先取「数量词」后面的数字（双/件/个/套），这是实际采购数量
  const countMatch = t.match(/已选[\d]*款?[\s]*(\d+)[\s]*(?:双|件|个|套|包)/)
    || t.match(/已选[\s]*(\d+)[\s]*(?:双|件|个|套|包)/)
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
    // 工业品频道专属（必须放最前）
    ".industry-pro-sku-selection-props-panel",
    "[class*='industry-pro-sku']",
    "[class*='industry-pro'] [class*='prop']",
    "[class*='industry-pro'] [class*='attr']",
    // 标准 1688 详情页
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

  // 0) 工业品频道专属：industry-pro 面板是 ul>li 结构，每个 li 是一个规格行
  //    取每个 li 的第二个 span 及之后的文本（第一个是标签名如"规格:"）
  try {
    const indPanel = document.querySelector(".industry-pro-sku-selection-props-panel");
    if (indPanel) {
      const lis = indPanel.querySelectorAll("li");
      for (const li of lis) {
        const spans = [...li.querySelectorAll("span")];
        // spans[0] 是标签（"规格:"），spans[1+] 是值
        const val = spans.slice(1).map(s => s.textContent.trim()).join(" ").trim();
        if (val && val.length <= 30 && !values.includes(val)) values.push(val);
      }
      if (values.length > 0) return values; // 工业品面板命中，直接返回
    }
  } catch (e) {}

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

  // 3) 新版 1688 展开视图 .expand-view-list：用户直接在尺码行里填数量，
  //    属性按钮区未必有 selected 状态。取「数量>0」或「当前高亮」的行文本作为规格。
  try {
    const expandContainers = document.querySelectorAll(
      ".expand-view-list, [class*='expand-view-list'], [class*='expandViewList'], " +
      ".sku-expand-list, [class*='sku-expand-list'], [class*='skuExpandList']"
    );
    for (const container of expandContainers) {
      const items = container.querySelectorAll(
        ".expand-view-item, [class*='expand-view-item'], [class*='expandViewItem'], " +
        ".sku-expand-item, [class*='sku-expand-item'], [class*='skuExpandItem'], " +
        "tr, li, [class*='item']"
      );
      for (const item of items) {
        // 找数量输入框/显示值：input[value]、class 含 quantity/amount/count
        const qtyEl = item.querySelector(
          "input[type='number'], input[type='text'], [class*='quantity'], [class*='amount'], [class*='count'], [class*='qty']"
        );
        const qtyText = (qtyEl?.value || qtyEl?.textContent || "").trim();
        const qty = parseInt(qtyText, 10);
        const isActive = /active|selected|cur|checked|on/.test(item.className || "");
        // 只要有数量>0，或行本身是高亮状态，就认为是当前选中 SKU
        if ((qty > 0) || isActive) {
          const labelEl = item.querySelector(
            ".item-label, [class*='item-label'], [class*='itemLabel'], .sku-name, [class*='skuName'], td"
          );
          const txt = (labelEl?.getAttribute("title") || labelEl?.textContent || item.textContent || "").trim();
          if (txt && !values.includes(txt) && values.length < 5) values.push(txt);
          // 取第一行数量>0 即可（通常只有一个 SKU 被选中购买）
          if (qty > 0) break;
        }
      }
    }
  } catch (e) {}

  return values;
}

// 读取页面价签区域显示的"当前选中款单价"
function readCurrentPrice() {
  const sels = [
    // 工业品频道专属（必须放最前，否则匹配不到）
    "[class*='industry-pro'] [class*='price']",
    "[class*='industry-pro'] [class*='price-value']",
    "[class*='industry-pro'] [class*='cost-price']",
    ".industry-pro-sku-selection [class*='price']",
    // 工业品面板正下方的价格行（截图结构：规格面板下方紧邻 ¥XX.X 库存XXX）
    ".industry-pro-sku-selection-props-panel + [class*='price']",
    ".industry-pro-sku-selection-props-panel ~ [class*='price']:not(sup):not(sub)",
    // 标准 1688 详情页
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

  // 兜底：工业品频道 — 在规格面板的父容器内搜索 ¥ 价格文本
  try {
    const indPanel = document.querySelector(".industry-pro-sku-selection-props-panel");
    if (indPanel) {
      // 搜索面板同级后续兄弟元素中的价格
      let sibling = indPanel.nextElementSibling;
      for (let i = 0; i < 5 && sibling; i++) {
        const text = sibling.textContent || "";
        const m = text.match(/¥\s*([\d.]+)/);
        if (m) return parseFloat(m[1]);
        sibling = sibling.nextElementSibling;
      }
      // 再搜父容器的更广范围（限制深度避免匹配到无关价格）
      const parent = indPanel.closest("[class*='industry-pro']") || indPanel.parentElement;
      if (parent) {
        const allText = parent.textContent || "";
        // 取第一个 ¥ 价格（工业品页通常只有一个主价格）
        const m = allText.match(/¥\s*([\d.]+)/);
        if (m) return parseFloat(m[1]);
      }
    }
  } catch (e) {}

  return 0;
}

// 合成一份"页面实时选中"数据
function extractLiveSelection() {
  const specValues = readSelectedSpecValues();
  const price = readCurrentPrice();
  const cart = extractCartSummary();
  const single = !!(cart && cart.itemCount === 1);

  // 单件进价（优先从底部栏推算，与运费同源于购物车，保证成本关系一致）：
  //   单件进价 = 总商品价 / 数量
  //   例如底部栏"已选1款6双 商品价格:¥100.80" → 单件进价 = 100.80/6 = 16.80
  // 价签单价仅作兜底（避免底部栏无数据时退化为 0）
  let unitPrice = 0;
  if (cart && cart.productPrice > 0 && cart.itemCount > 0) {
    unitPrice = cart.productPrice / cart.itemCount;   // 单件进价 = 总商品价 / 数量
  } else if (price > 0) {
    unitPrice = price;                                // 兜底：价签单件价
  }

  // 合理性校验：单件进价离谱（<0.1 或 >10000）或运费异常 → 标可疑，sidepanel 不盲填
  const suspiciousPrice = unitPrice > 0 && (unitPrice < 0.1 || unitPrice > 10000);
  const suspiciousFreight = (cart ? cart.freightPrice : 0) > 10000 || (cart && cart.freightPrice < 0);

  return {
    selectedSpec: specValues.join(" / "),
    specValues,
    price: unitPrice,           // 单件真实进价
    freight: cart ? cart.freightPrice : 0,
    qty: cart ? cart.itemCount : 0,
    singleSelected: single,
    hasSelection: specValues.length > 0 || (cart && cart.itemCount > 0),
    suspiciousPrice,
    suspiciousFreight,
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

// 注入反向联动高亮样式（只注一次）
let _focusStyleInjected = false;
function _ensureFocusStyle() {
  if (_focusStyleInjected) return;
  _focusStyleInjected = true;
  const style = document.createElement("style");
  style.textContent = `
    .ozon-ext-focus {
      outline: 2px dashed #2563eb !important;
      outline-offset: 2px !important;
      background-color: rgba(37, 99, 235, 0.08) !important;
      transition: background-color 0.2s ease;
    }
  `;
  (document.head || document.documentElement).appendChild(style);
}

// 从侧边栏反向点选：在 1688 页面高亮对应 SKU 规格
function focusSkuOnPage(spec) {
  const tokens = parseSpecTokens(spec);
  if (!tokens.length) return false;

  _ensureFocusStyle();

  // 1) 优先高亮新版展开视图 .expand-view-list 里的尺码行（用户可见的真实 SKU 列表）
  //    1688 真实 class 可能带哈希后缀，使用 contains 选择器兜底；文本匹配用整个 item 的 textContent。
  const expandContainers = document.querySelectorAll(
    ".expand-view-list, [class*='expand-view-list'], [class*='expandViewList'], " +
    ".sku-expand-list, [class*='sku-expand-list'], [class*='skuExpandList']"
  );
  for (const container of expandContainers) {
    const items = container.querySelectorAll(
      ".expand-view-item, [class*='expand-view-item'], [class*='expandViewItem'], " +
      ".sku-expand-item, [class*='sku-expand-item'], [class*='skuExpandItem'], " +
      "tr, li, [class*='item']"
    );
    let matched = null;
    let bestScore = 0;
    for (const item of items) {
      // 收集整行所有可见文本（包括 title 属性），避免 title/textContent 二选一漏掉
      const labelEl = item.querySelector(
        ".item-label, [class*='item-label'], [class*='itemLabel'], .sku-name, [class*='skuName'], td"
      );
      const titleTxt = (labelEl?.getAttribute("title") || "").trim();
      const textTxt = (item.textContent || "").trim();
      const txt = titleTxt || textTxt;
      if (!txt) continue;

      const itemTokens = parseSpecTokens(txt);
      // 评分：每个卡片 token 在 itemTokens 里命中一次 +1；同时要求至少命中一个
      let score = 0;
      let anyHit = false;
      for (const t of tokens) {
        if (!t) continue;
        const hit = itemTokens.some((it) => {
          if (!it) return false;
          return it.includes(t) || t.includes(it);
        });
        if (hit) { score++; anyHit = true; }
      }
      item.classList.remove("ozon-ext-focus");
      if (anyHit && score > bestScore) {
        bestScore = score;
        matched = item;
      }
    }
    if (matched) {
      matched.classList.add("ozon-ext-focus");
      matched.scrollIntoView({ block: "center", behavior: "smooth" });
      // 尝试在 1688 页面真正「选中」这个尺码：
      // 1) 优先点行内按钮/可选中元素；2) 如果没有，尝试把数量输入框设为 1 并触发 change
      try {
        const clickable = matched.querySelector(
          "button, [role='button'], [class*='select'], [class*='check'], [class*='radio'], a"
        );
        if (clickable) {
          clickable.click();
        } else {
          // 新版展开视图通常靠数量输入框触发选中：设置 1 件并派发改动事件
          const qtyInput = matched.querySelector("input[type='number'], input[type='text']");
          if (qtyInput) {
            // 先把同容器其他行的数量清空/置 0，避免 1688 认为多个 SKU 同时被选中
            for (const other of items) {
              if (other === matched) continue;
              const otherInput = other.querySelector("input[type='number'], input[type='text']");
              if (otherInput && otherInput.value && otherInput.value !== "0") {
                otherInput.value = "0";
                otherInput.dispatchEvent(new Event("input", { bubbles: true }));
                otherInput.dispatchEvent(new Event("change", { bubbles: true }));
              }
            }
            qtyInput.focus();
            qtyInput.value = "1";
            qtyInput.dispatchEvent(new Event("input", { bubbles: true }));
            qtyInput.dispatchEvent(new Event("change", { bubbles: true }));
          } else {
            matched.click();
          }
        }
      } catch (e) {}
      // 多次延迟推送，确保页面底部栏更新后 sidepanel 能拿到最新价格/运费/数量
      [200, 600, 1200, 2000].forEach((d) => setTimeout(pushLiveSelection, d));
      return true;
    }
  }

  // 2) 兜底：点击 SKU 属性选择器（颜色/尺码按钮）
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
