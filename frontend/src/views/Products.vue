<template>
  <div class="products-page">
    <!-- 主流程位置指示 -->
    <PipelineStepper current="products" />

    <!-- 顶栏 -->
    <div class="toolbar">
      <div class="filter-group">
        <button v-for="f in filters" :key="f.value" @click="currentFilter = f.value" :class="['filter-btn', { active: currentFilter === f.value }]">
          {{ f.label }} ({{ f.count }})
        </button>
      </div>
      <button @click="loadProducts" class="btn-refresh">刷新</button>
      <button @click="exportExcel" class="btn-refresh">导出Excel</button>
    </div>

    <!-- 商品列表 -->
    <div class="product-list" v-if="products.length">
      <div v-for="p in products" :key="p.id" :data-pid="p.id" :class="['product-card', { selected: selectedIds.includes(p.id) }]">
        <!-- 左侧：勾选 + 商品信息 -->
        <div class="card-left">
          <input type="checkbox" :value="p.id" v-model="selectedIds" class="card-checkbox" />
          <div class="card-thumb" @click="openGallery(p)">
            <img v-if="firstImage(p)" :src="firstImage(p)" referrerpolicy="no-referrer" />
            <span v-else class="thumb-placeholder">无图</span>
          </div>
          <div class="card-info">
            <div class="card-title" :title="p.title_cn || '未命名'">{{ p.title_cn || '未命名' }}</div>
            <div class="card-sub" v-if="p.title_ru" :title="p.title_ru">{{ p.title_ru.length > 70 ? p.title_ru.slice(0, 70) + '...' : p.title_ru }}</div>
            <div class="card-meta">
              <span v-if="imageCount(p.images)" class="meta-item">图 {{ imageCount(p.images) }}</span>
              <span v-if="p.skus && p.skus.length" class="meta-item">SKU {{ p.skus.length }}</span>
            </div>
          </div>
        </div>

        <!-- 中间：价格 + 利润 -->
        <div class="card-pricing">
          <div class="price-block">
            <span class="price-label">进货</span>
            <span class="price-val">¥{{ p.price_cny || '--' }}</span>
          </div>
          <div class="price-block" @mouseenter="showPriceDetail(p.id, $event)" @mouseleave="hidePriceDetail">
            <span class="price-label">售价</span>
            <span class="price-val rub price-hover-target">{{ p.price_rub ? p.price_rub + ' P' : '--' }}</span>
          </div>
          <div class="profit-badge" :class="profitClass(p.profit_margin)">
            {{ p.profit_margin ? (p.profit_margin > 0 ? '+' : '') + p.profit_margin + '%' : '--' }}
          </div>
        </div>

        <!-- 状态区 -->
        <div class="card-status">
          <span :class="['status-tag', statusClass(p.status)]">{{ statusLabel(p.status) }}</span>
          <span :class="['attr-tag', attrFilled(p) ? 'filled' : 'empty']">{{ attrFilled(p) ? '属性已填' : '属性待补' }}</span>
        </div>

        <!-- 流水线 -->
        <div class="card-pipeline">
          <div class="pipe-steps">
            <span v-for="s in productSteps(p)" :key="s.key" :class="['pipe-dot', s.done ? 'done' : '']">{{ s.label }}</span>
          </div>
          <button v-if="!nextStep(p).done" class="pipe-next" @click="$router.push(nextStep(p).path)">{{ nextStep(p).label }}</button>
          <span v-else class="pipe-complete">已完成</span>
        </div>

        <!-- 富内容 -->
        <div class="card-rich">
          <span :class="['rich-tag', richStatusClass(p)]">{{ richStatusLabel(p) }}</span>
          <button class="rich-btn rich-btn-prev" @click="previewRich(p.id)">预览</button>
          <button v-if="canPublishRich(p)" @click="publishRich(p.id)" class="rich-btn">发布富内容</button>
        </div>

        <!-- 操作 -->
        <div class="card-actions">
          <div class="action-primary">
            <button @click="$router.push('/listing?product_id=' + p.id)" class="btn-go">上架</button>
            <button @click="autoPipeline(p.id)" class="btn-pipe" :disabled="pipelineLoading === p.id">流水线</button>
          </div>
          <div class="action-secondary">
            <button @click="$router.push(`/ai?pid=${p.id}`)" class="btn-link">优化</button>
            <button @click="quickGenerateImage(p)" class="btn-link" :disabled="generatingImage === p.id">{{ generatingImage === p.id ? '生成中' : '生图' }}</button>
            <button @click="openSkuManager(p)" class="btn-link">SKU</button>
            <button @click="$router.push('/ozon-attributes/' + p.id)" class="btn-link">属性</button>
            <button @click="deleteProduct(p.id)" class="btn-link btn-del">删除</button>
          </div>
        </div>
      </div>
    </div>

    <div v-else class="empty-state">
      <div class="empty-text">商品库为空</div>
    </div>

    <!-- 批量操作 -->
    <div v-if="selectedIds.length" class="batch-bar">
      <span>已选 {{ selectedIds.length }} 个商品</span>
      <button @click="batchPipeline" class="btn-batch btn-pipeline-batch">批量流水线</button>
      <button @click="batchOptimize" class="btn-batch">批量AI优化</button>
      <button @click="batchList" class="btn-batch">批量上架</button>
      <button @click="showPriceModal = true" class="btn-batch">批量调价</button>
      <button @click="batchArchive" class="btn-batch btn-batch-arch">批量归档</button>
    </div>

    <!-- 调价弹窗 -->
    <div v-if="showPriceModal" class="modal-overlay" @click.self="showPriceModal = false">
      <div class="modal-box">
        <h3>批量调价 ({{ selectedIds.length }}件)</h3>
        <div class="modal-body">
          <div class="price-mode">
            <label class="radio-label" :class="{ active: priceMode === 'percent' }">
              <input type="radio" v-model="priceMode" value="percent" /> 按百分比
            </label>
            <label class="radio-label" :class="{ active: priceMode === 'fixed' }">
              <input type="radio" v-model="priceMode" value="fixed" /> 固定金额
            </label>
          </div>
          <div class="price-input-row">
            <select v-model="adjustDirection" class="dir-select">
              <option value="up">涨价 +</option>
              <option value="down">降价 -</option>
            </select>
            <input v-model.number="adjustValue" type="number" min="1" class="price-input" />
            <span class="price-suffix">{{ priceMode === 'percent' ? '%' : '₽' }}</span>
          </div>
          <div class="price-preview" v-if="previewProducts.length">
            <div class="preview-item" v-for="p in previewProducts" :key="p.id">
              <span>{{ p.title_cn?.substring(0, 30) }}...</span>
              <span>{{ p.price_rub }}₽ → <b>{{ calcNewPrice(p.price_rub) }}₽</b></span>
            </div>
          </div>
        </div>
        <div class="modal-actions">
          <button @click="showPriceModal = false" class="btn-cancel">取消</button>
          <button @click="execBatchPrice" class="btn-confirm">确认调价</button>
        </div>
      </div>
    </div>

    <!-- 图片画廊抽屉 -->
    <div v-if="galleryProduct" class="gallery-overlay" @click.self="galleryProduct = null">
      <div class="gallery-drawer">
        <div class="gallery-header">
          <span>图片库 · 共 {{ parseImages(galleryProduct.images).length }} 张（采集 {{ collectedCount }} · AI 生成 {{ aiCount }}）</span>
            <button @click="galleryProduct = null" class="gallery-close" title="关闭">关闭</button>
        </div>
        <div class="gallery-filter">
          <button :class="['filter-btn', { active: galleryFilter === 'all' }]" @click="galleryFilter = 'all'">全部</button>
          <button :class="['filter-btn', { active: galleryFilter === 'collected' }]" @click="galleryFilter = 'collected'">采集图</button>
          <button :class="['filter-btn', { active: galleryFilter === 'ai' }]" @click="galleryFilter = 'ai'">AI 生成</button>
        </div>
        <div class="gallery-grid">
          <div v-for="(img, i) in parseImages(galleryProduct.images)" :key="i" class="gallery-item"
               v-show="galleryFilter === 'all' || (galleryFilter === 'ai' && isAi(img)) || (galleryFilter === 'collected' && !isAi(img))"
               :class="{ just: justGenerated.includes(imgUrl(img)) }">
            <img :src="imgUrl(img)" referrerpolicy="no-referrer" @click="selectReference(i)" :class="{ selected: selectedRefs.includes(i) }" />
            <span class="gallery-tag" v-if="selectedRefs.includes(i)">参考图</span>
            <span class="source-badge" :class="isAi(img) ? 'ai' : 'collected'">{{ imgSourceLabel(img) }}</span>
            <div class="link-row">
              <span class="link-text" :title="imgUrl(img)">{{ shortUrl(imgUrl(img)) }}</span>
              <button class="copy-btn" @click="copyImageUrl(imgUrl(img))">复制链接</button>
            </div>
          </div>
        </div>
        <!-- 风格选择 + 生成 -->
        <div class="gallery-bottom" v-if="selectedRefs.length">
          <div class="style-section">
            <div class="style-label">选择图片风格</div>
            <div class="style-grid">
              <div v-for="s in stylePresets" :key="s.key"
                   :class="['style-card', { active: selectedStyle === s.key }]"
                   @click="selectedStyle = s.key">
                <span class="style-name">{{ s.name }}</span>
              </div>
            </div>
          </div>
          <div class="gallery-actions">
            <span>已选 {{ selectedRefs.length }} 张参考图 · 风格：{{ currentStyleName }}</span>
            <button @click="generateListing" :disabled="generating" class="btn-generate">
              {{ generating ? '生成中…' : '生成 Listing 图' }}
            </button>
            <button @click="selectedRefs = []" class="btn-cancel">取消选择</button>
          </div>
        </div>
      </div>
    </div>

    <!-- SKU 组织抽屉 -->
    <div v-if="skuProduct" class="sku-overlay" @click.self="closeSkuManager">
      <div class="sku-drawer">
        <div class="sku-header">
          <span>SKU 组织 · {{ skuProduct.title_cn || '未命名' }}</span>
          <button @click="closeSkuManager" class="sku-close" title="关闭">关闭</button>
        </div>
        <div class="sku-body">
          <div class="sku-add-row">
            <input v-model="newSku.name" class="sku-input" placeholder="SKU 名称，如 红色 / XL" @keyup.enter="addSku" />
            <button @click="addSku" class="sku-add-btn">新增 SKU</button>
          </div>
          <div v-if="skuDraft.length === 0" class="sku-empty">还没有 SKU，先新增一个，再把下方图片分配到对应 SKU。</div>
          <div v-for="sku in skuDraft" :key="sku.sku_id" class="sku-card">
            <div class="sku-card-head">
              <template v-if="editingSkuId === sku.sku_id">
                <input v-model="editSkuName" class="sku-input sm" @keyup.enter="saveSkuEdit(sku)" />
                <button @click="saveSkuEdit(sku)" class="sku-mini-btn ok">保存</button>
                <button @click="cancelSkuEdit" class="sku-mini-btn">取消</button>
              </template>
              <template v-else>
                <span class="sku-name">{{ sku.name }}</span>
                <div class="sku-card-actions">
                  <button @click="skuGenTarget = sku.sku_id" class="sku-mini-btn ai" title="用 AI 为该 SKU 生成图片">AI 生图</button>
                  <button @click="startSkuEdit(sku)" class="sku-mini-btn">重命名</button>
                  <button @click="deleteSku(sku.sku_id)" class="sku-mini-btn danger">删除</button>
                </div>
              </template>
            </div>
            <div class="sku-meta">
              图片 {{ imagesOfSku(sku.sku_id).length }} 张
              <span class="sku-ai-count" v-if="imagesOfSku(sku.sku_id).filter(i=>i.source==='ai').length">
                含 AI {{ imagesOfSku(sku.sku_id).filter(i=>i.source==='ai').length }} 张
              </span>
            </div>
            <div class="sku-imgs">
              <div v-for="img in imagesOfSku(sku.sku_id)" :key="img.url" class="sku-img" @click="setCover(sku, img.url)" title="点击设为封面">
                <img :src="img.url" referrerpolicy="no-referrer" />
                <span v-if="img.source==='ai'" class="sku-ai-tag">AI</span>
                <span v-if="sku.cover_url === img.url" class="sku-cover-tag">封面</span>
              </div>
              <div v-if="!imagesOfSku(sku.sku_id).length" class="sku-imgs-empty">未分配图片（可先分配采集图，或直接 AI 生图）</div>
            </div>
            <div class="sku-gen" v-if="skuGenTarget === sku.sku_id">
              <div class="sku-gen-label">生成风格</div>
              <div class="sku-gen-styles">
                <button v-for="s in stylePresets" :key="s.key"
                        :class="['sku-gen-style', { active: skuGenStyle === s.key }]"
                        @click="skuGenStyle = s.key">{{ s.name }}</button>
              </div>
              <div class="sku-gen-actions">
                <button @click="generateSkuImages(sku)" :disabled="skuGenerating" class="sku-mini-btn ok">
                  {{ skuGenerating ? '生成中…' : '生成 AI 图' }}
                </button>
                <button @click="skuGenTarget = null" class="sku-mini-btn">取消</button>
              </div>
            </div>
          </div>
          <div class="sku-unassigned">
            <div class="sku-section-title">
              未分组图片 ({{ unassignedImages.length }})
              <span class="sku-hint" v-if="selectedImgIdx.length">已选 {{ selectedImgIdx.length }} 张</span>
            </div>
            <div class="sku-imgs">
              <div v-for="(img, i) in imageDraft" :key="img.url" v-show="!img.sku_id"
                   :class="['sku-img', { selected: selectedImgIdx.includes(i) }]"
                   @click="toggleImgSelect(i)">
                <img :src="img.url" referrerpolicy="no-referrer" />
              </div>
            </div>
            <div class="sku-assign-bar" v-if="selectedImgIdx.length">
              <span>分配到</span>
              <select v-model="assignTarget" class="sku-select">
                <option :value="null">-- 选择 SKU --</option>
                <option v-for="s in skuDraft" :key="s.sku_id" :value="s.sku_id">{{ s.name }}</option>
              </select>
              <button @click="assignSelected" class="sku-mini-btn ok" :disabled="!assignTarget">确定分配</button>
              <button @click="unassignSelected" class="sku-mini-btn">移回未分组</button>
            </div>
          </div>
        </div>
        <div class="sku-footer">
          <button @click="closeSkuManager" class="btn-cancel">取消</button>
          <button @click="saveSkus" class="btn-confirm" :disabled="savingSkus">{{ savingSkus ? '保存中…' : '保存 SKU 组织' }}</button>
        </div>
      </div>
    </div>
  </div>

  <!-- 售价明细 Teleport（挂到 body，绕开卡片 overflow:hidden） -->
  <Teleport to="body">
    <div v-if="priceDetailId && priceBreakdown" class="price-tooltip" :style="tooltipStyle">
      <div class="pt-title">价格怎么算的</div>
      <div class="pt-row"><span class="pt-key">进货价</span><span class="pt-val">¥{{ priceBreakdown.purchase }}</span></div>
      <div class="pt-row"><span class="pt-key">运费({{ priceBreakdown.weight }}g)</span><span class="pt-val">¥{{ priceBreakdown.freight }}</span></div>
      <div class="pt-row"><span class="pt-key">平台佣金</span><span class="pt-val">¥{{ priceBreakdown.commission }}</span></div>
      <div class="pt-divider"></div>
      <div class="pt-row pt-total"><span class="pt-key">总成本</span><span class="pt-val">¥{{ priceBreakdown.totalCost }}</span></div>
      <div class="pt-row"><span class="pt-key">扣除项</span><span class="pt-note">平台12% + 退货4% + 广告5% + 利润25% = 46%</span></div>
      <!-- 计算过程 -->
      <div class="pt-calc">
        <div class="pt-calc-line">总成本 = {{ priceBreakdown.purchase }} + {{ priceBreakdown.freight }} + {{ priceBreakdown.commission }} = <b>{{ priceBreakdown.totalCost }}</b></div>
        <div class="pt-calc-line">售价(元) = {{ priceBreakdown.totalCost }} ÷ (1 − 46%) = <b>{{ priceBreakdown.priceCny }}</b></div>
        <div class="pt-calc-line">售价(₽) = {{ priceBreakdown.priceCny }} ÷ 0.09 = <b>{{ priceBreakdown.priceRub }}</b></div>
      </div>
      <div class="pt-divider"></div>
      <div class="pt-row pt-result"><span class="pt-key">最终售价(元)</span><span class="pt-val">¥{{ priceBreakdown.priceCny }}</span></div>
      <div class="pt-row pt-result"><span class="pt-key">最终售价(卢布)</span><span class="pt-val">{{ priceBreakdown.priceRub }} ₽</span></div>
    </div>
  </Teleport>

  <!-- 富内容预览弹窗 -->
  <Teleport to="body">
    <div v-if="richPreview.show" class="rc-mask" @click.self="richPreview.show = false">
      <div class="rc-modal">
        <div class="rc-header">
          <span class="rc-title">富内容预览（Rich Content）</span>
          <span class="rc-sub">结合主图 + 采集信息生成的俄语文案，提交后展示在 Ozon 商品详情页</span>
          <button class="rc-close" @click="richPreview.show = false">关闭</button>
        </div>
        <div v-if="richPreview.loading" class="rc-loading">正在生成图文预览…</div>
        <div v-else-if="richPreview.error" class="rc-error">{{ richPreview.error }}</div>
        <div v-else class="rc-body">
          <div v-for="(blk, i) in richPreview.blocks" :key="i" class="rc-block">
            <img :src="blk.img" class="rc-img" referrerpolicy="no-referrer" @error="$event.target.style.display='none'" />
            <div class="rc-text">
              <div class="rc-block-title">{{ blk.title }}</div>
              <div class="rc-block-desc">{{ blk.text }}</div>
            </div>
          </div>
          <div class="rc-tip">共 {{ richPreview.blocks.length }} 个图文块。确认无误后，回到列表点「发布富内容」提交到 Ozon 审核（需先上架商品）。</div>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script>
import axios from 'axios'
import { toast } from '../utils/toast'
import PipelineStepper from '../components/PipelineStepper.vue'

export default {
  name: 'Products',
  data() {
    return {
      products: [],
      selectedIds: [],
      selectAll: false,
      currentFilter: 'all',
      filters: [
        { label: '全部', value: 'all', count: 0 },
        { label: '待优化', value: 'draft', count: 0 },
        { label: '已就绪', value: 'ready', count: 0 },
        { label: '已优化', value: 'optimized', count: 0 },
        { label: '已上架', value: 'listed', count: 0 },
      ],
      showPriceModal: false,
      priceMode: 'percent',
      adjustDirection: 'up',
      adjustValue: 5,
      estimating: false,
      pipelineLoading: null,
      highlightId: null,
      galleryProduct: null,
      selectedRefs: [],
      generating: false,
      generatingImage: null,   // 正在生图的商品ID
      // 富内容预览
      richPreview: {
        show: false,
        loading: false,
        error: '',
        blocks: [],
      },
      // 售价悬停明细
      priceDetailId: null,
      priceBreakdown: null,
      tooltipStyle: {},
      galleryFilter: 'all',    // 全部 / collected / ai
      justGenerated: [],       // 刚生成的图 url 列表，用于高亮
      selectedStyle: 'white_bg',
      stylePresets: [
        { key: 'white_bg',     name: '纯白底电商图' },
        { key: 'home_scene',   name: '温馨家居场景' },
        { key: 'outdoor',      name: '户外自然场景' },
        { key: 'instagram',    name: 'Instagram风格' },
        { key: 'minimalist',   name: '极简高级感' },
        { key: 'russia',       name: '俄罗斯本土场景' },
      ],
      // SKU 组织（路线A：入库后手动分SKU）
      skuProduct: null,
      skuDraft: [],
      imageDraft: [],
      selectedImgIdx: [],
      assignTarget: null,
      newSku:  { name: '' },
      editingSkuId: null,
      editSkuName: '',
      savingSkus: false,
      // SKU 维度 AI 生图
      skuGenTarget: null,   // 当前正在生成图标的 SKU id
      skuGenStyle: 'white_bg',
      skuGenerating: false,
    }
  },
  // (computed 合并到下方统一定义)
  watch:  {
    currentFilter() { this.loadProducts() },
    '$route.query.highlight'() {
      this.highlightId = this.$route.query.highlight
      this.$nextTick(() => this.scrollToHighlight())
    }
  },
  async mounted() {
    // 从 1688 选品「算利润入库」跳转过来时的目标条
    if (this.$route.query.highlight) this.highlightId = this.$route.query.highlight
    await this.loadProducts()
    this.$nextTick(() => this.scrollToHighlight())
    // 切回此标签页时自动刷新（从 1688 采集后切回来就能看到新商品）
    document.addEventListener('visibilitychange', this.onVisibilityChange)
  },
  beforeUnmount() {
    document.removeEventListener('visibilitychange', this.onVisibilityChange)
  },
  activated() { this.loadProducts() },  // 从其他页面切回来时自动刷新
  beforeRouteEnter(to, from, next) {
    next(vm => vm.loadProducts())
  },
  methods:  {
    onVisibilityChange() {
      if (!document.hidden) this.loadProducts()
    },
    // ★ 售价悬停明细
    showPriceDetail(pid, event) {
      const p = this.products.find(x => x.id === pid)
      if (!p || !p.price_cny) return
      const pc = p.price_cny || 0
      const wg = (p.weight_kg || 0) * 1000  // kg → g
      const freight = +(3.37 + wg * 0.028).toFixed(2)
      const commission = +(15 * 0.0935).toFixed(2)
      const totalCost = +(pc + freight + commission).toFixed(2)
      const priceCny = +(totalCost / 0.54).toFixed(1)

      // 计算位置：在售价元素上方居中
      const rect = event.target.getBoundingClientRect()
      this.tooltipStyle = {
        position: 'fixed',
        left: (rect.left + rect.width / 2 - 140) + 'px',  // 280px宽的一半
        bottom: (window.innerHeight - rect.top + 8) + 'px',
      }

      this.priceDetailId = pid
      this.priceBreakdown = { purchase: pc, weight: Math.round(wg), freight, commission, totalCost, priceCny, priceRub: p.price_rub }
    },
    hidePriceDetail() {
      this.priceDetailId = null
      this.priceBreakdown = null
    },
    scrollToHighlight() {
      if (!this.highlightId) return
      const el = document.querySelector(`[data-pid="${this.highlightId}"]`)
      if (el) {
        el.scrollIntoView({ behavior: 'smooth', block: 'center' })
        el.classList.add('row-highlight')
        setTimeout(() => el.classList.remove('row-highlight'), 2500)
        this.highlightId = null
      }
    },
    firstImage(imagesOrProduct) {
      // ★ V9.14 兼容：传整个product对象时，images为空则从variants取图
      let images = imagesOrProduct
      if (imagesOrProduct && typeof imagesOrProduct === 'object' && !Array.isArray(imagesOrProduct)) {
        // 传入的是product对象
        images = imagesOrProduct.images
        if (!images || (Array.isArray(images) && !images.length)) {
          // 兜底：从variants取第一张SKU图
          const variants = imagesOrProduct.variants
          if (Array.isArray(variants) && variants.length && variants[0].image) {
            return variants[0].image
          }
        }
      }
      if (!images) return ''
      const arr = typeof images === 'string' ? JSON.parse(images) : images
      if (!Array.isArray(arr) || !arr.length) return ''
      const first = arr[0]
      return typeof first === 'string' ? first: (first.url || first.src || '')
    },
    imageCount(images) {
      if (!images) return 0
      const arr = typeof images === 'string' ? JSON.parse(images) : images
      return Array.isArray(arr) ? arr.length: 0
    },
    openGallery(p) {
      this.galleryProduct = p
      this.selectedRefs = []
    },
    parseImages(images) {
      if (!images) return []
      try {
        const arr = typeof images === 'string' ? JSON.parse(images) : images
        return Array.isArray(arr) ? arr: []
      } catch { return [] }
    },
    // 统一取图片 url（兼容字符串 / {url|src} 对象）
    imgUrl(img) {
      if (!img) return ''
      if (typeof img === 'string') return img
      return img.url || img.src || ''
    },
    isAi(img) {
      if (!img || typeof img === 'string') return false
      return img.source === 'ai'
    },
    imgSourceLabel(img) {
      return this.isAi(img) ? 'AI 生成' : '采集'
    },
    shortUrl(url) {
      if (!url) return ''
      if (url.length <= 46) return url
      return url.slice(0, 30) + '…' + url.slice(-14)
    },
    async copyImageUrl(url) {
      if (!url) return
      try {
        await navigator.clipboard.writeText(url)
        toast.success('已复制公网链接')
      } catch (e) {
        // 退化方案：临时输入框复制
        const ta = document.createElement('textarea')
        ta.value = url
        document.body.appendChild(ta)
        ta.select()
        try { document.execCommand('copy'); toast.success('已复制公网链接') }
        catch { toast.error('复制失败，请手动复制：' + url) }
        document.body.removeChild(ta)
      }
    },
    // 生成完成后保留画廊并刷新为最新数据，高亮新图
    async refreshGallery(productId, justUrls) {
      await this.loadProducts()
      const fresh = this.products.find(p => p.id === productId)
      if (fresh) {
        this.galleryProduct = fresh
        this.justGenerated = justUrls || []
        this.galleryFilter = 'ai'   // 生成后默认聚焦 AI 图
        setTimeout(() => { this.justGenerated = [] }, 4000)
      }
    },
    selectReference(idx) {
      const i = this.selectedRefs.indexOf(idx)
      if (i >= 0) this.selectedRefs.splice(i, 1)
      else if (this.selectedRefs.length < 2) this.selectedRefs.push(idx)
      else this.selectedRefs = [idx]
    },
    async generateListing() {
      if (!this.galleryProduct || !this.selectedRefs.length) return
      this.generating = true
      try {
        const imgs = this.parseImages(this.galleryProduct.images)
        const refUrls = this.selectedRefs.map(i => {
          const img = imgs[i]
          return typeof img === 'string' ? img: (img.url || img.src || '')
        })
        const res = await axios.post('/api/images/generate-listing-v2', {
          product_id: this.galleryProduct.id,
          reference_urls: refUrls,
          style_preset: this.selectedStyle,
        }, { timeout: 180000 })
        if (res.data.success) {
          const justUrls = (res.data.urls || []).map(u => typeof u === 'string' ? u: (u.url || ''))
          toast.success(res.data.message || `生成完成！${res.data.generated || 0} 张图片已上传 OSS`)
          this.refreshGallery(this.galleryProduct.id, justUrls)
        } else {
          toast.error('生成失败：' + (res.data.message || res.data.error || '未知'))
        }
      } catch (e) {
        toast.error('生成失败：' + (e.response?.data?.error || e.message))
      }
      this.generating = false
    },
    // 快捷 AI 生图（商品行直接点，不需要选参考图）
    async quickGenerateImage(p) {
      if (!confirm(`为「${p.title_cn || p.title_ru || '该商品'}」生成 AI 主图？\n将自动生成 5 张白底电商图并上传 OSS（约需 30~60 秒，请稍候）。`)) return
      this.generatingImage = p.id
      try {
        const res = await axios.post('/api/images/generate-listing-v2', {
          product_id: p.id,
          reference_urls: [],
          style_preset: 'white_bg',
        }, { timeout: 180000 })
        if (res.data.success) {
          const justUrls = (res.data.urls || []).map(u => typeof u === 'string' ? u: (u.url || ''))
          toast.success(res.data.message || `AI 生图完成！${res.data.generated || 0} 张图片已上传 OSS`)
          this.refreshGallery(p.id, justUrls)
        } else {
          toast.error('生图失败：' + (res.data.message || res.data.error || '未知错误') + '\n提示：请确保 Clash Verge 已开启（apimart.ai 需要代理）')
        }
      } catch (e) {
        const msg = e.response?.data?.message || e.response?.data?.error || e.message
        toast.error('生图失败：' + msg + '\n提示：请确保 Clash Verge 已开启')
      }
      this.generatingImage = null
    },
    async previewRich(id) {
      this.richPreview = { show: true, loading: true, error: '', blocks: [] }
      try {
        const res = await axios.post(`/api/products/${id}/rich-content?dry_run=true`, {}, { timeout: 180000 })
        if (res.data.success && res.data.content) {
          const blocks = []
          for (const widget of res.data.content) {
            for (const b of (widget.blocks || [])) {
              blocks.push({
                img: (b.img && (b.img.src || b.img.srcMobile)) || '',
                title: b.title || '',
                text: (b.text && Array.isArray(b.text.content) ? b.text.content.join(' ') : (b.text || '')),
              })
            }
          }
          this.richPreview = { show: true, loading: false, error: '', blocks }
        } else {
          this.richPreview.loading = false
          this.richPreview.error = '预览失败：' + (res.data.error || res.data.message || '未知错误')
        }
      } catch (e) {
        const msg = e.response?.data?.message || e.response?.data?.error || e.message
        this.richPreview.loading = false
        this.richPreview.error = '预览失败：' + msg
      }
    },
    async publishRich(id) {
      const p = this.products.find(x => x.id === id)
      const name = p?.title_cn || p?.title_ru || '该商品'
      if (!confirm(`把「${name}」的详情图发布成 Ozon 富内容(Rich Content)？\n会先把图片上传到 Ozon Media，再提交审核(通常 5-7 工作日)。`)) return
      try {
        const res = await axios.post(`/api/products/${id}/rich-content`, {}, { timeout: 180000 })
        if (res.data.success) {
          toast.success(res.data.message || '富内容已提交审核')
        } else {
          toast.error('发布失败：' + (res.data.error || res.data.message || '未知错误'))
        }
      } catch (e) {
        const msg = e.response?.data?.message || e.response?.data?.error || e.message
        toast.error('发布失败：' + msg)
      }
      await this.loadProducts()
    },
    async loadProducts() {
      try {
        const params = { page_size: 100 }
        if (this.currentFilter !== 'all') params.status = this.currentFilter
        const res = await axios.get('/api/products', { params })
        this.products = res.data.items || []

        // 更新筛选计数
        const stats = await axios.get('/api/products/stats/summary')
        this.filters[0].count = stats.data.total || 0
        this.filters[1].count = stats.data.draft || 0
        this.filters[2].count = stats.data.ready || 0
        this.filters[3].count = stats.data.optimized || 0
        this.filters[4].count = stats.data.listed || 0
      } catch (e) {
        console.error('加载商品失败: ', e)
        this.products = []
      }
    },
    toggleSelectAll() {
      this.selectedIds = this.selectAll ? this.products.map(p => p.id) : []
    },
    async autoPipeline(id) {
      this.pipelineLoading = id
      try {
        const res = await axios.post(`/api/products/${id}/auto-pipeline`)
        const d = res.data
        const missing = Object.entries(d.ready_check || {})
          .filter(([k, v]) => !v && k !== 'ai_status')
          .map(([k]) => k).join(', ')
        if (d.ready) {
          toast.success(`流水线完成！就绪度 ${d.ready_score}%，可直接上架。`)
        } else {
          // 文案优化：避免"完成"和"未完全"打架
          toast.warning(`AI 补全已执行（就绪度 ${d.ready_score}%）。缺失字段：${missing || '无'}。可到商品列表手动补充。`)
        }
        this.loadProducts()
      } catch (e) {
        toast.error('流水线失败: ' + (e.response?.data?.error || e.message))
      }
      this.pipelineLoading = null
    },
    async batchPipeline() {
      if (!this.selectedIds.length) return
      if (!confirm(`对 ${this.selectedIds.length} 个商品执行批量流水线？（AI补全+图片+就绪检查，约 ${Math.ceil(this.selectedIds.length * 2)}分钟）`)) return
      try {
        const res = await axios.post('/api/products/batch-auto-pipeline', { product_ids: this.selectedIds })
        const d = res.data
        toast.success(`批量流水线完成！就绪 ${d.ready_count}/${d.total} 个`)
        this.loadProducts()
      } catch (e) {
        toast.error('批量流水线失败: ' + (e.response?.data?.error || e.message))
      }
    },
    async batchOptimize() {
      try {
        await axios.post('/api/ai/batch-optimize', { product_ids: this.selectedIds })
        toast.success('批量优化已启动！')
        this.loadProducts()
      } catch (e) { toast.error('批量优化失败') }
    },
    async batchList() {
      try {
        await axios.post('/api/listing/batch', { product_ids: this.selectedIds })
        toast.success('批量上架已启动！')
        this.loadProducts()
      } catch (e) { toast.error('批量上架失败') }
    },
    async listProduct(id) {
      try {
        await axios.post('/api/listing', { product_id: id })
        toast.success('上架成功！')
        this.loadProducts()
      } catch (e) { toast.error('上架失败') }
    },
    async deleteProduct(id) {
      if (!confirm('确认删除该商品？')) return
      try {
        await axios.delete(`/api/products/${id}`)
        toast.success('已删除')
        this.loadProducts()
      } catch (e) { toast.error('删除失败') }
    },
    profitClass(margin) {
      if (margin === null || margin === undefined) return 'profit-none'
      if (margin > 20) return 'profit-good'
      if (margin > 0) return 'profit-low'
      return 'profit-bad'
    },
    canPublishRich(p) {
      const s = p.rich_content_status
      return s !== 'uploading' && s !== 'audit' && s !== 'passed'
    },
    statusClass(status) {
      const map = { draft: 'badge-gray', ready: 'badge-teal', optimized: 'badge-blue', listed: 'badge-green' }
      return map[status] || 'badge-gray'
    },
    statusLabel(status) {
      const map = { draft: '待优化', ready: '就绪', optimized: '已优化', listed: '已上架', archived: '已归档' }
      return map[status] || status
    },
    richStatusClass(p) {
      const s = p.rich_content_status || 'empty'
      const map = { empty: 'badge-gray', uploading: 'badge-yellow', audit: 'badge-blue', passed: 'badge-green', failed: 'badge-red' }
      return map[s] || 'badge-gray'
    },
    richStatusLabel(p) {
      const s = p.rich_content_status || 'empty'
      const map = { empty: '未发布', uploading: '上传中', audit: '审核中', passed: '已生效', failed: '失败' }
      return map[s] || '未发布'
    },
    // 被动感知 Ozon 属性完整度：manual 手填 / mapped AI映射 / complex_attributes 变体 任一有数据即视为已填
    attrFilled(p) {
      const oa = p.ozon_attributes
      if (!oa || typeof oa !== 'object') return false
      const manual = oa.manual
      const manualHas = manual && typeof manual === 'object' && Object.keys(manual).length > 0
      const mapped = oa.mapped
      const mappedHas = Array.isArray(mapped) && mapped.length > 0
      const complex = oa.complex_attributes
      const complexHas = Array.isArray(complex) && complex.length > 0
      return manualHas || mappedHas || complexHas
    },
    // 当前商品在主流程（优化→生图→上架）里走到哪了
    productSteps(p) {
      const optimized = p.ai_status === 'done' || p.status === 'optimized' || p.status === 'listed'
      const imaged = Array.isArray(p.images) && p.images.some((im) => im && im.source === 'ai')
      const listed = p.status === 'listed' || p.listing_status === 'success'
      return [
        { key: 'optimized', label: '优化', done: optimized },
        { key: 'imaged', label: '生图', done: imaged },
        { key: 'listed', label: '上架', done: listed },
      ]
    },
    // 这件商品下一步该去哪（新手引导核心）
    nextStep(p) {
      const next = this.productSteps(p).find((s) => !s.done)
      if (!next) return { label: '已完成', done: true, path: null }
      const map = {
        optimized:  { label: '去优化', path: '/ai?pid=' + p.id },
        imaged:  { label: '去生图', path: '/image-lab?pid=' + p.id },
        listed:  { label: '去上架', path: '/listing?product_id=' + p.id },
      }
      return { ...map[next.key], done: false }
    },
    exportExcel() {
      const status = this.currentFilter === 'all' ? '' : this.currentFilter
      window.open('/api/export/products' + (status ? '?status=' + status: ''), '_blank')
    },
    async execBatchPrice() {
      const multiplier = this.adjustDirection === 'up' ? 1: -1
      const type = this.priceMode
      const value = this.adjustValue * multiplier
      try {
        const res = await axios.post('/api/products/batch-adjust-price', {
          ids: this.selectedIds,
          type: type,
          value: value,
        })
        toast.success(res.data.message)
        this.showPriceModal = false
        this.loadProducts()
      } catch (e) {
        toast.error('调价失败: ' + (e.response?.data?.detail || e.message))
      }
    },
    calcNewPrice(oldPrice) {
      if (!oldPrice) return 0
      const multiplier = this.adjustDirection === 'up' ? 1: -1
      if (this.priceMode === 'percent') {
        return Math.round(oldPrice * (1 + this.adjustValue * multiplier / 100))
      } else {
        return Math.round(oldPrice + this.adjustValue * multiplier)
      }
    },
    async batchArchive() {
      if (!confirm('确认将 ' + this.selectedIds.length + ' 个商品归档？')) return
      try {
        await axios.post('/api/products/batch-update-status', {
          ids: this.selectedIds,
          status: 'archived',
        })
        toast.success('已归档 ' + this.selectedIds.length + ' 个商品')
        this.selectedIds = []
        this.loadProducts()
      } catch (e) {
        toast.error('归档失败')
      }
    },

    // ===== SKU 组织（路线A：入库后手动分SKU + 分配图片） =====
    genSkuId() {
      return 'sku_' + Date.now().toString(36) + '_' + Math.random().toString(36).slice(2, 6)
    },
    openSkuManager(p) {
      this.skuProduct = p
      this.populateSkuFromProduct(p)
      this.skuGenTarget = null
      this.skuGenStyle = 'white_bg'
      this.skuGenerating = false
    },
    populateSkuFromProduct(p) {
      const imgs = this.parseImages(p.images).map(i => ({
        url: typeof i === 'string' ? i : (i.url || ''),
        source: (typeof i === 'object' && i.source) || 'unknown',
        role: (typeof i === 'object' && i.role) || null,
        sku_id: (typeof i === 'object' && i.sku_id) || null,
      })).filter(i => i.url)
      this.skuDraft = JSON.parse(JSON.stringify(p.skus || []))
      this.imageDraft = imgs
      this.selectedImgIdx = []
      this.assignTarget = null
      this.newSku = { name: '' }
      this.editingSkuId = null
      this.editSkuName = ''
      this.savingSkus = false
    },
    async reloadSkuProduct() {
      if (!this.skuProduct) return
      try {
        const res = await axios.get(`/api/products/${this.skuProduct.id}`)
        this.populateSkuFromProduct(res.data)
      } catch (e) {
        // 保留当前草稿，不中断用户操作
      }
    },
    async generateSkuImages(sku) {
      if (!this.skuProduct) return
      this.skuGenerating = true
      try {
        const res = await axios.post('/api/images/generate-listing-v2', {
          product_id: this.skuProduct.id,
          sku_id: sku.sku_id,
          style_preset: this.skuGenStyle,
        }, { timeout: 180000 })
        if (res.data.success) {
          toast.success(res.data.message || `已为「${sku.name}」生成 ${res.data.generated || 0} 张 AI 图（已挂到该 SKU）`)
          await this.reloadSkuProduct()
        } else {
          toast.error('生成失败：' + (res.data.message || res.data.error || '未知'))
        }
      } catch (e) {
        toast.error('生成失败：' + (e.response?.data?.error || e.message))
      }
      this.skuGenerating = false
    },
    closeSkuManager() {
      this.skuProduct = null
      this.skuDraft = []
      this.imageDraft = []
      this.selectedImgIdx = []
      this.skuGenTarget = null
      this.skuGenStyle = 'white_bg'
      this.skuGenerating = false
    },
    addSku() {
      const name = (this.newSku.name || '').trim()
      if (!name) { toast.warning('请输入 SKU 名称'); return }
      this.skuDraft.push({ sku_id: this.genSkuId(), name, attrs: {}, cover_url: null })
      this.newSku.name = ''
    },
    startSkuEdit(sku) {
      this.editingSkuId = sku.sku_id
      this.editSkuName = sku.name
    },
    saveSkuEdit(sku) {
      const n = this.editSkuName.trim()
      if (!n) { toast.warning('名称不能为空'); return }
      sku.name = n
      this.editingSkuId = null
    },
    cancelSkuEdit() {
      this.editingSkuId = null
    },
    deleteSku(id) {
      this.skuDraft = this.skuDraft.filter(s => s.sku_id !== id)
      this.imageDraft.forEach(i => { if (i.sku_id === id) i.sku_id = null })
    },
    imagesOfSku(skuId) {
      return this.imageDraft.filter(i => i.sku_id === skuId)
    },
    toggleImgSelect(i) {
      const idx = this.selectedImgIdx.indexOf(i)
      if (idx >= 0) this.selectedImgIdx.splice(idx, 1)
      else this.selectedImgIdx.push(i)
    },
    assignSelected() {
      if (!this.assignTarget) { toast.warning('请选择目标 SKU'); return }
      this.selectedImgIdx.forEach(i => { if (this.imageDraft[i]) this.imageDraft[i].sku_id = this.assignTarget })
      this.selectedImgIdx = []
    },
    unassignSelected() {
      this.selectedImgIdx.forEach(i => { if (this.imageDraft[i]) this.imageDraft[i].sku_id = null })
      this.selectedImgIdx = []
    },
    setCover(sku, url) {
      sku.cover_url = url
    },
    async saveSkus() {
      if (!this.skuProduct) return
      this.savingSkus = true
      try {
        const res = await axios.put(`/api/products/${this.skuProduct.id}`, {
          skus: this.skuDraft,
          images: this.imageDraft,
        })
        if (res.status === 200) {
          toast.success('SKU 组织已保存')
          this.closeSkuManager()
          this.loadProducts()
        } else {
          toast.error('保存失败')
        }
      } catch (e) {
        toast.error('保存失败：' + (e.response?.data?.error || e.message))
      }
      this.savingSkus = false
    },
  },
  components:  { PipelineStepper },
  computed:  {
    currentStyleName() {
      const s = this.stylePresets.find(x => x.key === this.selectedStyle)
      return s ? s.name: ''
    },
    previewProducts() {
      return this.products.filter(p => this.selectedIds.includes(p.id)).slice(0, 5)
    },
    unassignedImages() {
      return this.imageDraft.filter(i => !i.sku_id)
    },
    collectedCount() {
      return this.parseImages(this.galleryProduct?.images).filter(i => !this.isAi(i)).length
    },
    aiCount() {
      return this.parseImages(this.galleryProduct?.images).filter(i => this.isAi(i)).length
    },
  },
}
</script>

<style scoped>
/* ===== 页面容器 ===== */
.products-page {
  padding: 0;
}

/* ===== 工具栏 ===== */
.toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 20px;
  padding: 4px 0;
}

.filter-group {
  display: flex;
  gap: 3px;
  background: #eef1f5;
  padding: 4px;
  border-radius: 12px;
}

.filter-btn {
  padding: 8px 18px;
  background: transparent;
  border: none;
  border-radius: 9px;
  color: #6b7280;
  font-size: 13px;
  cursor: pointer;
  transition: all 0.2s ease;
  font-weight: 500;
  position: relative;
}
.filter-btn:hover { color: #374151; background: rgba(255,255,255,0.6); }
.filter-btn.active {
  background: #ffffff;
  color: #1f2937;
  box-shadow: 0 1px 4px rgba(0,0,0,0.08);
  font-weight: 600;
  transform: translateY(-0.5px);
}

.btn-refresh {
  padding: 9px 20px;
  background: #ffffff;
  border: 1px solid #e5e7eb;
  border-radius: 10px;
  color: #374151;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s ease;
}
.btn-refresh:hover { border-color: #93c5fd; color: #2563eb; box-shadow: 0 2px 8px rgba(59,130,246,0.1); }

/* ===== 商品卡片列表 ===== */
.product-list {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.product-card {
  display: grid;
  grid-template-columns: auto 1fr auto auto auto auto auto;
  align-items: center;
  gap: 20px 24px;
  background: #ffffff;
  border: 1px solid #eaecef;
  border-radius: 14px;
  padding: 18px 24px;
  transition: all 0.25s cubic-bezier(0.4, 0, 0.2, 1);
  position: relative;
  overflow: hidden;
}
/* 左侧装饰条 */
.product-card::before {
  content: '';
  position: absolute;
  left: 0;
  top: 0;
  bottom: 0;
  width: 3px;
  background: transparent;
  transition: background 0.2s;
  border-radius: 3px 0 0 3px;
}
.product-card:hover {
  border-color: #d4dae3;
  box-shadow: 0 4px 20px rgba(0,0,0,0.06), 0 1px 3px rgba(0,0,0,0.04);
  transform: translateY(-1px);
}
.product-card:hover::before { background: #93c5fd; }
.product-card.selected {
  border-color: #93c5fd;
  background: linear-gradient(135deg, rgba(59,130,246,0.02) 0%, #ffffff 60%);
  box-shadow: 0 0 0 1px rgba(59,130,246,0.15), 0 2px 12px rgba(59,130,246,0.06);
}
.product-card.selected::before { background: #3b82f6; }

/* ===== 左侧：勾选 + 图 + 信息 ===== */
.card-left {
  display: flex;
  align-items: center;
  gap: 14px;
  min-width: 0;
}
.card-checkbox {
  width: 18px; height: 18px; accent-color: #3b82f6; cursor: pointer; flex-shrink: 0;
  border-radius: 4px;
}
.card-thumb {
  width: 72px; height: 72px; border-radius: 12px; overflow: hidden;
  flex-shrink: 0; cursor: pointer; border: 1px solid #eef0f2;
  display: flex; align-items: center; justify-content: center;
  transition: all 0.25s ease;
  background: #f8fafc;
}
.card-thumb:hover {
  transform: scale(1.05) rotate(-1deg);
  box-shadow: 0 4px 16px rgba(59,130,246,0.18);
  border-color: #bfdbfe;
}
.card-thumb img { width: 100%; height: 100%; object-fit: cover; }
.thumb-placeholder {
  font-size: 11px; color: #c4cdd5; font-weight: 500;
  letter-spacing: 0.5px;
}

.card-info { min-width: 0; flex: 1; max-width: 300px; }
.card-title {
  font-size: 15px; font-weight: 600; color: #111827;
  line-height: 1.4; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  margin-bottom: 4px;
}
.card-sub {
  font-size: 12px; color: #94a3b8; margin-top: 2px;
  line-height: 1.45; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  font-style: italic;
}
.card-meta {
  display: flex; gap: 8px; margin-top: 8px;
}
.meta-item {
  font-size: 11px; color: #7888a2; background: #f1f5f9; padding: 3px 10px; border-radius: 6px;
  font-weight: 500;
}

/* ===== 价格 + 利润区（视觉权重提升）===== */
.card-pricing {
  display: flex; flex-direction: column; gap: 6px; align-items: flex-start;
  padding-left: 8px;
  border-left: 1px dashed #eef1f5;
  padding-right: 8px;
  min-width: 110px;
}
.price-block { display: flex; align-items: baseline; gap: 6px; }
.price-label {
  font-size: 11px; color: #9ca3af; font-weight: 500;
  min-width: 28px;
}
.price-val {
  font-size: 17px; font-weight: 700; color: #111827;
  font-family: 'SF Mono', Monaco, Consolas, 'Courier New', monospace;
  letter-spacing: -0.3px;
}
.price-val.rub { color: #2563eb; cursor: help; }
.price-hover-target {
  position: relative;
  border-bottom: 2px dashed rgba(37,99,235,0.35);
  transition: border-color 0.15s;
}
.price-hover-target:hover { border-color: #2563eb; }

/* 售价悬停明细 tooltip（Teleport 到 body） */
.price-tooltip {
  width: 280px;
  background: #1f2937;
  color: #f9fafb;
  border-radius: 14px;
  padding: 16px 18px;
  box-shadow: 0 12px 36px rgba(0,0,0,0.3), 0 4px 12px rgba(0,0,0,0.2);
  z-index: 9999;
  animation: pt-fadeIn 0.15s ease;
  pointer-events: none;
}
.price-tooltip::after {
  content: '';
  position: absolute;
  bottom: -8px;
  left: 50%;
  transform: translateX(-50%);
  border: 8px solid transparent;
  border-top-color: #1f2937;
}
@keyframes pt-fadeIn { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: translateY(0); } }
.pt-title {
  font-size: 13px; font-weight: 700; color: #93c5fd;
  margin-bottom: 10px; padding-bottom: 6px;
  border-bottom: 1px solid rgba(255,255,255,0.08);
}
.pt-row {
  display: flex; justify-content: space-between; align-items: center;
  padding: 4px 0; font-size: 12px;
}
.pt-key { color: #9ca3af; }
.pt-val { color: #f9fafb; font-weight: 600; font-family: 'SF Mono', Monaco, Consolas, monospace; }
.pt-note { flex: 1; text-align: right; color: #6b7280; font-size: 11px; }
.pt-divider { height: 1px; background: rgba(255,255,255,0.08); margin: 5px 0; }
.pt-calc {
  background: rgba(148,163,184,0.1);
  border: 1px solid rgba(148,163,184,0.12);
  border-radius: 8px;
  padding: 8px 10px;
  margin: 6px 0;
}
.pt-calc-line {
  font-size: 11px;
  color: #cbd5e1;
  font-family: 'SF Mono', Monaco, Consolas, monospace;
  line-height: 1.7;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.pt-calc-line b { color: #fbbf24; font-weight: 700; }
.pt-total .pt-key { color: #d1d5db; font-weight: 600; }
.pt-total .pt-val { color: #fbbf24; }
.pt-result .pt-key { color: #93c5fd; font-weight: 700; }
.pt-result .pt-val { color: #34d399; font-size: 14px; }

.profit-badge {
  display: inline-block; padding: 4px 12px; border-radius: 8px;
  font-size: 12px; font-weight: 700; line-height: 1.35;
  letter-spacing: 0.2px;
}
.profit-good { background: linear-gradient(135deg, rgba(16,185,129,0.12) 0%, rgba(16,185,129,0.06) 100%); color: #047857; }
.profit-low { background: linear-gradient(135deg, rgba(245,158,11,0.12) 0%, rgba(245,158,11,0.06) 100%); color: #b45309; }
.profit-bad { background: linear-gradient(135deg, rgba(239,68,68,0.12) 0%, rgba(239,68,68,0.06) 100%); color: #dc2626; }
.profit-none { background: #f3f4f6; color: #b0bcc8; }

/* ===== 状态区 ===== */
.card-status { 
  display: flex; flex-direction: column; gap: 6px; align-items: flex-start;
  min-width: 80px;
}
.status-tag {
  display: inline-block; padding: 5px 14px; border-radius: 8px;
  font-size: 12px; font-weight: 600; line-height: 1.3;
  letter-spacing: 0.3px;
}
.attr-tag {
  font-size: 11px; padding: 3px 10px; border-radius: 6px; font-weight: 550;
}
.attr-tag.filled { background: rgba(29,158,117,0.1); color: #047857; border: 1px solid rgba(29,158,117,0.15); }
.attr-tag.empty { background: #f8fafc; color: #a0aab8; border: 1px solid #eef1f5; }

/* 状态颜色映射 */
.badge-gray, .status-tag.badge-gray { background: #f3f4f6; color: #6b7280; }
.badge-teal, .status-tag.badge-teal { background: rgba(29,158,117,0.1); color: #047857; border: 1px solid rgba(29,158,117,0.15); }
.badge-blue, .status-tag.badge-blue { background: rgba(59,130,246,0.1); color: #2563eb; border: 1px solid rgba(59,130,246,0.15); }
.badge-green, .status-tag.badge-green { background: rgba(16,185,129,0.1); color: #047857; border: 1px solid rgba(16,185,129,0.15); }
.badge-yellow, .status-tag.badge-yellow { background: rgba(245,158,11,0.1); color: #b45309; border: 1px solid rgba(245,158,11,0.15); }
.badge-red, .status-tag.badge-red { background: rgba(239,68,68,0.1); color: #dc2626; border: 1px solid rgba(239,68,68,0.15); }

/* ===== 流水线进度（连接式）===== */
.card-pipeline { 
  display: flex; flex-direction: column; gap: 8px; align-items: flex-start;
  min-width: 90px;
}
.pipe-steps { 
  display: flex; gap: 0; align-items: center;
  position: relative;
}
/* 连接线背景 */
.pipe-steps::before {
  content: '';
  position: absolute;
  top: 50%; left: 8px; right: 8px;
  height: 2px;
  background: #e5e7eb;
  z-index: 0;
  transform: translateY(-50%);
}
.pipe-dot {
  font-size: 10px; padding: 4px 10px; border-radius: 6px;
  background: #f8fafc; color: #b0bcc8; font-weight: 600;
  position: relative; z-index: 1;
  border: 1px solid #e5e7eb;
  transition: all 0.2s;
}
.pipe-dot.done { 
  background: linear-gradient(135deg, #ecfdf5 0%, #f0fdf4 100%);
  color: #047857; 
  border-color: rgba(16,185,129,0.25);
  box-shadow: 0 1px 4px rgba(16,185,129,0.1);
}
.pipe-next {
  padding: 6px 16px; background: linear-gradient(135deg, #3b82f6 0%, #2563eb 100%);
  color: #fff; border: none; border-radius: 8px;
  font-size: 12px; cursor: pointer; font-weight: 600; 
  transition: all 0.2s;
  box-shadow: 0 2px 8px rgba(59,130,246,0.25);
}
.pipe-next:hover { 
  transform: translateY(-1px);
  box-shadow: 0 4px 14px rgba(59,130,246,0.35);
}
.pipe-complete { 
  font-size: 12px; color: #047857; font-weight: 700;
  display: flex; align-items: center; gap: 4px;
}

/* ===== 富内容 ===== */
.card-rich { 
  display: flex; flex-direction: column; gap: 6px; align-items: flex-start;
  min-width: 80px;
}
.rich-tag {
  display: inline-block; padding: 4px 12px; border-radius: 7px;
  font-size: 11px; font-weight: 650;
}
.rich-btn {
  padding: 5px 14px; background: transparent; border: 1px solid #a78bfa;
  color: #7c3aed; border-radius: 7px; font-size: 11px; cursor: pointer;
  font-weight: 600; transition: all 0.2s;
}
.rich-btn:hover { background: rgba(139,92,246,0.08); border-color: #8b5cf6; }
.rich-btn-prev { border-color: #3b82f6; color: #2563eb; }
.rich-btn-prev:hover { background: rgba(59,130,246,0.08); border-color: #3b82f6; }

/* ===== 富内容预览弹窗 ===== */
.rc-mask {
  position: fixed; inset: 0; background: rgba(15,23,42,0.55);
  display: flex; align-items: center; justify-content: center; z-index: 1000;
}
.rc-modal {
  width: 720px; max-width: 92vw; max-height: 86vh; background: #ffffff;
  border-radius: 12px; display: flex; flex-direction: column; overflow: hidden;
  box-shadow: 0 24px 64px rgba(0,0,0,0.28);
}
.rc-header {
  padding: 16px 20px; border-bottom: 1px solid #e5e7eb;
  display: flex; flex-direction: column; gap: 3px; position: relative;
}
.rc-title { font-size: 15px; font-weight: 700; color: #1f2937; }
.rc-sub { font-size: 12px; color: #6b7280; }
.rc-close {
  position: absolute; top: 14px; right: 16px; border: none; background: #f3f4f6;
  color: #374151; border-radius: 6px; padding: 5px 12px; font-size: 12px; cursor: pointer; font-weight: 600;
}
.rc-close:hover { background: #e5e7eb; }
.rc-body { padding: 18px 20px; overflow-y: auto; display: flex; flex-direction: column; gap: 14px; }
.rc-block {
  display: grid; grid-template-columns: 160px 1fr; gap: 14px; align-items: center;
  background: #f9fafb; border: 1px solid #e5e7eb; border-radius: 10px; padding: 12px;
}
.rc-img { width: 160px; height: 160px; object-fit: contain; background: #fff; border-radius: 8px; }
.rc-text { display: flex; flex-direction: column; gap: 6px; }
.rc-block-title { font-size: 14px; font-weight: 700; color: #1f2937; }
.rc-block-desc { font-size: 13px; color: #4b5563; line-height: 1.5; }
.rc-tip { font-size: 12px; color: #9ca3af; padding-top: 4px; }
.rc-loading, .rc-error { padding: 40px; text-align: center; color: #6b7280; font-size: 14px; }
.rc-error { color: #ef4444; }

/* ===== 操作区（主次分明）===== */
.card-actions { 
  display: flex; flex-direction: column; gap: 8px; align-items: flex-end;
  min-width: 70px;
}
.action-primary { display: flex; gap: 8px; }
.action-secondary { 
  display: grid; grid-template-columns: 1fr 1fr; gap: 4px;
  justify-content: end;
}

.btn-go {
  padding: 8px 22px; background: linear-gradient(135deg, #3b82f6 0%, #2563eb 100%); 
  color: #fff; border: none; border-radius: 10px; font-size: 13px; 
  font-weight: 700; cursor: pointer; transition: all 0.25s;
  box-shadow: 0 2px 10px rgba(59,130,246,0.3);
  letter-spacing: 0.3px;
}
.btn-go:hover { 
  transform: translateY(-1.5px);
  box-shadow: 0 4px 18px rgba(59,130,246,0.4);
}
.btn-pipe {
  padding: 8px 16px; background: transparent; border: 1.5px solid #34d399; color: #059669;
  border-radius: 10px; font-size: 12px; font-weight: 700; cursor: pointer; 
  transition: all 0.2s;
}
.btn-pipe:hover { background: rgba(16,185,129,0.08); box-shadow: 0 2px 8px rgba(16,185,129,0.15); }
.btn-pipe:disabled { opacity: 0.4; cursor: wait; }

.btn-link {
  padding: 5px 12px; background: transparent; border: 1px solid #f0f1f3; color: #64748b;
  border-radius: 7px; font-size: 12px; cursor: pointer; 
  transition: all 0.2s; font-weight: 500;
}
.btn-link:hover { 
  background: #f8fafc; 
  color: #334155; 
  border-color: #e2e8f0;
  transform: translateY(-0.5px);
}
.btn-link.btn-del:hover { 
  background: rgba(239,68,68,0.06); 
  color: #dc2626; 
  border-color: #fecaca;
}
.btn-link:disabled { opacity: 0.4; cursor: wait; }

/* ===== 图片画廊抽屉 ===== */
.gallery-overlay {
  position: fixed; top: 0; right: 0; width: 100%; height: 100%;
  background: rgba(15,23,42,0.55); backdrop-filter: blur(4px);
  z-index: 1000;
  display: flex; justify-content: flex-end;
  animation: fadeIn 0.2s ease;
}
@keyframes fadeIn { from { opacity: 0; } to { opacity: 1; } }

.gallery-drawer {
  width: min(660px, 92vw); height: 100%; background: #ffffff;
  display: flex; flex-direction: column; 
  box-shadow: -8px 0 40px rgba(0,0,0,0.15);
  animation: slideInRight 0.3s cubic-bezier(0.4, 0, 0.2, 1);
}
@keyframes slideInRight { from { transform: translateX(100%); } to { transform: translateX(0); } }

.gallery-header {
  padding: 18px 24px; border-bottom: 1px solid #eef1f5;
  display: flex; justify-content: space-between; align-items: center;
  color: #1e293b; font-weight: 700; font-size: 15px;
}
.gallery-close {
  background: none; border: none; color: #64748b; font-size: 13px; 
  padding: 6px 12px; border-radius: 8px; cursor: pointer;
  font-weight: 500;
  transition: all 0.15s;
}
.gallery-close:hover { background: #fef2f2; color: #dc2626; }
.gallery-grid {
  flex: 1; overflow-y: auto; padding: 18px;
  display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px;
}
.gallery-item { position: relative; border-radius: 12px; overflow: hidden; }
.gallery-item img {
  width: 100%; aspect-ratio: 1; object-fit: cover; border-radius: 12px;
  cursor: pointer; border: 2.5px solid transparent; 
  transition: all 0.25s ease;
}
.gallery-item img:hover { 
  border-color: #93c5fd; 
  transform: scale(1.02);
  box-shadow: 0 4px 16px rgba(59,130,246,0.15);
}
.gallery-item img.selected {
  border-color: #3b82f6; 
  box-shadow: 0 0 0 3px rgba(59,130,246,0.15), 0 4px 16px rgba(59,130,246,0.2);
}
.gallery-tag {
  position: absolute; top: 8px; right: 8px;
  background: linear-gradient(135deg, #3b82f6, #2563eb); 
  color: white; font-size: 10px; padding: 3px 8px;
  border-radius: 6px; font-weight: 600;
  box-shadow: 0 2px 6px rgba(59,130,246,0.3);
}
.gallery-filter {
  display: flex; gap: 6px; padding: 12px 24px 0;
}
.gallery-filter .filter-btn {
  padding: 7px 16px; font-size: 12px; border-radius: 8px;
}
.source-badge {
  position: absolute; top: 8px; left: 8px;
  color: white; font-size: 10px; padding: 3px 8px; border-radius: 6px;
  font-weight: 600;
}
.source-badge.ai { background: linear-gradient(135deg, #059669, #047857); }
.source-badge.collected { background: rgba(71,85,105,0.85); backdrop-filter: blur(4px); }
.link-row {
  display: flex; align-items: center; gap: 8px; margin-top: 8px;
  padding: 6px 8px; background: #f8fafc; border-radius: 6px;
}
.link-text {
  flex: 1; font-size: 10px; color: #94a3b8; overflow: hidden;
  text-overflow: ellipsis; white-space: nowrap;
}
.copy-btn {
  flex-shrink: 0; padding: 4px 10px; font-size: 11px;
  background: #ffffff; color: #475569; border: 1px solid #e2e8f0;
  border-radius: 6px; cursor: pointer; font-weight: 500;
  transition: all 0.15s;
}
.copy-btn:hover { background: #f1f5f9; color: #1e293b; border-color: #cbd5e1; }
.gallery-item.just img {
  border-color: #10b981; 
  box-shadow: 0 0 0 3px rgba(16,185,129,0.2), 0 0 20px rgba(16,185,129,0.3);
  animation: justPulse 0.6s ease;
}
@keyframes justPulse {
  0% { transform: scale(0.95); }
  50% { transform: scale(1.03); }
  100% { transform: scale(1); }
}
.gallery-actions {
  padding: 16px 24px; border-top: 1px solid #eef1f5;
  display: flex; gap: 14px; align-items: center; justify-content: flex-end;
  background: #fafbfc;
}
.btn-generate {
  padding: 10px 24px; background: linear-gradient(135deg, #3b82f6 0%, #2563eb 100%); 
  color: white; border: none; border-radius: 10px; cursor: pointer; 
  font-weight: 700; font-size: 13px;
  box-shadow: 0 3px 12px rgba(59,130,246,0.3);
  transition: all 0.2s;
}
.btn-generate:hover { 
  transform: translateY(-1px);
  box-shadow: 0 5px 20px rgba(59,130,246,0.4);
}

/* 风格选择器 */
.gallery-bottom {
  border-top: 1px solid #eef1f5; padding: 18px 24px;
  background: #fafbfc;
}
.style-section { margin-bottom: 18px; }
.style-label {
  color: #374151; font-size: 13px; margin-bottom: 12px; font-weight: 700;
}
.style-grid {
  display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px;
}
.style-card {
  padding: 12px 10px; border: 1.5px solid #eef1f5; border-radius: 10px;
  cursor: pointer; text-align: center; transition: all 0.2s;
  display: flex; flex-direction: column; align-items: center; gap: 5px;
  background: #fff;
}
.style-card:hover { 
  border-color: #93c5fd; 
  background: rgba(59,130,246,0.02);
  transform: translateY(-1px);
}
.style-card.active {
  border-color: #3b82f6; 
  background: linear-gradient(135deg, rgba(59,130,246,0.06) 0%, rgba(59,130,246,0.02) 100%);
  box-shadow: 0 2px 12px rgba(59,130,246,0.12);
}
.style-name { font-size: 12px; color: #1e293b; font-weight: 600; }

/* ===== 批量操作栏 ===== */
.batch-bar {
  position: fixed;
  bottom: 28px;
  left: 50%;
  transform: translateX(-50%);
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 14px 28px;
  background: #ffffff;
  border: 1px solid #e5e7eb;
  border-radius: 16px;
  box-shadow: 0 10px 48px rgba(0,0,0,0.14), 0 2px 6px rgba(0,0,0,0.04);
  z-index: 200;
  animation: slideUpBar 0.3s cubic-bezier(0.4, 0, 0.2, 1);
}
@keyframes slideUpBar {
  from { transform: translateX(-50%) translateY(20px); opacity: 0; }
  to { transform: translateX(-50%) translateY(0); opacity: 1; }
}

.batch-bar span {
  color: #1e293b;
  font-size: 14px;
  font-weight: 700;
}

.btn-batch {
  padding: 8px 18px;
  background: rgba(59, 130, 246, 0.08);
  border: 1px solid rgba(59, 130, 246, 0.2);
  border-radius: 10px;
  color: #2563eb;
  font-size: 12px;
  font-weight: 650;
  cursor: pointer;
  transition: all 0.2s;
}
.btn-batch:hover { 
  background: rgba(59, 130, 246, 0.15); 
  border-color: rgba(59, 130, 246, 0.35);
  transform: translateY(-1px);
}
.btn-batch-arch { 
  background: #f8fafc; 
  border-color: #e5e7eb; 
  color: #64748b; 
}
.btn-batch-arch:hover { 
  background: #f1f5f9; 
  border-color: #cbd5e1;
}

/* ===== 调价弹窗 ===== */
.modal-overlay {
  position: fixed; top: 0; left: 0; right: 0; bottom: 0;
  background: rgba(15,23,42,0.55); backdrop-filter: blur(4px);
  display: flex; align-items: center; justify-content: center;
  z-index: 300;
  animation: fadeIn 0.2s ease;
}
.modal-box {
  background: #ffffff; border: 1px solid #e5e7eb; border-radius: 18px;
  padding: 28px; width: 460px; max-width: 92vw;
  box-shadow: 0 20px 60px rgba(0,0,0,0.2);
  animation: modalPop 0.3s cubic-bezier(0.34, 1.56, 0.64, 1);
}
@keyframes modalPop {
  from { transform: scale(0.92); opacity: 0; }
  to { transform: scale(1); opacity: 1; }
}
.modal-box h3 {
  font-size: 17px; color: #111827; margin-bottom: 18px; font-weight: 700;
}
.modal-body { margin-bottom: 24px; }
.price-mode { display: flex; gap: 10px; margin-bottom: 16px; }
.radio-label {
  flex: 1; padding: 12px; border-radius: 10px; border: 1.5px solid #e5e7eb;
  text-align: center; cursor: pointer; color: #374151; font-size: 13px;
  display: flex; align-items: center; justify-content: center; gap: 8px;
  font-weight: 500;
  transition: all 0.2s;
  background: #fafbfc;
}
.radio-label.active { 
  border-color: #3b82f6; 
  color: #1d4ed8; 
  background: linear-gradient(135deg, rgba(59,130,246,0.06) 0%, rgba(59,130,246,0.02) 100%);
  box-shadow: 0 2px 8px rgba(59,130,246,0.1);
}
.price-input-row { display: flex; align-items: center; gap: 10px; }
.dir-select {
  padding: 11px 14px; background: #ffffff; border: 1.5px solid #e5e7eb;
  border-radius: 10px; color: #1f2937; font-size: 14px; font-weight: 500;
  cursor: pointer;
}
.dir-select:focus { border-color: #93c5fd; outline: none; }
.price-input {
  flex: 1; padding: 11px 14px; background: #ffffff;
  border: 1.5px solid #e5e7eb; border-radius: 10px; color: #111827; 
  font-size: 17px; font-weight: 600;
  text-align: right;
  font-family: 'SF Mono', Monaco, Consolas, monospace;
}
.price-input:focus { border-color: #3b82f6; outline: none; box-shadow: 0 0 0 3px rgba(59,130,246,0.1); }
.price-suffix { color: #374151; font-size: 15px; font-weight: 700; }
.price-preview { 
  margin-top: 16px; max-height: 200px; overflow-y: auto;
  background: #f8fafc; border-radius: 10px; padding: 12px;
  border: 1px solid #eef1f5;
}
.preview-item {
  display: flex; justify-content: space-between; padding: 8px 0;
  font-size: 13px; color: #374151; 
  border-bottom: 1px solid #f1f5f9;
}
.preview-item:last-child { border-bottom: none; }
.preview-item b { color: #059669; font-weight: 700; }
.modal-actions { display: flex; gap: 12px; justify-content: flex-end; }
.btn-cancel {
  padding: 10px 24px; background: transparent; border: 1.5px solid #e5e7eb;
  border-radius: 10px; color: #475569; cursor: pointer; font-weight: 600;
  font-size: 13px;
  transition: all 0.15s;
}
.btn-cancel:hover { background: #f8fafc; border-color: #cbd5e1; }
.btn-confirm {
  padding: 10px 26px; background: linear-gradient(135deg, #3b82f6 0%, #2563eb 100%); 
  border: none; border-radius: 10px; color: #ffffff; 
  font-weight: 700; cursor: pointer; font-size: 13px;
  transition: all 0.2s;
  box-shadow: 0 3px 12px rgba(59,130,246,0.3);
}
.btn-confirm:hover { 
  transform: translateY(-1px);
  box-shadow: 0 5px 20px rgba(59,130,246,0.4);
}

/* ===== 空状态 ===== */
.empty-state {
  text-align: center; padding: 100px 0;
  background: #ffffff; border: 2px dashed #e5e7eb; border-radius: 16px;
}
.empty-text { 
  font-size: 16px; color: #9ca3af; 
  font-weight: 500;
}

/* ===== 新条目标记动画 ===== */
.row-highlight {
  background: linear-gradient(135deg, rgba(59,130,246,0.08) 0%, rgba(59,130,246,0.03) 100%) !important;
  box-shadow: inset 0 0 0 2px #3b82f6, 0 4px 20px rgba(59,130,246,0.1);
  animation: row-pulse 2.5s ease;
}
@keyframes row-pulse {
  0%, 100% { background: linear-gradient(135deg, rgba(59,130,246,0.08) 0%, rgba(59,130,246,0.03) 100%); }
  40% { background: linear-gradient(135deg, rgba(59,130,246,0.15) 0%, rgba(59,130,246,0.06) 100%); }
}

/* ===== SKU 组织抽屉 ===== */
.sku-overlay {
  position: fixed; top: 0; right: 0; width: 100%; height: 100%;
  background: rgba(15,23,42,0.55); backdrop-filter: blur(4px);
  z-index: 1100;
  display: flex; justify-content: flex-end;
}
.sku-drawer {
  width: min(700px, 94vw); height: 100%; background: #ffffff;
  display: flex; flex-direction: column; 
  box-shadow: -8px 0 40px rgba(0,0,0,0.15);
  animation: slideInRight 0.3s cubic-bezier(0.4, 0, 0.2, 1);
}
.sku-header {
  padding: 18px 24px; border-bottom: 1px solid #eef1f5;
  display: flex; justify-content: space-between; align-items: center;
  color: #1e293b; font-weight: 700; font-size: 15px;
}
.sku-close { 
  background: none; border: none; color: #64748b; font-size: 13px; 
  padding: 6px 12px; border-radius: 8px; cursor: pointer; font-weight: 500;
}
.sku-close:hover { background: #fef2f2; color: #dc2626; }
.sku-body { flex: 1; overflow-y: auto; padding: 18px 24px; }
.sku-add-row { display: flex; gap: 10px; margin-bottom: 18px; }
.sku-input {
  flex: 1; padding: 10px 14px; background: #ffffff; border: 1.5px solid #e5e7eb;
  border-radius: 10px; color: #1f2937; font-size: 14px;
  font-weight: 500;
}
.sku-input:focus { border-color: #93c5fd; outline: none; }
.sku-input.sm { flex: none; width: 200px; }
.sku-add-btn {
  padding: 9px 18px; background: rgba(59,130,246,0.08); border: 1.5px solid rgba(59,130,246,0.25);
  border-radius: 10px; color: #2563eb; font-size: 13px; font-weight: 650; cursor: pointer;
  display: inline-flex; align-items: center; gap: 4px;
  transition: all 0.2s;
}
.sku-add-btn:hover { background: rgba(59,130,246,0.16); transform: translateY(-0.5px); }
.sku-empty { 
  color: #64748b; font-size: 13px; padding: 20px 0 24px; 
  text-align: center; background: #f8fafc; border-radius: 10px;
  border: 1.5px dashed #e2e8f0;
}
.sku-card {
  border: 1.5px solid #eef1f5; border-radius: 12px; padding: 16px; margin-bottom: 14px;
  background: #ffffff;
  transition: all 0.2s;
}
.sku-card:hover { border-color: #d4dae3; box-shadow: 0 2px 8px rgba(0,0,0,0.04); }
.sku-card-head { display: flex; align-items: center; gap: 10px; }
.sku-name { color: #111827; font-weight: 700; font-size: 14px; flex: 1; }
.sku-card-actions { display: flex; gap: 6px; }
.sku-meta { color: #64748b; font-size: 12px; margin: 10px 0; font-weight: 500; }
.sku-imgs { display: grid; grid-template-columns: repeat(6, 1fr); gap: 10px; }
.sku-img {
  position: relative; aspect-ratio: 1; border-radius: 8px; overflow: hidden;
  border: 2px solid transparent; cursor: pointer; background: #f1f5f9;
  transition: all 0.2s;
}
.sku-img img { width: 100%; height: 100%; object-fit: cover; }
.sku-img:hover { border-color: #93c5fd; transform: scale(1.03); }
.sku-img.selected { border-color: #3b82f6; box-shadow: 0 0 0 3px rgba(59,130,246,0.15), 0 2px 10px rgba(59,130,246,0.2); }
.sku-cover-tag {
  position: absolute; bottom: 3px; left: 3px; background: #059669; color: #fff;
  font-size: 9px; padding: 2px 6px; border-radius: 4px; font-weight: 600;
}
.sku-imgs-empty { 
  color: #94a3b8; font-size: 12px; grid-column: 1/-1; padding: 12px 0; 
  text-align: center;
}
.sku-ai-count {
  color: #047857; font-weight: 600; font-size: 12px; margin-left: 8px;
  background: rgba(16,185,129,0.1); padding: 2px 8px; border-radius: 5px;
}
.sku-ai-tag {
  position: absolute; top: 3px; right: 3px; background: #059669; color: #fff;
  font-size: 9px; padding: 2px 6px; border-radius: 4px; font-weight: 600;
}
.sku-mini-btn.ai {
  background: rgba(16,185,129,0.08); border-color: rgba(16,185,129,0.3); color: #047857;
  font-weight: 600;
}
.sku-mini-btn.ai:hover { border-color: #059669; background: rgba(16,185,129,0.16); }
.sku-gen {
  margin-top: 14px; padding: 14px; border: 1.5px dashed #d4dae3; border-radius: 10px;
  background: rgba(16,185,129,0.03);
}
.sku-gen-label { color: #374151; font-size: 12px; margin-bottom: 10px; font-weight: 700; }
.sku-gen-styles { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
.sku-gen-style {
  padding: 7px 12px; border: 1.5px solid #e5e7eb; border-radius: 8px;
  background: transparent; color: #374151; font-size: 12px; cursor: pointer; 
  transition: all 0.15s; font-weight: 500;
}
.sku-gen-style:hover { border-color: #34d399; color: #059669; }
.sku-gen-style.active {
  border-color: #10b981; background: rgba(16,185,129,0.1); color: #047857;
  font-weight: 600;
}
.sku-gen-actions { display: flex; gap: 10px; }
.sku-unassigned { margin-top: 18px; border-top: 1.5px solid #eef1f5; padding-top: 18px; }
.sku-section-title { color: #1e293b; font-size: 13px; font-weight: 700; margin-bottom: 12px; display: flex; gap: 10px; align-items: center; }
.sku-hint { color: #0284c7; font-weight: 500; }
.sku-assign-bar { display: flex; gap: 10px; align-items: center; margin-top: 14px; }
.sku-select {
  padding: 9px 14px; background: #ffffff; border: 1.5px solid #e5e7eb;
  border-radius: 10px; color: #1f2937; font-size: 13px; font-weight: 500;
}
.sku-mini-btn {
  padding: 6px 14px; background: transparent; border: 1.5px solid #e5e7eb;
  border-radius: 8px; color: #475569; font-size: 12px; cursor: pointer;
  font-weight: 500;
  transition: all 0.15s;
}
.sku-mini-btn:hover { border-color: #93c5fd; color: #2563eb; }
.sku-mini-btn.ok { background: rgba(16,185,129,0.1); border-color: #10b981; color: #047857; font-weight: 600; }
.sku-mini-btn.danger:hover { border-color: #fecaca; color: #dc2626; }
.sku-footer {
  padding: 16px 24px; border-top: 1.5px solid #eef1f5;
  display: flex; gap: 12px; justify-content: flex-end;
  background: #fafbfc;
}

/* 图标与文字对齐 */
.btn-refresh,
.btn-batch,
.btn-primary-sm { display: inline-flex; align-items: center; gap: 6px; }
</style>
