import fs from "fs";
import vm from "vm";

let code = fs.readFileSync("sidepanel/sidepanel.js", "utf8");

// 内存中把关键顶层变量改为 var，使其可被外部注入
code = code.replace(/let spProduct = null;/, "var spProduct = null;");
code = code.replace(/let spSelectedSkus = [^;]*;/, "var spSelectedSkus = new Set();");
code = code.replace(/let spSkuInputs = [^;]*;/, "var spSkuInputs = {};");
code = code.replace(/let currentTabId = [^;]*;/, "var currentTabId = null;");
code = code.replace(/let lastSyncedSkuId = [^;]*;/, "var lastSyncedSkuId = null;");

// mock DOM
const captured = [];
function makeEl(tag) {
  const el = {
    tagName: tag, _innerHTML: "", className: "", dataset: {},
    classList: { add(){}, remove(){}, toggle(){}, contains(){return false;} },
    style: {},
    set innerHTML(v){ this._innerHTML = v; }, get innerHTML(){ return this._innerHTML; },
    textContent: "",
    querySelector(){ return makeEl("div"); },
    querySelectorAll(){ return []; },
    addEventListener(){}, setAttribute(){}, getAttribute(){ return null; },
    appendChild(c){ captured.push(c); },
  };
  return el;
}
const els = {};
function getEl(id){ if(!els[id]) els[id]=makeEl("div"); return els[id]; }

const sandbox = {
  console,
  document: { getElementById: getEl, createElement: makeEl, addEventListener(){}, querySelector(){return makeEl("div");} },
  chrome: {
    storage: { local: { get(k,cb){ cb({}); }, set(){}, onChanged: { addListener(){} } } },
    tabs: { sendMessage(){}, query(){return [];} },
    runtime: { sendMessage(){}, onMessage: { addListener(){} } },
  },
  window: {}, setTimeout, clearTimeout, location: { href: "" }, JSON,
};
sandbox.window = sandbox;
vm.createContext(sandbox);
vm.runInContext(code, sandbox);

// 注入 mock 数据并调用
sandbox.spProduct = {
  title: "测试商品", url: "https://detail.1688.com/offer/123.html",
  variants: [
    { sku_id: "A", spec: "红色 / XL", spec_text: "红色 / XL", price: null, image: "https://img.alicdn.com/a.jpg" },
    { sku_id: "B", spec: "蓝色 / L", spec_text: "蓝色 / L", price: 15.80, image: "" },
  ],
};
sandbox.spSelectedSkus = new Set();
sandbox.spSkuInputs = {};
vm.runInContext("renderSkuList()", sandbox);

console.log("捕获卡片数:", captured.length);
captured.forEach((card, i) => {
  const html = card._innerHTML;
  console.log(`\n=== 卡片 ${i} ===`);
  console.log("  长度:", html.length);
  console.log("  有 sku-card-body:", html.includes("sku-card-body"));
  console.log("  有 进货成本:", html.includes("进货成本"));
  console.log("  有 进价(元):", html.includes("进价(元)"));
  console.log("  有 AI 补充此款:", html.includes("AI 补充此款"));
  console.log("  有 导入商品库:", html.includes("导入商品库"));
});
fs.writeFileSync("tests/render_real_output.html", captured.map(c=>c._innerHTML).join("\n<hr>\n"));
console.log("\n已写入 tests/render_real_output.html");
