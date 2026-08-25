// extractors.js — 1688 商品字段提取器
// 优先读 window 上的 JS 数据对象（最完整），DOM 兜底
// 被详情页和搜索页 content script 共享

/**
 * 主入口：从当前 1688 详情页提取完整商品信息
 * 返回标准化 JSON
 */
function extractFullProduct() {
  const data = _readJSData();
  if (data) {
    const merged = _mergeJSData(data);
    if (merged && merged.title) {
      return _postProcessProduct(merged);
    }
  }
  return _postProcessProduct(_extractFromDOM());
}

/**
 * 读 1688 详情页的 JS 数据对象
 * 1688 把商品数据藏在多个 window 变量里，结构因页面版本而异
 */
function _readJSData() {
  const candidates = [
    "window.runParams",
    "window.__INITIAL_STATE__",
    "window.__INIT_DATA__",
    "window.__NEXT_DATA__",
    "window.__NUXT__",
    "window.detail",
    "window._d_cfg_",
    "window.iData",
    "window.appData",
    "window.pageData",
  ];

  for (const path of candidates) {
    try {
      const val = _safeGet(path);
      if (val && typeof val === "object") {
        return val;
      }
    } catch (e) {
      /* continue */
    }
  }

  // 兜底：扫描 <script type="application/json"> 标签找 SSR 数据
  try {
    const scripts = document.querySelectorAll('script[type="application/json"]');
    for (const s of scripts) {
      try {
        const d = JSON.parse(s.textContent || "");
        if (d && typeof d === "object" && Object.keys(d).length > 2) return d;
      } catch (e2) { /* 不是 JSON */ }
    }
  } catch (e) { /* 继续返回 null */ }

  return null;
}

function _safeGet(path) {
  const parts = path.replace("window.", "").split(".");
  let cur = window;
  for (const p of parts) {
    if (cur == null) return null;
    cur = cur[p];
  }
  return cur;
}

/**
 * 合并 JS 数据对象的多个可能路径，输出标准化格式
 */
function _mergeJSData(data) {
  // 1688 runParams 常见结构：data.offer / data.spuOffer / result.offer
  const offer =
    data?.data?.offer ||
    data?.data?.spuOffer ||
    data?.data?.result?.offer ||
    data?.offer ||
    data?.result?.offer ||
    data;

  if (!offer) return null;

  // 先从 JS 数据取 variants（可能不全，1688 常只返回部分 SKU）
  const jsVariants = _pickVariants(offer);

  // 再从 DOM 补充（DOM 表格通常包含页面渲染的全部 SKU）
  const domVariants = _extractVariantsFromDOM();

  // 【虚高过滤】JS 数据已拿到 ≥2 个真实 SKU 时，丢弃 DOM 里笛卡尔积合成的
  // _estimated 虚高组合（那些是"颜色×尺码"全排列，真实页面里很多无货）。
  // 只有 JS 没采到真实 SKU 时，才保留 DOM 的笛卡尔积兜底结果。
  const jsRealCount = (jsVariants || []).filter((v) => !v._estimated).length;
  let filteredDom = domVariants || [];
  if (jsRealCount >= 2) {
    filteredDom = (domVariants || []).filter((v) => !v._estimated);
  }

  const mergedVariants = _mergeVariantLists(jsVariants, filteredDom);

  return {
    title: _pick(offer, ["title", "subject", "offerTitle", "name"]) || "",
    source_url: location.href,
    source_platform: "1688",
    price_cny: _parsePrice(_pick(offer, ["price", "offerPrice", "unitPrice", "priceInfo.price"])),
    price_ladder: _parsePriceLadder(_pick(offer, ["priceInfo", "priceRange", "ladderPrice", "skuPrice"])),
    images: _pickImages(offer),
    specs: _pickSpecs(offer),
    variants: mergedVariants,
    weight_g: _parseWeight(_pick(offer, ["weight", "weightInfo.weight", "logistics.weight", "packageInfo.weight", "grossWeight", "netWeight"])),
    package_size: _pick(offer, ["packageSize", "sizeInfo.size", "logistics.packageSize", "packageInfo.size", "specDimensions", "dimensions"]) || "",
    supplier: _pickSupplier(offer),
    moq: _pick(offer, ["moq", "minOrder", "saleInfo.minOrderQuantity", "beginAmount"]) || 0,
    barcode: _pick(offer, ["barcode", "upc", "ean", "barCode"]) || "",
    brand: _pick(offer, ["brand", "brandName", "attributes.brand"]) || "",
    category: _pick(offer, ["category", "catName", "leafCatName"]) || "",
    description_cn: _pick(offer, ["description", "detailHtml", "descContent"]) || "",
    vat: _guessVat(_pick(offer, ["category", "catName", "leafCatName"]) || ""),
    // 运费模板（方案B骨架：多路径提取，沙箱不可达需用户贴 DUMP 校准）
    freight_tpl: _pickFreight(offer),
    // 商品级预估运费（从底部购物栏抓取，作为 SKU 默认运费）
    freight: _extractFreightFromDOM(),
    _source: "js-data",
  };
}

/**
 * 从 DOM 提取（JS 数据对象失败时兜底）
 */
function _extractFromDOM() {
  // 标题提取 — 必须精确限定在主商品区域，避免抓到"猜你喜欢""看了又看"等推荐区
  const title =
    // 浏览器标签栏标题（最可靠，是页面 <title> 标签内容，通常形如 "商品标题-1688.com"）
    (document.title?.replace(/\s*-\s*1688\.com.*$/i, "").trim() || "") ||
    // 主商品区 h1（限定在详情主体，不在推荐区）
    document.querySelector("main h1[class*='title'], .detail-main h1, .detail-title h1, h1.d-title, h1.title-text, [class*='offer-detail'] h1")?.textContent?.trim() ||
    document.querySelector("h1[class*='title']:not([class*='recommend']):not([class*='related'])")?.textContent?.trim() ||
    document.querySelector("[class*='offer-title']")?.textContent?.trim() ||
    // 兜底：用 og:title 标签
    document.querySelector('meta[property="og:title"]')?.getAttribute("content")?.replace(/\s*-\s*1688\.com.*$/i, "")?.trim() ||
    "";

  // 价格提取 — 同样限定在主商品区
  const priceText =
    document.querySelector(".price-content .value, .mod-detail-price .value, [class*='detail-price'] .value, [class*='price'] [class*='value']")?.textContent?.trim() ||
    document.querySelector(".mod-detail-price .price, [class*='detail-price']")?.textContent?.trim() ||
    // 兜底：从页面 title 中提取 ¥价格
    ((document.title || "").match(/¥([\d.]+)/) || [])[1] ||
    "0";
  const price_cny = _parsePrice(priceText);

  const images = _extractImagesFromDOM();
  const specs = _extractSpecsFromDOM();
  const variants = _extractVariantsFromDOM();
  const weight_g = _extractWeightFromDOM();
  const package_size = _extractPackageSizeFromDOM();
  const supplier =
    document.querySelector(".company-name, .supplier-name, [class*='company'] a, [class*='shop-name']")?.textContent?.trim() ||
    "";

  const moqText =
    document.querySelector(".moq, .min-order, [class*='min-order'], [class*='begin-amount']")?.textContent ||
    "";
  const moq = parseInt((moqText.match(/\d+/) || [0])[0], 10) || 0;

  const descEl = document.querySelector(".detail-desc, .desc-content, [class*='desc-content'], #desc-lazyload");
  const description_cn = descEl?.textContent?.trim()?.slice(0, 5000) || "";

  // 商品级运费：从底部购物栏/页面文本抓取「另需运费(预估): ¥X」
  const freight = _extractFreightFromDOM();

  // 给没有独立 SKU 图的 variant 默认填充商品主图，保证 sidepanel 卡片能显示图
  if (variants.length && images.length) {
    for (const v of variants) {
      if (!v.image) v.image = images[0];
    }
  }

  return {
    title,
    source_url: location.href,
    source_platform: "1688",
    price_cny,
    price_ladder: [],
    images,
    specs,
    variants,
    weight_g,
    package_size,
    supplier,
    moq,
    barcode: "",
    brand: _extractBrandFromSpecs(specs),
    category: "",
    description_cn,
    freight,
    _source: "dom",
  };
}

// 从 1688 详情页 DOM 提取商品级运费（底部购物栏「另需运费(预估): ¥X」）
function _extractFreightFromDOM() {
  // 1) 先找包含「另需运费」的最小容器
  const candidates = [];
  const selectors = [
    "[class*='sku-info-summary']",
    "[class*='sku-summary']",
    "[class*='sku-bar']",
    "[class*='bottom-bar']",
    ".offer-bottom-bar",
    "#J_SkuSummary",
    ".module-sku .sku-info-summary",
  ];
  for (const sel of selectors) {
    try {
      const els = document.querySelectorAll(sel);
      for (const el of els) {
        const t = el.textContent || "";
        if (/另需运费|商品价格|已选/i.test(t)) {
          candidates.push(el);
        }
      }
    } catch (e) {}
  }
  // 2) 从候选元素文本解析
  for (const el of candidates) {
    const t = (el.textContent || "").replace(/\s+/g, " ").trim();
    const m = t.match(/另需运费\s*[(（]?\s*预估\s*[)）]?\s*[：:]\s*[¥￥]?\s*([\d.]+)/i)
      || t.match(/运费\s*[(（]?\s*预估\s*[)）]?\s*[：:]\s*[¥￥]?\s*([\d.]+)/i)
      || t.match(/运费\s*[¥￥]?\s*([\d.]+)/i);
    if (m) {
      const v = parseFloat(m[1]);
      if (v > 0 && v < 10000) return v;
    }
  }
  // 3) 兜底：TreeWalker 找文本节点
  try {
    const walker = document.createTreeWalker(
      document.body,
      NodeFilter.SHOW_TEXT,
      { acceptNode: (n) => /另需运费|运费\s*预估/i.test(n.textContent) ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT }
    );
    while (walker.nextNode()) {
      const parent = walker.currentNode.parentElement;
      if (!parent) continue;
      const t = (parent.textContent || "").replace(/\s+/g, " ").trim();
      const m = t.match(/另需运费\s*[(（]?\s*预估\s*[)）]?\s*[：:]\s*[¥￥]?\s*([\d.]+)/i)
        || t.match(/运费\s*[(（]?\s*预估\s*[)）]?\s*[：:]\s*[¥￥]?\s*([\d.]+)/i)
        || t.match(/运费\s*[¥￥]?\s*([\d.]+)/i);
      if (m) {
        const v = parseFloat(m[1]);
        if (v > 0 && v < 10000) return v;
      }
    }
  } catch (e) {}
  return 0;
}

function _pick(obj, paths) {
  for (const p of paths) {
    const parts = p.split(".");
    let cur = obj;
    let ok = true;
    for (const part of parts) {
      if (cur == null || typeof cur !== "object") {
        ok = false;
        break;
      }
      cur = cur[part];
    }
    if (ok && cur != null && cur !== "") return cur;
  }
  return null;
}

// 判断一段文本是否只是库存/价格/数量信息，而不是规格名
function _looksLikeStockOrPriceRow(text) {
  if (!text || text.length < 2) return true;
  const t = text.replace(/\s+/g, "");
  // 纯数字+件/个/套/库存/可售
  if (/^[\d,]+(件|个|套|库存|可售)?$/.test(t)) return true;
  // 只有价格
  if (/^[\d.]+$/.test(t)) return true;
  if (/^(¥|￥)?[\d.]+$/.test(t)) return true;
  return false;
}

// 判断一行文本是否只是库存/价格/数量汇总（用于过滤 SKU 表格中的汇总行）
function _rowIsStockOrPriceSummary(rowText) {
  if (!rowText) return true;
  const t = rowText.replace(/\s+/g, "");
  // 整行只剩 "库存N件" / "¥15.5" / "15.5" / "498件" 等
  if (/^(库存|可售|存货)?\d+[件个套]?(库存|可售|存货)?$/.test(t)) return true;
  if (/^(¥|￥)?\d+(\.\d+)?$/.test(t)) return true;
  if (/^\d+(\.\d+)?(元)?$/.test(t)) return true;
  return false;
}

// 清洗规格文本：去掉营销长描述、尺码前后的冗余形容词
function _cleanSpecToken(text) {
  if (!text) return "";
  let s = String(text).trim();
  // 去掉 "前显胸大-后秀性感" / "前显胸大-后秀性感大露背" 这类营销后缀
  s = s.replace(/[\s\-—_]+前显.*?(后秀|性感|聚拢|舒适|无痕|美背|露背).*?$/g, "");
  // 去掉 "库存N件"
  s = s.replace(/库存\d+[件个套]?/g, "");
  // 去掉纯价格
  s = s.replace(/(¥|￥)\s*[\d.]+/g, "");
  // 去掉首尾常见垃圾词
  s = s.replace(/^(规格|型号|款式|颜色|尺码|尺寸|货号)[:：]/, "");
  return s.trim();
}

/**
 * 统一规格文本格式（解决"规格串了"根因）
 * 各来源的 spec 格式不一致：
 *   - JS 数据: "红色 / XL"（无前缀）
 *   - DOM 笛卡尔积: "颜色:红色 / 尺码:XL"（带维度前缀）
 *   - ant-table: "红色 / XL" 或带前缀
 * 归一化规则：去维度前缀、统一全角/半角分隔符、去包裹符号、去多余空格
 * 输出统一为 "红色 / XL"（纯取值，顺序保留）
 * 这样同一 SKU 无论来自哪个来源，归一化后 key 一致，去重/匹配才可靠。
 */
function _normalizeSpec(spec) {
  if (spec == null) return "";
  let s = String(spec).trim();
  if (!s) return "";
  // 统一全角/半角分隔符
  s = s.replace(/[｜|、，,;；]+/g, "/");
  const tokens = s.split("/").map((t) => {
    let x = t.trim();
    // 去掉 "颜色:红色" / "颜色：红色" 维度前缀
    x = x.replace(/^[^:：]*[:：]\s*/, "");
    // 去掉 【】[] () 包裹
    x = x.replace(/[【】[\]()（）]/g, "");
    // 清洗营销后缀、库存、价格
    x = _cleanSpecToken(x);
    // 压掉内部多余空格
    x = x.replace(/\s+/g, " ").trim();
    return x;
  }).filter(Boolean);
  return tokens.join(" / ");
}

// 判断 spec 是否像颜色维度（只取值，不含前缀）
function _looksLikeColorSpec(specText) {
  if (!specText) return false;
  const colorWords = /^(肤色|黑色|白色|咖色|红色|蓝色|绿色|黄色|紫色|粉色|灰色|棕色|褐色|橙色|米色|金色|银色|彩色|多色|纯色|透明|花色|图案)$/;
  // 包含常见颜色字且不含尺码数字
  if (colorWords.test(specText)) return true;
  if (/[黑白红蓝绿黄紫粉灰棕褐橙米金银]|纯色|花色|肤色|咖色/.test(specText) && !/[SMLXL]|\d{2,}/.test(specText)) {
    return true;
  }
  return false;
}

// 宽松判断：只要文本里出现颜色词（可带前后缀），就认为是颜色相关
function _containsColorWord(text) {
  if (!text) return false;
  return /[黑白红蓝绿黄紫粉灰棕褐橙米金银]|纯色|花色|肤色|咖色/.test(text);
}

// 判断 spec 是否像尺码维度
function _looksLikeSizeSpec(specText) {
  if (!specText) return false;
  // 尺码特征：S/M/L/XL/XXL/XXXL 或 数字+码/杯 等
  if (/\b(S|M|L|XL|XXL|XXXL|XS|XXS)\b/.test(specText)) return true;
  if (/\d{2,}\s*[\/\-]\s*\d+[A-Z]?/.test(specText)) return true;
  if (/[码号尺]/.test(specText) && /\d/.test(specText)) return true;
  return false;
}

// 从页面顶部颜色/颜色分类区提取颜色维度（名称 + 图片）
function _extractColorOptionsFromDOM() {
  const colors = [];
  const seen = new Set();

  // 优先：标准颜色列表容器
  const selectors = [
    "[class*='color-list']",
    "[class*='colorList']",
    "[class*='color-sku']",
    "[class*='sku-color']",
    "[class*='prop'][class*='color']",
    "[class*='sku-prop'][class*='color']",
    "[class*='sku'][class*='color']",
  ];
  for (const sel of selectors) {
    const container = document.querySelector(sel);
    if (!container) continue;
    const items = container.querySelectorAll("[data-value], [data-color], .item, li, span, div[role='button']");
    for (const item of items) {
      const text = (item.textContent || "").trim();
      const imgEl = item.querySelector("img");
      const imgSrc = imgEl?.getAttribute("src") || imgEl?.getAttribute("data-src") || imgEl?.getAttribute("data-lazyload-src") || "";
      if (!text || text.length > 30 || text.includes("¥") || seen.has(text)) continue;
      seen.add(text);
      colors.push({ name: text, image: _normalizeImgUrl(imgSrc) });
    }
    if (colors.length >= 2) return colors;
  }

  // 兜底：扫描「颜色/颜色分类」标签，取同容器内的选项
  for (const label of document.querySelectorAll("[class*='prop-name'], [class*='attr-name'], label, dt, .name, [class*='title']")) {
    const t = (label.textContent || "").trim();
    if (!/颜色|颜色分类|colour|color/i.test(t)) continue;
    const container = label.closest("[class*='prop'], [class*='attr'], [class*='sku']") || label.parentElement;
    if (!container) continue;
    const items = container.querySelectorAll("[data-value], [data-color], .item, li, span, img, div[role='button']");
    for (const item of items) {
      const text = (item.textContent || "").trim();
      const imgEl = item.tagName === "IMG" ? item : item.querySelector("img");
      const imgSrc = imgEl?.getAttribute("src") || imgEl?.getAttribute("data-src") || imgEl?.getAttribute("data-lazyload-src") || "";
      if (!text || text.length > 30 || text === t || text.includes("¥") || seen.has(text)) continue;
      seen.add(text);
      colors.push({ name: text, image: _normalizeImgUrl(imgSrc) });
    }
    if (colors.length >= 2) return colors;
  }

  return colors;
}

// 从 1688 新版「展开式 SKU 列表」提取当前可见 SKU
// 截图结构：.expand-view-list > .expand-view-item，
// 每个 item 含 .item-label（规格名，带 title 属性）、.item-price-stock（价格/库存）
// 这是用户当前选中颜色下可见的真实购买选项，优先级高于完整 ant-table 组合表。
function _extractExpandViewSkus() {
  const variants = [];
  const seen = new Set();

  const containers = document.querySelectorAll(
    ".expand-view-list, [class*='expand-view-list'], [class*='expandViewList']"
  );
  for (const container of containers) {
    const items = container.querySelectorAll(
      ".expand-view-item, [class*='expand-view-item'], [class*='expandViewItem']"
    );
    for (const item of items) {
      const labelEl = item.querySelector(".item-label, [class*='item-label'], [class*='itemLabel']");
      const spec = (labelEl?.getAttribute("title") || labelEl?.textContent || "").trim();
      if (!spec || _rowIsStockOrPriceSummary(spec)) continue;
      const normSpec = _normalizeSpec(spec);
      if (!normSpec || seen.has(normSpec)) continue;
      seen.add(normSpec);

      const itemText = item.textContent || "";

      // 价格：优先第一个含 ¥ 的 .item-price-stock
      let price = 0;
      const priceEls = item.querySelectorAll(".item-price-stock, [class*='item-price-stock']");
      for (const el of priceEls) {
        const pm = (el.textContent || "").match(/¥\s*([\d.]+)/);
        if (pm) { price = parseFloat(pm[1]); break; }
      }
      if (!price) {
        const pm = itemText.match(/¥\s*([\d.]+)/);
        if (pm) price = parseFloat(pm[1]);
      }

      // 库存
      let stock = 0;
      const sm = itemText.match(/库存\s*(\d[\d,]*)/);
      if (sm) stock = parseInt(sm[1].replace(/,/g, ""), 10) || 0;

      variants.push({
        sku_id: _stableSkuId(normSpec),
        spec,
        spec_text: normSpec,
        price,
        stock,
        weight: 0,
        image: "",
        price_ladder: [],
        _source: "expand-view",
      });
    }
  }

  return variants;
}

// 把尺码 SKU 表格按页面顶部颜色选择器合并成「颜色主规格 SKU」
// 1688 某些商品视觉上是「顶部颜色选择器 + 下方尺码范围表」，用户只把颜色当主 SKU，
// 尺码作为该颜色下的可选范围。因此生成 colorOptions.length 个 SKU，
// 每个 SKU 的 spec 为「颜色:颜色名 / 尺码:XL/S/M/L...」，价格/库存合并。
function _combineColorWithSizeVariants(colorOptions, sizeVariants) {
  if (!colorOptions || !colorOptions.length || !sizeVariants || !sizeVariants.length) return sizeVariants || [];

  // 颜色 × 尺码 笛卡尔积：每个组合生成一个独立 SKU
  const combined = [];
  for (const color of colorOptions) {
    for (const sv of sizeVariants) {
      const sizePart = (sv.spec_text || sv.spec || "").replace(/^颜色[^:：]*[:：]\s*/i, "").replace(/^尺码[^:：]*[:：]\s*/i, "").trim();
      const spec = sizePart ? `${color.name} / ${sizePart}` : color.name;
      const normSpec = _normalizeSpec(spec);
      if (!normSpec) continue;
      combined.push({
        sku_id: _stableSkuId(normSpec),
        spec,
        spec_text: normSpec,
        price: sv.price || 0,
        stock: sv.stock || 0,
        weight: sv.weight || 0,
        image: _normalizeImgUrl(color.image || sv.image || ""),
        price_ladder: sv.price_ladder || [],
      });
    }
  }
  return combined;
}

// 清洗尺码营销后缀：'S 32/70AB杯 前显胸大-后秀性感大露背' -> 'S 32/70AB杯'
function _stripMarketingSuffix(sizeText) {
  if (!sizeText) return sizeText;
  // 含 '杯' 的文胸类：保留到 '杯' 字为止（杯字后是营销描述）
  const cup = sizeText.match(/^.*?杯/);
  if (cup) return cup[0].trim();
  // 普通尺码：保留开头的 S/M/L/XL + 数字/字母部分，去掉中文营销后缀
  const m = sizeText.match(/^([SMLXL]+\s*[\d./A-Za-z]*)/i);
  if (m) return m[1].trim();
  // 兜底：去掉第一个中文字符及其后的所有内容
  const cjk = sizeText.match(/^([^\u4e00-\u9fa5]+)/);
  return cjk ? cjk[1].trim() : sizeText;
}

// 基于归一化 spec 生成稳定 sku_id（解决"价格错位"根因）
// 兜底路径没有真实 skuId 时，用 spec 的稳定 hash 代替 combo_i，
// 保证同一规格每次采集 id 一致，sidepanel 联动/输入框 key 才不会串位。
function _stableSkuId(spec) {
  const s = _normalizeSpec(spec);
  let h = 0;
  for (let i = 0; i < s.length; i++) {
    h = (h * 31 + s.charCodeAt(i)) >>> 0;
  }
  return "spec_" + h.toString(16);
}

function _parsePrice(val) {
  if (val == null) return 0;
  if (typeof val === "number") return val;
  if (typeof val === "string") {
    const m = val.match(/(\d+(?:\.\d+)?)/);
    return m ? parseFloat(m[1]) : 0;
  }
  if (Array.isArray(val) && val.length) {
    const first = val[0];
    if (typeof first === "object") {
      return _parsePrice(first.price || first.beginPrice || first.value);
    }
    return _parsePrice(first);
  }
  if (typeof val === "object") {
    return _parsePrice(val.price || val.beginPrice || val.min || val.value);
  }
  return 0;
}

function _parsePriceLadder(val) {
  if (!val) return [];
  // 字符串（如 "2件起批 ¥14.5；10件起批 ¥13.0"）也能解析为多档
  if (typeof val === "string") {
    const out = [];
    const tierRe = /(\d+)\s*件?\s*起批[^\d]*?([\d.]+)|(?:≥|大于|>=|以上)\s*(\d+)[^\d]*?([\d.]+)/g;
    let m;
    while ((m = tierRe.exec(val))) {
      const qty = parseInt(m[1] || m[3], 10);
      const pr = parseFloat(m[2] || m[4]);
      if (qty && pr) out.push({ min_quantity: qty, price: pr });
    }
    return out;
  }
  if (Array.isArray(val)) {
    return val.map((item) => ({
      min_quantity: item.min || item.quantity || item.beginAmount || 0,
      price: _parsePrice(item.price || item.beginPrice || item.value),
    }));
  }
  if (typeof val === "object") {
    const ranges = val.priceRangeList || val.ranges || val.ladder;
    if (Array.isArray(ranges)) return _parsePriceLadder(ranges);
  }
  return [];
}

function _pickImages(offer) {
  const result = [];
  const push = (url) => {
    const n = _normalizeImgUrl(url);
    if (n && _looksLikeProductImage(n) && !result.includes(n)) result.push(n);
  };

  // ===== 1) JS 数据主图册（最干净，优先）=====
  const galleryCandidates = [
    offer?.images,
    offer?.imageList,
    offer?.imgs,
    offer?.picList,
    offer?.imageUrls,
  ];
  for (const c of galleryCandidates) {
    if (Array.isArray(c) && c.length) {
      for (const img of c) {
        if (typeof img === "string") push(img);
        else if (typeof img === "object") {
          push(img.fullPath || img.url || img.src || img.originUrl || img.full || img.bigUrl || img.originalUrl);
        }
      }
      break;
    }
  }

  // ===== 2) DOM 主图区（严格限定：只收左侧主图轮播/缩略图区域）=====
  // 1688 主图区特征：左侧大图 + 底部缩略图条，class 通常含 gallery/thumb/main/dt-tab
  const mainGallerySelectors = [
    ".detail-gallery .dt-main-img img",       // 左侧主图大图
    ".detail-gallery .thumb-list img",         // 底部缩略图条
    "#dt-tab img",                             // 旧版主图 tab
    ".gallery .thumb-list img",
    "[class*='detail-gallery'] img[src*='alicdn.com']",
    "[class*='main-img'] img",
    "[class*='dt-tab'] img",
    // 1688 新版主图容器
    ".offer-detail-left img[src*='alicdn.com']",
    "[class*='offer-image'] img",
  ].join(", ");
  document.querySelectorAll(mainGallerySelectors).forEach((img) => {
    push(img.getAttribute("data-src") || img.getAttribute("src") || img.getAttribute("data-lazyload-src"));
  });

  // ===== 3) 详情描述区图（严格限制，最多2张，且必须像商品照）=====
  // 截图1问题：详情区大量营销推广图（带"电焊专用""加绒""牛皮"大红黑字水印）
  // 这些图对 Ozon 上架无用。这里只收明显是"商品实拍"的图，上限 2 张
  if (result.length < 5) { // 主图区已经够多就不补了
    const descImgs = [];
    const descSelectors = [
      ".detail-desc img",
      ".desc-content img",
      "#desc-lazyload img",
      "[class*='desc-content'] img",
    ].join(", ");
    document.querySelectorAll(descSelectors).forEach((img) => {
      const src = img.getAttribute("data-src") || img.getAttribute("src") || "";
      const url = _normalizeImgUrl(src);
      // 详情图额外过滤：必须是 alicdn 大图（排除推广 banner）
      if (url && _looksLikeProductImage(url) && /alicdn\.com.*_(\d{3,}x\d{3,})/.test(url)) {
        descImgs.push(url);
      }
    });
    // 最多补 2 张详情图
    for (const u of descImgs.slice(0, 2)) {
      push(u);
    }
  }

  // ===== 4) og:image 兜底 =====
  if (result.length === 0) {
    const og = document.querySelector('meta[property="og:image"]')?.getAttribute("content");
    if (og) push(og);
  }

  return result.slice(0, 12);
}

// 判断 URL 是否像"商品主图"而非页面图标/碎片
function _looksLikeProductImage(url) {
  if (!/alicdn\.com|1688\.com|taobao\.com|tbcdn\.cn/i.test(url)) return false;
  // 排除图标/箭头/logo/广告/关闭按钮等
  if (/(icon|logo|arrow|btn|sprite|avatar|banner|_ad_|close|triangle|corner)/i.test(url)) return false;
  // 1688 主图通常是 jpg/png/webp；排除 _40x40 / _20x20 这类极小尺寸缩略图（多为图标）
  if (/_\d{1,3}x\d{1,3}\./.test(url) && !/_\d{3,}x\d{3,}/.test(url)) return false;
  return true;
}

function _normalizeImgUrl(url) {
  if (!url) return "";
  if (url.startsWith("//")) return "https:" + url;
  if (url.startsWith("/")) return "https://detail.1688.com" + url;
  if (!url.startsWith("http")) return "";
  return url;
}

function _pickSpecs(offer) {
  const specs = {};
  const candidates = [
    offer?.attributes,
    offer?.props,
    offer?.propsList,
    offer?.productAttribute,
    offer?.detailAttrs,
    offer?.saleProps,
  ];
  for (const c of candidates) {
    if (Array.isArray(c)) {
      for (const attr of c) {
        const name = attr.name || attr.attrName || attr.key || attr.attributeName;
        const value = attr.value || attr.valueText || attr.attrValue || attr.valueTextList?.[0] || "";
        if (name && value) {
          specs[String(name).slice(0, 50)] = Array.isArray(value) ? value.join(", ") : String(value).slice(0, 200);
        }
      }
      if (Object.keys(specs).length > 0) return specs;
    } else if (c && typeof c === "object") {
      for (const [k, v] of Object.entries(c)) {
        if (k && v != null) specs[String(k).slice(0, 50)] = String(v).slice(0, 200);
      }
      if (Object.keys(specs).length > 0) return specs;
    }
  }
  return specs;
}

function _pickVariants(offer) {
  const variants = [];
  // 1688 把 SKU 信息藏在不同路径下，按概率依次尝试
  const skuList = offer?.skuList
    || offer?.skus
    || offer?.skuInfo?.skuList
    || offer?.saleProp?.skuList
    || offer?.skuPropList
    || offer?.colorSkuList
    || offer?.specSkuList
    || offer?.skuMap && Object.values(offer.skuMap)
    || offer?.skuPriceList
    || offer?.skuCore?.skuList
    // 1688 新版常见嵌套路径
    || offer?.skuModel?.skus
    || offer?.data?.skuList
    || offer?.data?.skus
    || offer?.result?.skuList;
  if (Array.isArray(skuList) && skuList.length) {
    for (const sku of skuList) {
      const rawSpec = sku.spec || sku.specAttrs || sku.properties || sku.skuName || "";
      const normSpec = _normalizeSpec(rawSpec);
      const rawId = sku.skuId || sku.id || sku.sku_id || "";
      variants.push({
        sku_id: String(rawId || _stableSkuId(normSpec)),
        spec: rawSpec,
        spec_text: normSpec,
        price: _parsePrice(sku.price || sku.beginPrice || sku.salePrice),
        stock: sku.quantity || sku.canBookCount || sku.stock || sku.inv || 0,
        image: _normalizeImgUrl(sku.image || sku.imgUrl || sku.skuImg || sku.picUrl || ""),
        price_ladder: _parsePriceLadder(sku.priceLadder || sku.ladderPrice || sku.priceInfo),
      });
    }
    if (variants.length) return variants;
  }

  // JS 数据对象无 SKU 时，尝试从 saleProps 列表（颜色×尺码组合）合成
  const saleProps = offer?.saleProps || offer?.skuProps || offer?.propsList || [];
  if (Array.isArray(saleProps) && saleProps.length) {
    let combos = [[]];
    for (const prop of saleProps) {
      const values = Array.isArray(prop.values) ? prop.values :
                     Array.isArray(prop.valueTextList) ? prop.valueTextList : [];
      const propName = prop.name || prop.attrName || "";
      const newCombos = [];
      for (const combo of combos) {
        for (const v of values) {
          const vText = typeof v === "object" ? (v.valueText || v.name || v.value) : v;
          newCombos.push([...combo, `${propName}:${vText}`]);
        }
      }
      combos = newCombos.length ? newCombos : combos;
    }
    combos.forEach((specArr) => {
      const spec = specArr.join(" / ");
      const normSpec = _normalizeSpec(spec);
      variants.push({
        sku_id: _stableSkuId(normSpec),
        spec,
        spec_text: normSpec,
        price: 0,
        stock: 0,
        image: "",
        _estimated: true, // 笛卡尔积合成，可能包含无货组合（虚高）
      });
    });
  }

  // 最后尝试：递归搜索 offer 对象中任何包含 spec/price/skuId 的数组
  if (!variants.length && offer && typeof offer === "object") {
    const found = _deepFindSkuArrays(offer, 0);
    if (found.length) return found;
  }

  return variants;
}

/**
 * 递归搜索对象中像 SKU 数组的字段（maxDepth=4 防无限循环）
 */
function _deepFindSkuArrays(obj, depth) {
  if (depth > 4 || !obj || typeof obj !== "object") return [];
  const results = [];
  for (const key of Object.keys(obj)) {
    const val = obj[key];
    if (Array.isArray(val) && val.length >= 2) {
      const first = val[0];
      if (first && typeof first === "object") {
        const hasSkuField = Object.keys(first).some(k => /spec|price|skuId|sku_id|skuName/i.test(k));
        if (hasSkuField) {
          for (const item of val) {
            if (!item || typeof item !== "object") continue;
            const rawSpec = item.spec || item.specAttrs || item.properties || item.skuName || "";
            const normSpec = _normalizeSpec(rawSpec);
            const rawId = item.skuId || item.id || item.sku_id || "";
            results.push({
              sku_id: String(rawId || _stableSkuId(normSpec)),
              spec: rawSpec,
              spec_text: normSpec,
              price: _parsePrice(item.price || item.beginPrice || item.salePrice),
              stock: item.quantity || item.stock || 0,
              image: _normalizeImgUrl(item.image || item.imgUrl || ""),
            });
          }
          if (results.length) return results;
        }
      }
    }
    if (val && typeof val === "object" && !Array.isArray(val)) {
      const sub = _deepFindSkuArrays(val, depth + 1);
      if (sub.length) return sub;
    }
  }
  return results;
}

// 取 variant 的归一化唯一键（解决"规格串了"根因）
// 优先 spec_text（已归一化），其次原始 spec 归一化，最后 sku_id
function _variantKey(v) {
  if (v && v.spec_text) return v.spec_text;
  if (v && v.spec) {
    const n = _normalizeSpec(v.spec);
    if (n) return n;
  }
  return String((v && v.sku_id) || "").trim();
}

/**
 * 合并两条 SKU 列表（JS 数据 + DOM），去重后返回完整列表
 * 关键修复：
 *  1) 用归一化 spec 做 key，同规格不同格式（"红色 / XL" vs "颜色:红色 / 尺码:XL"）能正确合并
 *  2) 价格以 JS 为准（JS 数据更可靠），DOM 只补缺 —— 解决"价格错位"
 *  3) 图片/库存/阶梯价/原始 spec 缺失时互相补充
 */
function _mergeVariantLists(jsList, domList) {
  if (!jsList || !jsList.length) return domList || [];
  if (!domList || !domList.length) return jsList;

  const map = new Map(); // key -> variant

  // 先入 JS 数据（可信度高，带真实 skuId/价格）
  for (const v of jsList) {
    const key = _variantKey(v);
    if (!key) continue;
    if (!map.has(key)) {
      map.set(key, { ...v, _source: "js" });
    } else {
      const existing = map.get(key);
      if ((v.price || 0) > (existing.price || 0)) existing.price = v.price;
    }
  }

  // 再入 DOM 数据（补图片/库存/阶梯价/规格细节，价格只在 JS 缺失时补）
  for (const v of domList) {
    const key = _variantKey(v);
    if (!key) continue;
    if (map.has(key)) {
      const existing = map.get(key);
      if (v.image && !existing.image) existing.image = v.image;
      if (v.stock && !existing.stock) existing.stock = v.stock;
      if (v.price_ladder && v.price_ladder.length && (!existing.price_ladder || !existing.price_ladder.length)) existing.price_ladder = v.price_ladder;
      if ((!existing.price || existing.price === 0) && v.price) existing.price = v.price;
      if (v.spec && (!existing.spec || v.spec.length > existing.spec.length)) existing.spec = v.spec;
      if (existing._source === "js") existing._source = "merged";
    } else {
      map.set(key, { ...v, _source: "dom" });
    }
  }

  return [...map.values()];
}

function _parseWeight(val) {
  if (!val) return 0;
  if (typeof val === "number") return val > 100 ? val : val * 1000;
  const m = String(val).match(/(\d+(?:\.\d+)?)/);
  if (!m) return 0;
  const num = parseFloat(m[1]);
  const s = String(val);
  if (/kg|кг|千克/i.test(s)) return num * 1000;
  return num; // 默认按 g
}

function _pickSupplier(offer) {
  const supplier = offer?.supplier || offer?.seller || offer?.shopInfo || offer?.company;
  if (!supplier) return "";
  if (typeof supplier === "string") return supplier;
  return supplier.companyName || supplier.name || supplier.memberName || supplier.shopName || "";
}

function _extractImagesFromDOM() {
  const images = [];
  const push = (url) => {
    const n = _normalizeImgUrl(url);
    if (n && _looksLikeProductImage(n) && !images.includes(n)) images.push(n);
  };

  // ===== 主图区（严格限定，只收干净商品照）=====
  const mainSelectors = [
    ".detail-gallery .dt-main-img img",
    ".gallery .thumb-list img",
    "[class*='thumb-item'] img",
    "[class*='detail-gallery'] img[src*='alicdn.com']",
    ".offer-detail-left img[src*='alicdn.com']",
    "#dt-tab img",
    "[class*='main-img'] img",
  ].join(", ");
  document.querySelectorAll(mainSelectors).forEach((img) => {
    push(img.getAttribute("data-src") || img.getAttribute("src") || img.getAttribute("data-lazyload-src"));
  });

  // ===== 详情描述区（最多补2张，必须是大尺寸商品实拍图）=====
  // 不再全量抓取详情区——那里大量是营销推广图（带大字水印的 banner）
  if (images.length < 5) {
    let descCount = 0;
    const descSelectors = [".detail-desc img", ".desc-content img", "#desc-lazyload img"].join(", ");
    document.querySelectorAll(descSelectors).forEach((img) => {
      if (descCount >= 2) return; // 最多 2 张
      const src = img.getAttribute("data-src") || img.getAttribute("src") || "";
      const url = _normalizeImgUrl(src);
      // 只收 alicdn 大尺寸图（_600x600 或更大），过滤推广小 banner
      if (url && /alicdn\.com.*_(\d{3,}x\d{3,})/.test(url)) {
        push(url);
        descCount++;
      }
    });
  }

  // og:image 兜底
  if (images.length === 0) {
    const og = document.querySelector('meta[property="og:image"]')?.getAttribute("content");
    if (og) push(og);
  }

  return images.slice(0, 12);
}

/**
 * 从 table 的一行提取所有 key-value 对。
 * 兼容 2 列（key|value）和 4/6 列（key|value|key|value...）布局，
 * 1688 新版商品属性表常用 4 列：款式/大露背 | 面料名称/锦纶。
 */
function _extractPairsFromRow(tr) {
  const pairs = [];
  const cells = [...tr.querySelectorAll("td, th")].filter((c) => c && c.textContent != null);
  // 去掉行首/行尾空白单元格
  while (cells.length && !(cells[0].textContent || "").trim()) cells.shift();
  while (cells.length && !(cells[cells.length - 1].textContent || "").trim()) cells.pop();

  if (cells.length < 2) return pairs;

  // 3 列特殊处理：常见 [参数项, 参数值, 单位] 或 [标题, key, value]
  // 优先按 "第1列像 header / 后两列像 key-value" 识别
  if (cells.length === 3) {
    const c0 = (cells[0].textContent || "").trim();
    const c1 = (cells[1].textContent || "").trim();
    const c2 = (cells[2].textContent || "").trim();
    if (c1 && c2 && c1 !== c2 && c1.length < 30 && c2.length < 200) {
      // 若第1列是空/短/通用标题，则取 (c1,c2)
      if (!c0 || c0.length <= 4 || /项目|参数|属性|item|property/i.test(c0)) {
        pairs.push([c1, c2]);
        return pairs;
      }
    }
  }

  // 偶数列：按 (0,1),(2,3)... 成对提取
  for (let i = 0; i + 1 < cells.length; i += 2) {
    const k = (cells[i].textContent || "").trim();
    const v = (cells[i + 1].textContent || "").trim();
    if (k && v && k !== v && k.length < 30 && v.length < 200) {
      pairs.push([k, v]);
    }
  }
  return pairs;
}

function _extractSpecsFromDOM() {
  const specs = {};

  // ===== 模式 A：标准 td/th 结构（支持 2/4/6 列 key-value 布局）=====
  const tdRows = document.querySelectorAll(
    ".attrs table tr, .attribute-list tr, [class*='attr-list'] tr, .obj-level3-content tr, .attribute-content tr, [class*='ant-table-tbody'] tr"
  );
  for (const tr of tdRows) {
    for (const [k, v] of _extractPairsFromRow(tr)) {
      specs[k] = v;
    }
  }
  if (Object.keys(specs).length > 0) return specs;

  // ===== 模式 B：1688 新版 — 规格参数表用 div.module-od-attribute 嵌套结构 =====
  // 每个属性是一个容器，里面 key 和 value 可能是 sibling 或独立 div
  const attrBlocks = document.querySelectorAll(
    "[class*='attribute-list'] > *, .module-od-attribute > *, [class*='spec-list'] > *, [class*='attr-list'] > *"
  );
  for (const block of attrBlocks) {
    const k = block.querySelector("[class*='key'], [class*='name'], dt")?.textContent?.trim() ||
              block.children[0]?.textContent?.trim() || "";
    const v = block.querySelector("[class*='value'], dd")?.textContent?.trim() ||
              block.children[1]?.textContent?.trim() || "";
    if (k && v && k !== v && k.length < 30) specs[k] = v;
  }
  if (Object.keys(specs).length > 0) return specs;

  // ===== 模式 C：兜底扫描所有 table，但排除明显是 SKU 价格表的 =====
  for (const table of document.querySelectorAll("table")) {
    const headerText = (table.querySelector("thead")?.textContent || table.rows[0]?.textContent || "").trim();
    // SKU 表特征：含价格/库存/批发/数量等列，跳过
    if (/价格|单价|批发价|库存|数量|起批|件数|¥/.test(headerText)) continue;
    for (const tr of table.querySelectorAll("tr")) {
      for (const [k, v] of _extractPairsFromRow(tr)) {
        if (/价格|单价|库存|数量|起批|¥/.test(k)) continue;
        specs[k] = v;
      }
    }
    if (Object.keys(specs).length >= 3) break; // 已拿到足够属性
  }
  if (Object.keys(specs).length > 0) return specs;

  // ===== 模式 D：key/value 分行（无 td 结构）=====
  // 从所有 tr 中找，key 是单独一行的下一个 tr 是 value
  const allTrs = [...document.querySelectorAll("table tr")];
  for (let i = 0; i < allTrs.length - 1; i++) {
    const trKey = allTrs[i];
    const trVal = allTrs[i + 1];
    const kText = trKey.textContent?.trim() || "";
    const vText = trVal.textContent?.trim() || "";
    // key 行特征：内容短（<20字）+ 下一行有数字/英文/中文描述（>5字）
    if (kText && vText && kText.length < 30 && vText.length > 3 &&
        /[a-zA-Z一-龥]/.test(kText) && !kText.includes("¥") && !kText.includes("库存")) {
      // 避免重复
      if (!specs[kText]) specs[kText] = vText.slice(0, 200);
    }
  }

  return specs;
}

// ====== 从 Ant Design Table 的 React Fiber 提取完整 dataSource ======
// 1688 新版 SKU 表格是 ant-table，虚拟滚动导致 DOM 里 tbody 为空，
// 但 React 内部 state.dataSource 持有全部行（不受渲染影响）。
// 遍历 fiber 树找到带 dataSource 数组的节点，即可拿全 11 个 SKU。
function _extractAntTableDataSource(startElOverride) {
  // 候选起点：标准 .ant-table 容器 / thead / cell / 工业品(industry-pro)表格 / 任意 table
  // 1688 工业品频道用 industry-pro- 前缀 class，容器不一定是标准 .ant-table，
  // 所以起点放宽到 thead/cell/table，再沿 fiber 链双向找 dataSource。
  // 优先使用调用方已选中的 SKU 表（避免误用规格参数表的 fiber）。
  const startEl =
    startElOverride ||
    document.querySelector(".ant-table") ||
    document.querySelector(".ant-table-thead") ||
    document.querySelector(".ant-table-cell") ||
    document.querySelector("[class*='industry-pro'] table") ||
    document.querySelector("table");
  if (!startEl) return null;

  const fiberKey = Object.keys(startEl).find(
    (k) => k.startsWith("__reactFiber$") || k.startsWith("__reactInternalInstance$")
  );
  if (!fiberKey) return null;

  // 双向 BFS：往下(child/sibling) + 往上(return)。
  // 关键修复：Table 组件的 dataSource 在 Table 组件实例的 fiber 上，
  // 而 .ant-table 是 Table 渲染出的子孙 DOM，必须沿 return 链往上才能找到。
  const queue = [startEl[fiberKey]];
  const visited = new Set();
  let guard = 0;
  while (queue.length && guard < 5000) {
    guard++;
    const node = queue.shift();
    if (!node || visited.has(node)) continue;
    visited.add(node);
    const props = node.memoizedProps || node.props;
    if (props && Array.isArray(props.dataSource) && props.dataSource.length > 0) {
      return { rows: props.dataSource, columns: Array.isArray(props.columns) ? props.columns : null };
    }
    if (node.return) queue.push(node.return);
    if (node.child) queue.push(node.child);
    if (node.sibling) queue.push(node.sibling);
  }
  return null;
}

// 递归提取 React 渲染节点里的纯文本
// 1688 新版 SKU 表格的单元格常常不是字符串，而是 React 元素
// （price 列渲染成 <span>¥15.80</span>），直接用 String() 会变成 "[object Object]"
// 读不到价格。这里把 React element / children 递归拍平成文本。
function _reactText(node) {
  if (node == null) return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(_reactText).join("");
  if (typeof node === "object") {
    if (node.props) {
      const c = node.props.children;
      if (c != null) return _reactText(c);
    }
    if (node.text != null) return String(node.text);
    if (node.value != null) return String(node.value);
    if (node.label != null) return String(node.label);
    if (node.content != null) return _reactText(node.content);
  }
  return "";
}

// 把 ant-table 的 dataSource 行映射成 variant 列表（稳健版）
// 关键改进：
//  1) 价格列不依赖"标题含价格"——优先用标题匹配，失败则整行扫 ¥ 模式；
//  2) 单元格用 _reactText 提取，能读渲染后的 React 价格节点；
//  3) 同时抓每行 库存 / 主图 / 阶梯价(起批量→价)。
function _variantsFromAntDataSource(ds) {
  if (!ds || !Array.isArray(ds.rows) || ds.rows.length === 0) return [];
  const { rows, columns } = ds;

  // 从 columns 定位 价格列 / 库存列 / 重量列 / 规格列(dataIndex)
  let priceIdx = null, stockIdx = null, weightIdx = null;
  const specIdxs = [];
  if (Array.isArray(columns)) {
    for (const col of columns) {
      const title = _reactText(col.title || col.dataIndex || col.key || "");
      if (/价格|单价|批发价|售价|参考价/.test(title) && priceIdx == null) priceIdx = col.dataIndex;
      else if (/库存|可售|存货|数量/.test(title) && stockIdx == null) stockIdx = col.dataIndex;
      else if (/重量|weight|克重|净重/.test(title) && weightIdx == null) weightIdx = col.dataIndex;
      // 规格列需排除 价格/阶梯/起批/ladder/数量/图 等干扰列，否则阶梯价文本会被误当成规格
      // 注意：尺寸 是真实 SKU 维度，不能排除（否则规格会丢掉「尺寸」）
      else if (title && !/操作|图片|图|重量|价格|单价|批发|售价|参考|阶梯|起批|ladder|数量|件数|库存|可售|存货/.test(title)) specIdxs.push(col.dataIndex);
    }
  }

  const variants = [];
  for (const row of rows) {
    if (typeof row !== "object" || row === null) continue;
    const rowKeys = Object.keys(row);

    // 先算整行文本，用于过滤库存/价格汇总行
    const rowText = rowKeys.map(k => _reactText(row[k])).join(" ");
    if (_rowIsStockOrPriceSummary(rowText)) continue;

    // 规格：优先按已识别的规格列拼起来（颜色 / 尺寸 组合），否则退化为第一个像规格的键
    let spec = "";
    if (specIdxs.length) {
      spec = specIdxs.map((di) => _reactText(row[di]).trim()).filter(Boolean).join(" / ");
    }
    if (!spec) {
      const key = rowKeys.find((k) => {
        const t = _reactText(row[k]);
        return t.length > 0 && t.length < 120 && !/价格|单价|库存|图片|图|操作/.test(k) && !/价格|单价|库存/.test(t);
      });
      spec = key ? _reactText(row[key]).trim() : "";
    }
    // 过滤库存/价格行，且清洗规格
    if (!spec || _rowIsStockOrPriceSummary(spec)) continue;

    // 进一步拆分规格中的库存/价格污染（例如 spec 里混进了 "库存498件"）
    spec = spec.split(" / ").map(t => _cleanSpecToken(t)).filter(t => !_looksLikeStockOrPriceRow(t) && t.length > 0).join(" / ");
    if (!spec) continue;

    // 价格：优先价格列 → 整行扫 ¥ → 再看键名含 price 的字段
    let price = 0;
    const priceCell = priceIdx != null ? _reactText(row[priceIdx]) : "";
    let m = priceCell.match(/¥\s*([\d.]+)/) || priceCell.match(/([\d.]+)/);
    if (m) price = parseFloat(m[1]);
    if (!price) {
      for (const k of rowKeys) {
        const t = _reactText(row[k]);
        const mm = t.match(/¥\s*([\d.]+)/) || (k.toLowerCase().includes("price") ? t.match(/([\d.]+)/) : null);
        if (mm) { price = parseFloat(mm[1]); break; }
      }
    }

    // 库存：优先库存列 → 整行扫 "数字+件/个/套/库存"
    let stock = 0;
    const stockCell = stockIdx != null ? _reactText(row[stockIdx]) : "";
    let sm = stockCell.match(/(\d[\d,]*)\s*(?:件|个|套|库存|可售)?/);
    if (sm) stock = parseInt(sm[1].replace(/,/g, "")) || 0;
    if (!stock) {
      for (const k of rowKeys) {
        const t = _reactText(row[k]);
        const mm = /(库存|可售|存货)\D*(\d[\d,]*)/.test(t) ? t.match(/(\d[\d,]*)/) : null;
        if (mm) { stock = parseInt(mm[1].replace(/,/g, "")) || 0; if (stock) break; }
      }
    }

    // 主图：扫描行内 alicdn/img 链接（支持 // 协议相对 URL，单元格可能是字符串或 React 节点）
    let image = "";
    for (const k of rowKeys) {
      const t = _reactText(row[k]);
      const im = t.match(/(?:https?:)?\/\/[^\s"']*(?:alicdn|1688|taobao|tbcdn)[^\s"']*(?:\.jpg|\.png|\.webp|\.jpeg)/i);
      if (im) { image = _normalizeImgUrl(im[0]); break; }
    }

    // 阶梯价（轻量）：在含"起批/阶梯/≥/以上"的单元格里解析全部 起批量→价 档位
    const priceLadder = [];
    for (const k of rowKeys) {
      const t = _reactText(row[k]);
      if (/(起批|阶梯|≥|以上|档)/.test(t)) {
        const tierRe = /(\d+)\s*件?\s*起批[^\d]*?([\d.]+)|(?:≥|大于|>=|以上)\s*(\d+)[^\d]*?([\d.]+)/g;
        let m;
        while ((m = tierRe.exec(t))) {
          const qty = parseInt(m[1] || m[3], 10);
          const pr = parseFloat(m[2] || m[4]);
          if (qty && pr) priceLadder.push({ min_quantity: qty, price: pr });
        }
      }
    }

    // 真实 skuId（row 里可能带 skuId/offerSkuId/sku_id 字段，优先取，没有则用稳定 hash）
    let realSkuId = "";
    for (const k of rowKeys) {
      if (/^(skuId|sku_id|offerSkuId|offer_sku_id|specId|id)$/i.test(k)) {
        const v = _reactText(row[k]);
        if (v && v.length > 0 && v.length < 40) { realSkuId = v; break; }
      }
    }

    // 重量(g)：优先 weightIdx 列，否则扫行内 "100g" / "0.1kg"
    let weight = 0;
    if (weightIdx != null) {
      const wm = _reactText(row[weightIdx]).match(/(\d+(?:\.\d+)?)/);
      if (wm) weight = parseFloat(wm[1]);
    }
    if (!weight) {
      for (const k of rowKeys) {
        if (/weight|重量|克重|净重/i.test(k)) {
          const wm = _reactText(row[k]).match(/(\d+(?:\.\d+)?)/);
          if (wm) { weight = parseFloat(wm[1]); break; }
        }
      }
    }

    const normSpec = _normalizeSpec(spec);
    if (!normSpec) continue;
    variants.push({
      sku_id: realSkuId || _stableSkuId(normSpec),
      spec,
      spec_text: normSpec,
      price,
      stock,
      weight,
      image,
      price_ladder: priceLadder.slice(0, 5),
    });
  }
  return variants;
}

// ====== 从 1688 工业品频道页面价签区提取价格和库存 ======
// 工业品频道（industry-pro- 前缀）的价签不在 SKU 面板内，
// 而在页面主价格区域（大号 ¥XX.XX + 库存数字）。
// 多路径扫描，兼容不同子版本的 DOM 结构。
function _extractIndustrialPriceStock() {
  let price = 0;
  let stock = 0;

  // ---- 价格提取（优先级从高到低）----
  // 路径 A：工业品频道专属价签（截图实测：¥16.80 大字在 .industry-pro-* 容器内）
  const indPriceSels = [
    // 工业品频道主价签区
    "[class*='industry-pro'] [class*='price']",
    "[class*='industry-pro'] [class*='price-value']",
    "[class*='industry-pro'] [class*='cost-price']",
    ".industry-pro-sku-selection [class*='price']",
    "[class*='industry-pro'] .price-text",
    // 通用 1688 价签（作为兜底）
    ".price-content .value",
    ".mod-detail-price .value",
    "[class*='detail-price'] .value",
    "[class*='price'] [class*='value']",
  ];
  for (const sel of indPriceSels) {
    try {
      const el = document.querySelector(sel);
      if (el) {
        const t = el.textContent || "";
        const m = t.match(/¥\s*([\d.]+)/) || t.match(/([\d.]+)/);
        if (m) { price = parseFloat(m[1]); break; }
      }
    } catch (e) {}
  }

  // 路径 B：全文找最大的 ¥数字（工业品页通常只有一个主价格）
  if (!price) {
    try {
      const bodyText = document.body?.innerText || "";
      // 匹配 "¥16.80" 或 "¥16.8" 格式，取第一个
      const pm = bodyText.match(/¥\s*(\d+(?:\.\d+)?)/);
      if (pm) price = parseFloat(pm[1]);
    } catch (e) {}
  }

  // ---- 库存提取 ----
  // 截图显示 "库存 835" 在价签下方
  const stockSels = [
    "[class*='industry-pro'] [class*='stock']",
    "[class*='industry-pro'] [class*='inventory']",
    "[class*='industry-pro'] [class*='count']",
    // 通用库存文本匹配："库存 835" / "库存:835"
  ];
  for (const sel of stockSels) {
    try {
      const el = document.querySelector(sel);
      if (el) {
        const t = el.textContent || "";
        const sm = t.match(/(\d[\d,]*)/);
        if (sm) { stock = parseInt(sm[1].replace(/,/g, "")) || 0; break; }
      }
    } catch (e) {}
  }
  // 兜底：全文搜 "库存 数字"
  if (!stock) {
    try {
      const bodyText = document.body?.innerText || "";
      const sm = bodyText.match(/库存\D*(\d[\d,]*)/);
      if (sm) stock = parseInt(sm[1].replace(/,/g, "")) || 0;
    } catch (e) {}
  }

  return { price, stock };
}

// 从页面多个 ant-table 中挑选真正的 SKU 表（而非规格参数表）
// 关键区分：
//  - 规格参数表：2 列（参数项|参数值），「颜色」行把全部颜色用顿号拼成一个单元格（"前扣式露背--肤色、前扣式露背--黑色…"）
//  - SKU 表：3+ 列（颜色|尺码|重量/价格/库存），每行一个「颜色+尺码」组合，行数=组合数（通常 ≥4）
function _selectSkuTable() {
  // 候选范围：优先 .ant-table 内的 table，再补充页面所有 <table>，
  // 因为 1688 真实 SKU 表有时不包在 .ant-table 容器里（实测为 ms-track 容器）。
  const antContainers = [...document.querySelectorAll(".ant-table")];
  const antTables = antContainers.map((at) => at.querySelector("table") || at);
  const allTables = [...document.querySelectorAll("table")];
  const candidates = [...new Set([...antTables, ...allTables])];
  if (candidates.length === 0) return null;
  if (candidates.length === 1) return candidates[0];

  let best = null, bestScore = -1;
  for (const tableEl of candidates) {
    if (!tableEl) continue;
    const thead = tableEl.querySelector("thead");
    const headerCells = thead
      ? [...thead.querySelectorAll("td, th")]
      : [...tableEl.querySelectorAll("tr")].slice(0, 1).flatMap((r) => [...r.querySelectorAll("td, th")]);
    const headerText = headerCells.map((c) => (c.textContent || "").trim()).join(" ");
    const rows = [...tableEl.querySelectorAll("tbody tr")];
    if (rows.length < 2) continue;
    const colCount = headerCells.length || (rows[0] ? rows[0].querySelectorAll("td, th").length : 0);

    let score = 0;
    const hasColor = /颜色|颜色分类|colour|color/i.test(headerText);
    const hasSize = /尺码|尺寸|size|规格|型号/i.test(headerText);
    if (hasColor && hasSize) score += 20;        // 强信号：颜色+尺码 双维度
    if (/价格|单价|批发价|售价/i.test(headerText)) score += 6;
    if (/库存|可售|数量|件/i.test(headerText)) score += 4;
    if (/重量|weight/i.test(headerText)) score += 2;
    if (colCount >= 3) score += 3;
    score += Math.min(rows.length, 25);           // 行数多 = 组合多

    // 排除参数表：某行第二列把多个值用顿号拼一起（"前扣式露背--肤色、前扣式露背--黑色…"）
    let isParamTable = false;
    for (const r of rows) {
      const cells = [...r.querySelectorAll("td, th")].map((c) => (c.textContent || "").trim());
      if (cells[1] && cells[1].includes("、") && (cells[1].match(/--/g) || []).length >= 2) {
        isParamTable = true; break;
      }
    }
    if (isParamTable) score -= 40;

    // 排除 2 列属性表（产地/品牌/货号…）
    if (colCount <= 2) {
      const firstCol = rows.map((r) => (r.querySelector("td, th")?.textContent || "").trim());
      if (firstCol.some((t) => /产地|品牌|货号|面料|材质|上市|风格|功能|是否|主面料/.test(t))) score -= 30;
    }

    if (score > bestScore) { bestScore = score; best = tableEl; }
  }
  return best;
}

// 从页面主价格区提取统一价（某些 1688 页 SKU 表无价格列，价格挂在 mainPrice 上，如 "¥ 15 .50"）
function _extractMainPrice() {
  try {
    const el = document.querySelector('#mainPrice, [data-module="od_main_price"]');
    if (el) {
      const t = el.textContent || "";
      // 允许 "¥ 15 .50"（数字间有空格），但小数位限制 1-2 位，
      // 避免把 "¥15.50" + "1件起批" 误拼成 15.501。
      const m = t.match(/¥\s*(\d+(?:\s*\.\s*\d{1,2})?)/);
      if (m) {
        const cleaned = m[1].replace(/\s+/g, "");
        const p = parseFloat(cleaned);
        if (p > 0) return p;
      }
    }
  } catch (e) { /* ignore */ }
  return 0;
}

function _extractVariantsFromDOM() {
  const variants = [];
  const seen = new Set();

  // ===== 工业品频道专用：industry-pro-sku-selection-props-panel =====
  // 1688 工业品频道用这个面板展示「当前选中款」的完整属性（规格/尺码/长度/颜色 + 缩略图），
  // 而不是传统的 SKU 明细表格。价格和库存在页面上方价签区（不在面板里）。
  // 这类页面通常只有一个款式，面板就是唯一的 SKU 信息源。
  // 检测到该面板直接返回 1 个 SKU，绕开后面所有兜底路径——
  // 否则兜底会把面板的 4 个 li 拆成 4 个「单项」SKU（规格/尺码/长度/颜色），造成虚高。
  const industryPanel = document.querySelector(".industry-pro-sku-selection-props-panel");
  if (industryPanel) {
    const parts = [];
    const lis = industryPanel.querySelectorAll("li");
    lis.forEach((li) => {
      const spans = [...li.querySelectorAll("span")];
      const name = (spans[0]?.textContent || "").trim().replace(/[:：]\s*$/, "");
      const val = spans.slice(1).map((s) => s.textContent.trim()).join(" ").trim()
        || li.textContent?.trim() || "";
      if (val && val !== name) parts.push(name ? `${name}:${val}` : val);
    });
    const spec = parts.join(" / ");
    const normSpec = _normalizeSpec(spec);
    const imgEl = industryPanel.querySelector("img");
    const image = _normalizeImgUrl(imgEl?.getAttribute("src") || imgEl?.getAttribute("data-src") || "");
    // 从页面价签区抓取价格和库存（工业品频道的价签在面板外）
    const { price: indPrice, stock: indStock } = _extractIndustrialPriceStock();
    if (normSpec) {
      return [{
        sku_id: _stableSkuId(normSpec),
        spec,
        spec_text: normSpec,
        price: indPrice,
        stock: indStock,
        image,
        _source: "industry-panel",
      }];
    }
  }

  // ===== 0. Ant Design Table 虚拟滚动处理（最高优先级）=====
  // 1688 新版用 ant-table 渲染 SKU 表格，初始 DOM 只有 <thead> 无 <tbody>
  // 策略：(a) 滚动触发表格渲染全部行 (b) 从 React Fiber 提取 (c) 从属性选择区合成
  // ===== 0. Ant Design Table 虚拟滚动处理（最高优先级）=====
  // 1688 页面可能存在多个 ant-table（规格参数表 + 真实 SKU 表），
  // 必须先用 _selectSkuTable 选对「SKU 表」，否则会把参数表的「颜色/尺码」属性行误当成 SKU。
  const skuTable = _selectSkuTable();
  if (skuTable) {
    const tableEl = skuTable;
    // 0a. 尝试滚动表格容器触发虚拟滚动渲染全部行
    try {
      const scrollContainer = tableEl.closest(".ant-table-body") || tableEl.parentElement;
      if (scrollContainer) scrollContainer.scrollTop = 999999; // 滚到底部
    } catch (e) { /* 滚动可能失败 */ }

    // 0b. 滚动后重新读取 tbody 行
    const tbodyRows = tableEl.querySelectorAll("tbody tr");
    if (tbodyRows.length >= 2) {
      const headerCells = [...(tableEl.querySelector("thead")?.querySelectorAll("td, th") || [])];
      // 定位列索引
      let colorColIdx = -1, sizeColIdx = -1, priceColIdx = -1, stockColIdx = -1, weightColIdx = -1;
      headerCells.forEach((c, i) => {
        const ht = (c.textContent || "").trim();
        if (/颜色|颜色分类|colour|color/i.test(ht) && colorColIdx === -1) colorColIdx = i;
        else if (/尺码|尺寸|size|规格|型号/i.test(ht) && sizeColIdx === -1) sizeColIdx = i;
        else if (/价格|单价|批发价|售价|参考价/i.test(ht) && priceColIdx === -1) priceColIdx = i;
        else if (/库存|可售|数量|件/i.test(ht) && stockColIdx === -1) stockColIdx = i;
        else if (/重量|weight|克重|净重/i.test(ht) && weightColIdx === -1) weightColIdx = i;
      });
      // 表头无明确列名时按位置推断：第0列=颜色，第1列=尺码
      if (colorColIdx === -1 && headerCells.length > 0) colorColIdx = 0;
      if (sizeColIdx === -1 && headerCells.length > 1) sizeColIdx = 1;

      // SKU 表无价格列时，从页面主价格区取统一价
      const mainPrice = _extractMainPrice();

      for (const row of tbodyRows) {
        const cells = [...row.querySelectorAll("td, th")];
        if (cells.length < 2) continue;
        const rowText = cells.map((c) => (c.textContent || "").trim()).join(" ");
        if (_rowIsStockOrPriceSummary(rowText)) continue;

        let colorVal = colorColIdx >= 0 && cells[colorColIdx] ? (cells[colorColIdx].textContent || "").trim() : "";
        let sizeVal = sizeColIdx >= 0 && cells[sizeColIdx] ? (cells[sizeColIdx].textContent || "").trim() : "";
        // 清洗：颜色「前扣式露背--肤色」->「肤色」；尺码「S 32/70AB杯 前显胸大-后秀性感大露背」->「S 32/70AB杯」
        if (colorVal.includes("--")) colorVal = colorVal.split("--").pop().trim() || colorVal;
        sizeVal = _stripMarketingSuffix(sizeVal) || sizeVal;
        // 过滤参数表拼接行：颜色/尺码单元格含顿号拼接多个值
        if (colorVal.includes("、") || sizeVal.includes("、")) continue;
        if (!colorVal && !sizeVal) continue;

        // 价格：优先价格列 → mainPrice
        let price = 0;
        if (priceColIdx >= 0 && cells[priceColIdx]) {
          const pm = (cells[priceColIdx].textContent || "").match(/¥\s*([\d.]+)/) || (cells[priceColIdx].textContent || "").match(/([\d.]+)/);
          if (pm) price = parseFloat(pm[1]);
        }
        if (!price) price = mainPrice;

        // 库存
        let stock = 0;
        if (stockColIdx >= 0 && cells[stockColIdx]) {
          const sm = (cells[stockColIdx].textContent || "").match(/(\d[\d,]*)/);
          if (sm) stock = parseInt(sm[1].replace(/,/g, ""), 10) || 0;
        }

        // 重量(g)
        let weight = 0;
        if (weightColIdx >= 0 && cells[weightColIdx]) {
          const wm = (cells[weightColIdx].textContent || "").match(/(\d+(?:\.\d+)?)/);
          if (wm) weight = parseFloat(wm[1]);
        }

        const imgEl = row.querySelector("img");
        const image = _normalizeImgUrl(imgEl?.getAttribute("src") || imgEl?.getAttribute("data-src") || "");

        const spec = [colorVal, sizeVal].filter(Boolean).join(" / ");
        const normSpec = _normalizeSpec(spec);
        if (!normSpec || seen.has(normSpec)) continue;
        seen.add(normSpec);
        variants.push({
          sku_id: _stableSkuId(normSpec),
          spec,
          spec_text: normSpec,
          price,
          stock,
          weight,
          image,
          price_ladder: [],
        });
      }
      // 滚动在采集瞬间可能只渲染了部分行，不提前 return，继续走 fiber 补全
    }
  }

  // ===== 0b. React Fiber 提取 ant-table 完整 dataSource（解决虚拟滚动只采到部分行）=====
  // 这是拿到全部 11 个 SKU 的最可靠路径：AntD Table 的 dataSource 持有完整行数据，
  // 与虚拟滚动渲染无关。
  try {
    const ds = _extractAntTableDataSource(skuTable);
    if (ds) {
      const fiberVariants = _variantsFromAntDataSource(ds);
      for (const fv of fiberVariants) {
        if (fv.spec && !seen.has(fv.spec)) {
          seen.add(fv.spec);
          variants.push(fv);
        }
      }
    }
  } catch (e) { /* fiber 提取失败不影响后续路径 */ }

  // 若已从真实 SKU 表（颜色×尺码 组合表，本例 4×4=16 行）拿到规格行：
  // 以这张 16 行表为基准生成 16 个独立 SKU（每个 = 一个颜色/尺码组合，带各自重量），
  // 再用 .expand-view-list 里当前颜色的 4 行尺码补充价格/库存/图片（按尺码匹配，应用到该尺码的所有颜色组合）。
  if (variants.length >= 1) {
    const expandVariants = _extractExpandViewSkus();
    if (expandVariants.length >= 1) {
      for (const v of variants) {
        const vSize = (v.spec_text || "").split(" / ").map(_stripMarketingSuffix).find((t) => _looksLikeSizeSpec(t))
          || _stripMarketingSuffix(v.spec_text) || v.spec_text;
        const match = expandVariants.find((ev) => {
          const evSize = (ev.spec_text || "").split(" / ").map(_stripMarketingSuffix).find((t) => _looksLikeSizeSpec(t))
            || _stripMarketingSuffix(ev.spec_text) || ev.spec_text;
          return evSize && vSize && evSize === vSize;
        });
        if (match) {
          if (match.price && !v.price) v.price = match.price;
          if (match.stock && !v.stock) v.stock = match.stock;
          if (match.image && !v.image) v.image = match.image;
          if (match.price_ladder && match.price_ladder.length) v.price_ladder = match.price_ladder;
        }
      }
    }
    return variants;
  }

  // ===== 0c. 属性选择区笛卡尔积合成（仅在前置路径都失败时的最后兜底）=====
  // 【关键修复】笛卡尔积会把"颜色×尺码"做成全组合，但 1688 真实页面里
  // 很多组合是无货/不可售的，直接合成会导致 SKU 数量虚高。
  // 因此：只有当 Fiber / tbody 都没采到 ≥2 个真实 SKU 时，才允许笛卡尔积兜底；
  // 且合成的 SKU 标记 _estimated，供上层识别。
  const attrAreaSelectors = [
    "[class*='sku-item-wrapper']",     // 新版主容器
    "[class*='sku-prop']",             // 属性块
    "[class*='attr-list']",            // 属性列表
    ".module-od-sku",                  // SKU 模块
    "[class*='module-od-sku']",
    "[class*='SkuProps']",             // 旧版
    "[class*='sku-attr']",
    "#J_DivSKUProp",                   // 旧版 ID
    ".offer-sku-props",                 // 通用
  ];

  // 前置路径已采到 ≥2 个真实 SKU，跳过笛卡尔积（避免虚高污染）
  const hasRealSkus = variants.length >= 2;

  let attrGroups = []; // [{ name: "颜色", values: ["红","蓝"] }, ...]
  for (const sel of attrAreaSelectors) {
    if (hasRealSkus) break; // 已有真实 SKU，不再扫属性选择区
    const container = document.querySelector(sel);
    if (!container) continue;

    // 找每个属性行（通常是一行标签 + 多个可选值按钮）
    const propItems = container.querySelectorAll(
      "[class*='prop-item'], [class*='propItem'], [class*='attr-row'], " +
      "[class*='sku-attr-item'], li[data-prop], .prop-row, [class*='property']"
    );
    if (propItems.length === 0) continue;

    for (const prop of propItems) {
      const propName =
        prop.querySelector("[class*='prop-name'], [class*='attr-name'], label, dt, .name")?.textContent?.trim()
        || prop.getAttribute("data-prop")
        || "";
      if (!propName || propName.length > 20) continue;

      const values = [];
      const valueEls = prop.querySelectorAll(
        "[class*='prop-value'], [class*='value-item'], span[data-value], " +
        "li, [class*='item']:not([class*='row']):not([class*='group'])"
      );
      for (const ve of valueEls) {
        const v = ve.getAttribute("data-value")
          || ve.textContent?.trim()
          || "";
        if (v && v.length > 0 && v.length <= 30 && v !== propName && !values.includes(v)) {
          values.push(v);
        }
      }
      if (values.length >= 2) { // 至少 2 个选项才算有效属性维度
        attrGroups.push({ name: propName, values });
      }
    }

    if (attrGroups.length >= 1) break; // 找到一组就够了
  }

  // 只有在前置路径没采到足够真实 SKU 时才笛卡尔积兜底
  if (attrGroups.length >= 1 && !hasRealSkus) {
    let combos = [[]];
    for (const group of attrGroups) {
      const newCombos = [];
      for (const combo of combos) {
        for (const val of group.values) {
          newCombos.push([...combo, `${group.name}:${val}`]);
        }
      }
      combos = newCombos;
    }
    // 合成 SKU（归一化 spec + 稳定 sku_id + 标记虚高）
    for (const comboArr of combos) {
      const spec = comboArr.join(" / ");
      const normSpec = _normalizeSpec(spec);
      if (seen.has(normSpec)) continue;
      seen.add(normSpec);
      variants.push({
        sku_id: _stableSkuId(normSpec),
        spec,
        spec_text: normSpec,
        price: 0, // 属性选择区没有价格，后续由 JS 数据补
        stock: 0,
        image: "",
        _estimated: true, // 笛卡尔积合成，可能虚高
      });
    }
  }
  // 新版 1688 常用 div 结构渲染 SKU 列表，不含 <table> 标签
  // 特征：多个同类子元素，每个含规格名+¥价格+可选图片
  const newSkuContainers = [
    // 新版 SKU 列表容器
    "[class*='sku-item-wrapper']",
    "[class*='skuItem']",
    "[class*='sku-item']",
    "[class*='skuList']",
    "[class*='sku-list']",
    "[class*='model-list']",
    "[class*='modelList']",
    "[class*='spec-model']",
    "[class*='specModel']",
    ".module-od-sku",
    "[class*='module-od-sku']",
    // 通用 SKU 行
    "[class*='sku-row']",
    "[class*='skuRow']",
    "div[data-sku-id]",
    "div[data-sku]",
  ];
  for (const sel of newSkuContainers) {
    try {
      const container = document.querySelector(sel);
      if (!container) continue;
      // 找所有子级 SKU 行
      const items = container.querySelectorAll(
        "[class*='item'], [class*='row'], [class*='cell'], li, tr, [data-sku-id], [data-sku], [class*='sku']"
      );
      if (items.length < 2) continue; // 至少 2 个才算 SKU 列表
      let foundAny = false;
      for (const item of items) {
        const text = item.textContent || "";
        // 必须包含价格信号或规格文字
        if (!/¥\s*[\d.]+|[\d.]+\s*元/.test(text) && text.length < 5) continue;
        const imgEl = item.querySelector("img");
        const imgSrc = imgEl?.getAttribute("src") || imgEl?.getAttribute("data-src") || "";
        // 尝试提取价格
        let price = 0;
        const pm = text.match(/¥\s*([\d.]+)/);
        if (pm) price = parseFloat(pm[1]);
        // 规格名：取第一个有实质内容的文本节点
        const spec = (item.querySelector("[class*='name'], [class*='title'], [class*='spec']")?.textContent?.trim()
          || text.replace(/[\s\n]+/g, " ").trim().slice(0, 80)
        ).replace(/¥[\d.]+.*/g, "").replace(/\s+/g, " ").trim();
        const normSpec = _normalizeSpec(spec);
        if (!normSpec || seen.has(normSpec)) continue;
        foundAny = true;
        seen.add(normSpec);
        const realId = item.getAttribute("data-sku-id") || item.getAttribute("data-id") || "";
        variants.push({
          sku_id: realId || _stableSkuId(normSpec),
          spec,
          spec_text: normSpec,
          price,
          stock: 0,
          image: _normalizeImgUrl(imgSrc),
        });
      }
      // 不 return！继续尝试其他容器选择器
    } catch (e) { /* 继续尝试下一个选择器 */ }
  }

  // ===== 1.6. 全文兜底：从页面文本提取"匹配到 N 个规格型号"做校验 + 扫描散落 SKU ======
  // 如果前面都没拿到足够 SKU，用暴力扫描找所有含价格的规格块
  const bodyText = document.body.innerText || "";
  const matchCount = bodyText.match(/匹配到\s*(\d+)\s*个\s*(规格型号|SKU|规格|款)/);
  const expectedCount = matchCount ? parseInt(matchCount[1]) : 0;

  if (expectedCount > 0 && variants.length < expectedCount) {
    // 期望 N 个但只拿到 M 个，尝试更宽泛的扫描
    // 策略A：找所有同时包含"中文/括号/【】"和"¥数字/价格"的紧凑 DOM 块
    const allEls = document.querySelectorAll("div, li, tr, td, [class*='item'], [class*='row'], [class*='cell']");
    for (const el of allEls) {
      const t = (el.textContent || "").trim();
      if (t.length > 120 || t.length < 4) continue; // 放宽上限
      // 必须有价格信号（¥数字 或 "元" 或纯数字价格列）
      if (!/(?:¥\s*[\d.]+|[\d.]+\s*元|价格[^0-9]*[\d.]+)/.test(t)) continue;
      // 必须有规格字符（中文括号/方括号/英文字母=规格特征）
      if (!/[【\]（）()\w]/.test(t)) continue;
      // 排除已处理的（spec 文本包含关系）
      const existingSpec = variants.find(v => (v.spec || "").length > 3 && t.includes(v.spec));
      if (existingSpec) continue;
      const imgEl = el.querySelector("img");
      let price = 0;
      const pm = t.match(/¥\s*([\d.]+)/) || t.match(/价格[^0-9]*([\d.]+)/);
      if (pm) price = parseFloat(pm[1]);
      // 规格名 = 去掉价格后的核心文字
      const spec = t.replace(/[\s\n]+/g, " ")
        .replace(/¥[\d.]+.*/g, "")
        .replace(/\s*价格.*$/g, "")
        .replace(/\s*\d+\s*元.*/g, "")
        .trim().slice(0, 80);
      const normSpec = _normalizeSpec(spec);
      if (!normSpec || normSpec.length < 2 || seen.has(normSpec)) continue;
      seen.add(normSpec);
      variants.push({
        sku_id: _stableSkuId(normSpec),
        spec,
        spec_text: normSpec,
        price,
        stock: 0,
        image: _normalizeImgUrl(imgEl?.getAttribute("src") || imgEl?.getAttribute("data-src") || ""),
      });
      if (variants.length >= expectedCount) break; // 够数就停
    }
    // 不 return！继续走老版路径补齐
  }

  // ===== 2. 老版 1688：sku-attr-list（颜色/尺码属性分块）=====
  // 注：上游 0b 之后已有 `if (variants.length >= 1) return variants;` 兜底短路，
  // 本路径只在 Fiber/tbody 完全失败、variants 为空时才执行。
  const propBlocks = document.querySelectorAll(
    ".sku-attr-list, .sku-prop, [class*='sku-attr'], [class*='SkuProp'], .sale-prop, .offer-prop"
  );
  for (const block of propBlocks) {
    const propName =
      block.querySelector(".sku-attr-name, [class*='attr-name'], dt, .label")?.textContent?.trim() || "";
    const items = block.querySelectorAll("li[data-value], .sku-attr-item, [data-property], .prop-item");
    if (!items.length) continue;
    for (const item of items) {
      const val =
        item.getAttribute("data-value") ||
        item.querySelector(".sku-attr-text, .text, span")?.textContent?.trim() ||
        item.textContent?.trim() || "";
      if (!val || val === propName) continue;
      const imgEl = item.querySelector("img");
      const spec = propName ? `${propName}:${val}` : val;
      const normSpec = _normalizeSpec(spec);
      if (seen.has(normSpec)) continue;
      seen.add(normSpec);
      const realId = item.getAttribute("data-sku-id") || item.getAttribute("data-id") || "";
      variants.push({
        sku_id: realId || _stableSkuId(normSpec),
        spec,
        spec_text: normSpec,
        price: 0,
        stock: 0,
        image: _normalizeImgUrl(
          imgEl?.getAttribute("src") || imgEl?.getAttribute("data-src") || imgEl?.getAttribute("data-lazyload-src") || ""
        ),
      });
    }
  }
  // 路径2不提前return，继续走路径3补齐

  // ===== 3. 兜底：顶部"颜色分类"行 =====
  const colorRow = document.querySelector(
    "[class*='color-list'], .colors-list, .sku-color, [class*='prop'][class*='color']"
  );
  if (colorRow) {
    const items = colorRow.querySelectorAll("[data-color], [data-value], .item, span, li");
    items.forEach((item) => {
      const text = item.textContent?.trim();
      if (!text || text.length > 20) return;
      const normSpec = _normalizeSpec(text);
      if (seen.has(normSpec)) return;
      seen.add(normSpec);
      variants.push({ sku_id: _stableSkuId(normSpec), spec: `颜色:${text}`, spec_text: normSpec, price: 0, stock: 0, image: "" });
    });
  }

  return variants;
}

// 定位 1688 的 SKU 表格
// 截图2真实结构：table，列=产品规格|尺码|长度|价格|库存|数量操作，每行有img+¥价格
// 关键区分：SKU表格 >=3列 且 有>=1行含¥ 且 >=2数据行；规格参数表通常只有2列(key|value)
function _findSkuTable() {
  const tables = document.querySelectorAll("table");
  let bestMatch = null;
  let bestScore = -1;

  for (const t of tables) {
    const rows = [...t.querySelectorAll("tr")];
    if (rows.length < 2) continue; // 至少 1 表头 + 1 数据

    // 检查列数（取第一行的 td/th 数量）
    const headerCells = [...rows[0].querySelectorAll("td, th")];
    if (headerCells.length < 3) continue; // SKU 表至少 3 列（规格名+属性+价格）

    // 全表文本
    const text = (t.textContent || "").trim();

    // 必须含价格信号
    if (!/(价格|¥)\s*[\d.]+/.test(text)) continue;

    // 计算匹配得分
    let score = 0;

    // 表头含 SKU 相关关键词 → 强信号
    const headerText = rows[0].textContent || "";
    if (/产品规格|规格型号|货品规格|规格名称|SKU|尺码|颜色|型号/i.test(headerText)) score += 10;
    if (/价格|单价|批发价/i.test(headerText)) score += 5;
    if (/库存|数量/i.test(headerText)) score += 3;

    // 数据行中有 ¥ 开头的价格 → 强信号
    let priceRowCount = 0;
    let imgRowCount = 0;
    for (let r = 1; r < rows.length; r++) {
      const rowText = rows[r].textContent || "";
      if (/¥\s*[\d.]+/.test(rowText)) priceRowCount++;
      if (rows[r].querySelector("img")) imgRowCount++;
    }
    score += priceRowCount * 3;
    score += imgRowCount * 2;

    // 列数越多越像 SKU 表（规格参数表通常 2 列）
    score += headerCells.length;

    // 排除明显的"规格参数"键值对表（2列 + 无价格行 + 无图片）
    if (headerCells.length <= 2 && priceRowCount === 0 && imgRowCount === 0) score = -1;

    if (score > bestScore) {
      bestScore = score;
      bestMatch = t;
    }
  }

  // 2) 非 table 容器兜底（div 模拟表格等）
  if (!bestMatch) {
    const containers = document.querySelectorAll(
      "[class*='sku-table'], [class*='sku-list'], [class*='spec-table'], #sku-list, .table-sku, [class*='module-od-sku']"
    );
    for (const c of containers) {
      if (c.querySelector("tr")) return c;
      const items = c.querySelectorAll("li, [class*='item'], [class*='row']");
      if (items.length > 1 && /(价格|¥)\s*[\d.]+/.test(c.textContent || "")) return c;
    }
  }

  return bestMatch;
}

function _extractWeightFromDOM() {
  // ===== 1. 优先从规格参数表（支持 2/4/6 列 key-value 布局）=====
  const rows = document.querySelectorAll(
    ".attrs table tr, .attribute-list tr, [class*='attr-list'] tr, .obj-level3-content tr, .attribute-content tr, [class*='ant-table-tbody'] tr, table tr"
  );
  for (const tr of rows) {
    for (const [k, v] of _extractPairsFromRow(tr)) {
      if (/^(毛重|净重|重量|包装重量|产品重量|商品重量|gross\s*weight|net\s*weight|weight)/i.test(k)) {
        const m = v.match(/(\d+(?:\.\d+)?)\s*(kg|千克|g|克|斤)/i);
        if (m) return _convertWeight(parseFloat(m[1]), m[2].toLowerCase());
        // value 可能是纯数字（如 "125"，单位在 key 里"重量(g)"）
        const numMatch = v.match(/(\d+(?:\.\d+)?)/);
        if (numMatch && /g|克/i.test(k)) return parseFloat(numMatch[1]);
        if (numMatch && /kg|千克/i.test(k)) return parseFloat(numMatch[1]) * 1000;
      }
    }
  }

  // ===== 2. 1688 新版 — key/value 分行（tr 是 sibling）=====
  const allTrs = [...document.querySelectorAll("table tr, [class*='attribute'] > *, [class*='spec-list'] > *")];
  for (let i = 0; i < allTrs.length - 1; i++) {
    const k = allTrs[i].textContent?.trim() || "";
    const v = allTrs[i + 1].textContent?.trim() || "";
    if (/^(毛重|净重|重量|包装重量|产品重量|商品重量|weight)/i.test(k)) {
      const m = v.match(/(\d+(?:\.\d+)?)\s*(kg|千克|g|克|斤)?/i);
      if (m) {
        const num = parseFloat(m[1]);
        const unit = (m[2] || "").toLowerCase();
        // 从 key 推断单位（如"重量(g)"）
        if (/kg|千克/i.test(k)) return num * 1000;
        if (/g|克/i.test(k)) return num;
        if (/斤/i.test(k)) return num * 500;
        if (unit && /kg|千克/.test(unit)) return num * 1000;
        if (unit && /g|克/.test(unit)) return num;
        return num; // 默认 g
      }
    }
  }

  // ===== 3. 1688 新版 — 规格 div 结构 =====
  const specBlocks = document.querySelectorAll("[class*='attribute'] > div, [class*='spec-item']");
  for (let i = 0; i < specBlocks.length - 1; i++) {
    const k = specBlocks[i].textContent?.trim() || "";
    const v = specBlocks[i + 1].textContent?.trim() || "";
    if (/^(毛重|净重|重量|包装重量|产品重量|商品重量)/.test(k)) {
      const m = v.match(/(\d+(?:\.\d+)?)/);
      if (m) return parseFloat(m[1]);
    }
  }

  // ===== 4. 全文正则兜底 =====
  const text = (document.body && (document.body.innerText || document.body.textContent)) || "";
  const patterns = [
    /毛重[：:\s]*([\d.]+)\s*(kg|千克|g|克|斤)/i,
    /净重[：:\s]*([\d.]+)\s*(kg|千克|g|克|斤)/i,
    /重量[：:\s]*([\d.]+)\s*(kg|千克|g|克|斤)/i,
    /包装重量[：:\s]*([\d.]+)\s*(kg|千克|g|克|斤)/i,
    /商品重量[：:\s]*([\d.]+)\s*(kg|千克|g|克|斤)/i,
  ];
  for (const p of patterns) {
    const m = text.match(p);
    if (m) return _convertWeight(parseFloat(m[1]), m[2].toLowerCase());
  }
  return 0;
}

function _convertWeight(num, unit) {
  if (/kg|千克/.test(unit)) return num * 1000;
  if (/斤/.test(unit)) return num * 500;
  return num; // 默认 g
}

function _extractPackageSizeFromDOM() {
  // ===== 1. 优先从规格参数表（支持 2/4/6 列 key-value 布局）精确提取 =====
  const rows = document.querySelectorAll(
    ".attrs table tr, .attribute-list tr, [class*='attr'] tr, .obj-level3-content tr, .attribute-content tr, [class*='ant-table-tbody'] tr, table tr"
  );
  for (const tr of rows) {
    for (const [k, v] of _extractPairsFromRow(tr)) {
      if (/^(包装尺寸|尺寸|产品规格|规格尺寸|product\s*size|dimensions?)/i.test(k)) {
        const m = v.match(/(\d+(?:\.\d+)?)\s*[×x*X]\s*(\d+(?:\.\d+)?)\s*[×x*X]\s*(\d+(?:\.\d+)?)\s*(cm|厘米|mm|毫米)?/i);
        if (m) return `${m[1]}×${m[2]}×${m[3]}${m[4] || "cm"}`;
      }
    }
  }

  // ===== 2. 详情图上标的尺寸（如截图里 10.7cm / 14.8cm）=====
  // 从 detail 图区域找带 cm 标注的文字
  const detailImgs = document.querySelectorAll(
    ".detail-desc img, .desc-content img, #desc-lazyload img, [class*='desc'] img"
  );
  for (const img of detailImgs) {
    const alt = img.getAttribute("alt") || "";
    const title = img.getAttribute("title") || "";
    const text = (alt + " " + title).trim();
    const m = text.match(/(\d+(?:\.\d+)?)\s*(cm|厘米|mm|毫米)/);
    if (m) {
      // 找到了单条尺寸线索，记录备用
      // 实际需要从相邻元素找"长×宽"组合
    }
  }
  // 从商品描述区找形如 "尺寸：20×15×8cm" 或 "14.8×10.7×2cm" 的文字
  const descText = (document.querySelector(".detail-desc")?.innerText ||
                    document.querySelector(".desc-content")?.innerText || "").trim();
  const sizePatterns = [
    /尺寸[：:\s]*([\d.]+)\s*[×x*X]\s*([\d.]+)\s*[×x*X]\s*([\d.]+)\s*(cm|厘米|mm|毫米)?/i,
    /规格[：:\s]*([\d.]+)\s*[×x*X]\s*([\d.]+)\s*[×x*X]\s*([\d.]+)\s*(cm|厘米|mm|毫米)?/i,
    /([\d.]+)\s*cm\s*[×x*X]\s*([\d.]+)\s*cm\s*[×x*X]\s*([\d.]+)\s*cm/i,
    /([\d.]+)\s*[×x*X]\s*([\d.]+)\s*[×x*X]\s*([\d.]+)\s*(cm|厘米|mm)/i,
  ];
  for (const p of sizePatterns) {
    const m = descText.match(p);
    if (m) return `${m[1]}×${m[2]}×${m[3]}${m[4] || "cm"}`;
  }

  // ===== 3. 全文正则兜底 =====
  const text = (document.body && (document.body.innerText || document.body.textContent)) || "";
  const m = text.match(/包装尺寸[：:\s]*([\d.]+)\s*[×x*X]\s*([\d.]+)\s*[×x*X]\s*([\d.]+)\s*(cm|厘米|mm|毫米)?/i);
  if (m) return `${m[1]}×${m[2]}×${m[3]}${m[4] || "cm"}`;
  const m2 = text.match(/尺寸[：:\s]*([\d.]+)\s*[×x*X]\s*([\d.]+)\s*[×x*X]\s*([\d.]+)/);
  if (m2) return `${m2[1]}×${m2[2]}×${m2[3]}cm`;
  return "";
}

function _extractBrandFromSpecs(specs) {
  for (const [k, v] of Object.entries(specs)) {
    if (/品牌|brand/i.test(k)) return v;
  }
  return "";
}

/**
 * Ozon 就绪度检查 — 升级版（PM评审 B5/B6/B7）
 * 红色 = 缺 Ozon 必填字段，无法上架
 * 黄色 = 有值但需 AI 翻译/补全
 * 绿色 = 已就绪可直接上架
 */
function checkOzonReadiness(product) {
  const needsEAC = _predictEAC(product);
  const checks = [
    // === 必填项（红色=无法上架） ===
    { field: "title", status: product.title && product.title.length >= 5 ? "ok" : "miss", label: "标题", level: "required", hint: "Ozon 名称必填" },
    { field: "price", status: product.price_cny > 0 ? "ok" : "miss", label: "进货价", level: "required", hint: "需 > 0" },
    { field: "images", status: product.images && product.images.length >= 1 ? (product.images.length >= 3 ? "ok" : "warn") : "miss", label: `图片 ${product.images?.length || 0}张`, level: "required", hint: "至少 1 张主图" },
    { field: "weight", status: product.weight_g > 0 ? "ok" : "miss", label: product.weight_g > 0 ? `重量 ${product.weight_g}g` : "重量", level: "required", hint: "Ozon 必填" },
    { field: "barcode", status: product.barcode ? "ok" : "miss", label: product.barcode ? "条码" : "条码缺失", level: "required", hint: "需采购 EAN-13 条码" },
    { field: "package_size", status: product.package_size ? "ok" : "miss", label: "包装尺寸", level: "required", hint: "Ozon 长×宽×高必填" },
    // === 需 AI 补全（黄色） ===
    { field: "title_ru", status: "warn", label: "俄语标题", level: "ai", hint: "需 AI 翻译生成" },
    { field: "price_rub", status: "warn", label: "卢布售价", level: "ai", hint: "需反向定价计算" },
    { field: "description_ru", status: "warn", label: "俄语描述", level: "ai", hint: "需 AI 翻译" },
    { field: "keywords", status: "warn", label: "搜索标签", level: "ai", hint: "需 AI 生成 20 个" },
    { field: "ozon_category", status: "warn", label: "Ozon 类目", level: "ai", hint: "需智能匹配" },
    { field: "ozon_attributes", status: "warn", label: "类目属性", level: "ai", hint: "需映射 Ozon 属性 ID" },
    // === 辅助项 ===
    { field: "specs", status: Object.keys(product.specs || {}).length >= 3 ? "ok" : "warn", label: `规格 ${Object.keys(product.specs || {}).length}项`, level: "info", hint: "影响属性映射质量" },
    { field: "variants", status: product.variants?.length > 0 ? "ok" : "warn", label: product.variants?.length ? `SKU ${product.variants.length}个` : "无 SKU", level: "info", hint: "多变体需单独映射" },
    { field: "brand", status: product.brand ? "ok" : "warn", label: product.brand ? "品牌" : "品牌待补", level: "info", hint: "部分类目必填" },
    { field: "supplier", status: product.supplier ? "ok" : "warn", label: "供应商", level: "info", hint: "供应商信息" },
  ];

  // EAC 认证提醒
  if (needsEAC) {
    checks.push({ field: "eac", status: "miss", label: "EAC 认证", level: "required", hint: "该品类需要 EAC 认证证书，无证书将被 Ozon 拒审" });
  }

  // 计算就绪度
  const requiredChecks = checks.filter((c) => c.level === "required");
  const requiredOk = requiredChecks.filter((c) => c.status === "ok").length;
  const canList = requiredOk === requiredChecks.length;
  const aiPending = checks.filter((c) => c.level === "ai" && c.status === "warn").length;
  const score = Math.round((requiredOk / requiredChecks.length) * 100);

  return {
    checks,
    score,
    canList,
    needsEAC,
    aiPending,
    requiredOk,
    requiredTotal: requiredChecks.length,
    summary: canList
      ? `可上架（${requiredOk}/${requiredChecks.length} 必填项就绪）`
      : `不可上架（${requiredChecks.length - requiredOk} 项必填缺失）`,
  };
}

/**
 * EAC 认证预判 — 根据品类关键词判断是否需要 EAC 认证
 * Ozon 对电子、儿童、食品、化妆品等品类要求 EAC 认证
 */
function _predictEAC(product) {
  const text = `${product.title || ""} ${product.category || ""} ${JSON.stringify(product.specs || {})}`.toLowerCase();
  const eacKeywords = [
    // 电子电器
    "充电器", "电源", "电池", "电器", "电子", "电动", "usb", "蓝牙", "wifi",
    "灯", "灯泡", "led", "电吹风", "剃须刀", "美容仪",
    // 儿童
    "儿童", "婴儿", "宝宝", "玩具", "童车", "奶瓶", "童装",
    // 食品接触
    "餐具", "杯子", "水壶", "保温杯", "饭盒", "厨具", "锅",
    // 化妆品
    "化妆品", "护肤", "面膜", "口红", "香水",
    // 医疗
    "口罩", "体温计", "血压", "医疗",
  ];
  return eacKeywords.some((kw) => text.includes(kw));
}

/**
 * 增值税率预判 — 默认 0，食品类 10%，大部分商品 20%
 * 实际由用户在审核时确认
 */
function _guessVat(category) {
  if (!category) return "0";
  const foodKeywords = ["食品", "零食", "茶叶", "咖啡", "调料", "粮食", "水果"];
  if (foodKeywords.some((kw) => category.includes(kw))) return "0.1";
  return "0"; // 默认 0，用户审核时改
}

// 兼容旧调用
function checkCompleteness(product) {
  return checkOzonReadiness(product);
}

// =====================================================================
// 运费计算引擎（方案 A+B 共用）
// 解决核心诉求：1688 运费随下单数量/重量变化（按重续重 / 按件 / 包邮），
// 用户"定成本价"时可卡到运费最低的批量，算出单件到手成本。
// 纯函数，不依赖 window，可在 popup / content / Node 测试里复用。
// =====================================================================

// 宽松转数字：处理字符串 "8" / "8.0" / 数字 / 空
function _num(v) {
  if (v == null) return 0;
  if (typeof v === "number") return v;
  const m = String(v).match(/-?\d+(?:\.\d+)?/);
  return m ? parseFloat(m[1]) : 0;
}

// 宽松判断布尔（1688 常把 isFreeDeliver 写成字符串 "true"）
function _bool(v) {
  if (typeof v === "boolean") return v;
  if (typeof v === "string") return /^(true|1|yes)$/i.test(v.trim());
  return !!v;
}

/**
 * 运费模板结构（freight_tpl）：
 *   mode: "weight" | "piece" | "free"
 *   freePostageAmount: 满额包邮门槛（元），0 = 无
 *   // 按重量
 *   firstWeightKg: 首重 kg（默认 1）
 *   firstFee: 首重运费（元）
 *   addFeePerKg: 续重每 kg 运费（元）
 *   // 按件
 *   firstPiece: 首件（默认 1）
 *   firstPieceFee: 首件运费
 *   addPieceFee: 续件每件运费
 */
function defaultFreightTpl() {
  return {
    mode: "weight",
    freePostageAmount: 0,
    firstWeightKg: 1,
    firstFee: 0,
    addFeePerKg: 0,
    firstPiece: 1,
    firstPieceFee: 0,
    addPieceFee: 0,
  };
}

/**
 * 计算总运费
 * opts: { totalWeightKg, qty, amount(商品总价，用于满额包邮判断), tpl }
 * 返回 { freight, free, unitFreight, reason }
 */
function calc1688Freight(opts) {
  const tpl = opts.tpl;
  if (!tpl) return { freight: 0, free: false, unitFreight: 0, reason: "未设置运费模板" };

  const totalWeightKg = opts.totalWeightKg || 0;
  const qty = opts.qty || 1;
  const amount = opts.amount || 0;

  let freight = 0;
  let free = false;
  let reason = "";

  // 1) 满额包邮
  if (tpl.freePostageAmount > 0 && amount >= tpl.freePostageAmount) {
    freight = 0; free = true; reason = `满¥${tpl.freePostageAmount}包邮`;
  }
  // 2) 全包邮
  else if (tpl.mode === "free") {
    freight = 0; free = true; reason = "卖家包邮";
  }
  // 3) 按重量（首次重 + 续重按 kg 进位）
  else if (tpl.mode === "weight") {
    const firstKg = tpl.firstWeightKg > 0 ? tpl.firstWeightKg : 1;
    const add = tpl.addFeePerKg > 0 ? tpl.addFeePerKg : 0;
    if (totalWeightKg <= firstKg) {
      freight = tpl.firstFee;
      reason = `首重≤${firstKg}kg`;
    } else {
      const extraKg = totalWeightKg - firstKg;
      const addUnits = Math.ceil(extraKg); // 续重不足 1kg 按 1kg 进位
      freight = tpl.firstFee + addUnits * add;
      reason = `首重${firstKg}kg+续${addUnits}kg`;
    }
  }
  // 4) 按件
  else if (tpl.mode === "piece") {
    const first = tpl.firstPiece > 0 ? tpl.firstPiece : 1;
    const add = tpl.addPieceFee > 0 ? tpl.addPieceFee : 0;
    if (qty <= first) {
      freight = tpl.firstPieceFee;
      reason = `首${first}件`;
    } else {
      freight = tpl.firstPieceFee + (qty - first) * add;
      reason = `首${first}件+续${qty - first}件`;
    }
  }

  return {
    freight: Math.round(freight * 100) / 100,
    free,
    unitFreight: qty > 0 ? Math.round((freight / qty) * 100) / 100 : 0,
    reason,
  };
}

/**
 * 扫描 1..maxQty，找出单件到手成本最低的批量点（用户核心诉求：卡运费最低）
 * opts: { unitPrice(单件进价), weightKgPerUnit, tpl, maxQty=50 }
 * 返回 { best:{qty,perUnit,freight,total}, rows:[...] }
 */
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
    const f = calc1688Freight({ totalWeightKg: w, qty: q, amount: unitPrice * q, tpl });
    const total = unitPrice * q + f.freight;
    const perUnit = q > 0 ? Math.round((total / q) * 100) / 100 : 0;
    rows.push({ qty: q, freight: f.freight, perUnit, total });
    if (!best || perUnit < best.perUnit) best = { qty: q, perUnit, freight: f.freight, total };
  }
  return { best, rows };
}

/**
 * 运费模板提取（方案 B 骨架）
 * 1688 把运费模板藏在 JS 对象的 offer.freightModel / delivery 等路径下，
 * 字段名因页面版本而异。沙箱不可达 1688，此处搭多路径骨架 + 字段映射，
 * 真实字段名需用户点「导出原始数据」贴回后校准。
 */
function _pickFreight(offer) {
  if (!offer || typeof offer !== "object") return null;

  // 多路径尝试取运费模板原始对象
  const rawCandidates = [
    offer.freightModel,
    offer.freight,
    offer.delivery,
    offer.freightTemplate,
    offer.freightInfo,
    offer.offerDetail?.freightTemplate,
    offer.offerDetail?.freightModel,
    offer.trade?.freight,
  ];
  let raw = null;
  for (const c of rawCandidates) {
    if (c && typeof c === "object") { raw = c; break; }
  }
  if (!raw) return null;

  const tpl = defaultFreightTpl();

  // 包邮优先判断
  if (_bool(raw.isFreeDeliver ?? raw.free ?? raw.freeDelivery ?? raw.free_deliver)) {
    tpl.mode = "free";
    return tpl;
  }

  // 满额包邮门槛
  tpl.freePostageAmount = _num(
    raw.freePostageAmount ?? raw.freeAmount ?? raw.freePostage ?? raw.freeShippingAmount ?? raw.fullCutFreight
  );

  // 计费方式：0=按重量 1=按件（1688 chargeType 约定）
  const chargeType = String(raw.chargeType ?? raw.freightType ?? raw.type ?? raw.billingType ?? "0");

  if (chargeType === "1" || /piece|件/i.test(raw.freightType || "")) {
    // 按件
    tpl.mode = "piece";
    tpl.firstPiece = _num(raw.firstPiece ?? raw.startingNumber ?? raw.firstNumber) || 1;
    tpl.firstPieceFee = _num(raw.firstPieceFee ?? raw.startingPrice ?? raw.firstFee ?? raw.firstPrice);
    tpl.addPieceFee = _num(raw.addPieceFee ?? raw.continuedPrice ?? raw.addFee ?? raw.addPiecePrice);
  } else {
    // 按重量（默认）
    tpl.mode = "weight";
    const fw = _num(raw.firstWeight ?? raw.startingWeight ?? raw.firstWeightKg ?? raw.first_weight);
    // 首重原始单位可能是 g，转 kg
    tpl.firstWeightKg = fw ? (fw > 100 ? fw / 1000 : fw) : 1;
    tpl.firstFee = _num(raw.firstFee ?? raw.startingPrice ?? raw.firstPrice ?? raw.first_fee);
    // 续重费率（元/kg）；1688 有些返回"续重每 500g 费用"，这里保守按 kg
    tpl.addFeePerKg = _num(raw.addFeePerKg ?? raw.continuedPrice ?? raw.addFee ?? raw.add_weight_price ?? raw.continuedFee);
  }

  // 全零模板（没解析出有效运费）视为未采集
  const hasReal =
    tpl.mode === "free" ||
    tpl.freePostageAmount > 0 ||
    tpl.firstFee > 0 ||
    tpl.addFeePerKg > 0 ||
    tpl.firstPieceFee > 0 ||
    tpl.addPieceFee > 0;
  return hasReal ? tpl : null;
}

// =====================================================================
// 采集后处理 + 校验（DOM 为主 + 校验兜底架构核心）
// =====================================================================

/**
 * 统一后处理：补 SKU 主图 + 跑校验，把结果挂到 product._validation 与每个 v._suspicious。
 * 任何提取路径（JS 数据 / DOM）出口都走这里，保证产物结构一致、页面渲染有统一依据。
 */
function _postProcessProduct(product) {
  if (!product || typeof product !== "object") {
    return { _validation: { level: "error", warnings: [], errors: ["采集结果为空"], suspicious: {} } };
  }
  // 1) SKU 无独立图时，回退商品主图第一张（修复原 _mergeJSData 死代码导致的无图问题）
  if (product.variants && product.variants.length && product.images && product.images.length) {
    const cover = (typeof product.images[0] === "string")
      ? product.images[0]
      : (product.images[0] && product.images[0].url) || "";
    if (cover) {
      for (const v of product.variants) {
        if (!v.image) v.image = cover;
      }
    }
  }
  // 2) 校验
  const val = validateExtractedProduct(product);
  product._validation = val;
  if (product.variants && val.suspicious) {
    for (const v of product.variants) {
      v._suspicious = val.suspicious[v.sku_id] ? val.suspicious[v.sku_id].slice() : [];
    }
  }
  return product;
}

/**
 * 采集合理性校验。返回：
 *   level: "ok" | "warn" | "error"
 *   warnings: string[]
 *   errors: string[]
 *   suspicious: { [sku_id]: [field, ...] }   字段：price / weight / stock
 * 校验不过的字段不盲填错值，sidepanel 渲染时据此标红 + 留空让手动确认。
 */
function validateExtractedProduct(product) {
  const warnings = [];
  const errors = [];
  const suspicious = {};
  let level = "ok";

  const variants = product.variants || [];

  if (variants.length === 0) {
    errors.push("未采集到任何 SKU，请手动补充或检查页面");
    level = "error";
  } else if (variants.length > 100) {
    warnings.push(`SKU 数量异常多（${variants.length}），可能误采了参数表，请核对`);
    level = "warn";
  }

  for (const v of variants) {
    const sus = [];
    // 进价
    if (!(v.price > 0)) {
      sus.push("price");
      warnings.push(`「${v.spec_text || v.sku_id}」未采集到进价`);
    } else if (v.price > 100000) {
      sus.push("price");
      warnings.push(`「${v.spec_text || v.sku_id}」进价异常高（${v.price}），请确认单位`);
    }
    // 克重
    if (!(v.weight > 0)) {
      sus.push("weight");
      warnings.push(`「${v.spec_text || v.sku_id}」未采集到克重`);
    }
    // 库存（轻量，仅标 suspicious 供渲染参考，不进 warnings 刷屏）
    if (!(v.stock > 0)) {
      sus.push("stock");
    }
    if (sus.length) suspicious[v.sku_id] = sus;
  }

  // 商品级运费（轻量提示，不阻断导入）
  if (!(product.freight > 0)) {
    warnings.push("未采集到运费，单件成本将不含运费，可手动填写");
  }

  return { level, warnings, errors, suspicious };
}

// 暴露到 window 给 content script 用
if (typeof window !== "undefined") {
  window.__OzonExtractor = {
    extractFullProduct,
    _postProcessProduct,
    validateExtractedProduct,
    checkOzonReadiness,
    checkCompleteness,
    calc1688Freight,
    findBestBatch,
    defaultFreightTpl,
    _pickFreight,
    _extractAntTableDataSource,
    _extractPairsFromRow,
    _extractSpecsFromDOM,
    _extractWeightFromDOM,
    _extractPackageSizeFromDOM,
    _normalizeSpec,
    _stableSkuId,
    _mergeVariantLists,
    _variantKey,
    _variantsFromAntDataSource,
    _extractIndustrialPriceStock,
    _extractColorOptionsFromDOM,
    _combineColorWithSizeVariants,
    _looksLikeColorSpec,
    _looksLikeSizeSpec,
    _containsColorWord,
    _selectSkuTable,
    _extractMainPrice,
  };
}
