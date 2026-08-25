import assert from 'node:assert/strict'
import fs from 'node:fs'

const products = fs.readFileSync(
  new URL('../src/views/Products.vue', import.meta.url),
  'utf8',
)
const listing = fs.readFileSync(
  new URL('../src/views/Listing.vue', import.meta.url),
  'utf8',
)
const dashboard = fs.readFileSync(
  new URL('../src/views/Dashboard.vue', import.meta.url),
  'utf8',
)
const workbench = fs.readFileSync(
  new URL('../src/views/AIWorkbench.vue', import.meta.url),
  'utf8',
)
const settings = fs.readFileSync(
  new URL('../src/views/Settings.vue', import.meta.url),
  'utf8',
)
const diagnosis = fs.readFileSync(
  new URL('../src/views/ProductDiagnosis.vue', import.meta.url),
  'utf8',
)
const analytics = fs.readFileSync(
  new URL('../../backend/app/services/analytics_engine.py', import.meta.url),
  'utf8',
)
const exportRouter = fs.readFileSync(
  new URL('../../backend/app/routers/export.py', import.meta.url),
  'utf8',
)
const diagnosisEngine = fs.readFileSync(
  new URL('../../backend/app/services/diagnosis_engine.py', import.meta.url),
  'utf8',
)

assert.match(products, /\/api\/products\/batch-ai-complete/)
assert.doesNotMatch(products, /\/api\/ai\/batch-optimize/)
assert.match(products, /workflow\?\.next_action/)
assert.match(products, /批量AI补全/)
assert.doesNotMatch(products, /批量AI优化/)
assert.doesNotMatch(products, /去优化|去生图|去上架/)
assert.doesNotMatch(products, /AI工作台|图片生成/)
assert.match(listing, /还没有可审核的商品，请先去「AI 工作台」处理|还没有可审核的商品，请先去 AI 工作台处理/)
assert.doesNotMatch(listing, /还没有已优化的商品/)
assert.doesNotMatch(dashboard, /Opus|生成图片/)
assert.doesNotMatch(workbench, /Opus 深度分析|生成图片/)
assert.doesNotMatch(settings, /配置 Opus|Opus \+ OSS/)
assert.doesNotMatch(diagnosis, /\.s-optimized|\.s-draft/)
assert.doesNotMatch(diagnosis, /待优化|已优化/)
assert.doesNotMatch(analytics, /待优化|已优化/)
assert.doesNotMatch(exportRouter, /待优化|已优化/)
assert.doesNotMatch(diagnosisEngine, /待优化|已优化|AI优化/)
