<template>
  <div class="sourcing-page">
    <!-- 分段 tab：手动选品 / 自动选品（默认 manual，对现有 1688 行为零改动） -->
    <div class="sourcing-tabs">
      <button :class="['filter-btn', { active: tab === 'manual' }]" @click="tab = 'manual'">手动选品</button>
      <button :class="['filter-btn', { active: tab === 'auto' }]" @click="tab = 'auto'">自动选品</button>
    </div>

    <!-- 手动选品（现有 1688 逻辑，零改动） -->
    <div v-show="tab === 'manual'">
    <!-- 搜索栏 -->
    <div class="search-bar">
      <div class="search-input-wrap">
        <input v-model="keyword" @keyup.enter="search" placeholder="输入1688搜索关键词，如：蓝牙耳机、女装连衣裙、手套..." class="search-input" />
        <button @click="search" :disabled="loading" class="btn-primary">
          {{ loading ? '搜索中...' : '搜索' }}
        </button>
        <button @click="realSearch" :disabled="loading || realSearching" class="btn-real" title="用真实浏览器采集1688数据">
          {{ realSearching ? '采集中...' : '真实采集' }}
        </button>
      </div>
      <div v-if="realTaskId" class="real-task-hint">
        真实采集进行中... {{ realTaskId }}
        <button @click="pollRealTask" class="btn-refresh">刷新</button>
      </div>
      <!-- 采集模式：真实Chrome(CDP) 优先，全量数据·绕过反爬 -->
      <div class="cdp-bar">
        <label class="cdp-switch">
          <input type="checkbox" v-model="useCdp" @change="onCdpToggle" />
          <span>用本机真实Chrome采集（CDP · 全量SKU+图片 · 绕过反爬）</span>
        </label>
        <span class="cdp-status" :class="cdpStatusClass">{{ cdpStatusText }}</span>
        <button class="btn-cdp-help" @click="showCdpHelp = !showCdpHelp" type="button">如何开启</button>
        <div class="cdp-help" v-if="showCdpHelp">
          <p><b>第1步</b>：完全关闭所有 Chrome 窗口</p>
          <p><b>第2步</b>：用命令行启动（保留你已登录1688的那个用户目录）：</p>
          <code class="cdp-cmd">"C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222</code>
          <p><b>第3步</b>：在该 Chrome 里确认已登录 1688，回到本页点「采集详情」即可拿到完整 SKU + 图片（和你浏览器插件看到的一致）</p>
          <p class="cdp-note">若 Chrome 已开着，可右键其快捷方式 → 属性 → 目标末尾加 <code>--remote-debugging-port=9222</code> 后重启</p>
        </div>
      </div>
    </div>

    <!-- 热门搜索 -->
    <div class="hot-keywords" v-if="!searched">
      <span class="hot-label">热门搜索：</span>
      <span class="hot-tag" v-for="tag in hotKeywords" :key="tag" @click="quickSearch(tag)">{{ tag }}</span>
    </div>

    <!-- 手动导入 1688 数据（绕过反爬直采通道） -->
    <div class="import-raw-block">
      <button class="btn-import-toggle" @click="showImportRaw = !showImportRaw" type="button">
        {{ showImportRaw ? '收起手动导入' : '手动导入1688数据（采集失败时用此通道）' }}
      </button>
      <div class="import-raw-panel" v-if="showImportRaw">
        <p class="import-tip">在1688商品详情页用本机浏览器打开，点「复制提取脚本」保存为书签；在详情页点该书签即可一键复制完整数据（全部SKU+图片），粘贴到下方输入框即可。此通道不经过服务端反爬，数据100%完整。</p>
        <div class="import-row">
          <button class="btn-copy-bookmark" @click="copyBookmarklet" type="button">复制提取脚本</button>
          <span class="import-copied" v-if="bookmarkCopied">已复制，保存为书签即可</span>
        </div>
        <textarea v-model="importRawText" class="import-textarea" placeholder="在此粘贴从1688详情页复制的 JSON 数据..."></textarea>
        <div class="import-row">
          <button class="btn-primary" @click="importRaw" :disabled="importLoading" type="button">
            {{ importLoading ? '解析中...' : '解析并导入' }}
          </button>
          <span class="import-msg" :class="importMsgType" v-if="importMsg">{{ importMsg }}</span>
        </div>
      </div>
    </div>

    <!-- 加载状态 -->
    <div v-if="loading" class="loading-state">
      <div class="spinner"></div>
      <span>正在从1688采集数据...</span>
    </div>

    <!-- 搜索结果 -->
    <div v-else-if="results.length" class="results-section">
      <div class="results-header">
        <span class="results-count">找到 <b>{{ results.length }}</b> 个相关商品</span>
        <span class="results-source" :class="sourceType">
          {{ sourceType.includes('真实') ? '真实采集' : '模拟数据' }}
        </span>
      </div>
      <div class="results-grid">
        <div class="result-card" v-for="(item, idx) in results" :key="idx">
          <div class="card-image">
            <img v-if="item.image" :src="item.image" :alt="item.title" @error="handleImgError" referrerpolicy="no-referrer" />
            <div v-else class="image-fallback" :style="{ background: categoryColor(item.title) }">
              <span class="image-placeholder">{{ getCategoryLabel(item.title) }}</span>
              <span class="image-hint">暂无图片 · 点击下方链接去1688查看实物</span>
            </div>
            <!-- 图片选择网格：采集详情后展示全部图片，可勾选 -->
            <div class="img-select-panel" v-if="item.images && item.images.length">
              <div class="img-select-header">
                <span class="img-select-title">图片 {{ item.images.length }} 张</span>
                <span class="img-select-count">已选 <b>{{ selectedImageCount(item) }}</b>/{{ item.images.length }}</span>
                <button class="btn-xs" @click.stop="toggleAllImages(item)" type="button">
                  {{ allImagesSelected(item) ? '取消全选' : '全选' }}
                </button>
              </div>
              <div class="img-grid" :class="{ collapsed: !item._showImgGrid && item.images.length > 8 }">
                <label v-for="(img, ti) in item.images" :key="ti"
                       class="img-check-item" :class="{ checked: isImageSelected(item, img) }">
                  <input type="checkbox" :checked="isImageSelected(item, img)"
                         @change="toggleImageSelect(item, img)" class="img-cbx" />
                  <div class="img-thumb-wrap">
                    <img :src="img" :alt="'图'+(ti+1)" referrerpolicy="no-referrer"
                         @error="handleImgError" loading="lazy" />
                    <span class="img-index">{{ ti + 1 }}</span>
                  </div>
                </label>
              </div>
              <button v-if="item.images.length > 8" class="btn-expand-imgs"
                      @click.stop="item._showImgGrid = !item._showImgGrid" type="button">
                {{ item._showImgGrid ? '收起图片' : `展开全部 ${item.images.length} 张` }}
              </button>
            </div>
            <div class="card-badge" v-if="item.sales">销量 {{ formatSales(item.sales) }}</div>
          </div>
          <div class="card-body">
            <div class="card-title" :title="item.title">{{ item.title }}</div>
            <div class="card-rating" v-if="item.rating">
              <span class="stars">评分 {{ item.rating }}</span>
            </div>
            <div class="card-meta">
              <span class="card-price">¥{{ item.price_cny }}</span>
              <span class="card-supplier">{{ item.supplier }}</span>
            </div>
            <div class="card-moq" v-if="item.moq">{{ item.moq }}</div>
            <div class="card-shipping" v-if="item.price_cny > 0">
              <span class="ship-label">1688运费 ¥</span>
              <input v-model.number="item.shipping_cny" type="number" min="0" step="0.1"
                     class="ship-input" @change="recalcOnShipping(item, idx)"
                     :placeholder="item.detail_fetched ? '已采集' : '默认0(包邮)'" />
              <span class="ship-hint">商家→中转仓</span>
            </div>
            <!-- 单 SKU 商品：进价/克重手填（不自动抓取，避免乱填） -->
            <div class="card-weight" v-if="!item.detail_fetched || !item.skus || !item.skus.length">
              <div class="cw-item">
                <label>进货价(¥)</label>
                <input v-model.number="item.price_cny" type="number" min="0" step="0.01" class="cw-input" placeholder="手填" @input="onSkuInput(item)" />
              </div>
              <div class="cw-item">
                <label>克重(g)</label>
                <input v-model.number="item.weight_g" type="number" min="0" step="1" class="cw-input" placeholder="手填" @input="onSkuInput(item)" />
              </div>
            </div>
            <a :href="getVerifyUrl(item)" target="_blank" class="card-verify-link" @click.stop>
              去1688查看实物图片和详情
            </a>
            <!-- 利润预估 -->
            <div class="card-profit" v-if="profitMap[idx]">
              <!-- 单SKU / 无SKU：原有展示 -->
              <div class="profit-line profit-summary" @click="toggleProfitDetail(idx)" v-if="!item.skus || !item.skus.length || !item.selected_sku_ids || item.selected_sku_ids.size <= 1">
                <span class="profit-label">Ozon售价</span>
                <span class="profit-val-rub">{{ profitMap[idx].pricing.selling_price_rub }} ₽</span>
                <span class="profit-val-margin" :class="{ 'good': profitMap[idx].pricing.actual_margin_pct >= 25 }">
                  利润率 {{ profitMap[idx].pricing.actual_margin_pct }}%
                </span>
                <span class="profit-expand">{{ profitDetailIdx === idx ? '收起' : '明细' }}</span>
              </div>
              <!-- 多SKU：汇总展示各SKU独立利润 -->
              <div class="profit-line profit-summary profit-multi-sku" @click="toggleProfitDetail(idx)" v-else>
                <span class="profit-label">多SKU利润</span>
                <span class="profit-val-rub">{{ skuProfitRange(item) }} ₽</span>
                <span class="profit-val-margin" :class="{ 'good': skuMinMargin(item) >= 25 }">
                  利润率 {{ skuMinMargin(item) }}~{{ skuMaxMargin(item) }}%
                </span>
                <span class="profit-expand">{{ profitDetailIdx === idx ? '收起' : '明细' }}</span>
              </div>
              <!-- 展开的公式明细（利润引擎 v2：克重+进价反推） -->
              <div class="profit-formula" v-if="profitDetailIdx === idx && profitMap[idx] && profitMap[idx]._v2">
                <!-- 多SKU：展示各SKU独立定价（真实v2结果） -->
                <div v-if="item.skus && item.skus.length && item.selected_sku_ids && item.selected_sku_ids.size > 1" class="sku-profit-breakdown">
                  <div class="sku-bd-title">各SKU独立定价（按各进价+克重反推）</div>
                  <div class="sku-bd-row" v-for="sp in getSkuProfits(item)" :key="sp.skuId">
                    <span class="sku-bd-name">{{ sp.name }}</span>
                    <span class="sku-bd-price">进价¥{{ (sp.price_cny||0).toFixed(2) }} / {{ sp.weight }}g</span>
                    <span class="sku-bd-rub">→ {{ sp.rub }}₽</span>
                    <span class="sku-bd-margin" :class="{ 'good': sp.margin >= 25 }">毛利{{ sp.margin }}%</span>
                  </div>
                </div>
                <!-- v2 公式明细（①~⑬） -->
                <div class="formula-row">
                  <span class="formula-step">① 进货价</span>
                  <span class="formula-val">¥{{ profitMap[idx]._v2.purchase_price_cny }}</span>
                </div>
                <div class="formula-row">
                  <span class="formula-step">② 重量</span>
                  <span class="formula-val">{{ profitMap[idx]._v2.weight_g }} g</span>
                </div>
                <div class="formula-row">
                  <span class="formula-step">③ 每件佣金</span>
                  <span class="formula-val">¥{{ profitMap[idx]._v2.per_item_commission_cny }}</span>
                </div>
                <div class="formula-row">
                  <span class="formula-step">④ 起运价</span>
                  <span class="formula-val">¥{{ profitMap[idx]._v2.base_freight_cny }}</span>
                </div>
                <div class="formula-row">
                  <span class="formula-step">⑤ 运费(起运+克重×费率)</span>
                  <span class="formula-val">¥{{ profitMap[idx]._v2.weight_freight_cny }}</span>
                </div>
                <div class="formula-row formula-row-total">
                  <span class="formula-step">= ⑥ 成本</span>
                  <span class="formula-val formula-bold">¥{{ profitMap[idx]._v2.cost_price_cny }}</span>
                </div>
                <div class="formula-row">
                  <span class="formula-step">⑦~⑪ 扣项合计</span>
                  <span class="formula-val">{{ profitMap[idx]._v2.total_deduction_pct }}%（佣金+退货+券+推广+目标利润）</span>
                </div>
                <div class="formula-row formula-row-result">
                  <span class="formula-step">⑫ 售价(元) = 成本÷(1-扣项%)</span>
                  <span class="formula-val formula-bold result">¥{{ profitMap[idx]._v2.selling_price_cny }}</span>
                </div>
                <div class="formula-row formula-row-result">
                  <span class="formula-step">⑬ 售价(卢布) = ⑫÷{{ profitMap[idx]._v2.params.rub_conversion_divisor }}</span>
                  <span class="formula-val formula-bold result">{{ profitMap[idx]._v2.selling_price_rub }}₽</span>
                </div>
                <div class="formula-row">
                  <span class="formula-step">利润(元/卢布)</span>
                  <span class="formula-val">¥{{ profitMap[idx]._v2.profit_cny }} / {{ profitMap[idx]._v2.profit_rub }}₽</span>
                </div>
              </div>
            </div>
            <!-- 多 SKU 采集选择（全量展示 + 勾选） -->
            <div class="card-skus" v-if="item.detail_fetched && item.skus && item.skus.length">
              <div class="sku-toolbar">
                <div class="sku-toolbar-left">
                  <span class="sku-preview-title">SKU 共 {{ item.skus.length }} 个</span>
                  <span class="sku-selected-count">已选 {{ selectedSkuCount(item) }} 个</span>
                </div>
                <div class="sku-toolbar-right">
                  <button class="btn-sku-tool" @click="toggleAllSkus(item)" type="button">{{ isAllSkusSelected(item) ? '取消全选' : '全选' }}</button>
                  <button class="btn-sku-tool" @click="selectValidSkus(item)" type="button">选有效({{ validSkuCount(item) }})</button>
                </div>
              </div>
              <!-- 汇总条：选中SKU的售价区间 + 平均毛利，一眼看清这批货 -->
              <div class="sku-summary" v-if="selectedSkuCount(item) > 0 && (skuProfitMap[results.indexOf(item)] || profitMap[results.indexOf(item)])">
                <span class="sum-item">已选 <b>{{ selectedSkuCount(item) }}</b>/{{ item.skus.length }}</span>
                <span class="sum-sep">·</span>
                <span class="sum-item">售价 <b>{{ skuProfitRange(item) }}₽</b></span>
                <span class="sum-sep">·</span>
                <span class="sum-item">平均毛利 <b :class="{ 'good': skuAvgMargin(item) >= 25 }">{{ skuAvgMargin(item) }}%</b></span>
              </div>
              <!-- SKU 表格：进价/克重 手填，实时算显示 Ozon售价/毛利率 -->
              <div class="sku-select-table">
                <div class="sku-row sku-header">
                  <span class="col-check"><input type="checkbox" :checked="isAllSkusSelected(item)" @change="toggleAllSkus(item)" /></span>
                  <span class="col-name">规格组合</span>
                  <span class="col-price">进货价(¥)</span>
                  <span class="col-weight">克重(g)</span>
                  <span class="col-stock">库存</span>
                  <span class="col-rub">Ozon售价(₽)</span>
                  <span class="col-margin">毛利率</span>
                  <span class="col-status">状态</span>
                </div>
                <div class="sku-row" v-for="sku in item.skus" :key="sku.sku_id"
                     :class="{ 'sku-row-selected': isSkuSelected(item, sku), 'sku-row-disabled': !sku.valid }">
                  <span class="col-check"><input type="checkbox" :checked="isSkuSelected(item, sku)" :disabled="!sku.valid" @change="toggleSkuSelection(item, sku)" /></span>
                  <span class="col-name sku-name">{{ sku.name }}</span>
                  <span class="col-price">
                    <input v-model.number="sku.price_cny" type="number" min="0" step="0.01" class="sku-input" placeholder="手填" @input="onSkuInput(item)" />
                  </span>
                  <span class="col-weight">
                    <input v-model.number="sku.weight_g" type="number" min="0" step="1" class="sku-input" placeholder="手填" @input="onSkuInput(item)" />
                  </span>
                  <span class="col-stock sku-stock">{{ sku.stock > 0 ? sku.stock : '0' }}</span>
                  <span class="col-rub">{{ skuProfitOf(item, sku) ? skuProfitOf(item, sku).selling_price_rub + '₽' : '—' }}</span>
                  <span class="col-margin" :class="{ 'good': skuProfitOf(item, sku) && skuProfitOf(item, sku).actual_margin_pct >= 25 }">
                    {{ skuProfitOf(item, sku) ? skuProfitOf(item, sku).actual_margin_pct + '%' : '—' }}
                  </span>
                  <span class="col-status">
                    <span class="sku-badge" :class="sku.valid ? 'badge-valid' : 'badge-invalid'">{{ sku.valid ? '有货' : '缺货' }}</span>
                  </span>
                </div>
              </div>
              <div class="sku-hint" v-if="!item.selected_sku_ids || !item.selected_sku_ids.size">请至少勾选 1 个 SKU 后入库</div>
              <div class="sku-hint sku-hint-tip" v-else>进价/克重请按实际手填（不自动抓取）；填完自动按「克重+进价」反推定价，缺货SKU已置灰不可选</div>
            </div>
            <div class="card-profit card-profit-loading" v-else-if="profitLoading[idx]">
              计算利润中...
            </div>
            <div class="card-actions">
              <button @click="collectItem(item)" class="btn-sm btn-outline" :disabled="item.detail_fetched">
                {{ item.detail_fetched ? '已采集' : '采集详情' }}
              </button>
              <button @click="quickSave(item)" class="btn-sm btn-primary-sm">算利润入库</button>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- 空状态 -->
    <div v-else-if="searched" class="empty-state">
      <div class="empty-text">没有找到相关商品，换个关键词试试？</div>
      <div class="empty-suggestion">
        试试：<span class="suggestion-tag" v-for="tag in hotKeywords.slice(0,4)" :key="tag" @click="quickSearch(tag)">{{ tag }}</span>
      </div>
    </div>

    <div v-else class="empty-state">
      <div class="empty-text">输入关键词搜索1688货源，开始你的选品之旅！</div>
      <div class="empty-suggestion">
        热门：<span class="suggestion-tag" v-for="tag in hotKeywords" :key="tag" @click="quickSearch(tag)">{{ tag }}</span>
      </div>
    </div>

    <!-- Toast 提示 -->
    <div v-if="toast.show" class="toast" :class="toast.type">
      {{ toast.message }}
    </div>
    </div>

    <!-- 自动选品（子组件，路由仍 /sourcing，对 manual 零改动） -->
    <AutomationSourcing v-if="tab === 'auto'" />
  </div>
</template>

<script>
import axios from 'axios'
import { toast } from '../utils/toast'
import AutomationSourcing from '../components/AutomationSourcing.vue'

export default {
  name: 'Sourcing',
  components:  { AutomationSourcing },
  data() {
    return {
      tab: 'manual',  // manual / auto 分段 tab，默认手动选品
      keyword: '',
      results: [],
      // 每个商品的利润计算结果
      profitMap:  {},
      skuProfitMap: {},     // 多 SKU：{ [卡片idx]: { [sku_id]: v2结果 } }
      profitLoading:  {},
      profitDetailIdx: -1,  // 当前展开公式明细的卡片索引
      loading: false,
      searched: false,
      sourceType: 'mock',
      realSearching: false,
      realTaskId: '',
      hotKeywords: ['手套', '手机壳', '耳机', '包包', '运动鞋', '蓝牙耳机', '数据线', '充电宝'],
      colors: ['#1e3a5f', '#1e4d3a', '#4a1e5f', '#5f3a1e', '#1e4d5f', '#3a1e4d', '#2d4a6b', '#4a2d1e'],
      toast:  { show: false, message: '', type: 'success' },
      // 手动导入（绕过反爬直采通道）
      showImportRaw: false,
      importRawText: '',
      importLoading: false,
      importMsg: '',
      importMsgType: '',
      bookmarkCopied: false,
      // 真实Chrome(CDP) 采集模式
      useCdp: true,          // 默认开启：连本机已登录Chrome拿全量数据
      showCdpHelp: false,
      cdpConnected: false,
      cdpStatusText: '检测中...',
    }
  },
  async mounted() {
    // 接收从品类分析页传过来的关键词
    const kw = this.$route.query.keyword
    if (kw) {
      this.keyword = kw
      await this.search()
    }
    // 可选增强：?tab=auto 直接切到自动选品
    if (this.$route.query.tab === 'auto') this.tab = 'auto'
    // 探测本机 Chrome 调试端口状态（CDP 采集）
    this.checkCdp()
  },
  watch:  {
    // 监听路由变化：用户从其他页面切回 Sourcing 时重新触发搜索
    '$route.query.keyword'(newKw, oldKw) {
      if (newKw && newKw !== this.keyword) {
        this.keyword = newKw
        this.search()
      }
    }
  },
  computed:  {
    cdpStatusClass() {
      return this.cdpConnected ? 'cdp-on' : 'cdp-off'
    }
  },
  activated() {
    // keep-alive 激活时也触发
    const kw = this.$route.query.keyword
    if (kw && kw !== this.keyword) {
      this.keyword = kw
      this.search()
    }
  },
  methods:  {
    async importRaw() {
      const text = (this.importRawText || '').trim()
      if (!text) {
        this.importMsg = '请先粘贴数据'
        this.importMsgType = 'error'
        return
      }
      this.importLoading = true
      this.importMsg = ''
      try {
        const res = await axios.post('/api/sourcing/import-raw', { raw: text })
        const d = res.data
        const skus = d.skus || []
        const imgs = d.images || []
        if (!d.success && skus.length === 0 && imgs.length === 0) {
          this.importMsg = '解析失败：' + (d.error || '无有效数据')
          this.importMsgType = 'error'
          return
        }
        const selSet = new Set()
        skus.forEach(s => { if (s.valid !== false) selSet.add(s.sku_id) })
        if (selSet.size === 0) skus.forEach(s => selSet.add(s.sku_id))
        const item = {
          title: d.title || '手动导入商品',
          url: '',
          image: imgs[0] || '',
          images: imgs,
          selectedImageUrls: imgs.length ? new Set(imgs) : new Set(),
          _showImgGrid: false,
          price_cny: 0,
          weight_g: 0,
          shipping_cny: 0,
          skus: skus,
          sku_count: d.sku_count || skus.length,
          variants: d.variants || {},
          detail_fetched: true,
          selected_sku_ids: selSet,
          supplier: '手动导入',
          source: '手动导入',
          moq: '',
          sales: 0,
          rating: 0,
          category: '',
        }
        this.results.unshift(item)
        this.importMsg = '导入成功！SKU ' + skus.length + ' 个，图片 ' + imgs.length + ' 张'
        this.importMsgType = 'success'
        this.importRawText = ''
        this.showImportRaw = false
        this.showToast('导入成功：' + skus.length + ' 个SKU / ' + imgs.length + ' 张图，请在卡片上手填进价克重', 'success')
      } catch (e) {
        this.importMsg = '导入出错：' + ((e.response && e.response.data && e.response.data.error) || e.message)
        this.importMsgType = 'error'
      } finally {
        this.importLoading = false
      }
    },
    async checkCdp() {
      // 探测本机 Chrome 远程调试端口
      try {
        const res = await axios.get('/api/sourcing/cdp-status')
        this.cdpConnected = !!res.data.connected
        this.cdpStatusText = res.data.connected
          ? ('已连接 ' + (res.data.browser || 'Chrome') + ' · 可采集全量数据')
          : '未连接 Chrome · 点「如何开启」'
      } catch (e) {
        this.cdpConnected = false
        this.cdpStatusText = '状态检测失败'
      }
    },
    onCdpToggle() {
      if (this.useCdp) this.checkCdp()
    },
    // ---- 图片勾选方法 ----
    isImageSelected(item, url) {
      return item.selectedImageUrls ? item.selectedImageUrls.has(url) : false
    },
    toggleImageSelect(item, url) {
      if (!item.selectedImageUrls) item.selectedImageUrls = new Set()
      if (item.selectedImageUrls.has(url)) {
        item.selectedImageUrls.delete(url)
      } else {
        item.selectedImageUrls.add(url)
      }
      // 强制更新（Set 变化 Vue 检测不到）
      this.$set(item, 'selectedImageUrls', new Set(item.selectedImageUrls))
    },
    selectedImageCount(item) {
      return item.selectedImageUrls ? item.selectedImageUrls.size : 0
    },
    allImagesSelected(item) {
      return item.images && item.selectedImageUrls && item.selectedImageUrls.size === item.images.length
    },
    toggleAllImages(item) {
      if (!item.selectedImageUrls) item.selectedImageUrls = new Set()
      if (this.allImagesSelected(item)) {
        item.selectedImageUrls = new Set()  // 取消全选
      } else {
        item.selectedImageUrls = new Set(item.images)  // 全选
      }
      this.$set(item, 'selectedImageUrls', item.selectedImageUrls)
    },
    getSelectedImages(item) {
      if (!item.selectedImageUrls || !item.images) return item.image ? [item.image] : []
      const sel = item.images.filter(u => item.selectedImageUrls.has(u))
      return sel.length > 0 ? sel : (item.image ? [item.image] : [])
    },
    copyBookmarklet() {
      // 浏览器一键提取脚本：在 1688 详情页（已通过验证）从真实渲染后的 HTML 提取 skuModel + mainImage
      const bm = 'javascript:(function(){try{function eb(s){var d=0;var h=document.documentElement.outerHTML;for(var i=s;i<h.length;i++){var c=h[i];if(c===\'{\')d++;else if(c===\'}\'){d--;if(d===0)return h.slice(s,i+1);}}return null;}function ea(s){var d=0;var h=document.documentElement.outerHTML;for(var i=s;i<h.length;i++){var c=h[i];if(c===\'[\')d++;else if(c===\']\'){d--;if(d===0)return h.slice(s,i+1);}}return null;}var html=document.documentElement.outerHTML;var sm=null;var m=html.match(/skuModel\\s*[:=]\\s*\\{/);if(m){sm=JSON.parse(eb(m.index+m[0].length-1));}var imgs=[];var mi=html.match(/mainImage\\s*[:=]\\s*\\[/);if(mi){try{imgs=JSON.parse(ea(mi.index+mi[0].length-1));}catch(e){}}var title=(document.title||\'\').replace(/\\s*-\\s*阿里巴巴.*/,\'\');var data={title:title,skuModel:sm,mainImage:imgs};copy(JSON.stringify(data));alert(\'已复制1688完整数据，去 ozon-master 粘贴即可\');}catch(e){alert(\'提取失败：\'+e.message);}})();'
      this._copyText(bm)
      this.bookmarkCopied = true
      setTimeout(() => { this.bookmarkCopied = false }, 3000)
    },
    _copyText(text) {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).catch(() => this._fallbackCopy(text))
      } else {
        this._fallbackCopy(text)
      }
    },
    _fallbackCopy(text) {
      const ta = document.createElement('textarea')
      ta.value = text
      ta.style.position = 'fixed'
      ta.style.opacity = '0'
      document.body.appendChild(ta)
      ta.select()
      try { document.execCommand('copy') } catch (e) {}
      document.body.removeChild(ta)
    },
    async search() {
      if (!this.keyword.trim()) return
      this.loading = true
      this.searched = true
      this.profitMap = {}
      try {
        const res = await axios.post('/api/sourcing/search', { keyword: this.keyword, page: 1 })
        this.results = res.data.items || []
        this.sourceType = res.data.source || 'mock'
        if (this.results.length === 0) {
          this.showToast('未找到相关商品，换个关键词试试', 'warning')
        } else {
          // 自动计算每个商品的利润
          this.results.forEach((item, i) => {
            this.calcProfitForItem(item, i)
          })
        }
      } catch (e) {
        this.showToast('搜索失败，请确认后端服务已启动', 'error')
      }
      this.loading = false
    },
    quickSearch(tag) {
      this.keyword = tag
      this.search()
    },
    async calcProfitForItem(item, idx, silent = false) {
      // 收集要计算的对象：多 SKU 用选中 SKU 的(进价+克重)，单 SKU 用主商品
      const items = []
      const isMulti = item.skus && item.skus.length && item.selected_sku_ids && item.selected_sku_ids.size > 1
      if (isMulti) {
        this.getSelectedSkus(item).forEach(s => {
          items.push({ price_cny: s.price_cny || 0, weight_g: s.weight_g || 0 })
        })
      } else {
        items.push({ price_cny: item.price_cny || 0, weight_g: item.weight_g || 0 })
      }
      // 没有任何进价可算 → 提示用户先填（即时算静默不弹警告）
      if (items.every(i => !(i.price_cny > 0))) {
        if (!silent) this.showToast('请先在 SKU 表或商品处填写进货价再计算', 'warning')
        return
      }
      this.profitLoading[idx] = true
      try {
        const res = await axios.post('/api/sourcing/calc-sku-profits', { items })
        if (res.data.success) {
          if (isMulti) {
            // 按 sku_id 映射回每个 SKU 的利润（利润引擎 v2 真实结果）
            const map = {}
            const selected = this.getSelectedSkus(item)
            selected.forEach((s, i) => { map[s.sku_id] = res.data.results[i] })
            this.skuProfitMap[idx] = map
            this.profitMap[idx] = this._wrapV2(res.data.results[0], item)  // 占位，多SKU卡片不读它
          } else {
            this.profitMap[idx] = this._wrapV2(res.data.results[0], item)
          }
        }
      } catch (e) {
        console.error('利润计算失败', e)
        this.showToast('利润计算失败', 'error')
      }
      this.profitLoading[idx] = false
    },
    // 手填即时反馈：进价/克重任一处变化 → 防抖 450ms → 调 v2 批量算
    // 注意：只读取用户手填值，绝不自动改用户填的进价/克重
    onSkuInput(item) {
      const idx = this.results.indexOf(item)
      if (idx < 0) return
      // 多 SKU 且未勾选任何 → 暂不计算（避免空算/误提示），勾选后自动触发
      const isMulti = item.skus && item.skus.length && item.selected_sku_ids
      if (isMulti && item.selected_sku_ids.size === 0) return
      this._calcTimers = this._calcTimers || {}
      if (this._calcTimers[idx]) clearTimeout(this._calcTimers[idx])
      this._calcTimers[idx] = setTimeout(() => {
        this.calcProfitForItem(item, idx, true)
      }, 450)
    },
    // 把 v2 原生结果包装成前端利润卡片/公式明细期望的结构（兼容模板）
    _wrapV2(v2, item) {
      if (!v2) return null
      return {
        pricing: {
          selling_price_rub: v2.selling_price_rub,
          actual_margin_pct: v2.actual_margin_pct,
          selling_price_cny: v2.selling_price_cny,
        },
        cost_breakdown: {
          cost_cny: v2.purchase_price_cny,
          cost_rub: v2.cost_price_cny,
          commission_rate: v2.params ? v2.params.commission_pct : 0,
          commission_rub: v2.commission_cny,
          total_cost_rub: v2.cost_price_cny,
        },
        package: { weight_kg: (v2.weight_g || 0) / 1000, weight_g: v2.weight_g },
        logistics: { total_rub: 0 },
        input: { price_cny: v2.purchase_price_cny, keyword: item.title },
        _v2: v2,  // 公式明细用原生 v2 字段
      }
    },
    async recalcOnShipping(item, idx) {
      // 运费在 v2 利润引擎里不单独参与，但重量/进价变化都重算
      await this.calcProfitForItem(item, idx)
    },
    async realSearch() {
      if (!this.keyword.trim()) return
      this.realSearching = true
      try {
        const res = await axios.post('/api/sourcing/search-real', { keyword: this.keyword, page: 1 })
        this.realTaskId = res.data.task_id
        this.showToast('真实采集已启动，稍后刷新查看结果', 'info')
        // 自动轮询
        setTimeout(() => this.pollRealTask(), 5000)
      } catch (e) {
        this.showToast('真实采集启动失败', 'error')
      }
      this.realSearching = false
    },
    async pollRealTask() {
      if (!this.realTaskId) return
      try {
        const res = await axios.get(`/api/sourcing/task/${this.realTaskId}`)
        if (res.data.status === 'completed') {
          this.results = res.data.items || []
          this.sourceType = 'real'
          this.searched = true
          this.realTaskId = ''
          this.showToast(`真实采集完成！获取 ${this.results.length} 个商品`, 'success')
        } else if (res.data.status === 'failed') {
          this.realTaskId = ''
          this.showToast('真实采集失败: ' + (res.data.error || '未知'), 'error')
        } else {
          // 继续轮询
          setTimeout(() => this.pollRealTask(), 3000)
        }
      } catch (e) {
        this.realTaskId = ''
        this.showToast('查询采集状态失败', 'error')
      }
    },
    async collectItem(item) {
      const modeText = this.useCdp ? '真实Chrome(CDP)' : '服务端'
      this.showToast(`正在用${modeText}采集1688详情...`, 'info')
      try {
        const res = await axios.post('/api/sourcing/detail', { url: item.url, use_cdp: this.useCdp })
        if (res.data.success) {
          // 把抓到的运费/重量/尺寸保存到item，后续算利润用
          item.shipping_cny = res.data.shipping_cny || 0
          item.weight_g = res.data.weight_g || 0
          item.package_size = res.data.package_size || ''
          item.specs = res.data.specs || {}
          // 多 SKU 采集结果
          item.skus = res.data.skus || []
          item.variants = res.data.variants || {}
          item.sku_count = res.data.sku_count || 0
          item.detail_fetched = true
          // 图片：存多图数组，并把第一张作为主图（用户要"看图片"）
          if (res.data.images && res.data.images.length) {
            item.images = res.data.images
            item.image = res.data.images[0]
            // 图片勾选：默认全选
            item.selectedImageUrls = new Set(res.data.images)
            item._showImgGrid = false  // >8张时默认折叠
          }
          // 初始化 SKU 选中状态：默认全选有效SKU（价>0且库存>0）
          if (item.skus && item.skus.length) {
            const validIds = new Set()
            item.skus.forEach(s => { if (s.valid !== false) validIds.add(s.sku_id) })
            // 如果没有有效的，则全选（让用户自己筛）
            item.selected_sku_ids = validIds.size > 0 ? validIds : new Set(item.skus.map(s => s.sku_id))
          }

          // 重新算利润（用真实运费）
          const idx = this.results.indexOf(item)
          if (idx >= 0) {
            await this.calcProfitForItem(item, idx)
          }

          if (res.data.shipping_cny > 0) {
            this.showToast(`采集成功！运费¥${res.data.shipping_cny}，利润已重算`, 'success')
          } else {
            this.showToast(`采集成功！包邮，利润已重算`, 'success')
          }
        } else {
          this.showToast('采集失败: ' + (res.data.error || '未知错误'), 'error')
        }
      } catch (e) {
        this.showToast('采集失败', 'error')
      }
    },
    async quickSave(item) {
      const idx = this.results.indexOf(item)
      const isMulti = item.skus && item.skus.length && item.selected_sku_ids && item.selected_sku_ids.size > 1

      // 先确保利润已计算（有进价才算）
      if (!this.profitMap[idx] && !this.skuProfitMap[idx]) {
        if (isMulti || item.price_cny > 0) {
          this.showToast('正在计算利润...', 'info')
          await this.calcProfitForItem(item, idx)
        }
      }

      const saveData = {
        title_cn: item.title,
        source_url: item.url || '',
        price_cny: item.price_cny || 0,
        images: this.getSelectedImages(item),
        category: this.keyword,
        // 入库只代表已采集，AI 补全必须由商品库/工作台显式推进。
        status: 'draft',
      }

      // 多 SKU：只入库用户勾选的，每个带独立进价/克重/定价（由克重+进价反推）
      if (isMulti) {
        const selected = this.getSelectedSkus(item)
        if (!selected.length) {
          this.showToast('请先勾选要入库的 SKU', 'warning')
          return
        }
        let effectivePrice = item.price_cny || 0
        let mainRub = 0
        let mainMargin = 0
        const mapped = selected.map(sku => {
          const p = this.skuProfitOf(item, sku) || {}
          const price = sku.price_cny || 0
          if (price > 0 && (!effectivePrice || price < effectivePrice)) effectivePrice = price
          const rub = p.selling_price_rub || 0
          const margin = p.actual_margin_pct || 0
          if (rub > 0) {
            if (!mainRub || rub < mainRub) mainRub = rub
            if (margin > 0) mainMargin = mainMargin ? Math.min(mainMargin, margin) : margin
          }
          return {
            sku_id: sku.sku_id,
            name: sku.name,
            attrs: sku.attrs || {},
            price_cny: price,
            weight_g: sku.weight_g || 0,
            stock: sku.stock || 0,
            selling_price_rub: rub,
            margin_pct: margin,
          }
        })
        saveData.price_cny = effectivePrice
        saveData.price_rub = mainRub
        saveData.profit_margin = mainMargin
        saveData.skus = mapped
        saveData.variants = item.variants || {}
      } else {
        // 单 SKU / 无 SKU：用主商品利润
        const profit = this.profitMap[idx]
        if (profit && profit._v2) {
          saveData.price_rub = profit._v2.selling_price_rub
          saveData.profit_margin = profit._v2.actual_margin_pct
          saveData.weight_g = profit._v2.weight_g
        }
        if (item.weight_g > 0) saveData.weight_g = item.weight_g
        if (item.shipping_cny !== undefined && item.shipping_cny > 0) {
          saveData.shipping_cny = item.shipping_cny
        }
      }

      try {
        const res = await axios.post('/api/products', saveData)
        const newId = res.data?.id
        const marginStr = saveData.profit_margin ? ` (利润率${saveData.profit_margin}%)` : ''
        const priceStr = saveData.price_rub ? ` → Ozon售价${saveData.price_rub}₽` : ''
        const shipStr = saveData.shipping_cny ? ` [含1688运费¥${saveData.shipping_cny}]` : ''
        this.showToast(`已入库！进价¥${saveData.price_cny}${priceStr}${shipStr}${marginStr}`, 'success')
        setTimeout(() => {
          const targetId = newId || 'latest'
          this.$router.push({ path: '/products', query: { highlight: targetId } })
        }, 1200)
      } catch (e) {
        this.showToast('入库失败: ' + (e.response?.data?.detail || e.message), 'error')
      }
    },
    showToast(message, type = 'success') {
      toast[type === 'success' ? 'success' : type === 'error' ? 'error' : type === 'warning' ? 'warning' : 'info'](message)
    },
    // ---- SKU 选择交互 ----
    isSkuSelected(item, sku) {
      return !!(item.selected_sku_ids && item.selected_sku_ids.has(sku.sku_id))
    },
    toggleSkuSelection(item, sku) {
      if (sku.valid === false) return  // 缺货 SKU 不可勾选
      if (!item.selected_sku_ids) item.selected_sku_ids = new Set()
      if (item.selected_sku_ids.has(sku.sku_id)) {
        item.selected_sku_ids.delete(sku.sku_id)
      } else {
        item.selected_sku_ids.add(sku.sku_id)
      }
      // 强制刷新（Set 不是响应式的，用 key trick 触发）
      this.$set(item, 'selected_sku_ids', new Set(item.selected_sku_ids))
      this.onSkuInput(item)  // 勾选变化后自动重算（若已填进价）
    },
    isAllSkusSelected(item) {
      if (!item.skus || !item.selected_sku_ids) return false
      return item.selected_sku_ids.size >= item.skus.length
    },
    toggleAllSkus(item) {
      if (!item.selected_sku_ids) item.selected_sku_ids = new Set()
      // 只选有货的（缺货不可选），避免误选无库存 SKU
      const validIds = item.skus.filter(s => s.valid !== false).map(s => s.sku_id)
      const allSelected = validIds.length > 0 && validIds.every(id => item.selected_sku_ids.has(id))
      if (allSelected) {
        item.selected_sku_ids = new Set()
      } else {
        item.selected_sku_ids = new Set(validIds)
      }
      this.$set(item, 'selected_sku_ids', item.selected_sku_ids)
      this.onSkuInput(item)  // 勾选变化后自动重算（若已填进价）
    },
    selectValidSkus(item) {
      const validIds = new Set()
      if (item.skus) {
        item.skus.forEach(s => { if (s.valid !== false) validIds.add(s.sku_id) })
      }
      item.selected_sku_ids = validIds
      this.$set(item, 'selected_sku_ids', item.selected_sku_ids)
      this.onSkuInput(item)  // 勾选变化后自动重算（若已填进价）
    },
    selectedSkuCount(item) {
      return item.selected_sku_ids ? item.selected_sku_ids.size : 0
    },
    validSkuCount(item) {
      if (!item.skus) return 0
      return item.skus.filter(s => s.valid !== false).length
    },
    getSelectedSkus(item) {
      if (!item.skus || !item.selected_sku_ids) return []
      return item.skus.filter(s => item.selected_sku_ids.has(s.sku_id))
    },
    // ---- 多SKU独立利润计算 ----
    /** 多SKU售价区间文字，如 "33.4~56.7" */
    skuProfitRange(item) {
      const profits = this.getSkuProfits(item)
      if (!profits.length) return '—'
      const rubs = profits.map(p => p.rub).filter(Boolean)
      if (!rubs.length) return '—'
      const min = Math.min(...rubs)
      const max = Math.max(...rubs)
      return min === max ? `${min}` : `${min}~${max}`
    },
    skuMinMargin(item) {
      const profits = this.getSkuProfits(item)
      return profits.length ? Math.min(...profits.map(p => p.margin)) : 0
    },
    skuMaxMargin(item) {
      const profits = this.getSkuProfits(item)
      return profits.length ? Math.max(...profits.map(p => p.margin)) : 0
    },
    /** 选中 SKU 的平均毛利率（四舍五入） */
    skuAvgMargin(item) {
      const profits = this.getSkuProfits(item)
      if (!profits.length) return 0
      const margins = profits.map(p => p.margin).filter(Boolean)
      if (!margins.length) return 0
      return Math.round(margins.reduce((a, b) => a + b, 0) / margins.length)
    },
    /** 读取某 SKU 的真实 v2 利润结果（用于表格列展示） */
    skuProfitOf(item, sku) {
      const idx = this.results.indexOf(item)
      if (!this.skuProfitMap[idx]) return null
      return this.skuProfitMap[idx][sku.sku_id] || null
    },
    /** 为每个选中的SKU 返回真实 v2 利润（按各进价+克重独立反推） */
    getSkuProfits(item) {
      const idx = this.results.indexOf(item)
      if (!item.skus || !this.skuProfitMap[idx]) return []
      return this.getSelectedSkus(item).map(sku => {
        const p = this.skuProfitMap[idx][sku.sku_id] || {}
        return {
          skuId: sku.sku_id,
          name: sku.name,
          price_cny: sku.price_cny,
          weight: p.weight_g || 0,
          rub: p.selling_price_rub || 0,
          margin: p.actual_margin_pct || 0,
          cost: p.cost_price_cny || 0,
        }
      })
    },
    handleImgError(e) {
      e.target.style.display = 'none'
      e.target.nextElementSibling?.classList?.add('show-fallback')
    },
    formatSales(num) {
      if (num >= 10000) return (num / 10000).toFixed(1) + '万'
      if (num >= 1000) return (num / 1000).toFixed(1) + 'k'
      return num
    },
    toggleProfitDetail(idx) {
      this.profitDetailIdx = this.profitDetailIdx === idx ? -1: idx
    },
    categoryColor(title) {
      const colors = {
        '手机': '#1e3a5f', '耳': '#1e4d3a', '手': '#4a1e5f',
        '数据': '#5f3a1e', '发': '#1e4d5f', '袜': '#3a1e4d',
        '玩具': '#2d4a6b', '首饰': '#4a2d1e', '汽车': '#2d4a3a',
        '厨房': '#3d3a1e', '收纳': '#1e3d4a', '贴': '#4a3a2d',
        '墨': '#2a3a5f', '笔': '#3a2e4d',
      }
      for (const [k, v] of Object.entries(colors)) {
        if (title.includes(k)) return v
      }
      return '#1e2d3d'
    },
    getCategoryLabel(title) {
      // 根据标题返回对应品类文字，用作无图时的占位标签
      const map = {
        '手机': '手机', '数据线': '数据线', '耳机': '耳机', '蓝牙': '蓝牙',
        '手套': '手套', '袜子': '袜子', '耳环': '耳环', '首饰': '首饰',
        '发': '发饰', '太阳镜': '太阳镜', '贴纸': '贴纸', '解压': '解压玩具',
        '玩具': '玩具', '汽车': '汽车用品', '收纳': '收纳', '厨房': '厨房',
        '化妆': '化妆', '洁面': '洁面', '吸尘': '吸尘器',
        '灯': '灯具', '音箱': '音箱', '手表': '手表', '鞋': '鞋类',
      }
      for (const [k, v] of Object.entries(map)) {
        if (title.includes(k)) return v
      }
      return '商品'
    },
    getVerifyUrl(item) {
      // 优先使用后端生成的verify_url（已用清理后的关键词编码）
      if (item.verify_url) return item.verify_url
      if (item.url) return item.url
      // 兜底：前端用清理后的关键词重新编码
      const cleaned = this.cleanKeyword(item.cleaned_keyword || item.keyword || this.keyword)
      return 'https: //s.1688.com/selloffer/offer_search.htm?keywords=' + encodeURIComponent(cleaned)
    },
    cleanKeyword(keyword) {
      if (!keyword) return ''
      // 前端兜底清理（与后端 clean_keyword_for_1688 同步）
      const stop = ['跨境', '跨境热销', '跨境爆款', '跨境货源', '跨境电商', '俄罗斯', '俄语',
                    'ozon', 'wildberries', '源头工厂', '实力厂家', '工厂直销',
                    '一件代发', '代发', '无货源', '新款', '爆款', '热卖', '热销',
                    'ins风', 'ins', '网红同款', '同款', '高品质', '高颜值', '高性价比']
      let cleaned = keyword
      for (const word of [...stop].sort((a, b) => b.length - a.length)) {
        cleaned = cleaned.replace(new RegExp(word, 'g'), '')
      }
      return cleaned.replace(/\s+/g, ' ').trim() || keyword
    },
  }
}
</script>

<style scoped>
.sourcing-page { padding: 0; }

/* 手动/自动 分段 tab（复用 Products.vue .filter-btn 取值） */
.sourcing-tabs {
  display: flex;
  gap: 4px;
  margin-bottom: 20px;
}

.filter-btn {
  padding: 8px 16px;
  background: transparent;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  color: #374151;
  font-size: 13px;
  cursor: pointer;
  transition: all 0.2s;
}

.filter-btn:hover { border-color: #4fc3f7; color: #374151; }
.filter-btn.active {
  background: rgba(59, 130, 246, 0.15);
  border-color: #4fc3f7;
  color: #0284c7;
}

.search-bar { margin-bottom: 20px; }
.search-input-wrap {
  display: flex;
  gap: 12px;
}

.search-input {
  flex: 1;
  padding: 14px 18px;
  background: #ffffff;
  border: 1px solid #e5e7eb;
  border-radius: 12px;
  color: #1f2937;
  font-size: 15px;
  outline: none;
  transition: border-color 0.2s, box-shadow 0.2s;
}

.search-input:focus {
  border-color: #4fc3f7;
  box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.15);
}

.search-input::placeholder { color: #6b7280; }

.btn-primary {
  padding: 14px 28px;
  background: linear-gradient(135deg, #4fc3f7, #29b6f6);
  border: none;
  border-radius: 12px;
  color: #9ca3af;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  transition: opacity 0.2s, transform 0.1s;
  white-space: nowrap;
}

.btn-primary:hover { opacity: 0.9; }
.btn-primary:active { transform: scale(0.97); }
.btn-primary:disabled { opacity: 0.5; cursor:not-allowed; }

.btn-real {
  padding: 14px 20px;
  background: linear-gradient(135deg, #ef5350, #e53935);
  border: none;
  border-radius: 12px;
  color: white;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
  transition: opacity 0.2s, transform 0.1s;
}
.btn-real:hover { opacity: 0.9; }
.btn-real:active { transform: scale(0.97); }
.btn-real:disabled { opacity: 0.5; cursor:not-allowed; }

.real-task-hint {
  display: flex; align-items: center; gap: 8px;
  margin-top: 10px; padding: 8px 14px;
  background: rgba(255, 193, 7, 0.1);
  border: 1px solid rgba(255, 193, 7, 0.2);
  border-radius: 8px;
  font-size: 12px; color: #ffc107;
}

.btn-refresh {
  padding: 3px 10px;
  background: rgba(255, 193, 7, 0.15);
  border: none;
  border-radius: 5px;
  color: #ffc107;
  font-size: 11px;
  cursor: pointer;
}
.btn-refresh:hover { background: rgba(255, 193, 7, 0.3); }

/* 热门搜索 */
.hot-keywords {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 20px;
  flex-wrap: wrap;
}

.hot-label { color: #374151; font-size: 13px; }

.hot-tag {
  padding: 4px 12px;
  background: rgba(59, 130, 246, 0.1);
  border: 1px solid rgba(59, 130, 246, 0.2);
  border-radius: 20px;
  color: #0284c7;
  font-size: 12px;
  cursor: pointer;
  transition: all 0.2s;
}

.hot-tag:hover {
  background: rgba(59, 130, 246, 0.2);
  border-color: #4fc3f7;
}

/* 加载状态 */
/* 手动导入直采通道 */
.import-raw-block {
  margin: 12px 0;
  padding: 0;
}
/* CDP 真实Chrome采集模式控制条 */
.cdp-bar {
  margin: 10px 0 4px;
  padding: 10px 12px;
  background: #ffffff;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px 14px;
}
.cdp-switch {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  color: #1f2937;
  font-weight: 600;
  cursor: pointer;
}
.cdp-switch input[type="checkbox"] {
  width: 16px;
  height: 16px;
  accent-color: #3b82f6;
  cursor: pointer;
}
.cdp-status {
  font-size: 13px;
  padding: 3px 10px;
  border-radius: 12px;
  font-weight: 600;
}
.cdp-status.cdp-on { background: #ecfdf5; color: #10b981; }
.cdp-status.cdp-off { background: #fef2f2; color: #ef4444; }
.btn-cdp-help {
  background: #f4f6f8;
  border: 1px solid #e5e7eb;
  color: #3b82f6;
  padding: 5px 12px;
  border-radius: 6px;
  cursor: pointer;
  font-size: 13px;
  font-weight: 600;
}
.btn-cdp-help:hover { background: #eef2f7; }
.cdp-help {
  flex-basis: 100%;
  margin-top: 6px;
  padding: 12px 14px;
  background: #f8fafc;
  border: 1px dashed #cbd5e1;
  border-radius: 8px;
  font-size: 13px;
  color: #374151;
  line-height: 1.7;
}
.cdp-help p { margin: 0 0 6px; }
.cdp-cmd {
  display: block;
  background: #1f2937;
  color: #e5e7eb;
  padding: 8px 10px;
  border-radius: 6px;
  font-family: Consolas, Monaco, monospace;
  font-size: 12px;
  margin: 4px 0 8px;
  word-break: break-all;
}
.cdp-note { color: #6b7280; font-size: 12px; }
.cdp-note code { background: #eef2f7; padding: 1px 5px; border-radius: 4px; color: #1f2937; }
.btn-import-toggle {
  width: 100%;
  text-align: left;
  background: #f4f6f8;
  border: 1px dashed #cbd5e1;
  color: #3b82f6;
  padding: 10px 14px;
  border-radius: 8px;
  cursor: pointer;
  font-size: 14px;
  font-weight: 600;
}
.btn-import-toggle:hover { background: #eef2f7; }
.import-raw-panel {
  margin-top: 8px;
  padding: 14px;
  background: #ffffff;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
}
.import-tip {
  margin: 0 0 10px;
  font-size: 13px;
  color: #6b7280;
  line-height: 1.6;
}
.import-row {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 10px;
}
.btn-copy-bookmark {
  background: #1f2937;
  color: #fff;
  border: none;
  padding: 8px 14px;
  border-radius: 6px;
  cursor: pointer;
  font-size: 13px;
}
.btn-copy-bookmark:hover { background: #374151; }
.import-copied { color: #10b981; font-size: 13px; }
.import-textarea {
  width: 100%;
  min-height: 120px;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  padding: 10px;
  font-size: 12px;
  font-family: monospace;
  resize: vertical;
  box-sizing: border-box;
  color: #1f2937;
}
.import-textarea:focus { outline: none; border-color: #3b82f6; }
.import-msg { font-size: 13px; }
.import-msg.success { color: #10b981; }
.import-msg.error { color: #ef4444; }

.loading-state {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
  padding: 80px 0;
  color: #374151;
}

.spinner {
  width: 28px;
  height: 28px;
  border: 3px solid #e5e7eb;
  border-top-color: #4fc3f7;
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}

@keyframes spin { to { transform: rotate(360deg); } }

/* 结果区域 */
.results-section { animation: fadeIn 0.3s ease; }

@keyframes fadeIn { from { opacity: 0; transform: translateY(10px); } to { opacity: 1; transform: translateY(0); } }

.results-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
  padding: 0 4px;
}

.results-count { color: #374151; font-size: 14px; }
.results-count b { color: #0284c7; }

.results-source {
  padding: 4px 10px;
  border-radius: 6px;
  font-size: 12px;
  font-weight: 600;
}

.results-source.real { background: rgba(76, 175, 80, 0.15); color: #4caf50; }
.results-source.mock { background: rgba(255, 193, 7, 0.15); color: #ffc107; }

.results-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
  gap: 16px;
}

.result-card {
  background: #ffffff;
  border: 1px solid #e5e7eb;
  border-radius: 14px;
  overflow: hidden;
  transition: border-color 0.2s, transform 0.2s;
}

.result-card:hover {
  border-color: #4fc3f7;
  transform: translateY(-2px);
}

.card-image {
  height: 180px;
  position: relative;
  overflow: hidden;
  background: #f4f6f8;
}

.card-image img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  transition: transform 0.3s;
}

.result-card:hover .card-image img { transform: scale(1.05); }

.image-fallback {
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  position: relative;
}

.image-placeholder { font-size: 15px; font-weight: 600; opacity: 0.55; }
.image-hint {
  position: absolute; bottom: 6px; left: 0; right: 0;
  text-align: center; font-size: 10px; color: #374151; opacity: 0.6;
}

.card-verify-link {
  display: block; padding: 6px 0; margin-bottom: 8px;
  font-size: 11px; color: #0284c7; text-decoration: none;
  text-align: center; border-radius: 4px;
  background: rgba(59, 130, 246, 0.06); border: 1px dashed rgba(59, 130, 246, 0.2);
}
.card-verify-link:hover { background: rgba(59, 130, 246, 0.12); color: #0284c7; }

.card-badge {
  position: absolute;
  top: 8px;
  left: 8px;
  padding: 3px 8px;
  background: rgba(239, 83, 80, 0.9);
  border-radius: 6px;
  color: white;
  font-size: 11px;
  font-weight: 600;
}

/* 图片选择网格：可勾选，浅色主题 */
.img-select-panel {
  margin-top: 8px;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  background: #f9fafb;
  overflow: hidden;
}
.img-select-header {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 7px 10px;
  background: #f3f4f6;
  border-bottom: 1px solid #e5e7eb;
  flex-wrap: wrap;
}
.img-select-title {
  font-size: 12px;
  font-weight: 600;
  color: #374151;
}
.img-select-count {
  font-size: 11px;
  color: #6b7280;
}
.img-select-count b {
  color: #3b82f6;
  font-weight: 700;
}
.btn-xs {
  margin-left: auto;
  padding: 2px 10px;
  font-size: 11px;
  border: 1px solid #d1d5db;
  border-radius: 4px;
  background: #ffffff;
  color: #374151;
  cursor: pointer;
  transition: all 0.15s;
}
.btn-xs:hover {
  border-color: #3b82f6;
  color: #3b82f6;
  background: #eff6ff;
}

.img-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(72px, 1fr));
  gap: 6px;
  padding: 8px;
  max-height: 220px;
  overflow-y: auto;
}
.img-grid.collapsed {
  max-height: 150px;
}
.img-check-item {
  position: relative;
  cursor: pointer;
  border-radius: 6px;
  border: 2px solid #e5e7eb;
  transition: all 0.15s;
  overflow: hidden;
}
.img-check-item:hover {
  border-color: #93c5fd;
}
.img-check-item.checked {
  border-color: #3b82f6;
  box-shadow: 0 0 0 2px rgba(59, 130, 246, 0.2);
}
.img-cbx {
  position: absolute;
  top: 3px;
  left: 3px;
  z-index: 2;
  width: 15px;
  height: 15px;
  cursor: pointer;
  accent-color: #3b82f6;
}
.img-thumb-wrap {
  position: relative;
  width: 100%;
  aspect-ratio: 1;
  overflow: hidden;
  background: #ffffff;
}
.img-thumb-wrap img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
.img-index {
  position: absolute;
  bottom: 2px;
  right: 3px;
  font-size: 9px;
  color: #fff;
  background: rgba(0, 0, 0, 0.45);
  padding: 0 4px;
  border-radius: 3px;
  line-height: 14px;
}
.btn-expand-imgs {
  display: block;
  width: 100%;
  padding: 6px;
  font-size: 11px;
  text-align: center;
  color: #3b82f6;
  background: none;
  border: none;
  border-top: 1px solid #e5e7eb;
  cursor: pointer;
  transition: background 0.15s;
}
.btn-expand-imgs:hover {
  background: #f3f4f6;
}

.card-body { padding: 14px; }

.card-title {
  font-size: 14px;
  color: #1f2937;
  line-height: 1.5;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  margin-bottom: 8px;
  min-height: 42px;
}

.card-rating { margin-bottom: 6px; }
.card-rating .stars { color: #ffc107; font-size: 13px; }

.card-meta {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 6px;
}

.card-price {
  font-size: 20px;
  font-weight: 700;
  color: #0284c7;
}

.card-supplier {
  font-size: 12px;
  color: #374151;
}

.card-moq {
  font-size: 12px;
  color: #374151;
  margin-bottom: 8px;
}

.card-shipping {
  display: flex; align-items: center; gap: 6px;
  font-size: 12px; color: #374151;
  margin-bottom: 8px; padding: 6px 10px;
  background: rgba(255, 193, 7, 0.06);
  border: 1px dashed rgba(255, 193, 7, 0.2);
  border-radius: 6px;
}
.ship-label { color: #ffc107; }
.ship-input {
  width: 60px; padding: 3px 6px;
  background: #ffffff; border: 1px solid #e5e7eb;
  color: #1f2937; border-radius: 4px;
  font-size: 12px; text-align: center; outline: none;
}
.ship-input:focus { border-color: #4fc3f7; }
.ship-hint { color: #374151; font-size: 11px; }

/* 单 SKU 进价/克重手填 */
.card-weight {
  display: flex;
  gap: 8px;
  margin-bottom: 8px;
  padding: 8px 10px;
  background: rgba(59, 130, 246, 0.05);
  border: 1px dashed rgba(59, 130, 246, 0.2);
  border-radius: 6px;
}
.cw-item {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.cw-item label {
  font-size: 11px;
  color: #3b82f6;
  font-weight: 600;
}
.cw-input {
  width: 100%;
  padding: 4px 6px;
  background: #ffffff;
  border: 1px solid #e5e7eb;
  color: #1f2937;
  border-radius: 4px;
  font-size: 12px;
  text-align: center;
  outline: none;
}
.cw-input:focus { border-color: #3b82f6; box-shadow: 0 0 0 2px rgba(59,130,246,0.12); }
.cw-input::placeholder { color: #9ca3af; }

/* 利润预估卡片 */
.card-profit {
  background: rgba(76, 175, 80, 0.06);
  border: 1px solid rgba(76, 175, 80, 0.15);
  border-radius: 8px;
  padding: 8px 10px;
  margin-bottom: 8px;
}
.card-profit-loading {
  background: rgba(255, 193, 7, 0.06);
  border-color: rgba(255, 193, 7, 0.15);
  color: #ffc107;
  font-size: 12px;
  text-align: center;
}
.profit-line {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 12px;
  padding: 2px 0;
}
.profit-summary {
  cursor: pointer;
  padding: 4px 0;
  border-bottom: 1px dashed rgba(59, 130, 246, 0.2);
  margin-bottom: 0;
}
.profit-summary:hover { background: rgba(59, 130, 246, 0.04); border-radius: 4px; }
.profit-label { color: #374151; }
.profit-val-rub { color: #0284c7; font-weight: 700; font-size: 13px; }
.profit-val-margin { color: #ff9800; font-weight: 700; margin-left: 8px; }
.profit-val-margin.good { color: #4caf50; }
.profit-val-logistics { color: #374151; }
.profit-expand { color: #6b7280; font-size: 11px; margin-left: auto; padding-left: 8px; }

/* 公式明细 */
.profit-formula {
  margin-top: 8px;
  padding-top: 6px;
  border-top: 1px solid rgba(59, 130, 246, 0.1);
}
.formula-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 3px 4px;
  font-size: 11px;
  color: #374151;
}
.formula-row-total {
  border-bottom: 1px dashed rgba(0, 0, 0, 0.05);
  padding-bottom: 4px;
  margin-bottom: 2px;
}
.formula-row-result {
  background: rgba(59, 130, 246, 0.08);
  border-radius: 4px;
  padding: 5px 6px;
  margin: 4px 0;
}
.formula-step { color: #374151; }
.formula-val { color: #374151; text-align: right; }
.formula-bold { color: #1f2937; font-weight: 700; }
.formula-val.result { color: #0284c7; font-weight: 700; font-size: 13px; }

.card-actions {
  display: flex;
  gap: 8px;
}

/* 多 SKU 选择表格 */
.card-skus {
  margin: 12px 0 4px;
  padding: 12px 14px;
  background: #f8fafc;
  border: 1px solid #e5e7eb;
  border-radius: 10px;
}
.sku-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 10px;
  flex-wrap: wrap;
  gap: 6px;
}
.sku-toolbar-left {
  display: flex;
  align-items: center;
  gap: 8px;
}
.sku-toolbar-right {
  display: flex;
  gap: 6px;
}
.sku-preview-title {
  font-size: 13px;
  font-weight: 700;
  color: #1f2937;
}
.sku-selected-count {
  font-size: 11.5px;
  color: #3b82f6;
  font-weight: 600;
  background: #eff6ff;
  padding: 2px 8px;
  border-radius: 10px;
}
.btn-sku-tool {
  padding: 3px 10px;
  font-size: 11.5px;
  border-radius: 6px;
  cursor: pointer;
  background: #fff;
  border: 1px solid #d1d5db;
  color: #374151;
  transition: all 0.15s;
}
.btn-sku-tool:hover { background: #f3f4f6; border-color: #3b82f6; color: #3b82f6; }
.sku-select-table {
  display: flex;
  flex-direction: column;
  gap: 1px;
  max-height: 280px;
  overflow-y: auto;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  background: #fff;
}
.sku-row {
  display: flex;
  align-items: center;
  font-size: 12px;
  padding: 6px 10px;
  gap: 4px;
  transition: background 0.1s;
}
.sku-row:hover { background: #f8fafc; }
.sku-header {
  background: #f1f5f9;
  font-weight: 700;
  color: #374151;
  position: sticky;
  top: 0;
  z-index: 1;
  font-size: 11.5px;
}
.sku-row-selected { background: #eff6ff !important; }
.sku-row-disabled { opacity: 0.45; }
.sku-row-disabled .col-name,
.sku-row-disabled .col-stock { color: #9ca3af; }
.sku-row-disabled input[type="checkbox"] { cursor: not-allowed; }
.sku-summary { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; background: #f1f5f9; border-radius: 8px; padding: 8px 12px; margin-bottom: 10px; font-size: 12px; color: #374151; }
.sku-summary .sum-item b { color: #1f2937; font-weight: 600; font-variant-numeric: tabular-nums; }
.sku-summary .sum-item b.good { color: #059669; }
.sku-summary .sum-item b:not(.good) { color: #dc2626; }
.sku-summary .sum-sep { color: #9ca3af; }
.col-check { width: 28px; flex-shrink: 0; text-align: center; }
.col-check input[type="checkbox"] {
  width: 15px; height: 15px; cursor: pointer; accent-color: #3b82f6;
}
.col-name { flex: 1; text-align: left; color: #1f2937; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.col-price { width: 85px; text-align: right; color: #3b82f6; font-weight: 600; font-variant-numeric: tabular-nums; flex-shrink: 0; }
.col-stock { width: 55px; text-align: right; color: #6b7280; font-variant-numeric: tabular-nums; flex-shrink: 0; }
.col-status { width: 48px; flex-shrink: 0; text-align: center; }
.col-weight { width: 78px; flex-shrink: 0; text-align: center; }
.col-rub { width: 92px; flex-shrink: 0; text-align: right; color: #0369a1; font-weight: 600; font-variant-numeric: tabular-nums; }
.col-margin { width: 62px; flex-shrink: 0; text-align: right; color: #ff9800; font-weight: 600; font-variant-numeric: tabular-nums; }
.col-margin.good { color: #059669; }
.sku-name { font-size: 12px; }
.sku-price { font-size: 12px; }
.sku-stock { font-size: 11.5px; }
.sku-input {
  width: 100%;
  min-width: 0;
  padding: 3px 4px;
  background: #ffffff;
  border: 1px solid #e5e7eb;
  color: #1f2937;
  border-radius: 4px;
  font-size: 12px;
  text-align: center;
  outline: none;
}
.sku-input:focus { border-color: #3b82f6; box-shadow: 0 0 0 2px rgba(59,130,246,0.12); }
.sku-input::placeholder { color: #9ca3af; font-size: 11px; }
.sku-badge {
  display: inline-block;
  padding: 1px 8px;
  border-radius: 8px;
  font-size: 10.5px;
  font-weight: 600;
  line-height: 1.6;
}
.badge-valid { background: #ecfdf5; color: #059669; }
.badge-invalid { background: #fef2f2; color: #dc2626; }
.sku-hint {
  margin-top: 8px;
  font-size: 11.5px;
  color: #ef4444;
  text-align: center;
}
.sku-hint-tip {
  color: #059669;
  text-align: left;
  margin-top: 6px;
}

/* 多SKU利润明细 */
.profit-multi-sku { border-bottom-color: rgba(59, 130, 246, 0.2); }
.sku-profit-breakdown {
  margin-bottom: 10px;
  padding: 10px 12px;
  background: #f0f9ff;
  border: 1px solid #bae6fd;
  border-radius: 8px;
}
.sku-bd-title {
  font-size: 11.5px;
  font-weight: 700;
  color: #0369a1;
  margin-bottom: 6px;
}
.sku-bd-row {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 3px 0;
  font-size: 11.5px;
}
.sku-bd-name {
  flex: 1;
  color: #1f2937;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.sku-bd-price { color: #6b7280; min-width: 62px; text-align: right; }
.sku-bd-rub { color: #0369a1; font-weight: 600; min-width: 60px; text-align: right; }
.sku-bd-margin { color: #ff9800; font-weight: 600; min-width: 52px; text-align: right; }
.sku-bd-margin.good { color: #059669; }

.btn-sm {
  flex: 1;
  padding: 8px 12px;
  border-radius: 8px;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  border: none;
  transition: all 0.2s;
}

.btn-outline {
  background: transparent;
  border: 1px solid #2d4a6b;
  color: #374151;
}

.btn-outline:hover {
  border-color: #4fc3f7;
  color: #0284c7;
}

.btn-primary-sm {
  background: linear-gradient(135deg, #4fc3f7, #29b6f6);
  color: #9ca3af;
}

.btn-primary-sm:hover { opacity: 0.9; }

/* 空状态 */
.empty-state {
  text-align: center;
  padding: 80px 0;
  color: #374151;
}

.empty-text { font-size: 15px; margin-bottom: 16px; }

.empty-suggestion {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  flex-wrap: wrap;
}

.suggestion-tag {
  padding: 4px 12px;
  background: rgba(59, 130, 246, 0.1);
  border: 1px solid rgba(59, 130, 246, 0.2);
  border-radius: 20px;
  color: #0284c7;
  font-size: 12px;
  cursor: pointer;
  transition: all 0.2s;
}

.suggestion-tag:hover {
  background: rgba(59, 130, 246, 0.2);
  border-color: #4fc3f7;
}

/* Toast */
.toast {
  position: fixed;
  bottom: 30px;
  left: 50%;
  transform: translateX(-50%);
  padding: 12px 24px;
  border-radius: 10px;
  font-size: 14px;
  font-weight: 500;
  z-index: 1000;
  animation: toastIn 0.3s ease;
}

.toast.success { background: rgba(76, 175, 80, 0.9); color: white; }
.toast.error { background: rgba(239, 83, 80, 0.9); color: white; }
.toast.warning { background: rgba(255, 193, 7, 0.9); color: #9ca3af; }
.toast.info { background: rgba(59, 130, 246, 0.9); color: #9ca3af; }

@keyframes toastIn {
  from { opacity: 0; transform: translateX(-50%) translateY(20px); }
  to { opacity: 1; transform: translateX(-50%) translateY(0); }
}
</style>
