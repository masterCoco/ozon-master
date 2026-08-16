<template>
  <div class="ai-page">
    <div class="page-header">
      <h2>AI智能优化</h2>
      <p class="page-subtitle">将1688商品智能转化为Ozon俄语优化版本</p>
    </div>

    <PipelineStepper current="ai" />

    <!-- 操作栏 -->
    <div class="toolbar">
      <div class="toolbar-left">
        <span class="toolbar-info" v-if="products.length">
          共 {{ products.length }} 个商品，{{ optimizedCount }} 个已优化
        </span>
        <span class="toolbar-info muted" v-else>商品库暂无商品，请先去「1688选品」搜索入库</span>
      </div>
      <div class="toolbar-right">
        <button @click="batchOptimize" :disabled="!selected.length || optimizing" class="btn-primary">
          批量优化 ({{ selected.length }})
        </button>
      </div>
    </div>

    <!-- 商品列表 -->
    <div v-if="products.length" class="products-table-wrap">
      <table class="products-table">
        <thead>
          <tr>
            <th class="col-check">
              <input type="checkbox" @change="toggleAll" :checked="allSelected" />
            </th>
            <th class="col-img">图片</th>
            <th class="col-title">商品</th>
            <th class="col-price">进价</th>
            <th class="col-optimized">优化状态</th>
            <th class="col-action">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="p in products" :key="p.id" :class="{ optimized: p.status === 'optimized' || p.status === 'listed' }">
            <td>
              <input type="checkbox" :value="p.id" v-model="selected" :disabled="p.status === 'listed'" />
            </td>
            <td>
              <div class="product-thumb">
                <img v-if="getProductImage(p)" :src="getProductImage(p)" />
                <span v-else class="thumb-empty">无图</span>
              </div>
            </td>
            <td>
              <div class="product-name" :title="p.title_cn">{{ p.title_cn || '未命名' }}</div>
              <div class="product-sub" v-if="p.title_ru">
                俄语：{{ p.title_ru.substring(0, 60) }}{{ p.title_ru.length > 60 ? '...' : '' }}
              </div>
            </td>
            <td class="price-cell">¥{{ p.price_cny || '--' }}</td>
            <td>
              <span class="status-badge" :class="statusClass(p.status)">
                {{ statusLabel(p.status) }}
              </span>
              <div class="price-rub" v-if="p.price_rub">{{ p.price_rub }} ₽</div>
            </td>
            <td>
              <div class="action-btns">
                <button @click="optimizeOne(p.id)" class="btn-sm btn-optimize" :disabled="optimizing">
                  {{ optimizing ? '优化中' : '优化' }}
                </button>
                <button v-if="p.status === 'optimized'" @click="viewDetail(p)" class="btn-sm btn-view">
                  查看
                </button>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 空状态 -->
    <div v-else class="empty-state">
      <div class="empty-text">商品库是空的，先去「1688选品」搜索商品并快速入库！</div>
    </div>

    <!-- 详情弹窗 -->
    <div v-if="detailVisible" class="modal-mask" @click.self="detailVisible = false">
      <div class="modal-card">
        <div class="modal-header">
          <h3>优化结果预览 — 书页式中俄对照</h3>
          <button class="modal-close" @click="detailVisible = false" title="关闭">关闭</button>
        </div>
        <div class="modal-body" v-if="detailProduct">
          <!-- 书页式：左俄语 / 右中文，每行对应 -->
          <div class="book">
            <div class="book-tabs">
              <div class="book-tab ru-tab">俄语 · Ozon 上架内容</div>
              <div class="book-tab cn-tab">中文 · 原始 / 参考</div>
            </div>

            <!-- 标题 -->
            <div class="book-row">
              <div class="book-page ru-page">
                <div class="book-page-title">商品标题</div>
                <div class="book-page-text ru-text">{{ detailProduct.title_ru || '—' }}</div>
              </div>
              <div class="book-page cn-page">
                <div class="book-page-title">中文翻译（供审核）</div>
                <div class="book-page-text cn-text">{{ detailProduct.title_ru_cn || '—' }}</div>
              </div>
            </div>

            <!-- 描述 -->
            <div class="book-row">
              <div class="book-page ru-page">
                <div class="book-page-title">商品描述（俄语）</div>
                <div class="book-page-text ru-text pre-line desc-box">{{ parsedDescriptionRu || '—' }}</div>
              </div>
              <div class="book-page cn-page">
                <div class="book-page-title">中文翻译（供审核）</div>
                <div class="book-page-text cn-text pre-line desc-box">{{ detailProduct.description_ru_cn || '—' }}</div>
              </div>
            </div>

            <!-- 关键词 -->
            <div class="book-row" v-if="detailProduct.keywords">
              <div class="book-page ru-page">
                <div class="book-page-title">搜索关键词</div>
                <div class="book-tags">
                  <span class="book-tag" v-for="kw in (detailProduct.keywords || '').split(',').slice(0, 14)" :key="'r'+kw">{{ kw.trim() }}</span>
                </div>
              </div>
              <div class="book-page cn-page">
                <div class="book-page-title">关键词中文翻译</div>
                <div class="book-tags">
                  <span class="book-tag" v-for="kw in (detailProduct.keywords_cn || '').split(',').slice(0, 14)" :key="'c'+kw">{{ kw.trim() }}</span>
                </div>
              </div>
            </div>

            <!-- 定价 -->
            <div class="book-row">
              <div class="book-page ru-page">
                <div class="book-page-title">Ozon 售价</div>
                <div class="book-price-big rub">{{ detailProduct.price_rub || '—' }} ₽</div>
                <div class="book-price-sub" v-if="detailProduct.old_price_rub">划线价 {{ detailProduct.old_price_rub }} ₽</div>
              </div>
              <div class="book-page cn-page">
                <div class="book-page-title">成本与利润</div>
                <div class="book-price-line">进货价(含运费)：<b>¥{{ detailProduct.price_cny || '—' }}</b></div>
                <div class="book-price-line">利润率：<b>{{ detailProduct.profit_margin || '—' }}%</b></div>
              </div>
            </div>

            <!-- 规格 -->
            <div class="book-row" v-if="detailProduct.specs">
              <div class="book-page ru-page">
                <div class="book-page-title">商品规格</div>
                <div class="book-specs">
                  <div class="book-spec" v-for="(val, key) in parsedSpecs" :key="'rs'+key">
                    <span class="bs-key">{{ key }}</span><span class="bs-val">{{ val }}</span>
                  </div>
                </div>
              </div>
              <div class="book-page cn-page">
                <div class="book-page-title">商品属性</div>
                <div class="book-specs">
                  <div class="book-spec" v-for="(val, key) in parsedSpecs" :key="'cs'+key">
                    <span class="bs-key">{{ key }}</span><span class="bs-val">{{ val }}</span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
        <div class="modal-footer">
          <button @click="detailVisible = false" class="btn-outline">关闭</button>
        </div>
      </div>
    </div>

    <!-- Toast -->
    <div v-if="toast.show" class="toast" :class="toast.type">{{ toast.message }}</div>
  </div>
</template>

<script>
import axios from 'axios'
import { toast as toastBus } from '../utils/toast'
import PipelineStepper from '../components/PipelineStepper.vue'

export default {
  name: 'AIOptimize',
  components:  { PipelineStepper },
  data() {
    return {
      products: [],
      selected: [],
      optimizing: false,
      detailVisible: false,
      detailProduct: null,
      toast:  { show: false, message: '', type: 'success' }
    }
  },
  computed:  {
    allSelected() {
      return this.products.length > 0 && this.selected.length === this.products.filter(p => p.status !== 'listed').length
    },
    optimizedCount() {
      return this.products.filter(p => p.status === 'optimized' || p.status === 'listed').length
    },
    // 解析俄语描述（美化换行）
    parsedDescriptionRu() {
      if (!this.detailProduct || !this.detailProduct.description_ru) return ''
      let d = this.detailProduct.description_ru
      d = d.replace(/#{1,6}\s*/g, '').replace(/\*\*/g, '')
      d = d.replace(/[✓✅✔]\s*/g, '\n• ')
      return d.trim()
    },
    // 解析规格（JSON字符串 → 对象）
    parsedSpecs() {
      if (!this.detailProduct || !this.detailProduct.specs) return {}
      const s = this.detailProduct.specs
      if (typeof s === 'object') return s
      if (typeof s === 'string') {
        try { return JSON.parse(s) } catch { return {} }
      }
      return {}
    },
  },
  async mounted() {
    await this.loadProducts()
  },
  methods:  {
    async loadProducts() {
      try {
        const res = await axios.get('/api/products', { params:  { page_size: 100 } })
        this.products = res.data.items || []
      } catch (e) {
        this.showToast('加载商品失败', 'error')
      }
    },
    toggleAll(e) {
      this.selected = e.target.checked
        ? this.products.filter(p => p.status !== 'listed').map(p => p.id)
        : []
    },
    async optimizeOne(id) {
      this.optimizing = true
      try {
        const res = await axios.post('/api/ai/optimize', { product_id: id, target_margin: 30, logistics_cost: 500 })
        if (res.data && res.data.title_ru) {
          this.showToast('AI优化成功！', 'success')
          await this.loadProducts()
        }
      } catch (e) {
        this.showToast('优化失败: ' + (e.response?.data?.detail || e.message), 'error')
      }
      this.optimizing = false
    },
    async batchOptimize() {
      if (!this.selected.length) return
      this.optimizing = true
      try {
        const res = await axios.post('/api/ai/batch-optimize', { product_ids: this.selected }, {
          params:  { target_margin: 30, logistics_cost: 500 }
        })
        this.showToast(`批量优化完成：${res.data.success}/${res.data.total} 成功`, 'success')
        await this.loadProducts()
        this.selected = []
      } catch (e) {
        this.showToast('批量优化失败', 'error')
      }
      this.optimizing = false
    },
    viewDetail(p) {
      this.detailProduct = p
      this.detailVisible = true
    },
    getFirstImage(images) {
      if (!images) return null
      if (typeof images === 'string') {
        try { images = JSON.parse(images) } catch { return images }
      }
      if (Array.isArray(images) && images.length) {
        const f = images[0]
        // 支持对象格式 {url: '...'} 和纯字符串
        if (typeof f === 'object' && f !== null) return f.url || f.src || ''
        if (typeof f === 'string') return f
      }
      return null
    },
    // 兜底：从 variants 取图（与 Products.vue firstImage 对齐）
    getProductImage(p) {
      const img = this.getFirstImage(p && p.images)
      if (img) return img
      // 从 variants 取第一张有图的 SKU
      if (p && Array.isArray(p.variants)) {
        for (const sku of p.variants) {
          if (sku && sku.image) return sku.image
        }
      }
      return null
    },
    statusClass(s) {
      return { draft: 'draft', ready: 'ready', optimized: 'optimized', listed: 'listed' }[s] || 'draft'
    },
    statusLabel(s) {
      return { draft: '待优化', ready: '已就绪', optimized: '已优化', listed: '已上架' }[s] || '待优化'
    },
    showToast(msg, type) {
      toastBus[type === 'success' ? 'success' : type === 'error' ? 'error' : type === 'warning' ? 'warning' : 'info'](msg)
    },
  }
}
</script>

<style scoped>
.ai-page { padding: 0; }

.page-header { margin-bottom: 24px; }
.page-header h2 { font-size: 20px; color: #1f2937; margin: 0 0 4px; }
.page-subtitle { color: #374151; font-size: 13px; margin: 0; }

/* 工具栏 */
.toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
  padding: 12px 16px;
  background: #ffffff;
  border-radius: 10px;
  border: 1px solid #e5e7eb;
}

.toolbar-info { font-size: 13px; color: #374151; }
.toolbar-info.muted { color: #6b7280; }

.btn-primary {
  padding: 10px 20px;
  background: linear-gradient(135deg, #4fc3f7, #29b6f6);
  border: none;
  border-radius: 10px;
  color: #9ca3af;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  transition: opacity 0.2s;
}

.btn-primary:hover { opacity: 0.9; }
.btn-primary:disabled { opacity: 0.5; cursor:not-allowed; }

/* 表格 */
.products-table-wrap {
  background: #ffffff;
  border: 1px solid #e5e7eb;
  border-radius: 12px;
  overflow: hidden;
}

.products-table {
  width: 100%;
  border-collapse: collapse;
}

.products-table th {
  text-align: left;
  padding: 12px 14px;
  font-size: 12px;
  color: #374151;
  font-weight: 600;
  text-transform: uppercase;
  border-bottom: 1px solid #e5e7eb;
  background: #ffffff;
}

.products-table td {
  padding: 12px 14px;
  border-bottom: 1px solid #e5e7eb;
  font-size: 13px;
}

.products-table tr:last-child td { border-bottom: none; }
.products-table tr.optimized { background: rgba(59, 130, 246, 0.03); }

.col-check { width: 40px; }
.col-img { width: 60px; }
.col-price { width: 90px; }
.col-optimized { width: 120px; }
.col-action { width: 160px; }

.product-thumb {
  width: 44px; height: 44px;
  border-radius: 8px;
  overflow: hidden;
  background: #f4f6f8;
  display: flex;
  align-items: center;
  justify-content: center;
}

.product-thumb img { width: 100%; height: 100%; object-fit: cover; }
.thumb-empty { font-size: 11px; color: #374151; }

.product-name {
  font-size: 13px; color: #1f2937;
  max-width: 300px;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}

.product-sub {
  font-size: 11px; color: #374151;
  margin-top: 2px;
  max-width: 300px;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}

.price-cell { font-weight: 600; color: #0284c7; }

.status-badge {
  padding: 3px 10px;
  border-radius: 6px;
  font-size: 11px;
  font-weight: 600;
}

.status-badge.draft { background: #ffffff; color: #374151; }
.status-badge.optimized { background: rgba(59, 130, 246, 0.15); color: #0284c7; }
.status-badge.listed { background: rgba(76, 175, 80, 0.15); color: #4caf50; }

.price-rub { font-size: 12px; color: #ffc107; margin-top: 4px; }

.action-btns { display: flex; gap: 6px; }

.btn-sm {
  padding: 6px 12px;
  border-radius: 7px;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  border: none;
  transition: all 0.2s;
}

.btn-optimize { background: rgba(59, 130, 246, 0.15); color: #0284c7; }
.btn-optimize:hover { background: rgba(59, 130, 246, 0.25); }
.btn-optimize:disabled { opacity: 0.5; }

.btn-view { background: transparent; border: 1px solid #2d4a6b; color: #374151; }
.btn-view:hover { border-color: #4fc3f7; color: #0284c7; }

/* 弹窗 */
.modal-mask {
  position: fixed; inset: 0;
  background: rgba(0,0,0,0.5);
  display: flex; align-items: center; justify-content: center;
  z-index: 100;
}

.modal-card {
  background: #ffffff;
  border: 1px solid #e5e7eb;
  border-radius: 14px;
  width: 760px; max-height: 84vh;
  overflow-y: auto;
  box-shadow: 0 20px 60px rgba(0,0,0,0.15);
}

.modal-header {
  display: flex; justify-content: space-between; align-items: center;
  padding: 16px 24px;
  border-bottom: 1px solid #e5e7eb;
  background: linear-gradient(135deg, #f8fafc 0%, #f1f5f9 100%);
  border-radius: 14px 14px 0 0;
}

.modal-header h3 { margin: 0; color: #1f2937; font-size: 16px; font-weight: 700; }

.modal-close {
  background: none; border: none;
  color: #6b7280; font-size: 13px;
  padding: 4px 12px; border-radius: 6px;
  cursor: pointer;
}
.modal-close:hover { color: #1f2937; background: rgba(0, 0, 0, 0.05); }

.modal-body { padding: 20px 24px; }
.modal-footer { padding: 12px 24px; border-top: 1px solid #e5e7eb; display: flex; justify-content: flex-end; border-radius: 0 0 14px 14px; }

/* ===== 书页式中俄对照布局 ===== */
.book {
  border: 1px solid #e5e7eb;
  border-radius: 12px;
  overflow: hidden;
  background: #ffffff;
  box-shadow: 0 2px 10px rgba(0,0,0,0.04);
}

.book-tabs {
  display: flex;
  border-bottom: 2px solid #e5e7eb;
}
.book-tab {
  flex: 1;
  text-align: center;
  padding: 11px 10px;
  font-size: 13px;
  font-weight: 700;
  letter-spacing: 0.5px;
}
.ru-tab { background: #eff6ff; color: #1d4ed8; }
.cn-tab { background: #fefce8; color: #a16207; }

.book-row {
  display: flex;
  border-bottom: 1px solid #eef0f3;
}
.book-row:last-child { border-bottom: none; }

.book-page {
  flex: 1;
  padding: 14px 18px;
  min-height: 56px;
  box-sizing: border-box;
}
/* 左页俄语（淡蓝），中缝书脊 */
.book-page.ru-page {
  background: #f8fbff;
  border-right: 2px solid #dbeafe;
}
/* 右页中文（淡黄） */
.book-page.cn-page {
  background: #fffdf5;
}

.book-page-title {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 1px;
  margin-bottom: 8px;
  opacity: 0.65;
}
.ru-page .book-page-title { color: #1d4ed8; }
.cn-page .book-page-title { color: #a16207; }

.book-page-text { font-size: 13.5px; line-height: 1.7; word-break: break-word; }
.ru-text { color: #0369a1; }
.cn-text { color: #374151; }
.pre-line { white-space: pre-line; }

.desc-box {
  max-height: 260px;
  overflow-y: auto;
  font-size: 13px;
}

/* 关键词 */
.book-tags { display: flex; flex-wrap: wrap; gap: 6px; }
.book-tag {
  padding: 3px 9px;
  border-radius: 6px;
  font-size: 11.5px;
  font-weight: 500;
  line-height: 1.5;
}
.ru-page .book-tag {
  background: rgba(59, 130, 246, 0.08);
  border: 1px solid rgba(59, 130, 246, 0.18);
  color: #0369a1;
}
.cn-page .book-tag {
  background: rgba(217, 119, 6, 0.08);
  border: 1px solid rgba(217, 119, 6, 0.18);
  color: #b45309;
}

/* 定价 */
.book-price-big {
  font-size: 26px;
  font-weight: 800;
  color: #ef4444;
  line-height: 1.2;
}
.book-price-sub { font-size: 12px; color: #9ca3af; margin-top: 4px; text-decoration: line-through; }
.book-price-line { font-size: 13.5px; color: #374151; line-height: 1.9; }
.book-price-line b { color: #1f2937; font-weight: 700; }

/* 规格 */
.book-specs { display: flex; flex-direction: column; gap: 4px; }
.book-spec {
  display: flex;
  align-items: baseline;
  gap: 6px;
  font-size: 12.5px;
  padding: 3px 0;
  border-bottom: 1px dashed #eef0f3;
}
.bs-key { color: #6b7280; font-weight: 600; flex-shrink: 0; }
.bs-key::after { content: '：'; }
.bs-val { color: #1f2937; word-break: break-all; }

.btn-outline {
  padding: 8px 20px;
  background: transparent;
  border: 1px solid #2d4a6b;
  border-radius: 8px;
  color: #374151;
  cursor: pointer;
  font-size: 13px;
}

.empty-state {
  text-align: center; padding: 80px 0; color: #374151;
}
.empty-text { font-size: 15px; }

/* Toast */
.toast {
  position: fixed; bottom: 30px; left: 50%; transform: translateX(-50%);
  padding: 12px 24px; border-radius: 10px; font-size: 14px;
  z-index: 200; animation: toastIn 0.3s ease;
}
.toast.success { background: rgba(76, 175, 80, 0.9); color: white; }
.toast.error { background: rgba(239, 83, 80, 0.9); color: white; }
@keyframes toastIn {
  from { opacity: 0; transform: translateX(-50%) translateY(20px); }
  to { opacity: 1; transform: translateX(-50%) translateY(0); }
}
</style>
