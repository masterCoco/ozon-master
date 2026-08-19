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
          <div class="scene-card" v-for="(scene, i) in scenes.scenes" :key="i">
            <div class="scene-name">{{ scene.name }}</div>
            <div class="scene-desc">{{ sceneDescs[i] || '' }}</div>
            <div class="scene-tags">
              <span v-for="(tag, j) in scene.tags" :key="j" class="scene-tag">{{ tag }}</span>
            </div>
          </div>
        </div>
        <div v-else class="empty-hint">等待场景识别...</div>

        <div class="prompt-box">
          <label class="lbl">生成描述 (Prompt)</label>
          <textarea v-model="masterPrompt" rows="3" class="ipt area" placeholder="场景识别后将自动生成 Prompt..."></textarea>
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
            <div class="cw-lang-item"><span class="lang-tag cn">中文</span><span class="cw-text pre">{{ copywriting.desc_cn }}</span><button class="btn-xs" @click="clip(copywriting.desc_cn)">全部复制</button><button class="btn-xs" @click="clip(copywriting.desc_cn)">复制</button></div>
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
            <button class="btn-xs btn-primary" @click="clipAllTags">全部复制</button>
          </div>
        </div>
        <div v-else class="empty-hint">等待标签生成...</div>
      </div>
    </section>

    <!-- ===== 图片生成 ===== -->
    <section class="wb-section" id="image-gen">
      <div class="sec-header">
        <span class="sec-num">08</span>
        <span class="sec-title">图片生成</span>
      </div>
      <div class="sec-body">
        <div class="img-model-row">
          <span class="lbl">生成模型</span>
          <button :class="['model-btn', { active: imgModel === 'gpt-image-2' }]" @click="imgModel = 'gpt-image-2'">GPT Image 2</button>
        </div>
        <div class="img-options">
          <div class="opt-group">
            <span class="lbl">图片尺寸</span>
            <div class="size-btns">
              <button v-for="s in sizeOptions" :key="s" :class="['size-btn', { active: imgSize === s }]" @click="imgSize = s">{{ s }}</button>
            </div>
          </div>
          <div class="opt-group">
            <span class="lbl">生成数量</span>
            <div class="count-btns">
              <button v-for="n in [1,2,3,4]" :key="n" :class="['count-btn', { active: imgCount === n }]" @click="imgCount = n">{{ n }}</button>
            </div>
          </div>
        </div>
        <div class="watermark-toggle">
          <span class="lbl">下载水印</span>
          <label class="switch"><input type="checkbox" v-model="watermarkEnabled"><span class="slider"></span></label>
          <span class="hint">开启后下载的图片将自动添加水印文字</span>
        </div>
        <button class="btn-generate" @click="generateImages" :disabled="imgGenerating || !masterPrompt.trim()">
          <span v-if="imgGenerating" class="spin">⟳</span>
          {{ imgGenerating ? '生成中...' : '生成图片' }}
        </button>
        <div class="img-results" v-if="generatedImages.length">
          <div v-for="(img, i) in generatedImages" :key="i" class="img-result-card">
            <img :src="img.url || `data:image/png;base64,${img.b64_json}`" referrerpolicy="no-referrer" />
            <div class="img-meta">
              <span>{{ imgModel }} · {{ imgSize }}</span>
              <a v-if="img.url" :href="img.url" target="_blank">查看原图</a>
            </div>
          </div>
        </div>
      </div>
    </section>

    <!-- Toast -->
    <div v-if="toast.show" class="toast" :class="toast.type">{{ toast.message }}</div>
  </div>
</template>

<script>
import axios from 'axios'

const SCENE_DESCS = [
  '适合Ozon平台主图，展示手套整体外观和关键特性标注，使用火焰背景突出耐高温特性，添加醒目的功能图标和文字标注',
  '展示手套在实际焊接或工业作业场景中的使用效果，突出防护功能和专业性',
  '特写展示手套的表面纹理、缝线工艺、手掌防滑设计和双层结构细节',
  '展示手套的正面、背面、侧面和内部结构，全方位呈现产品细节和尺寸信息',
]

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
      masterPrompt: '',
      sceneDescs: SCENE_DESCS,
      // 06 营销文案
      copywriting: {},
      cwInputText: '',
      // 07 热门标签
      hotTags: {},
      // 08 图片生成
      imgModel: 'gpt-image-2',
      imgSize: '3:4',
      imgCount: 4,
      watermarkEnabled: false,
      imgGenerating: false,
      generatedImages: [],
      // 尺寸选项
      sizeOptions: ['1:1', '3:2', '2:3', '16:9', '9:16', '4:5', '3:4'],
      // Toast
      toast: { show: false, message: '', type: 'success' },
    }
  },
  computed: {
    filteredKeywords() {
      if (!this.heatFilter) return this.keywords
      return this.keywords.filter(kw => kw.heat === this.heatFilter)
    },
  },
  mounted() {
    this.loadProducts()
  },
  methods: {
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
        const title = ''
        const desc = this.productDescription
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
    async fetchScenes() {
      try {
        const res = await axios.post('/api/ai-workbench/scenes', {
          product_id: this.selectedPid, title: '', desc: this.productDescription,
        })
        if (res.data.success) {
          this.scenes = res.data
          this.masterPrompt = res.data.master_prompt || ''
        }
      } catch (e) { console.error('场景识别失败:', e) }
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

    // ---- 图片生成 ----
    async generateImages() {
      if (!this.masterPrompt.trim()) { this.showToast('请先生成场景 Prompt', 'warning'); return }
      this.imgGenerating = true
      this.generatedImages = []
      try {
        const res = await axios.post('/api/ai-workbench/generate-image', {
          prompt: this.masterPrompt,
          model: this.imgModel,
          n: this.imgCount,
          size: this.imgSize === '3:4' ? '768x1024' : this.imgSize === '4:3' ? '1024x768' : this.imgSize,
        })
        if (res.data.success) {
          this.generatedImages = res.data.images || []
          this.showToast(`成功生成 ${this.generatedImages.length} 张图片`, 'success')
        } else {
          this.showToast(res.data.error || '生成失败', 'error')
        }
      } catch (e) {
        this.showToast('图片生成失败: ' + (e.response?.data?.error || e.message), 'error')
      } finally {
        this.imgGenerating = false
      }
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

/* ===== 顶部 ===== */
.wb-header {
  display: flex; justify-content: space-between; align-items: flex-start;
  padding: 20px 24px; background: linear-gradient(135deg, #1a1a2e 0%, #16213e 100%);
  border-radius: 12px; margin-bottom: 20px;
}
.wb-title-row { display: flex; flex-direction: column; gap: 4px; }
.wb-title { font-size: 22px; color: #fff; margin: 0; font-weight: 700; }
.wb-subtitle { font-size: 12px; color: #8b8fa8; }
.wb-actions { display: flex; align-items: center; gap: 10px; }
.field.inline { display: flex; align-items: center; gap: 6px; }
.field.inline .lbl { font-size: 12px; color: #8b8fa8; white-space: nowrap; }
.field.inline .ipt { width: 260px; padding: 7px 10px; }

/* ===== Section 通用 ===== */
.wb-section {
  background: #1e1e32; border: 1px solid #2a2a40; border-radius: 12px;
  margin-bottom: 16px; overflow: hidden;
}
.sec-header {
  display: flex; align-items: center; gap: 10px;
  padding: 14px 20px; border-bottom: 1px solid #2a2a40;
}
.sec-num {
  font-size: 14px; font-weight: 800; color: #f59e0b;
  font-family: 'Courier New', monospace;
}
.sec-title { font-size: 14px; font-weight: 600; color: #e2e2f0; }
.sec-icon { font-size: 16px; margin-left: auto; }
.sec-body { padding: 16px 20px; }

/* ===== 输入控件 ===== */
.ipt {
  background: #141428; border: 1px solid #2a2a40; color: #e2e2f0;
  padding: 8px 12px; border-radius: 6px; font-size: 13px; outline: none;
  width: 100%; box-sizing: border-box;
}
.ipt:focus { border-color: #f59e0b; }
.ipt.area { resize: vertical; font-family: inherit; min-height: 60px; }
.lbl { display: block; font-size: 12px; color: #8b8fa8; margin-bottom: 6px; }

/* 按钮 */
.btn-primary {
  background: linear-gradient(135deg, #f59e0b, #d97706); border: none;
  color: #fff; padding: 9px 20px; border-radius: 8px; font-size: 13px;
  font-weight: 600; cursor: pointer; transition: opacity 0.2s;
}
.btn-primary:hover { opacity: 0.9; }
.btn-primary:disabled { opacity: 0.5; cursor: not-allowed; }
.btn-sm {
  padding: 5px 12px; border-radius: 5px; font-size: 12px; cursor: pointer;
  border: 1px solid #3a3a54; background: transparent; color: #c8c8dc; transition: all 0.2s;
}
.btn-sm:hover { border-color: #f59e0b; color: #f59e0b; }
.btn-xs {
  padding: 3px 8px; border-radius: 4px; font-size: 11px; cursor: pointer;
  border: 1px solid #3a3a54; background: transparent; color: #8b8fa8; white-space: nowrap;
}
.btn-xs:hover { border-color: #f59e0b; color: #f59e0b; }
.btn-fill { background: #f59e0b !important; color: #1a1a2e !important; border-color: #f59e0b !important; font-weight: 600; }
.btn-outline { border-color: #3a3a54; }
.btn-generate {
  width: 100%; padding: 14px; background: linear-gradient(135deg, #f59e0b, #d97706);
  border: none; color: #fff; border-radius: 8px; font-size: 16px; font-weight: 700;
  cursor: pointer; margin-top: 12px; transition: opacity 0.2s;
}
.btn-generate:hover { opacity: 0.9; }
.btn-generate:disabled { opacity: 0.5; cursor: not-allowed; }

/* ===== 03 关键词 ===== */
.kw-toolbar { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
.kw-label { font-size: 14px; font-weight: 600; color: #e2e2f0; }
.kw-count { font-size: 12px; color: #8b8fa8; }
.heat-filters { display: flex; gap: 8px; margin-bottom: 14px; }
.heat-btn {
  padding: 5px 14px; border-radius: 14px; font-size: 12px; cursor: pointer;
  border: 1px solid transparent; background: #2a2a40; color: #8b8fa8; transition: all 0.2s;
}
.heat-btn.active { border-color: #f59e0b; color: #f59e0b; background: rgba(245,158,11,0.1); }
.tag-cloud { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 14px; }
.tag {
  padding: 6px 14px; border-radius: 6px; font-size: 13px; cursor: pointer;
  border: 1px solid #3a3a54; background: #1a1a2e; color: #c8c8dc; transition: all 0.15s;
}
.tag:hover { border-color: #6366f1; }
.tag.selected { border-color: #f59e0b; background: rgba(245,158,11,0.15); color: #f59e0b; }
.tag.heat-high { border-left: 3px solid #ef4444; }
.tag.heat-medium { border-left: 3px solid #f59e0b; }
.tag.heat-low { border-left: 3px solid #6b7280; }
.kw-actions { display: flex; gap: 8px; }

/* ===== 04 产品分析 ===== */
.analysis-desc { margin-bottom: 16px; }
.analysis-grid { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 16px; }
.col-title { font-size: 12px; font-weight: 700; color: #f59e0b; margin-bottom: 8px; text-transform: uppercase; letter-spacing: 0.5px; }
.col-list { list-style: none; padding: 0; margin: 0; }
.col-list li { padding: 5px 0; font-size: 13px; color: #c8c8dc; border-bottom: 1px dashed #2a2a40; }
.style-tags { display: flex; flex-wrap: wrap; gap: 6px; }
.style-tag {
  padding: 4px 10px; border-radius: 4px; font-size: 11px;
  background: #2a2a40; color: #8b8fa8; border: 1px solid #3a3a54;
}

/* ===== 05 场景识别 ===== */
.scenes-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-bottom: 16px; }
.scene-card {
  background: #16162a; border: 1px solid #2a2a40; border-radius: 8px;
  padding: 14px; transition: border-color 0.2s;
}
.scene-card:hover { border-color: #3b82f6; }
.scene-name { font-size: 14px; font-weight: 600; color: #e2e2f0; margin-bottom: 6px; }
.scene-desc { font-size: 11px; color: #8b8fa8; line-height: 1.5; margin-bottom: 8px; }
.scene-tags { display: flex; flex-wrap: wrap; gap: 5px; }
.scene-tag {
  padding: 3px 8px; border-radius: 4px; font-size: 11px;
  background: #1e1e32; color: #6366f1; border: 1px solid #313149;
}
.prompt-box { margin-top: 12px; }

/* ===== 06 营销文案 ===== */
.cw-input-row { display: flex; gap: 8px; margin-bottom: 6px; }
.cw-input { flex: 1; }
.cw-hint { font-size: 11px; color: #6b7280; margin-bottom: 14px; }
.cw-block { margin-bottom: 16px; }
.cw-block-title { font-size: 13px; font-weight: 600; color: #f59e0b; margin-bottom: 8px; }
.cw-lang-row { display: flex; flex-direction: column; gap: 8px; }
.cw-lang-item {
  display: flex; align-items: center; gap: 8px; padding: 10px 12px;
  background: #16162a; border: 1px solid #2a2a40; border-radius: 6px;
}
.ru-item { border-color: rgba(34,197,94,0.3); }
.lang-tag {
  padding: 2px 8px; border-radius: 4px; font-size: 11px; font-weight: 700; flex-shrink: 0;
}
.lang-tag.cn { background: rgba(239,68,68,0.2); color: #ef4444; }
.lang-tag.en { background: rgba(59,130,246,0.2); color: #3b82f6; }
.lang-tag.ru { background: rgba(34,197,94,0.2); color: #22c55e; }
.cw-text { font-size: 12px; color: #c8c8dc; flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.cw-text.pre { white-space: pre-wrap; overflow: auto; max-height: 120px; line-height: 1.6; }
.desc-row .cw-lang-item { align-items: flex-start; }
.desc-row .cw-text.pre { flex: 1; min-height: 50px; }

/* ===== 07 热门标签 ===== */
.tags-bar { margin-bottom: 8px; }
.tags-list { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 10px; }
.hot-tag {
  padding: 5px 12px; border-radius: 5px; font-size: 12px;
  background: rgba(34,197,94,0.08); color: #22c55e; border: 1px solid rgba(34,197,94,0.25);
}
.tags-actions { display: flex; gap: 6px; justify-content: flex-end; }

/* ===== 08 图片生成 ===== */
.img-model-row { display: flex; align-items: center; gap: 10px; margin-bottom: 14px; }
.model-btn {
  padding: 6px 18px; border-radius: 6px; font-size: 13px; cursor: pointer;
  border: 1px solid #f59e0b; background: rgba(245,158,11,0.1); color: #f59e0b; font-weight: 600;
}
.model-btn.active { background: #f59e0b; color: #1a1a2e; }
.img-options { display: flex; gap: 24px; margin-bottom: 14px; }
.opt-group { display: flex; flex-direction: column; gap: 6px; }
.size-btns, .count-btns { display: flex; gap: 6px; }
.size-btn, .count-btn {
  padding: 6px 12px; border-radius: 5px; font-size: 12px; cursor: pointer;
  border: 1px solid #3a3a54; background: #1a1a2e; color: #8b8fa8; transition: all 0.15s;
}
.size-btn.active, .count-btn.active { border-color: #f59e0b; color: #f59e0b; background: rgba(245,158,11,0.1); }
.watermark-toggle { display: flex; align-items: center; gap: 10px; margin-bottom: 14px; }
.watermark-toggle .hint { font-size: 11px; color: #6b7280; }
.switch { position: relative; width: 40px; height: 22px; }
.switch input { opacity: 0; width: 0; height: 0; }
.slider {
  position: absolute; inset: 0; background: #3a3a54; border-radius: 22px; cursor: pointer; transition: 0.2s;
}
.slider::before {
  content: ''; position: absolute; height: 16px; width: 16px; left: 3px; bottom: 3px;
  background: #fff; border-radius: 50%; transition: 0.2s;
}
.switch input:checked + .slider { background: #f59e0b; }
.switch input:checked + .slider::before { transform: translateX(18px); }

.img-results {
  display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
  gap: 12px; margin-top: 16px;
}
.img-result-card {
  background: #16162a; border: 1px solid #2a2a40; border-radius: 8px; overflow: hidden;
}
.img-result-card img { width: 100%; aspect-ratio: 1; object-fit: cover; display: block; }
.img-meta {
  display: flex; justify-content: space-between; padding: 6px 10px;
  font-size: 11px; color: #8b8fa8;
}
.img-meta a { color: #3b82f6; text-decoration: none; }

/* ===== 空状态 & Toast ===== */
.empty-hint {
  text-align: center; padding: 30px; color: #6b7280; font-size: 13px;
  background: #16162a; border-radius: 8px; border: 1px dashed #2a2a40;
}
.toast {
  position: fixed; bottom: 30px; left: 50%; transform: translateX(-50%);
  padding: 10px 24px; border-radius: 8px; font-size: 13px; z-index: 200;
  animation: fadeIn 0.3s ease;
}
.toast.success { background: rgba(34,197,94,0.92); color: #fff; }
.toast.error { background: rgba(239,68,68,0.92); color: #fff; }
.toast.warning { background: rgba(245,158,11,0.92); color: #1a1a2e; }
.toast.info { background: rgba(59,130,246,0.92); color: #fff; }
@keyframes fadeIn { from { opacity: 0; transform: translateX(-50%) translateY(10px); } to { opacity: 1; transform: translateX(-50%) translateY(0); } }

.spin { display: inline-block; animation: spin 1s linear infinite; margin-right: 4px; }
@keyframes spin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }

/* 响应式 */
@media (max-width: 900px) {
  .analysis-grid { grid-template-columns: 1fr; }
  .scenes-grid { grid-template-columns: 1fr; }
  .wb-header { flex-direction: column; gap: 12px; }
}
</style>
