// verify_real_dump.js
// 用真实 dump_raw_1688.json 的 HTML，在 jsdom 里加载真实 extractors.js，
// 验证 _extractVariantsFromDOM 对「颜色×尺码 16 行组合表（ms-track 容器）」页面，
// 忠实返回 16 个独立 SKU（4 颜色 × 4 尺码），每 SKU 带颜色/尺码/重量(g)/价格。
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const { JSDOM } = require("jsdom");

const EXT = path.resolve(__dirname, "..");
const dumpPath = process.argv[2] || "C:/Users/Lenovo/Downloads/dump_raw_1688 (1).json";
const extractorsSrc = fs.readFileSync(path.join(EXT, "content", "extractors.js"), "utf8");

const dump = JSON.parse(fs.readFileSync(dumpPath, "utf8"));
const html = dump.html;

const dom = new JSDOM(html, { runScripts: "outside-only", pretendToBeVisual: true });
const { window } = dom;

const noop = () => {};
const sandbox = {
  console,
  chrome: {
    runtime: { onMessage: { addListener: noop }, sendMessage: () => Promise.resolve({}) },
    storage: { local: { set: () => Promise.resolve(), get: () => Promise.resolve({}) } },
    tabs: { sendMessage: () => Promise.resolve({}), query: () => [] },
  },
  document: window.document,
  window: window,
  location: window.location,
  setTimeout: noop,
  setInterval: noop,
  MutationObserver: window.MutationObserver,
  URL: window.URL,
  Blob: window.Blob,
};
sandbox.window = window;

vm.createContext(sandbox);
vm.runInContext(extractorsSrc, sandbox, { filename: "extractors.js" });

const variants = sandbox._extractVariantsFromDOM();
console.log("=== 解析结果 ===");
console.log("SKU 数量:", variants.length);
console.log("价格分布:", [...new Set(variants.map(v => v.price))]);
console.log("重量分布:", [...new Set(variants.map(v => v.weight))]);
console.log("所有 SKU:");
variants.forEach(v => console.log("  ", JSON.stringify(v.spec), "price=", v.price, "stock=", v.stock, "weight=", v.weight));

let pass = 0, fail = 0;
function assert(name, cond, detail) {
  if (cond) { pass++; console.log("[PASS]", name); }
  else { fail++; console.log("[FAIL]", name, "->", detail); }
}

assert("解析出 16 个独立 SKU（4 颜色 × 4 尺码）", variants.length === 16, `got=${variants.length}`);
assert("每个 SKU 都是「颜色 / 尺码」组合", variants.every(v => v.spec.includes(" / ")), "有 SKU 不是组合格式");
assert("4 个颜色都存在", ["肤色", "黑色", "白色", "咖色"].every(c => variants.some(v => v.spec.includes(c))), "颜色不全");
assert("尺码包含 S/M/L/XL", ["S 32", "M 34", "L 36", "XL 38"].every(s => variants.some(v => v.spec.includes(s))), "尺码不全");
assert("每个 SKU 都有重量(g)", variants.every(v => v.weight > 0), `有 SKU 无重量`);
assert("每个 SKU 都有库存", variants.every(v => v.stock > 0), `有 SKU 无库存`);
assert("尺码营销后缀已清洗 (无'前显胸大')", variants.every(v => !v.spec_text.includes("前显胸大")), "营销后缀未清洗");
assert("价格统一为 15.5 (来自 mainPrice)", variants.every(v => v.price === 15.5), `价格=${[...new Set(variants.map(v=>v.price))]}`);
assert("没有 '、' 拼接的参数表脏 SKU", !variants.some(v => v.spec.includes("、")), "参数表脏数据混入");

// ===== 采集质量校验（DOM 为主 + 校验兜底）=====
try {
  const product = sandbox.extractFullProduct();
  assert("extractFullProduct 返回带 _validation", !!(product && product._validation), "无校验结果");
  assert("采集质量 level 非 error", product._validation && product._validation.level !== "error", `level=${product._validation && product._validation.level}`);
  assert("每个 SKU 都挂了 _suspicious 数组", product.variants.every(v => Array.isArray(v._suspicious)), "SKU 缺 _suspicious");
  assert("16 SKU 均有 weight>0 与 price>0（非可疑进价/克重）", product.variants.every(v => v.weight > 0 && v.price > 0), "有 SKU 缺重量或进价");
  // 单独验证死代码修复：_postProcessProduct 应给无图 SKU 回退商品主图（不依赖 jsdom 图片提取）
  const fakeProduct = {
    title: "测试", images: ["https://img.example.com/cover.jpg"],
    variants: [
      { sku_id: "a", spec: "X", price: 1, weight: 1, stock: 1 },
      { sku_id: "b", spec: "Y", price: 2, weight: 2, stock: 2, image: "https://img.example.com/b.jpg" },
    ],
  };
  const pp = sandbox._postProcessProduct(fakeProduct);
  assert("无图 SKU 回退主图（死代码修复）", pp.variants.every(v => !!v.image), "有 SKU 无图");
  assert("已有图的 SKU 不被主图覆盖", pp.variants.find(v => v.sku_id === "b").image === "https://img.example.com/b.jpg", "主图覆盖了原图");
} catch (e) {
  console.error("EXTRACT ERROR STACK:\n", e.stack);
  assert("extractFullProduct 校验链路不抛异常", false, e.message);
}

console.log(`\n结果: ${pass} passed, ${fail} failed`);
process.exit(fail === 0 ? 0 : 1);
