// 插件配置 — 后端服务地址
const CONFIG = {
  // 后端 API 基础地址（本地开发用 localhost，生产可改）
  API_BASE: "http://localhost:8000",
  // 导入端点
  IMPORT_ENDPOINT: "/api/products/import-from-extension",
  // 标题+标签生成端点
  GENERATE_TITLE_ENDPOINT: "/api/listing/generate-title",
  // 请求超时（毫秒）
  TIMEOUT: 60000,
  // 单次批量采集上限
  MAX_BATCH: 20,
};

// 兼容 chrome.storage 不可用时的兜底
if (typeof globalThis !== "undefined" && !globalThis.CONFIG) {
  globalThis.CONFIG = CONFIG;
}
