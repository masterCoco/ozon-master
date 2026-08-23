import assert from 'node:assert/strict'
import fs from 'node:fs'

const source = fs.readFileSync(
  new URL('../src/views/Products.vue', import.meta.url),
  'utf8',
)

assert.match(source, /\/api\/products\/batch-ai-complete/)
assert.doesNotMatch(source, /\/api\/ai\/batch-optimize/)
assert.match(source, /workflow\?\.next_action/)
