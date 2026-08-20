<template>
  <div class="workbench">
    <!-- 顶部操作栏 -->
    <div class="wb-header">
      <div class="wb-title-row">
        <h2 class="wb-title">AI 铺品工作台</h2>
        <span class="wb-subtitle">智能关键词 → 产品分析 → 场景识别 → 营销文案 → 热门标签 → 图片生成</span>
      </div>
      <div class="wb-actions">
        <label class="field inline">
          <span class="lbl">选择商品</span>
          <select v-model.number="selectedPid" @change="onSelectProduct" class="ipt">
            <option :value="null">-- 从商品库选择 --</option>
            <option v-for="p in products" :key="p.id" :value="p.id">
              #{{ p.id }} {{ (p.title_cn || p.title_ru || '未命名').slice(0, 50) }}
            </option>
          </select>
        </label>
        <button class="btn-primary" @click="runAll" :disabled="loading || !selectedPid">
          <span v-if="loading" class="spin">⟳</span>
          {{ loading ? 'AI 处理中...' : '一键生成全部' }}
        </button>
      </div>
    </div>

    <!-- ===== 03 - KEYWORDS / 智能关键词 ===== -->
    <section class="wb-section" id="keywords">
      <div class="sec-header">
        <span class="sec-num">03</span>
        <span class="sec-title">KEYWORDS / 智能关键词</span>
        <span class="sec-icon">🤖</span>
      </div>
      <div class="sec-body">
        <div class="kw-toolbar">
          <span class="kw-label">AI 智能推荐关键词</span>
          <span class="kw-count">已选 {{ selectedKeywords.length }} 个</span>
        </div>
        <div class="heat-filters">
          <button
            v-for="h in heatLevels" :key="h.key"
            :class="['heat-btn', { active: heatFilter === h.key }]"
            @click="heatFilter = h.key"
          >{{ h.label }}</button>
        </div>
        <div class="tag-cloud" v-if="keywords.length">
          <button
            v-for="(kw, i) in filteredKeywords" :key="i"
            :class="['tag', `heat-${kw.heat}`, { selected: isKwSelected(kw) }]"
            @click="toggleKeyword(kw)"
          >{{ kw.word }}</button>
        </div>
        <div v-else class="empty-hint">点击「一键生成全部」或选择商品后自动生成关键词</div>
        <div class="kw-actions">
          <button class="btn-sm btn-outline" @click="selectAllKeywords">全选</button>
          <button class="btn-sm btn-outline" @click="selectedKeywords = []">清空</button>
          <button class="btn-sm btn-primary" @click="fillKeywordsToInput">+ 填充到输入框</button>
        </div>
      </div>
    </section>

    <!-- ===== 04 - ANALYSIS / 产品分析 ===== -->
    <section class="wb-section" id="analyze">
      <div class="sec-header">
        <span class="sec-num">04</span>
        <span class="sec-title">ANALYSIS / 产品分析</span>
        <span class="sec-icon">📋</span>
      </div>
      <div class="sec-body">
        <div class="analysis-desc">
          <label class="lbl">产品描述</label>
          <textarea v-model="productDescription" rows="3" class="ipt area" placeholder="AI 生成的产品描述将显示在这里，也可手动编辑..."></textarea>
        </div>
        <div class="analysis-grid" v-if="analysis.features">
          <div class="analysis-col">
            <div class="col-title">主要特征</div>
            <ul class="col-list"><li v-for="(f, i) in analysis.features" :key="i">{{ f }}</li></ul>
          </div>
          <div class="analysis-col">
            <div class="col-title">目标人群</div>
            <ul class="col-list"><li v-for="(a, i) in analysis.target_audience" :key="i">{{ a }}</li></ul>
          </div>
          <div class="analysis-col">
            <div class="col-title">风格标签</div>
            <div class="style-tags">
              <span v-for="(t, i) in analysis.style_tags" :key="i" class="style-tag">{{ t }}</span>
            </div>
          </div>
        </div>
        <div v-else class="empty-hint">等待产品分析...</div>
      </div>
    </section>

    <!-- ===== 05 - SCENES / 场景识别 ===== -->
    <section class="wb-section" id="scenes">
      <div class="sec-header">
        <span class="sec-num">05</span>
        <span class="sec-title">SCENES / 场景识别</span>
        <span class="sec-icon">🎬</span>
      </div>
      <div class="sec-body">
        <div class="scenes-grid" v-if="scenes.scenes">
          <div class="scene-card" v-for="(scene, i) in scenes.scenes" :key="i"
               :class="{ active: selectedScene === i }" @click="selectScene(i)">
            <div class="scene-head">
              <div class="scene-name">{{ scene.name }}</div>
              <span class="scene-pick">{{ selectedScene === i ? '✓ 已选' : '选用' }}</span>
            </div>
            <div class="scene-tags">
              <span v-for="(tag, j) in scene.tags" :key="j" class="scene-tag">{{ tag }}</span>
            </div>
          </div>
        </div>
        <div v-else class="empty-hint">等待场景识别...（先选商品点「一键生成全部」，或上传参考图做智能分析）</div>

        <div class="prompt-box">
          <label class="lbl">生成描述 (Prompt) — 供「自由创作」生图使用</label>
          <textarea v-model="masterPrompt" rows="3" class="ipt area" placeholder="场景识别后将自动生成 Prompt，也可手动编辑..."></textarea>
        </div>
      </div>
    </section>

    <!-- ===== 营销文案 ===== -->
    <section class="wb-section" id="copywriting">
      <div class="sec-header">
        <span class="sec-num">06</span>
        <span class="sec-title">营销文案（显示在图片上）</span>
      </div>
      <div class="sec-body">
        <div class="cw-input-row">
          <input v-model="cwInputText" class="ipt cw-input" placeholder='例如：НОВИНКА! ХИТ ПРОДАЖ! БЕСПЛАТНАЯ ДОСТАВКА（中文也可，出图前自动转俄文）'>
          <button class="btn-sm btn-primary" @click="translateCwInput" :disabled="!cwInputText.trim()">转俄文</button>
        </div>
        <p class="cw-hint">出图前会自动把中文文案本地化成地道俄文，再要求模型「逐字照抄渲染」（请勿输入价格、折扣等具体数值）</p>

        <div class="cw-block" v-if="copywriting.title_cn">
          <div class="cw-block-title">商品标题</div>
          <div class="cw-lang-row">
            <div class="cw-lang-item"><span class="lang-tag cn">中文</span><span class="cw-text">{{ copywriting.title_cn }}</span><button class="btn-xs" @click="clip(copywriting.title_cn)">复制</button></div>
            <div class="cw-lang-item"><span class="lang-tag en">EN</span><span class="cw-text">{{ copywriting.title_en }}</span><button class="btn-xs" @click="clip(copywriting.title_en)">复制</button></div>
            <div class="cw-lang-item ru-item"><span class="lang-tag ru">RU</span><span class="cw-text">{{ copywriting.title_ru }}</span><button class="btn-xs" @click="clip(copywriting.title_ru)">复制</button><button class="btn-xs btn-fill" @click="fillTitleRu">填入文案</button></div>
          </div>
        </div>

        <div class="cw-block" v-if="copywriting.desc_cn">
          <div class="cw-block-title">商品描述</div>
          <div class="cw-lang-row desc-row">
            <div class="cw-lang-item"><span class="lang-tag cn">中文</span><span class="cw-text pre">{{ copywriting.desc_cn }}</span><button class="btn-xs" @click="clip(copywriting.desc_cn)">复制</button></div>
            <div class="cw-lang-item"><span class="lang-tag en">EN</span><span class="cw-text pre">{{ copywriting.desc_en }}</span><button class="btn-xs" @click="clip(copywriting.desc_en)">复制</button></div>
            <div class="cw-lang-item ru-item"><span class="lang-tag ru">RU</span><span class="cw-text pre">{{ copywriting.desc_ru }}</span><button class="btn-xs" @click="clip(copywriting.desc_ru)">复制</button></div>
          </div>
        </div>

        <div v-else class="empty-hint">等待营销文案生成...</div>
      </div>
    </section>

    <!-- ===== 商品热门标签 ===== -->
    <section class="wb-section" id="tags">
      <div class="sec-header">
        <span class="sec-num">07</span>
        <span class="sec-title">商品热门标签</span>
        <span class="tag-count" v-if="hotTags.tags">({{ hotTags.tags.length }})</span>
      </div>
      <div class="sec-body">
        <div class="tags-bar" v-if="hotTags.tags">
          <div class="tags-list">
            <span v-for="(t, i) in hotTags.tags" :key="i" class="hot-tag">{{ t.cn }}</span>
          </div>
          <div class="tags-actions">
            <button class="btn-xs" @click="clip(hotTags.tags.map(t => t.cn).join(' '))">中文复制</button>
            <button class="btn-xs" @click="clip(hotTags.tags.map(t => t.ru).join(', '))">俄文复制</button>
            <button class="btn-xs btn-fill" @click="clipAllTags">全部复制</button>
          </div>
        </div>
        <div v-else class="empty-hint">等待标签生成...</div>
      </div>
    </section>

    <!-- ===== 08 图片生成（统一入口：Listing 组图 / 自由创作） ===== -->
    <section class="wb-section" id="image-gen">
      <div class="sec-header">
        <span class="sec-num">08</span>
        <span class="sec-title">图片生成</span>
        <span class="model-badge">Opus · gpt-image-2 文生图</span>
      </div>
      <div class="sec-body">
        <!-- ===== 智能图片分析（Vision 多模态，看图产出提示词） ===== -->
        <div class="analyze-block">
          <div class="analyze-block-head">
            <span class="analyze-title">🧠 智能图片分析</span>
            <span class="analyze-sub">上传参考图，AI 看图提炼卖点并生成生图 Prompt</span>
          </div>

          <!-- 参考图上传 -->
          <div class="ref-upload">
            <label class="ref-pick">
              <input type="file" accept="image/*" multiple :disabled="analyzing"
                     @change="onAnalyzeFiles" hidden />
              <span class="ref-pick-btn">+ 上传参考图（≤5 张）</span>
            </label>
            <div class="ref-thumbs" v-if="analyzeImages.length">
              <div class="ref-thumb" v-for="(img, i) in analyzeImages" :key="i">
                <img :src="img" />
                <button class="ref-del" @click="removeAnalyzeImg(i)" :disabled="analyzing">×</button>
              </div>
            </div>
          </div>

          <!-- 分析接口 + 种子关键词 -->
          <div class="analyze-opts">
            <div class="opt-group">
              <span class="lbl">分析接口</span>
              <div class="iface-btns">
                <button :class="['iface-btn', { active: analyzeInterface === 'default' }]"
                        @click="analyzeInterface = 'default'">系统默认（视觉模型）</button>
                <button :class="['iface-btn', { active: analyzeInterface === 'opus' }]"
                        @click="analyzeInterface = 'opus'">Opus 深度分析</button>
              </div>
            </div>
            <div class="opt-group grow">
              <span class="lbl">种子关键词（可选，引导方向）</span>
              <input v-model="seedKeywords" class="ipt" placeholder="如：焊接 耐磨 工业风" :disabled="analyzing" />
            </div>
          </div>

          <button class="btn-generate analyze-btn" @click="runImageAnalysis"
                  :disabled="analyzing || !analyzeImages.length">
            <span v-if="analyzing" class="spin">⟳</span>
            {{ analyzing ? 'AI 分析中…' : 'AI 智能分析产品' }}
          </button>

          <!-- 分析结果 -->
          <div class="analyze-result" v-if="imageAnalysis">
            <div class="ar-cols">
              <div class="ar-col" v-if="imageAnalysis.features?.length">
                <div class="ar-title">主要特征</div>
                <ul><li v-for="(f, i) in imageAnalysis.features" :key="i">{{ f }}</li></ul>
              </div>
              <div class="ar-col" v-if="imageAnalysis.target_audience?.length">
                <div class="ar-title">目标人群</div>
                <ul><li v-for="(a, i) in imageAnalysis.target_audience" :key="i">{{ a }}</li></ul>
              </div>
              <div class="ar-col" v-if="imageAnalysis.style_tags?.length">
                <div class="ar-title">风格标签</div>
                <div class="ar-tags">
                  <span v-for="(t, i) in imageAnalysis.style_tags" :key="i" class="ar-tag">{{ t }}</span>
                </div>
              </div>
            </div>
            <div class="ar-prompt" v-if="imageAnalysis.seed_prompt">
              <div class="ar-title">生成 Prompt（供生图使用）</div>
              <textarea class="ipt area" rows="2" readonly :value="imageAnalysis.seed_prompt"></textarea>
              <button class="btn-sm btn-primary" @click="useAnalysisPrompt">填入自由创作 Prompt →</button>
            </div>
            <p class="ar-model" v-if="imageAnalysis.model">
              分析模型：{{ imageAnalysis.model }}（参考图已转化为生图 Prompt，实现图→生图驱动）
            </p>
          </div>
        </div>

        <!-- 模式切换 -->
        <div class="mode-tabs">
          <button :class="['mode-tab', { active: imgMode === 'listing' }]" @click="imgMode = 'listing'">
            Listing 组图<span class="mode-sub">生成后自动存入商品图库</span>
          </button>
          <button :class="['mode-tab', { active: imgMode === 'free' }]" @click="imgMode = 'free'">
            自由创作<span class="mode-sub">按 Prompt 生成，可下载</span>
          </button>
        </div>

        <!-- Listing 模式 -->
        <template v-if="imgMode === 'listing'">
          <div class="gen-notice" v-if="!selectedPid">
            请先在顶部选择商品，生成的组图将上传 OSS 并追加到该商品的图片库。
          </div>
          <div class="style-grid">
            <button v-for="s in stylePresets" :key="s.key"
                    :class="['style-card', { active: imgStyle === s.key }]"
                    @click="imgStyle = s.key">
              <span class="style-name">{{ s.name }}</span>
            </button>
          </div>
          <div class="opt-group">
            <span class="lbl">生成数量（按电商角色分工：主图 / 细节 / 场景 / 包装 …）</span>
            <div class="count-btns">
              <button v-for="n in [3, 5, 8]" :key="n" :class="['count-btn', { active: imgCount === n }]" @click="imgCount = n">{{ n }} 张</button>
            </div>
          </div>
          <p class="gen-note">当前 Opus 纯文生图：基于商品标题 + 风格生成，采集图作为灵感参考（参考图直传能力待 Opus 支持图生图后启用）。</p>
          <button class="btn-generate" @click="generateListingImages" :disabled="imgGenerating || !selectedPid">
            <span v-if="imgGenerating" class="spin">⟳</span>
            {{ imgGenerating ? '生成中（约 30~60 秒）...' : '生成并存入商品图库' }}
          </button>
        </template>

        <!-- 自由创作模式 -->
        <template v-else>
          <div class="prompt-box">
            <label class="lbl">Prompt（场景识别完成后自动填入，可编辑）</label>
            <textarea v-model="freePrompt" rows="3" class="ipt area" placeholder="描述想要生成的图片，如：焊接手套特写，工业风背景，专业产品摄影..."></textarea>
          </div>
          <div class="free-options">
            <div class="opt-group">
              <span class="lbl">尺寸</span>
              <div class="size-btns">
                <button v-for="s in sizeOptions" :key="s.value" :class="['size-btn', { active: freeSize === s.value }]" @click="freeSize = s.value">{{ s.label }}</button>
              </div>
            </div>
            <div class="opt-group">
              <span class="lbl">数量</span>
              <div class="count-btns">
                <button v-for="n in [1, 2, 3, 4]" :key="n" :class="['count-btn', { active: freeCount === n }]" @click="freeCount = n">{{ n }} 张</button>
              </div>
            </div>
          </div>
          <button class="btn-generate" @click="generateFreeImages" :disabled="imgGenerating || !freePrompt.trim()">
            <span v-if="imgGenerating" class="spin">⟳</span>
            {{ imgGenerating ? '生成中...' : '生成图片' }}
          </button>
        </template>

        <!-- 结果区 -->
        <div class="img-results" v-if="generatedImages.length">
          <div v-for="(img, i) in generatedImages" :key="i" class="img-result-card">
            <img :src="imgSrc(img)" referrerpolicy="no-referrer" />
            <div class="img-meta">
              <span>{{ imgMode === 'listing' ? '已入库 · OSS' : imgSizeLabel }}</span>
              <div class="img-ops">
                <button class="btn-xs" @click="downloadImage(img, i)">下载</button>
                <a v-if="img.url" :href="img.url" target="_blank" class="img-link">原图</a>
              </div>
            </div>
          </div>
        </div>
        <div class="result-actions" v-if="generatedImages.length && selectedPid">
          <router-link to="/products" class="btn-sm btn-outline">查看商品库图库</router-link>
          <router-link v-if="selectedPid" :to="'/listing?product_id=' + selectedPid" class="btn-sm btn-primary">去上架审核 →</router-link>
        </div>
      </div>
    </section>

    <!-- Toast -->
    <div v-if="toast.show" class="toast" :class="toast.type">{{ toast.message }}</div>
  </div>
</template>

<script>
import axios from 'axios'

export default {
  name: 'AIWorkbench',
  data() {
    return {
      // 商品选择
      products: [],
      selectedPid: null,
      // 全局状态
      loading: false,
      // 03 关键词
      keywords: [],
      selectedKeywords: [],
      heatFilter: '', // '' = all, high/medium/low
      heatLevels: [
        { key: 'high', label: '热度较高' },
        { key: 'medium', label: '热度中等' },
        { key: 'low', label: '热度一般' },
      ],
      // 04 产品分析
      analysis: {},
      productDescription: '',
      // 05 场景识别
      scenes: {},
      selectedScene: null,
      masterPrompt: '',
      // 06 营销文案
      copywriting: {},
      cwInputText: '',
      // 07 热门标签
      hotTags: {},
      // 08 图片生成（统一入口）
      imgMode: 'listing',          // 'listing' 存入商品图库 | 'free' 自由创作
      imgStyle: 'white_bg',
      imgCount: 5,
      stylePresets: [
        { key: 'white_bg',   name: '纯白底电商图' },
        { key: 'home_scene', name: '温馨家居场景' },
        { key: 'outdoor',    name: '户外自然场景' },
        { key: 'instagram',  name: 'Instagram风格' },
        { key: 'minimalist', name: '极简高级感' },
        { key: 'russia',     name: '俄罗斯本土场景' },
      ],
      freePrompt: '',
      freeSize: '1024x1024',
      freeCount: 1,
      sizeOptions: [
        { label: '1:1 方形', value: '1024x1024' },
        { label: '2:3 竖版', value: '1024x1536' },
        { label: '3:2 横版', value: '1536x1024' },
      ],
      imgGenerating: false,
      generatedImages: [],
      // 08-1 智能图片分析（Vision → 生图提示词）
      analyzeImages: [],        // 参考图 base64 列表（≤5）
      analyzeInterface: 'default',  // default | opus
      seedKeywords: '',
      analyzing: false,
      imageAnalysis: null,      // {features, target_audience, style_tags, seed_prompt, description}
      // Toast
      toast: { show: false, message: '', type: 'success' },
    }
  },
  computed: {
    filteredKeywords() {
      if (!this.heatFilter) return this.keywords
      return this.keywords.filter(kw => kw.heat === this.heatFilter)
    },
    imgSizeLabel() {
      const s = this.sizeOptions.find(x => x.value === this.freeSize)
      return s ? s.label : this.freeSize
    },
  },
  watch: {
    // 商品库「去生图/AI优化」跳转 /ai-workbench?pid=xxx 时自动选中商品
    '$route.query.pid': {
      immediate: false,
      handler(pid) { this.applyPid(pid) },
    },
  },
  mounted() {
    this.loadProducts().then(() => {
      this.applyPid(this.$route.query.pid)
    })
  },
  // keep-alive 缓存页二次进入时 mounted 不再触发，用 activated 兜底
  activated() {
    this.applyPid(this.$route.query.pid)
  },
  methods: {
    applyPid(pid) {
      const id = parseInt(pid, 10)
      if (!id || id === this.selectedPid) return
      if (this.products.length) {
        this.selectedPid = id
        this.onSelectProduct()
      } else {
        this.loadProducts().then(() => {
          if (this.products.some(p => p.id === id)) {
            this.selectedPid = id
            this.onSelectProduct()
          }
        })
      }
    },
    async loadProducts() {
      try {
        const res = await axios.get('/api/products?limit=100')
        this.products = res.data?.items || []
      } catch (e) {
        console.error('加载商品失败:', e)
      }
    },
    onSelectProduct() {
      if (!this.selectedPid) return
      const p = this.products.find(x => x.id === this.selectedPid)
      if (p) {
        this.productDescription = p.description_ru || p.description_cn || p.title_cn || ''
        this.cwInputText = p.title_ru || p.title_cn || ''
      }
    },

    // ---- 一键生成全部 ----
    async runAll() {
      if (!this.selectedPid) { this.showToast('请先选择商品', 'warning'); return }
      this.loading = true
      try {
        await Promise.all([
          this.fetchKeywords(),
          this.fetchAnalysis(),
          this.fetchScenes(),
          this.fetchCopywriting(),
          this.fetchTags(),
        ])
        this.showToast('全部 AI 模块生成完成！', 'success')
      } catch (e) {
        this.showToast('部分模块生成失败: ' + (e.message || e), 'error')
      } finally {
        this.loading = false
      }
    },

    // ---- 各模块 API 调用 ----
    async fetchKeywords() {
      try {
        const res = await axios.post('/api/ai-workbench/keywords', {
          product_id: this.selectedPid, title: '', desc: this.productDescription,
        })
        if (res.data.success) this.keywords = res.data.keywords || []
      } catch (e) { console.error('关键词失败:', e) }
    },
    async fetchAnalysis() {
      try {
        const res = await axios.post('/api/ai-workbench/analyze', {
          product_id: this.selectedPid, title: '', desc: this.productDescription,
        })
        if (res.data.success) {
          this.analysis = res.data
          this.productDescription = res.data.description || this.productDescription
        }
      } catch (e) { console.error('分析失败:', e) }
    },
    async fetchScenes(overrideDesc) {
      const payload = { product_id: this.selectedPid, title: '', desc: this.productDescription }
      // 图片分析联动：用图分析结果覆盖 desc，且不走商品库真实数据，确保场景基于"图"生成
      if (overrideDesc !== undefined) {
        payload.product_id = null
        payload.desc = overrideDesc
      }
      try {
        const res = await axios.post('/api/ai-workbench/scenes', payload)
        if (res.data.success) {
          this.scenes = res.data
          this.masterPrompt = res.data.master_prompt || ''
          this.selectedScene = null
        }
      } catch (e) { console.error('场景识别失败:', e); this.showToast('场景识别失败', 'error') }
    },
    selectScene(i) {
      const scene = this.scenes.scenes && this.scenes.scenes[i]
      if (!scene) return
      this.selectedScene = i
      if (scene.prompt) {
        this.freePrompt = scene.prompt
        this.imgMode = 'free'
        this.showToast(`已选用「${scene.name}」场景 Prompt`, 'success')
      }
    },
    async fetchCopywriting() {
      try {
        const res = await axios.post('/api/ai-workbench/copywriting', {
          product_id: this.selectedPid, title: '', desc: this.productDescription,
          keywords: this.selectedKeywords.map(k => k.word).join(', '),
        })
        if (res.data.success) this.copywriting = res.data
      } catch (e) { console.error('文案生成失败:', e) }
    },
    async fetchTags() {
      try {
        const res = await axios.post('/api/ai-workbench/tags', {
          product_id: this.selectedPid, title: '', desc: this.productDescription, count: 15,
        })
        if (res.data.success) this.hotTags = res.data
      } catch (e) { console.error('标签生成失败:', e) }
    },

    // ---- 关键词交互 ----
    isKwSelected(kw) {
      return this.selectedKeywords.some(s => s.word === kw.word)
    },
    toggleKeyword(kw) {
      const idx = this.selectedKeywords.findIndex(s => s.word === kw.word)
      if (idx >= 0) this.selectedKeywords.splice(idx, 1)
      else this.selectedKeywords.push(kw)
    },
    selectAllKeywords() {
      this.selectedKeywords = [...this.filteredKeywords]
    },
    fillKeywordsToInput() {
      this.cwInputText = this.selectedKeywords.map(k => k.word).join(' ')
      this.showToast(`已填充 ${this.selectedKeywords.length} 个关键词`, 'success')
    },

    // ---- 文案操作 ----
    async translateCwInput() {
      if (!this.cwInputText.trim()) return
      this.showToast('正在翻译...', 'info')
      try {
        const res = await axios.post('/api/ai-workbench/copywriting', {
          product_id: this.selectedPid, title: this.cwInputText, desc: '', style: 'translate_only',
        })
        if (res.data.success && res.data.title_ru) {
          this.cwInputText = res.data.title_ru
          this.showToast('翻译完成', 'success')
        }
      } catch (e) {
        this.showToast('翻译失败', 'error')
      }
    },
    fillTitleRu() {
      if (this.copywriting.title_ru) {
        this.cwInputText = this.copywriting.title_ru
        this.showToast('已填入俄语标题', 'success')
      }
    },

    // ---- 标签操作 ----
    clipAllTags() {
      if (!this.hotTags.tags) return
      const cn = this.hotTags.tags.map(t => t.cn).join(' ')
      const ru = this.hotTags.tags.map(t => t.ru).join(', ')
      this.clip(`中文: ${cn}\n俄文: ${ru}`)
    },

    // ---- 图片生成（统一入口，与商品库画廊共用同一条后端链路） ----
    async generateListingImages() {
      if (!this.selectedPid) { this.showToast('请先选择商品', 'warning'); return }
      this.imgGenerating = true
      this.generatedImages = []
      try {
        const res = await axios.post('/api/ai-workbench/generate-image', {
          mode: 'listing',
          product_id: this.selectedPid,
          style_preset: this.imgStyle,
          n_images: this.imgCount,
        }, { timeout: 180000 })
        if (res.data.success) {
          this.generatedImages = (res.data.urls || []).map(u => ({ url: u }))
          this.showToast(res.data.message || `成功生成 ${res.data.generated} 张，已存入商品图库`, 'success')
        } else {
          this.showToast(res.data.error || '生成失败', 'error')
        }
      } catch (e) {
        this.showToast('生成失败: ' + (e.response?.data?.error || e.message), 'error')
      } finally {
        this.imgGenerating = false
      }
    },
    async generateFreeImages() {
      if (!this.freePrompt.trim()) { this.showToast('请填写 Prompt', 'warning'); return }
      this.imgGenerating = true
      this.generatedImages = []
      try {
        const res = await axios.post('/api/ai-workbench/generate-image', {
          mode: 'free',
          prompt: this.freePrompt,
          n: this.freeCount,
          size: this.freeSize,
          product_id: this.selectedPid,
        }, { timeout: 180000 })
        if (res.data.success) {
          this.generatedImages = res.data.images || []
          this.showToast(`成功生成 ${this.generatedImages.length} 张图片`, 'success')
        } else {
          this.showToast(res.data.error || '生成失败', 'error')
        }
      } catch (e) {
        this.showToast('生成失败: ' + (e.response?.data?.error || e.message), 'error')
      } finally {
        this.imgGenerating = false
      }
    },
    imgSrc(img) {
      return img.url || `data:image/png;base64,${img.b64_json}`
    },
    downloadImage(img, i) {
      if (img.b64_json) {
        const a = document.createElement('a')
        a.href = `data:image/png;base64,${img.b64_json}`
        a.download = `ai_image_${Date.now()}_${i + 1}.png`
        a.click()
      } else if (img.url) {
        window.open(img.url, '_blank')
      }
    },

    // ---- 智能图片分析 ----
    onAnalyzeFiles(e) {
      const files = Array.from(e.target.files || [])
      for (const f of files) {
        if (this.analyzeImages.length >= 5) { this.showToast('最多 5 张参考图', 'warning'); break }
        if (f.size > 5 * 1024 * 1024) { this.showToast(`「${f.name}」超过 5MB，已跳过`, 'warning'); continue }
        const reader = new FileReader()
        reader.onload = () => {
          if (this.analyzeImages.length < 5) this.analyzeImages.push(reader.result)
        }
        reader.readAsDataURL(f)
      }
      e.target.value = ''
    },
    removeAnalyzeImg(i) {
      this.analyzeImages.splice(i, 1)
      if (!this.analyzeImages.length) this.imageAnalysis = null
    },
    async runImageAnalysis() {
      if (!this.analyzeImages.length) return
      this.analyzing = true
      this.imageAnalysis = null
      try {
        const res = await axios.post('/api/images/analyze', {
          images: this.analyzeImages.map(b64 => ({ b64_json: b64 })),
          seed_keywords: this.seedKeywords,
          interface: this.analyzeInterface,
        }, { timeout: 120000 })
        if (res.data.success) {
          this.imageAnalysis = res.data
          this.showToast('图片分析完成，正在匹配拍摄场景…', 'success')
          // 联动场景识别：把图片分析出的卖点/风格作为 desc，生成基于"图"的场景方案
          // 拼装场景识别描述: 图片分析出的卖点/风格/人群 + 卖家种子词
          const descParts = [
            res.data.description || '',
            ...(res.data.style_tags || []).map(t => `风格标签: ${t}`),
            ...(res.data.target_audience || []).map(a => `目标人群: ${a}`),
          ]
          // 贴种子词: 让场景识别更贴近卖家指定的热搜方向
          if (this.seedKeywords.trim()) {
            descParts.push(`种子关键词(卖家指定方向): ${this.seedKeywords.trim()}`)
          }
          const sceneDesc = descParts.filter(Boolean).join('\n')
          this.fetchScenes(sceneDesc)
        } else {
          this.showToast(res.data.error || '分析失败', 'error')
        }
      } catch (err) {
        this.showToast('分析失败: ' + (err.response?.data?.error || err.message), 'error')
      } finally {
        this.analyzing = false
      }
    },
    useAnalysisPrompt() {
      if (!this.imageAnalysis?.seed_prompt) return
      this.freePrompt = this.imageAnalysis.seed_prompt
      this.imgMode = 'free'
      this.showToast('已填入自由创作 Prompt', 'success')
    },

    // ---- 工具 ----
    clip(text) {
      navigator.clipboard?.writeText(text).then(() => this.showToast('已复制', 'success'))
    },
    showToast(msg, type = 'success') {
      this.toast = { show: true, message: msg, type }
      setTimeout(() => { this.toast.show = false }, 2500)
    },
  },
}
</script>

<style scoped>
.workbench { max-width: 1120px; margin: 0 auto; }

/* ===== 顶部（浅色主题，与全站一致） ===== */
.wb-header {
  display: flex; justify-content: space-between; align-items: flex-start;
  padding: 20px 24px; background: #ffffff;
  border: 1px solid #e5e7eb; border-radius: 12px; margin-bottom: 20px;
}
.wb-title-row { display: flex; flex-direction: column; gap: 4px; }
.wb-title { font-size: 22px; color: #1f2937; margin: 0; font-weight: 700; }
.wb-subtitle { font-size: 12px; color: #6b7280; }
.wb-actions { display: flex; align-items: center; gap: 10px; }
.field.inline { display: flex; align-items: center; gap: 6px; }
.field.inline .lbl { font-size: 12px; color: #6b7280; white-space: nowrap; }
.field.inline .ipt { width: 260px; padding: 7px 10px; }

/* ===== Section 通用（白卡片） ===== */
.wb-section {
  background: #ffffff; border: 1px solid #e5e7eb; border-radius: 12px;
  margin-bottom: 16px; overflow: hidden;
}
.sec-header {
  display: flex; align-items: center; gap: 10px;
  padding: 14px 20px; border-bottom: 1px solid #e5e7eb; background: #f8fafc;
}
.sec-num {
  font-size: 14px; font-weight: 800; color: #f59e0b;
  font-family: 'Courier New', monospace;
}
.sec-title { font-size: 14px; font-weight: 600; color: #1f2937; }
.sec-icon { font-size: 16px; margin-left: auto; }
.sec-body { padding: 16px 20px; }
.model-badge {
  margin-left: auto; padding: 3px 10px; border-radius: 4px;
  font-size: 11px; color: #3b82f6; background: rgba(59,130,246,0.1);
  border: 1px solid rgba(59,130,246,0.2);
}

/* ===== 输入控件 ===== */
.ipt {
  background: #ffffff; border: 1px solid #d1d5db; color: #1f2937;
  padding: 8px 12px; border-radius: 6px; font-size: 13px; outline: none;
  width: 100%; box-sizing: border-box; transition: border-color 0.15s;
}
.ipt:focus { border-color: #3b82f6; }
.ipt.area { resize: vertical; font-family: inherit; min-height: 60px; }
.lbl { display: block; font-size: 12px; color: #6b7280; margin-bottom: 6px; }

/* 按钮 */
.btn-primary {
  background: #3b82f6; border: none;
  color: #fff; padding: 9px 20px; border-radius: 8px; font-size: 13px;
  font-weight: 600; cursor: pointer; transition: background 0.2s;
}
.btn-primary:hover { background: #2563eb; }
.btn-primary:disabled { opacity: 0.5; cursor: not-allowed; }
.btn-sm {
  padding: 5px 12px; border-radius: 5px; font-size: 12px; cursor: pointer;
  border: 1px solid #d1d5db; background: #ffffff; color: #374151; transition: all 0.2s;
  text-decoration: none; display: inline-block;
}
.btn-sm:hover { border-color: #3b82f6; color: #3b82f6; }
.btn-sm.btn-primary { background: #3b82f6; color: #fff; border-color: #3b82f6; }
.btn-sm.btn-primary:hover { background: #2563eb; color: #fff; }
.btn-xs {
  padding: 3px 8px; border-radius: 4px; font-size: 11px; cursor: pointer;
  border: 1px solid #d1d5db; background: #ffffff; color: #6b7280; white-space: nowrap;
}
.btn-xs:hover { border-color: #3b82f6; color: #3b82f6; }
.btn-fill { background: #3b82f6 !important; color: #fff !important; border-color: #3b82f6 !important; font-weight: 600; }
.btn-generate {
  width: 100%; padding: 14px; background: #3b82f6;
  border: none; color: #fff; border-radius: 8px; font-size: 16px; font-weight: 700;
  cursor: pointer; margin-top: 12px; transition: background 0.2s;
}
.btn-generate:hover { background: #2563eb; }
.btn-generate:disabled { opacity: 0.5; cursor: not-allowed; }
.gen-note {
  font-size: 12px; color: #6b7280; line-height: 1.6; margin: 4px 0 0;
}

/* ===== 智能图片分析 ===== */
.analyze-block {
  background: #f8fafc; border: 1px solid #eef1f5; border-radius: 10px;
  padding: 16px 18px; margin-bottom: 18px;
}
.analyze-block-head { display: flex; align-items: baseline; gap: 10px; margin-bottom: 12px; }
.analyze-title { font-size: 15px; font-weight: 700; color: #1f2937; }
.analyze-sub { font-size: 12px; color: #6b7280; }
.ref-upload { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; margin-bottom: 14px; }
.ref-pick-btn {
  display: inline-flex; align-items: center; padding: 8px 14px; cursor: pointer;
  border: 1.5px dashed #93c5fd; border-radius: 8px; color: #2563eb;
  font-size: 13px; font-weight: 600; background: #fff; transition: all 0.2s;
}
.ref-pick-btn:hover { background: rgba(59,130,246,0.05); }
.ref-thumbs { display: flex; gap: 8px; flex-wrap: wrap; }
.ref-thumb { position: relative; width: 56px; height: 56px; border-radius: 8px; overflow: hidden; border: 1px solid #e5e7eb; }
.ref-thumb img { width: 100%; height: 100%; object-fit: cover; }
.ref-del {
  position: absolute; top: -6px; right: -6px; width: 18px; height: 18px;
  border-radius: 50%; border: none; background: #ef4444; color: #fff;
  font-size: 12px; line-height: 1; cursor: pointer;
}
.analyze-opts { display: flex; gap: 16px; align-items: flex-end; margin-bottom: 12px; flex-wrap: wrap; }
.analyze-opts .opt-group.grow { flex: 1; min-width: 200px; }
.iface-btns { display: flex; gap: 8px; }
.iface-btn {
  padding: 6px 14px; border-radius: 8px; font-size: 12px; cursor: pointer;
  border: 1px solid #e5e7eb; background: #fff; color: #6b7280; transition: all 0.2s;
}
.iface-btn.active { border-color: #3b82f6; color: #3b82f6; background: rgba(59,130,246,0.08); font-weight: 600; }
.analyze-btn { margin-top: 0; }
.analyze-result {
  margin-top: 14px; border-top: 1px dashed #e5e7eb; padding-top: 14px;
}
.ar-cols { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 14px; margin-bottom: 12px; }
.ar-col .ar-title, .ar-prompt .ar-title { font-size: 13px; font-weight: 700; color: #374151; margin-bottom: 6px; }
.ar-col ul { margin: 0; padding-left: 18px; }
.ar-col li { font-size: 12px; color: #4b5563; line-height: 1.7; }
.ar-tags { display: flex; flex-wrap: wrap; gap: 6px; }
.ar-tag {
  padding: 3px 10px; border-radius: 12px; font-size: 11px;
  background: rgba(59,130,246,0.1); color: #2563eb;
}
.ar-prompt textarea { width: 100%; background: #fff; margin-bottom: 8px; }
.ar-model { font-size: 11px; color: #9ca3af; margin: 8px 0 0; }

/* ===== 03 关键词 ===== */

/* ===== 03 关键词 ===== */
.kw-toolbar { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
.kw-label { font-size: 14px; font-weight: 600; color: #1f2937; }
.kw-count { font-size: 12px; color: #6b7280; }
.heat-filters { display: flex; gap: 8px; margin-bottom: 14px; }
.heat-btn {
  padding: 5px 14px; border-radius: 14px; font-size: 12px; cursor: pointer;
  border: 1px solid #e5e7eb; background: #f8fafc; color: #6b7280; transition: all 0.2s;
}
.heat-btn.active { border-color: #3b82f6; color: #3b82f6; background: rgba(59,130,246,0.08); }
.tag-cloud { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 14px; }
.tag {
  padding: 6px 14px; border-radius: 6px; font-size: 13px; cursor: pointer;
  border: 1px solid #e5e7eb; background: #ffffff; color: #374151; transition: all 0.15s;
}
.tag:hover { border-color: #3b82f6; color: #3b82f6; }
.tag.selected { border-color: #3b82f6; background: rgba(59,130,246,0.1); color: #3b82f6; }
.tag.heat-high { border-left: 3px solid #ef4444; }
.tag.heat-medium { border-left: 3px solid #f59e0b; }
.tag.heat-low { border-left: 3px solid #9ca3af; }
.kw-actions { display: flex; gap: 8px; }

/* ===== 04 产品分析 ===== */
.analysis-desc { margin-bottom: 16px; }
.analysis-grid { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 16px; }
.col-title { font-size: 12px; font-weight: 700; color: #3b82f6; margin-bottom: 8px; text-transform: uppercase; letter-spacing: 0.5px; }
.col-list { list-style: none; padding: 0; margin: 0; }
.col-list li { padding: 5px 0; font-size: 13px; color: #374151; border-bottom: 1px dashed #e5e7eb; }
.style-tags { display: flex; flex-wrap: wrap; gap: 6px; }
.style-tag {
  padding: 4px 10px; border-radius: 4px; font-size: 11px;
  background: #f1f5f9; color: #475569; border: 1px solid #e2e8f0;
}

/* ===== 05 场景识别 ===== */
.scenes-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-bottom: 16px; }
.scene-card {
  background: #f8fafc; border: 1px solid #e5e7eb; border-radius: 8px;
  padding: 14px; transition: all 0.2s; cursor: pointer;
}
.scene-card:hover { border-color: #3b82f6; }
.scene-card.active {
  border-color: #3b82f6; background: rgba(59,130,246,0.06);
  box-shadow: 0 2px 12px rgba(59,130,246,0.12);
}
.scene-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; }
.scene-name { font-size: 14px; font-weight: 600; color: #1f2937; }
.scene-pick {
  font-size: 11px; padding: 2px 8px; border-radius: 10px;
  color: #9ca3af; border: 1px solid #e5e7eb; background: #fff; transition: all 0.2s;
}
.scene-card.active .scene-pick { color: #fff; background: #3b82f6; border-color: #3b82f6; }
.scene-tags { display: flex; flex-wrap: wrap; gap: 5px; }
.scene-tag {
  padding: 3px 8px; border-radius: 4px; font-size: 11px;
  background: rgba(59,130,246,0.08); color: #3b82f6; border: 1px solid rgba(59,130,246,0.15);
}
.prompt-box { margin-top: 12px; }

/* ===== 06 营销文案 ===== */
.cw-input-row { display: flex; gap: 8px; margin-bottom: 6px; }
.cw-input { flex: 1; }
.cw-hint { font-size: 11px; color: #9ca3af; margin-bottom: 14px; }
.cw-block { margin-bottom: 16px; }
.cw-block-title { font-size: 13px; font-weight: 600; color: #374151; margin-bottom: 8px; }
.cw-lang-row { display: flex; flex-direction: column; gap: 8px; }
.cw-lang-item {
  display: flex; align-items: center; gap: 8px; padding: 10px 12px;
  background: #f8fafc; border: 1px solid #e5e7eb; border-radius: 6px;
}
.ru-item { border-color: rgba(34,197,94,0.35); }
.lang-tag {
  padding: 2px 8px; border-radius: 4px; font-size: 11px; font-weight: 700; flex-shrink: 0;
}
.lang-tag.cn { background: rgba(239,68,68,0.1); color: #ef4444; }
.lang-tag.en { background: rgba(59,130,246,0.1); color: #3b82f6; }
.lang-tag.ru { background: rgba(34,197,94,0.1); color: #16a34a; }
.cw-text { font-size: 12px; color: #374151; flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.cw-text.pre { white-space: pre-wrap; overflow: auto; max-height: 120px; line-height: 1.6; }
.desc-row .cw-lang-item { align-items: flex-start; }
.desc-row .cw-text.pre { flex: 1; min-height: 50px; }

/* ===== 07 热门标签 ===== */
.tags-bar { margin-bottom: 8px; }
.tags-list { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 10px; }
.hot-tag {
  padding: 5px 12px; border-radius: 5px; font-size: 12px;
  background: rgba(34,197,94,0.06); color: #16a34a; border: 1px solid rgba(34,197,94,0.25);
}
.tags-actions { display: flex; gap: 6px; justify-content: flex-end; }
.tag-count { font-size: 12px; color: #6b7280; }

/* ===== 08 图片生成 ===== */
.mode-tabs { display: flex; gap: 10px; margin-bottom: 16px; }
.mode-tab {
  flex: 1; padding: 12px 16px; border-radius: 8px; cursor: pointer; text-align: left;
  border: 1px solid #e5e7eb; background: #f8fafc; color: #374151;
  font-size: 14px; font-weight: 600; display: flex; flex-direction: column; gap: 3px;
  transition: all 0.15s;
}
.mode-tab:hover { border-color: #93c5fd; }
.mode-tab.active { border-color: #3b82f6; background: rgba(59,130,246,0.06); color: #1d4ed8; }
.mode-sub { font-size: 11px; font-weight: 400; color: #6b7280; }
.mode-tab.active .mode-sub { color: #3b82f6; }

.gen-notice {
  padding: 10px 14px; border-radius: 8px; margin-bottom: 14px;
  background: #fffbeb; border: 1px solid #fde68a; color: #92400e; font-size: 13px;
}
.style-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; margin-bottom: 14px; }
.style-card {
  padding: 10px 14px; border-radius: 8px; cursor: pointer; text-align: left;
  border: 1px solid #e5e7eb; background: #ffffff; transition: all 0.15s;
}
.style-card:hover { border-color: #93c5fd; }
.style-card.active { border-color: #3b82f6; background: rgba(59,130,246,0.06); }
.style-card.active .style-name { color: #1d4ed8; }
.style-name { font-size: 13px; color: #374151; }

.opt-group { display: flex; flex-direction: column; gap: 6px; margin-bottom: 14px; }
.free-options { display: flex; gap: 32px; }
.size-btns, .count-btns { display: flex; gap: 6px; }
.size-btn, .count-btn {
  padding: 6px 12px; border-radius: 5px; font-size: 12px; cursor: pointer;
  border: 1px solid #e5e7eb; background: #ffffff; color: #6b7280; transition: all 0.15s;
}
.size-btn:hover, .count-btn:hover { border-color: #93c5fd; color: #3b82f6; }
.size-btn.active, .count-btn.active { border-color: #3b82f6; color: #3b82f6; background: rgba(59,130,246,0.08); }

.img-results {
  display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
  gap: 12px; margin-top: 16px;
}
.img-result-card {
  background: #f8fafc; border: 1px solid #e5e7eb; border-radius: 8px; overflow: hidden;
}
.img-result-card img { width: 100%; aspect-ratio: 1; object-fit: cover; display: block; background: #e5e7eb; }
.img-meta {
  display: flex; justify-content: space-between; align-items: center; padding: 6px 10px;
  font-size: 11px; color: #6b7280;
}
.img-ops { display: flex; gap: 6px; align-items: center; }
.img-link { color: #3b82f6; text-decoration: none; font-size: 11px; }
.img-link:hover { text-decoration: underline; }
.result-actions { margin-top: 12px; display: flex; justify-content: center; }

/* ===== 空状态 & Toast ===== */
.empty-hint {
  text-align: center; padding: 30px; color: #9ca3af; font-size: 13px;
  background: #f8fafc; border-radius: 8px; border: 1px dashed #e5e7eb;
}
.toast {
  position: fixed; bottom: 30px; left: 50%; transform: translateX(-50%);
  padding: 10px 24px; border-radius: 8px; font-size: 13px; z-index: 200;
  animation: fadeIn 0.3s ease; box-shadow: 0 4px 16px rgba(0,0,0,0.12);
}
.toast.success { background: rgba(34,197,94,0.95); color: #fff; }
.toast.error { background: rgba(239,68,68,0.95); color: #fff; }
.toast.warning { background: rgba(245,158,11,0.95); color: #fff; }
.toast.info { background: rgba(59,130,246,0.95); color: #fff; }
@keyframes fadeIn { from { opacity: 0; transform: translateX(-50%) translateY(10px); } to { opacity: 1; transform: translateX(-50%) translateY(0); } }

.spin { display: inline-block; animation: spin 1s linear infinite; margin-right: 4px; }
@keyframes spin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }

/* 响应式 */
@media (max-width: 900px) {
  .analysis-grid { grid-template-columns: 1fr; }
  .scenes-grid { grid-template-columns: 1fr; }
  .ar-cols { grid-template-columns: 1fr; }
  .analyze-opts { flex-direction: column; align-items: stretch; gap: 12px; }
  .style-grid { grid-template-columns: repeat(2, 1fr); }
  .wb-header { flex-direction: column; gap: 12px; }
  .free-options { flex-direction: column; gap: 14px; }
}
</style>
