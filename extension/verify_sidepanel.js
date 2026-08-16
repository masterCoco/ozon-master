// 校验 manifest + background 是否处于"右键图标会出现『在侧边栏中打开』菜单项"的必备状态
// 说明：这是"配置前提"检查，不是真的去点 GUI。Chrome 是否显示该菜单项由以下条件决定。
const fs = require("fs");
const path = require("path");

const EXT = path.resolve(__dirname);
const manifestPath = path.join(EXT, "manifest.json");
const bgPath = path.join(EXT, "background.js");

const checks = [];
function check(name, cond, detail) {
  checks.push({ name, pass: !!cond, detail });
}

const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf8"));
const sidePanelPath = manifest.side_panel && manifest.side_panel.default_path;
const sidePanelFile = sidePanelPath ? path.join(EXT, sidePanelPath) : null;

check("permissions 含 sidePanel",
  Array.isArray(manifest.permissions) && manifest.permissions.includes("sidePanel"),
  "manifest.permissions = " + JSON.stringify(manifest.permissions));

check("side_panel.default_path 已设置",
  !!sidePanelPath,
  "side_panel.default_path = " + sidePanelPath);

check("side_panel.default_path 指向的文件真实存在",
  sidePanelFile && fs.existsSync(sidePanelFile),
  sidePanelFile ? (fs.existsSync(sidePanelFile) ? "存在" : "不存在！") : "路径为空");

check("action.default_popup 已移除（关键修复）",
  !manifest.action || !manifest.action.default_popup,
  "action.default_popup = " + (manifest.action && manifest.action.default_popup ? manifest.action.default_popup : "(无，正确)"));

const bg = fs.readFileSync(bgPath, "utf8");
check("background 调用 setPanelBehavior({openPanelOnActionClick:true})",
  /setPanelBehavior\(\s*\{\s*openPanelOnActionClick\s*:\s*true\s*\}/.test(bg),
  "图标点击直接开侧边栏");

check("background 没有遗留 openPanelOnActionClick:false 的旧配置",
  !/openPanelOnActionClick\s*:\s*false/.test(bg),
  "无 false 残留");

let allPass = true;
console.log("========== 侧边栏右键菜单 前置条件校验 ==========");
for (const c of checks) {
  if (!c.pass) allPass = false;
  console.log((c.pass ? "[PASS] " : "[FAIL] ") + c.name + "\n       -> " + c.detail);
}
console.log("===============================================");
console.log(allPass
  ? "结论: 配置已处于 Chrome 显示『在侧边栏中打开』菜单项所需的完整状态。"
  : "结论: 仍有前置条件未满足，需修复上面 [FAIL] 项。");
process.exit(allPass ? 0 : 1);
