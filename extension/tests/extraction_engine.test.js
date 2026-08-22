// extraction_engine.test.js
// 在 Node 里用 vm 加载真实的 content/extractors.js 与 content/detail.js，
// 喂入「仿 1688 新版 Ant Design 表格的 React 节点 dataSource」，
// 验证真实进价提取引擎（_reactText / _variantsFromAntDataSource / _parsePriceLadder）
// 与「页面→卡片」规格匹配算法是否真的能工作（无需真机 1688）。
//
// 运行：node extension/tests/extraction_engine.test.js

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const EXT = path.resolve(__dirname, "..");
const extractorsSrc = fs.readFileSync(path.join(EXT, "content", "extractors.js"), "utf8");
const detailSrc = fs.readFileSync(path.join(EXT, "content", "detail.js"), "utf8");

// ---- 构造最小浏览器环境桩（仅满足两个文件「顶层」所需，不进入函数体） ----
const noop = () => {};
const sandbox = {
  console,
  // detail.js 顶层会注册 chrome 监听器、并读取 document.readyState
  chrome: {
    runtime: {
      onMessage: { addListener: noop },
      sendMessage: () => Promise.resolve({}),
    },
    storage: { local: { set: () => Promise.resolve(), get: () => Promise.resolve({}) } },
    tabs: { sendMessage: () => Promise.resolve({}), query: () => [] },
  },
  document: {
    readyState: "loading",
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener: noop,
    body: { innerText: "" },
    title: "",
  },
  window: { addEventListener: noop },
  location: { href: "" },
  setTimeout: noop,
  setInterval: noop,
  MutationObserver: function () { return { observe: noop, disconnect: noop }; },
};
// 不定义 window.__OzonExtractor 的赋值目标，extractors.js 末尾的
// `if (typeof window !== "undefined")` 会因 window 存在而执行——
// 这里 window 存在，所以会把导出挂到 window 上，无妨。

vm.createContext(sandbox);
vm.runInContext(extractorsSrc, sandbox, { filename: "extractors.js" });
vm.runInContext(detailSrc, sandbox, { filename: "detail.js" });

const { _reactText, _variantsFromAntDataSource, _parsePriceLadder, _normalizeImgUrl } = sandbox;
const { _normalizeSpec, _stableSkuId, _mergeVariantLists, _variantKey } = sandbox;
const { _extractPairsFromRow, _extractSpecsFromDOM, _extractWeightFromDOM } = sandbox;
const { _extractColorOptionsFromDOM, _combineColorWithSizeVariants } = sandbox;
const { _looksLikeColorSpec, _looksLikeSizeSpec } = sandbox;
const { parseSpecTokens } = sandbox;

// ---- 断言工具 ----
let pass = 0, fail = 0;
function assert(name, cond, detail) {
  if (cond) { pass++; console.log(`[PASS] ${name}`); }
  else { fail++; console.log(`[FAIL] ${name}\n       -> ${detail || ""}`); }
}
function approx(a, b, eps = 1e-6) { return Math.abs(a - b) < eps; }

// ============================================================
// 1) _reactText：把 React 渲染节点拍平成纯文本（这是修进价为空的根）
// ============================================================
assert("_reactText 处理 {props:{children:'¥15.80'}}",
  _reactText({ props: { children: "¥15.80" } }) === "¥15.80",
  `got=${_reactText({ props: { children: "¥15.80" } })}`);

assert("_reactText 处理数组 children ['¥','15.80']",
  _reactText({ props: { children: ["¥", "15.80"] } }) === "¥15.80",
  `got=${_reactText({ props: { children: ["¥", "15.80"] } })}`);

assert("_reactText 处理多层嵌套 React 节点",
  _reactText({ props: { children: { props: { children: "深层价" } } } }) === "深层价",
  `got=${_reactText({ props: { children: { props: { children: "深层价" } } } })}`);

assert("_reactText null -> 空串", _reactText(null) === "", `got=${_reactText(null)}`);
assert("_reactText 数字 -> 字符串", _reactText(42) === "42", `got=${_reactText(42)}`);

// ============================================================
// 2) _variantsFromAntDataSource：仿 1688 新版 AntD 表格的 dataSource
//    价格列是 React 节点（<span>¥15.80</span>），库存/图/阶梯价混在单元格里
// ============================================================
const mockDS = {
  columns: [
    { title: "颜色", dataIndex: "color" },
    { title: "尺寸", dataIndex: "size" },
    { title: "批发价", dataIndex: "price" },
    { title: "库存", dataIndex: "stock" },
    { title: "商品图", dataIndex: "img" },
    { title: "阶梯价", dataIndex: "ladder" },
  ],
  rows: [
    {
      color: "红色",
      size: "XL",
      price: { props: { children: "¥15.80" } },          // React 节点价格
      stock: "1234 件",
      img: "https://cbu01.alicdn.com/img/ibank/xxx.jpg",
      ladder: "2件起批 ¥14.50；10件起批 ¥13.00",
    },
    {
      color: "蓝色",
      size: "L",
      price: { props: { children: ["¥", "12.30"] } },     // 数组 children
      stock: "888 个",
      img: "//gd2.alicdn.com/img/yyy.png",                // 协议相对 URL
      ladder: "",
    },
    {
      color: "黑色",
      size: "M",
      price: "¥9.99",                                      // 纯字符串兜底
      stock: "0",
      img: "",
      ladder: "≥50 ¥8.50",
    },
  ],
};

const variants = _variantsFromAntDataSource(mockDS);
assert("提取到 3 个 variant", variants.length === 3, `got=${variants.length}`);
if (variants.length === 3) {
  const v0 = variants[0], v1 = variants[1], v2 = variants[2];

  assert("v0 规格 = 红色 / XL", v0.spec === "红色 / XL", `got=${v0.spec}`);
  assert("v0 真实进价 = 15.80（React 节点也读到）", approx(v0.price, 15.80), `got=${v0.price}`);
  assert("v0 库存 = 1234", v0.stock === 1234, `got=${v0.stock}`);
  assert("v0 主图被标准化为 https", v0.image === "https://cbu01.alicdn.com/img/ibank/xxx.jpg", `got=${v0.image}`);
  assert("v0 阶梯价 2 档", Array.isArray(v0.price_ladder) && v0.price_ladder.length === 2, `got=${JSON.stringify(v0.price_ladder)}`);
  if (v0.price_ladder && v0.price_ladder.length === 2) {
    assert("v0 阶梯价[0] = 2件¥14.5", v0.price_ladder[0].min_quantity === 2 && approx(v0.price_ladder[0].price, 14.5), `got=${JSON.stringify(v0.price_ladder[0])}`);
    assert("v0 阶梯价[1] = 10件¥13.0", v0.price_ladder[1].min_quantity === 10 && approx(v0.price_ladder[1].price, 13.0), `got=${JSON.stringify(v0.price_ladder[1])}`);
  }

  assert("v1 真实进价 = 12.30（数组 children）", approx(v1.price, 12.30), `got=${v1.price}`);
  assert("v1 库存 = 888", v1.stock === 888, `got=${v1.stock}`);
  assert("v1 协议相对 URL 补 https", v1.image === "https://gd2.alicdn.com/img/yyy.png", `got=${v1.image}`);

  assert("v2 真实进价 = 9.99（纯字符串）", approx(v2.price, 9.99), `got=${v2.price}`);
  assert("v2 库存 = 0", v2.stock === 0, `got=${v2.stock}`);
  assert("v2 阶梯价 ≥50 ¥8.5", v2.price_ladder && v2.price_ladder.length === 1 && v2.price_ladder[0].min_quantity === 50 && approx(v2.price_ladder[0].price, 8.5), `got=${JSON.stringify(v2.price_ladder)}`);
}

// ============================================================
// 3) _parsePriceLadder 单测
// ============================================================
const pl = _parsePriceLadder("2件起批 ¥14.50；10件起批 ¥13.00");
assert("_parsePriceLadder 返回 2 档", Array.isArray(pl) && pl.length === 2, `got=${JSON.stringify(pl)}`);

// ============================================================
// 4) parseSpecTokens：规格文本 -> 叶子取值
// ============================================================
assert("parseSpecTokens 去前缀", JSON.stringify(parseSpecTokens("颜色:红色 / 尺寸:XL")) === JSON.stringify(["红色", "XL"]), `got=${JSON.stringify(parseSpecTokens("颜色:红色 / 尺寸:XL"))}`);
assert("parseSpecTokens 无前缀", JSON.stringify(parseSpecTokens("红色 / XL")) === JSON.stringify(["红色", "XL"]), `got=${JSON.stringify(parseSpecTokens("红色 / XL"))}`);
assert("parseSpecTokens 全角分隔", JSON.stringify(parseSpecTokens("红色｜XL")) === JSON.stringify(["红色", "XL"]), `got=${JSON.stringify(parseSpecTokens("红色｜XL"))}`);

// ============================================================
// 5) 页面→卡片 规格匹配（与 sidepanel.js applyLiveSelection 修正后同算法）
//    这是「真实进价自动填入对应卡片」的核心判定。
// ============================================================
function matchCardForLive(variants, pageTokens) {
  const norm = (s) => String(s || "").trim().toLowerCase();
  const ptNorm = (pageTokens || []).map(norm).filter(Boolean);
  let bestId = null, bestMatched = -1;
  for (const v of variants) {
    const cardTokens = parseSpecTokens(v.spec_text || v.spec || "").map(norm).filter(Boolean);
    let matched = 0;
    for (const pt of ptNorm) {
      if (cardTokens.includes(pt)) matched++; // 精确集合命中，顺序无关
    }
    if (matched > bestMatched) { bestMatched = matched; bestId = v.sku_id; }
  }
  return (bestId && bestMatched === ptNorm.length && bestMatched > 0) ? bestId : null;
}

// 卡片集：C 含一个「多余且也会匹配页面 token」的取值（红色系），用于暴露旧算法 bug
const cards = [
  { sku_id: "A", spec: "红色 / XL" },
  { sku_id: "B", spec: "蓝色 / L" },
  { sku_id: "C", spec: "红色 / 红色系 / XL" }, // 多余 token「红色系」同样匹配页面「红色」
];

assert("页面[红色,XL] -> 命中 A", matchCardForLive(cards, ["红色", "XL"]) === "A", `got=${matchCardForLive(cards, ["红色", "XL"])}`);
assert("页面[蓝色,L] -> 命中 B", matchCardForLive(cards, ["蓝色", "L"]) === "B", `got=${matchCardForLive(cards, ["蓝色", "L"])}`);
assert("页面[绿色] -> 无命中（不误填）", matchCardForLive(cards, ["绿色"]) === null, `got=${matchCardForLive(cards, ["绿色"])}`);
assert("页面[红色,XXL] -> 无命中（部分匹配不填错卡）", matchCardForLive(cards, ["红色", "XXL"]) === null, `got=${matchCardForLive(cards, ["红色", "XXL"])}`);

// 演示旧算法的 bug：把 (page×card) 命中对数当分数，要求 === pageTokens.length。
// 当唯一命中卡片含「多余匹配 token」时，分数会超过 pageTokens.length 而漏填。
function matchCardOldBuggy(variants, pageTokens) {
  let bestId = null, bestScore = -1;
  for (const v of variants) {
    const cardTokens = parseSpecTokens(v.spec_text || v.spec || "");
    let s = 0;
    for (const pt of pageTokens) for (const ct of cardTokens) if (pt && ct && (ct.includes(pt) || pt.includes(ct))) s++;
    if (s > bestScore) { bestScore = s; bestId = v.sku_id; }
  }
  return (bestId && bestScore === pageTokens.length && bestScore > 0) ? bestId : null;
}

const onlyC = [{ sku_id: "C", spec: "红色 / 红色系 / XL" }];
assert("修复后：页面[红色,XL] 在「含多余匹配 token 的卡片」上仍正确命中 C",
  matchCardForLive(onlyC, ["红色", "XL"]) === "C", `got=${matchCardForLive(onlyC, ["红色", "XL"])}`);
assert("对照：旧算法在此场景下漏填（返回 null），证明修复必要",
  matchCardOldBuggy(onlyC, ["红色", "XL"]) === null, `旧算法返回=${matchCardOldBuggy(onlyC, ["红色", "XL"])}（应为 null，即漏填）`);

// ============================================================
// 6) SKU 提取去重重构（解决"规格串了 / 价格错位 / 数量虚高"）
// ============================================================

// 6.1 spec 归一化：各来源格式统一
assert("_normalizeSpec 去维度前缀", _normalizeSpec("颜色:红色 / 尺码:XL") === "红色 / XL", `got=${_normalizeSpec("颜色:红色 / 尺码:XL")}`);
assert("_normalizeSpec 无前缀保持", _normalizeSpec("红色 / XL") === "红色 / XL", `got=${_normalizeSpec("红色 / XL")}`);
assert("_normalizeSpec 全角分隔符统一", _normalizeSpec("红色｜XL") === "红色 / XL", `got=${_normalizeSpec("红色｜XL")}`);
assert("_normalizeSpec 中文冒号去前缀", _normalizeSpec("颜色：红色 / 尺码：XL") === "红色 / XL", `got=${_normalizeSpec("颜色：红色 / 尺码：XL")}`);
assert("_normalizeSpec 去包裹符号", _normalizeSpec("【红色】/（XL）") === "红色 / XL", `got=${_normalizeSpec("【红色】/（XL）")}`);

// 6.2 sku_id 稳定：同 spec 同 id，不同 spec 不同 id
assert("_stableSkuId 稳定（同 spec 同 id）", _stableSkuId("红色 / XL") === _stableSkuId("红色 / XL"), "");
assert("_stableSkuId 归一化后同 id（格式不同同规格）", _stableSkuId("红色 / XL") === _stableSkuId("颜色:红色 / 尺码:XL"), `got=${_stableSkuId("颜色:红色 / 尺码:XL")}`);
assert("_stableSkuId 不同 spec 不同 id", _stableSkuId("红色 / XL") !== _stableSkuId("蓝色 / L"), "");

// 6.3 合并：归一化 spec 去重（"红色 / XL" 与 "颜色:红色 / 尺码:XL" 是同一 SKU）
const jsList = [
  { sku_id: "sku_001", spec: "红色 / XL", spec_text: "红色 / XL", price: 15.8, stock: 100, image: "" },
  { sku_id: "sku_002", spec: "蓝色 / L", spec_text: "蓝色 / L", price: 12.3, stock: 50, image: "" },
];
const domList = [
  { sku_id: "spec_abc", spec: "颜色:红色 / 尺码:XL", spec_text: "红色 / XL", price: 0, stock: 100, image: "https://img.alicdn.com/red_xl.jpg", _estimated: false },
  { sku_id: "spec_def", spec: "颜色:蓝色 / 尺码:L", spec_text: "蓝色 / L", price: 9.9, stock: 50, image: "", _estimated: false },
];
const merged = _mergeVariantLists(jsList, domList);
assert("合并后数量=2（同规格不同格式去重）", merged.length === 2, `got=${merged.length}, list=${JSON.stringify(merged.map(m => m.spec_text))}`);
assert("合并后价格以 JS 为准（15.8 不被 DOM 的 0 覆盖）",
  merged.find(m => m.spec_text === "红色 / XL")?.price === 15.8,
  `got=${merged.find(m => m.spec_text === "红色 / XL")?.price}`);
assert("合并后图片由 DOM 补（JS 空图补 DOM 图）",
  merged.find(m => m.spec_text === "红色 / XL")?.image === "https://img.alicdn.com/red_xl.jpg",
  `got=${merged.find(m => m.spec_text === "红色 / XL")?.image}`);
assert("合并后 JS 缺失价格时用 DOM 补（蓝 L 用 DOM 的 9.9？否——JS 有 12.3 为准）",
  merged.find(m => m.spec_text === "蓝色 / L")?.price === 12.3,
  `got=${merged.find(m => m.spec_text === "蓝色 / L")?.price}`);

// 6.4 合并：JS 无价格 + DOM 有价格 → 用 DOM 补价
const jsNoPrice = [{ sku_id: "spec_x", spec: "黑色 / M", spec_text: "黑色 / M", price: 0, stock: 0, image: "" }];
const domWithPrice = [{ sku_id: "spec_y", spec: "颜色:黑色 / 尺码:M", spec_text: "黑色 / M", price: 18.8, stock: 30, image: "" }];
const merged2 = _mergeVariantLists(jsNoPrice, domWithPrice);
assert("JS 无价格时 DOM 补价（0 → 18.8）",
  merged2[0]?.price === 18.8, `got=${merged2[0]?.price}`);

// 6.5 _variantKey 归一化
assert("_variantKey 用 spec_text", _variantKey({ spec_text: "红色 / XL", spec: "颜色:红色 / 尺码:XL", sku_id: "x" }) === "红色 / XL", "");
assert("_variantKey 无 spec_text 时归一化 spec", _variantKey({ spec: "颜色:红色 / 尺码:XL", sku_id: "x" }) === "红色 / XL", `got=${_variantKey({ spec: "颜色:红色 / 尺码:XL", sku_id: "x" })}`);

// ============================================================
// 7) 商品属性表提取：支持 1688 新版 4 列（key/value/key/value）布局
// ============================================================

// 7.1 _extractPairsFromRow 单元级
function makeRow(cells) {
  return {
    querySelectorAll: (sel) => {
      if (sel !== "td, th") return [];
      return cells.map((t) => ({ textContent: t }));
    },
  };
}

const pairs2 = _extractPairsFromRow(makeRow(["颜色", "红色"]));
assert("2 列属性行提取 (颜色=红色)",
  pairs2.length === 1 && pairs2[0][0] === "颜色" && pairs2[0][1] === "红色",
  JSON.stringify(pairs2));

const pairs4 = _extractPairsFromRow(makeRow(["款式", "大露背", "面料名称", "锦纶"]));
assert("4 列属性行提取 2 对",
  pairs4.length === 2 && pairs4[0][0] === "款式" && pairs4[0][1] === "大露背" && pairs4[1][0] === "面料名称" && pairs4[1][1] === "锦纶",
  JSON.stringify(pairs4));

const pairs6 = _extractPairsFromRow(makeRow(["A", "1", "B", "2", "C", "3"]));
assert("6 列属性行提取 3 对", pairs6.length === 3, JSON.stringify(pairs6));

// 7.2 _extractSpecsFromDOM 整表级（模拟截图中的 1688 商品属性表）
(function () {
  // 还原原始 stub，避免影响其他测试
  const origQuerySelectorAll = sandbox.document.querySelectorAll;
  const origQuerySelector = sandbox.document.querySelector;

  // 伪造 4 列属性表 DOM
  const attrTableHTML = `
    <table class="attribute-table">
      <tr><td>款式</td><td>大露背</td><td>面料名称</td><td>锦纶</td></tr>
      <tr><td>功能</td><td>聚拢,舒适</td><td>主面料成分</td><td>锦纶</td></tr>
      <tr><td>模杯面料</td><td>聚酰胺纤维(锦纶)</td><td>模杯类型</td><td>中模杯</td></tr>
      <tr><td>里料成分</td><td>锦纶</td><td>适用年龄段</td><td>青年（18-40周岁）</td></tr>
      <tr><td>产地</td><td>谷饶</td><td>品牌</td><td>其他</td></tr>
      <tr><td>货号</td><td>如梦月光</td><td>颜色</td><td>前扣式露背--肤色、前扣式露背--黑色、前扣式露背--白色、前扣式露背--咖色</td></tr>
    </table>
  `;

  function parseAttrTable(html) {
    // 轻量解析：按 tr/td 切分，构造 fake row/cell 对象
    const rows = [];
    const trRe = /<tr[^>]*>(.*?)<\/tr>/gi;
    const tdRe = /<t[dh][^>]*>(.*?)<\/t[dh]>/gi;
    let trm;
    while ((trm = trRe.exec(html))) {
      const cells = [];
      let tdm;
      while ((tdm = tdRe.exec(trm[1]))) {
        cells.push(tdm[1].replace(/<[^>]+>/g, "").trim());
      }
      if (cells.length) rows.push(makeRow(cells));
    }
    return rows;
  }

  const fakeRows = parseAttrTable(attrTableHTML);

  sandbox.document.querySelectorAll = (sel) => {
    // 只有属性表相关选择器返回伪造行；其他返回空数组
    if (/attribute|attr-list|obj-level3|attribute-content|ant-table-tbody|table\s*tr/.test(sel)) {
      return fakeRows;
    }
    return [];
  };
  sandbox.document.querySelector = () => null;

  const specs = _extractSpecsFromDOM();
  assert("4 列属性表提取到 ≥10 个属性", Object.keys(specs).length >= 10,
    `got=${Object.keys(specs).length}: ${JSON.stringify(specs)}`);
  assert("4 列属性表包含「款式=大露背」", specs["款式"] === "大露背", JSON.stringify(specs));
  assert("4 列属性表包含「面料名称=锦纶」", specs["面料名称"] === "锦纶", JSON.stringify(specs));
  assert("4 列属性表包含「品牌=其他」", specs["品牌"] === "其他", JSON.stringify(specs));
  assert("4 列属性表包含「适用年龄段=青年（18-40周岁）」", specs["适用年龄段"] === "青年（18-40周岁）", JSON.stringify(specs));

  sandbox.document.querySelectorAll = origQuerySelectorAll;
  sandbox.document.querySelector = origQuerySelector;
})();

// ============================================================
// 8) SKU 表格过滤：库存/价格汇总行不能当 SKU（对应截图红框问题）
// ============================================================
(function () {
  // 模拟 1688 文胸商品 SKU 表格：含颜色、尺码（带营销后缀）、价格、库存列
  // 其中混入两行汇总/库存行："库存498件" / "库存499件"，必须被过滤
  const skuRows = [
    { color: "前扣式露背--肤色", size: "XL 38 / 85AB杯 前显胸大-后秀性感", price: "¥15.50", stock: "库存498件", img: "//img.alicdn.com/a.jpg" },
    { color: "前扣式露背--肤色", size: "S 32 / 70AB杯 前显胸大-后秀性感", price: "¥15.50", stock: "库存499件", img: "" },
    { color: "前扣式露背--黑色", size: "M 34 / 75AB杯 前显胸大-后秀性感", price: "¥15.50", stock: "库存494件", img: "" },
    // 以下两行是错误来源：纯库存汇总行
    { color: "库存498件", size: "", price: "", stock: "", img: "" },
    { color: "库存499件", size: "", price: "", stock: "", img: "" },
  ];

  const ds = {
    columns: [
      { title: "颜色", dataIndex: "color" },
      { title: "尺码", dataIndex: "size" },
      { title: "价格", dataIndex: "price" },
      { title: "库存", dataIndex: "stock" },
      { title: "商品图", dataIndex: "img" },
    ],
    rows: skuRows,
  };

  const vars = _variantsFromAntDataSource(ds);
  assert("SKU 过滤后只剩 3 个真实规格（库存行被丢弃）", vars.length === 3, `got=${vars.length}: ${JSON.stringify(vars.map(v => v.spec_text))}`);
  assert("尺码营销后缀被清洗：XL 38 / 85AB杯", vars.some(v => v.spec_text.includes("XL 38 / 85AB杯") && !v.spec_text.includes("前显胸大")), `got=${JSON.stringify(vars.map(v => v.spec_text))}`);
  assert("没有 SKU 规格叫「库存498件」", !vars.some(v => /库存\d+件/.test(v.spec_text)), `got=${JSON.stringify(vars.map(v => v.spec_text))}`);
  assert("肤色 XL 价格正确", vars.some(v => v.spec_text.includes("XL 38 / 85AB杯") && v.price === 15.5), `got=${JSON.stringify(vars)}`);
})();

// ============================================================
// 9) 颜色/尺码分离结构：尺码表格 + 顶部颜色选择器 => 笛卡尔积组合
// ============================================================
(function () {
  // 9.1 颜色/尺码维度判断
  assert("_looksLikeSizeSpec 识别 XL 38 / 85AB杯", _looksLikeSizeSpec("XL 38 / 85AB杯"), "");
  assert("_looksLikeColorSpec 识别 肤色", _looksLikeColorSpec("肤色"), "");
  assert("_looksLikeColorSpec 不误判尺码", !_looksLikeColorSpec("XL 38 / 85AB杯"), "");

  // 9.2 按颜色主规格合并尺码范围
  const colorOptions = [
    { name: "肤色", image: "//img.alicdn.com/skin.jpg" },
    { name: "黑色", image: "//img.alicdn.com/black.jpg" },
    { name: "白色", image: "//img.alicdn.com/white.jpg" },
    { name: "咖色", image: "//img.alicdn.com/coffee.jpg" },
  ];
  const sizeVariants = [
    { spec: "XL 38 / 85AB杯", spec_text: "XL 38 / 85AB杯", price: 15.5, stock: 498, image: "", price_ladder: [] },
    { spec: "S 32 / 70AB杯", spec_text: "S 32 / 70AB杯", price: 15.5, stock: 499, image: "", price_ladder: [] },
    { spec: "M 34 / 75AB杯", spec_text: "M 34 / 75AB杯", price: 15.5, stock: 494, image: "", price_ladder: [] },
    { spec: "L 36 / 80AB杯", spec_text: "L 36 / 80AB杯", price: 15.5, stock: 495, image: "", price_ladder: [] },
  ];
  const combined = _combineColorWithSizeVariants(colorOptions, sizeVariants);
  assert("4 颜色 × 4 尺码 = 16 个独立 SKU", combined.length === 16, `got=${combined.length}`);
  assert("组合 SKU 含颜色", combined[0].spec.includes("肤色"), `got=${combined[0].spec}`);
  assert("组合 SKU 含尺码", combined[0].spec.includes("XL 38"), `got=${combined[0].spec}`);
  assert("组合 SKU 价格保留", combined[0].price === 15.5, `got=${combined[0].price}`);
  assert("组合 SKU 图片使用颜色图", combined[0].image === "https://img.alicdn.com/skin.jpg", `got=${combined[0].image}`);

  // 9.3 颜色选择器 DOM 提取（mock）
  const origQuerySelector = sandbox.document.querySelector;
  const origQuerySelectorAll = sandbox.document.querySelectorAll;

  function makeEl(text, imgSrc) {
    return {
      textContent: text,
      querySelector: () => imgSrc ? { getAttribute: () => imgSrc } : null,
      getAttribute: () => null,
    };
  }

  const fakeColorItems = [makeEl("肤色", "//img/skin.jpg"), makeEl("黑色", "//img/black.jpg")];
  const fakeContainer = {
    querySelectorAll: () => fakeColorItems,
    textContent: "颜色",
  };

  sandbox.document.querySelector = (sel) => {
    if (/color-list|colorList|color-sku|sku-color|prop.*color|sku.*color/i.test(sel)) return fakeContainer;
    return null;
  };
  sandbox.document.querySelectorAll = () => [];

  const colors = _extractColorOptionsFromDOM();
  assert("颜色选择器提取到 2 个颜色", colors.length === 2, `got=${colors.length}`);
  assert("颜色图片被标准化", colors[0].image === "https://img/skin.jpg", `got=${colors[0].image}`);

  sandbox.document.querySelector = origQuerySelector;
  sandbox.document.querySelectorAll = origQuerySelectorAll;
})();

// ============================================================
console.log("\n===============================================");
console.log(`结果: ${pass} passed, ${fail} failed`);
console.log("===============================================");
process.exit(fail === 0 ? 0 : 1);
