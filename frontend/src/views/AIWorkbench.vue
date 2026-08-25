<template>
  <div class="workbench">
    <!-- 顶部操作栏 -->
    <div class="wb-header">
      <div class="wb-title-row">
        <h2 class="wb-title">AI 铺品工作台</h2>
        <span class="wb-subtitle">上传图片分析 → 智能关键词 → 产品分析 → 场景识别 → 营销文案 → 热门标签 → AI 生图</span>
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
          <span class="product-count" v-if="products.length">共 {{ products.length }} 个商品</span>
          <span class="product-count muted" v-else>加载中…</span>
        </label>
        <button class="btn-primary" @click="runAll" :disabled="loading || !selectedPid">
          <span v-if="loading" class="spin">⟳</span>
          {{ loading ? 'AI 处理中...' : '一键生成全部' }}
        </button>
      </div>
    </div>

    <!-- 商品上下文 + AI 完成度 -->
    <div class="wb-status" v-if="selectedPid" :class="{ complete: completedCount === 7 }">
      <div class="ws-left">
        <span class="ws-dot" :class="{ on: selectedProduct }"></span>
        <span class="ws-name">{{ selectedProduct ? (selectedProduct.title_cn || selectedProduct.title_ru || '未命名') : '' }}</span>
        <span class="ws-meta">#{{ selectedPid }}</span>
        <span class="ws-ref" v-if="refCount">· {{ refCount }} 张参考图</span>
      </div>
      <div class="ws-right">
        <span class="ws-next" v-if="workflowSnapshot?.next_action">
          下一步：{{ workflowSnapshot.next_action.label }}
        </span>
        <div class="ws-progress-bar" :title="`已完成 ${completedCount} / 7 个步骤`">
          <div class="ws-progress-fill" :style="{ width: progressPct + '%' }"></div>
        </div>
        <span class="ws-progress-text">
          {{ completedCount }}/7 完成
          <em v-if="completedCount === 7">· 全部搞定 🎉</em>
        </span>
      </div>
    </div>

    <!-- 空状态：未选商品 -->
    <div class="wb-empty" v-else>
      <div class="we-icon">🛒</div>
      <h3 class="we-title">选择一个商品，开始 AI 铺品</h3>
      <p class="we-desc">从右上角或下方选择商品后，工作台会按七步帮你完成铺品：上传分析 → 关键词 → 产品分析 → 场景识别 → 营销文案 → 热门标签 → AI 生图。</p>
      <div class="we-select">
        <select v-model.number="selectedPid" @change="onSelectProduct" class="ipt">
          <option :value="null">-- 从商品库选择 --</option>
          <option v-for="p in products" :key="p.id" :value="p.id">
            #{{ p.id }} {{ (p.title_cn || p.title_ru || '未命名').slice(0, 50) }}
          </option>
        </select>
      </div>
    </div>

    <!-- 步骤导航（吸顶） -->
    <nav class="wb-steps">
      <button
        v-for="s in steps" :key="s.key"
        class="wb-step"
        :class="{ active: activeStep === s.key, done: stepDone[s.key] }"
        @click="scrollToStep(s.key)"
      >
        <span class="ws-num">{{ s.num }}</span>
        <span class="ws-label">{{ s.label }}</span>
        <span class="ws-check" v-if="stepDone[s.key]">✓</span>
      </button>
      <div class="ws-nav-progress" :title="`总进度 ${progressPct}%`">
        <div class="ws-nav-fill" :style="{ width: progressPct + '%' }"></div>
      </div>
    </nav>

    <!-- ===== 01 - 上传图片 · AI 分析（工作台第一步） ===== -->
    <section class="wb-section" id="upload-analyze" :class="{ 'is-done': stepDone['upload-analyze'] }">
      <div class="sec-header">
        <span class="sec-num">01</span>
        <span class="sec-title">上传图片 · AI 分析</span>
        <span class="sec-icon">📷</span>
      </div>
      <div class="sec-body">
        <p class="step-hint">第一步：上传产品图片 → AI 看图分析卖点/风格/人群 → 自动生成场景与生图 Prompt（供后续步骤使用）</p>

        <!-- 参考图上传 -->
        <div class="ref-upload">
          <label class="ref-pick">
            <input type="file" accept="image/*" multiple :disabled="analyzing"
                   @change="onAnalyzeFiles" hidden />
            <span class="ref-pick-btn">+ 上传产品图片（≤5 张）</span>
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
                      @click="analyzeInterface = 'opus'">AI 模型深度分析</button>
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
          {{ analyzing ? 'AI 分析中…' : '上传并 AI 分析产品' }}
        </button>

        <!-- 分析进度条 -->
        <div class="analyze-progress" v-if="analyzing">
          <div class="ap-bar">
            <div class="ap-fill" :style="{ width: analyzeProgress + '%' }"></div>
          </div>
          <div class="ap-text">{{ analyzeProgress }}%</div>
        </div>

        <!-- 分析结果 -->
        <div class="analyze-result" v-if="imageAnalysis">
          <div class="ar-head">
            <span class="ar-head-title">AI 图片分析结果</span>
            <button class="btn-xs" @click="showAnalysisJson = !showAnalysisJson">
              {{ showAnalysisJson ? '隐藏原始 JSON' : '查看原始 JSON' }}
            </button>
          </div>
          <pre class="ar-json" v-if="showAnalysisJson">{{ JSON.stringify(imageAnalysis, null, 2) }}</pre>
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
            <button class="btn-sm btn-primary" @click="useAnalysisPrompt">填入生图 Prompt →</button>
          </div>
          <p class="ar-model" v-if="imageAnalysis.model">
            分析模型：{{ imageAnalysis.model }}（参考图已转化为生图 Prompt，实现图→生图驱动）
          </p>
          <p class="ar-next" v-if="imageAnalysis.seed_prompt">
            ✓ 已自动联动「02 智能关键词」（全选）与「04 场景识别」，可直接在下方选择场景生成最终 Prompt
          </p>
        </div>
        <div class="analyze-empty" v-else-if="!analyzing">
          <p class="empty-hint">尚未分析。上传产品图片后点击「上传并 AI 分析产品」，系统会自动提炼卖点并联动场景识别。</p>
        </div>
      </div>
    </section>

    <!-- ===== 03 - KEYWORDS / 智能关键词 ===== -->
    <section class="wb-section" id="keywords" :class="{ 'is-done': stepDone['keywords'] }">
      <div class="sec-header">
        <span class="sec-num">02</span>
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

    <!-- ===== 03 - ANALYSIS / 产品卖点精炼 ===== -->
    <section class="wb-section" id="analyze" :class="{ 'is-done': stepDone['analyze'] }">
      <div class="sec-header">
        <span class="sec-num">03</span>
        <span class="sec-title">SELLING POINTS / 产品卖点精炼</span>
        <span class="sec-icon">📋</span>
      </div>
      <div class="sec-body">
        <p class="step-hint">基于商品信息提炼核心卖点，用于后续营销文案与图片卖点叠加。重复内容已在「01 上传分析」中展示。</p>
        <div class="analysis-desc">
          <label class="lbl">产品描述（可编辑，会传给 05 营销文案）</label>
          <textarea v-model="productDescription" rows="3" class="ipt area" placeholder="AI 生成的产品描述将显示在这里，也可手动编辑..."></textarea>
        </div>
        <div class="analysis-points" v-if="analysis.selling_points?.length">
          <div class="col-title">核心卖点（去重后）</div>
          <ul class="col-list selling-list">
            <li v-for="(p, i) in analysis.selling_points" :key="i">
              <span class="sp-marker">{{ i + 1 }}</span>
              <span class="sp-text">{{ p }}</span>
            </li>
          </ul>
        </div>
        <div class="analysis-points" v-else-if="analysis.features?.length">
          <div class="col-title">核心卖点</div>
          <ul class="col-list selling-list">
            <li v-for="(f, i) in analysis.features.slice(0, 5)" :key="i">
              <span class="sp-marker">{{ i + 1 }}</span>
              <span class="sp-text">{{ f }}</span>
            </li>
          </ul>
        </div>
        <div v-else class="empty-hint">等待产品卖点提炼...</div>
      </div>
    </section>

    <!-- ===== 05 - SCENES / 场景识别 ===== -->
    <section class="wb-section" id="scenes" :class="{ 'is-done': stepDone['scenes'] }">
      <div class="sec-header">
        <span class="sec-num">04</span>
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
          <label class="lbl">生成描述 (Prompt) — 供「07 AI 生图」使用</label>
          <textarea v-model="imgPrompt" rows="3" class="ipt area" placeholder="场景识别后将自动生成 Prompt，也可手动编辑..."></textarea>
        </div>
      </div>
    </section>

    <!-- ===== 营销文案 ===== -->
    <section class="wb-section" id="copywriting" :class="{ 'is-done': stepDone['copywriting'] }">
      <div class="sec-header">
        <span class="sec-num">05</span>
        <span class="sec-title">营销文案（显示在图片上）</span>
      </div>
      <div class="sec-body">
        <div class="cw-input-row">
          <input v-model="cwInputText" class="ipt cw-input" placeholder='例如：НОВИНКА! ХИТ ПРОДАЖ! БЕСПЛАТНАЯ ДОСТАВКА（中文也可，出图前自动转俄文）'>
          <button class="btn-sm btn-primary" @click="translateCwInput" :disabled="!cwInputText.trim()">转俄文</button>
        </div>
        <p class="cw-hint">出图前会自动把中文文案本地化成地道俄文，再要求模型「逐字照抄渲染」（请勿输入价格、折扣等具体数值）</p>

        <div class="cw-block" v-if="copywriting.title_cn || copywriting.title_en || copywriting.title_ru">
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
    <section class="wb-section" id="tags" :class="{ 'is-done': stepDone['tags'] }">
      <div class="sec-header">
        <span class="sec-num">06</span>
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
      <!-- 沉淀到商品：把 06 文案 + 07 标签写入商品表（俄语标题/描述/标签 + 中文审核） -->
      <div class="save-to-product" v-if="selectedPid">
        <button class="btn-save" @click="saveToProduct" :disabled="savingProduct">
          <span v-if="savingProduct" class="spin">⟳</span>
          {{ savingProduct ? '保存中...' : '保存俄语信息到商品属性' }}
        </button>
        <button class="btn-save btn-save-go" @click="saveToProductAndGo" :disabled="savingProduct">
          <span v-if="savingProduct" class="spin">⟳</span>
          {{ savingProduct ? '保存中...' : '保存并打开上架页 →' }}
        </button>
        <span class="save-hint">将 05 俄语简介、06 俄语标签 写入商品 #{{ selectedPid }}，打开上架页即显示在「俄语描述 / 俄语关键词」属性中</span>
      </div>
    </section>

    <!-- ===== 08 AI 生图（简化版：Prompt + 模型 + 尺寸 + 数量） ===== -->
    <section class="wb-section" id="image-gen" :class="{ 'is-done': stepDone['image-gen'] }">
      <div class="sec-header">
        <span class="sec-num">07</span>
        <span class="sec-title">AI 生图</span>
        <span class="model-badge">Visionary · {{ imgModel }}</span>
      </div>

      <!-- 生图花费对账：看清花在哪、省在哪（零额度读取） -->
      <div class="cost-report" v-if="costReport && costReport.total_events">
        <div class="cr-head">
          <span class="cr-ico">💰</span>
          <span class="cr-title">生图花费对账</span>
          <span class="cr-spent" :class="{ on: costReport.has_spent }">
            {{ costReport.has_spent ? '已花额度' : '未花钱' }}
          </span>
        </div>
        <div class="cr-body">
          <div class="cr-item" v-if="costReport.generate_events">
            <span class="cr-num">{{ costReport.generate_events }}</span>
            <span class="cr-label">真实生图 ({{ costReport.generate_images }}张)</span>
          </div>
          <div class="cr-item" v-if="costReport.cache_hits">
            <span class="cr-num">{{ costReport.cache_hits }}</span>
            <span class="cr-label">缓存复用 (省{{ costReport.cache_saved_images }}张)</span>
          </div>
          <div class="cr-item" v-if="costReport.precheck_blocks">
            <span class="cr-num">{{ costReport.precheck_blocks }}</span>
            <span class="cr-label">预检拦截 (未花)</span>
          </div>
          <div class="cr-item" v-if="costReport.failed_events">
            <span class="cr-num warn">{{ costReport.failed_events }}</span>
            <span class="cr-label">失败</span>
          </div>
          <div class="cr-item" v-if="costReport.last_duration_ms">
            <span class="cr-num">{{ costReport.last_duration_ms }}ms</span>
            <span class="cr-label">最近耗时</span>
          </div>
        </div>
        <div class="cr-msg" v-if="costReport.message">{{ costReport.message }}</div>
        <div class="cr-quota" v-if="costReport.quota_exhausted_hits">
          ⚠ 检测到 {{ costReport.quota_exhausted_hits }} 次额度耗尽，请充值 visionary 后重试
        </div>
      </div>

      <div class="sec-body">
        <!-- 卡片 1：画面内容（Prompt + 俄语叠加） -->
        <div class="gen-card">
          <div class="gen-card-title"><span class="gc-ico">🎨</span> 画面内容</div>

          <div class="prompt-box">
            <label class="lbl">画面描述 Prompt（场景识别完成后自动填入，可编辑）</label>
            <textarea v-model="imgPrompt" rows="3" class="ipt area" placeholder="描述想要生成的图片，如：焊接手套特写，工业风背景，专业产品摄影..."></textarea>
          </div>

          <!-- 俄语卖点/标签自动叠加到图片上 -->
          <div class="overlay-card" :class="{ on: imgOverlayEnabled }">
            <div class="overlay-top">
              <label class="overlay-switch">
                <input type="checkbox" v-model="imgOverlayEnabled" />
                <span class="os-track"><span class="os-dot"></span></span>
                <span class="os-text">自动叠加俄语卖点 / 标签到图片</span>
              </label>
              <div class="overlay-sources" v-if="autoOverlayText">
                <span class="src-chip">05 俄语标题·描述</span>
                <span class="src-chip">06 俄语标签</span>
              </div>
            </div>

            <div class="overlay-empty" v-if="!autoOverlayText">
              先生成 <b>05 营销文案</b> 和 <b>06 热门标签</b>，系统会自动把俄语文字填进来
            </div>

            <div class="overlay-content" v-if="imgOverlayEnabled">
              <div class="overlay-preview">
                <div class="op-head">
                  <span class="op-label">将渲染到图片上的俄语文字</span>
                  <span class="op-count">{{ effectiveOverlayText.length }} 字</span>
                </div>
                <div class="op-text">{{ effectiveOverlayText || '（暂无，先完成 05/06 或手动输入）' }}</div>
              </div>
              <textarea v-model="imgOverlayCustom" rows="2" class="ipt area"
                placeholder="可追加自定义俄语，如：БЕСПЛАТНАЯ ДОСТАВКА · НОВИНКА"></textarea>
            </div>
          </div>
        </div>

        <!-- 卡片 2：生成参数 -->
        <div class="gen-card">
          <div class="gen-card-title"><span class="gc-ico">⚙️</span> 生成参数</div>

          <div class="gen-options-simple">
            <div class="opt-group">
              <span class="lbl">生成模型</span>
              <div class="pill-btns">
                <button v-for="m in imgModels" :key="m.value"
                        :class="['pill-btn', { active: imgModel === m.value }]"
                        @click="imgModel = m.value">{{ m.label }}</button>
              </div>
            </div>

            <div class="opt-group">
              <span class="lbl">图片尺寸</span>
              <div class="pill-btns">
                <button v-for="s in sizeOptions" :key="s.value"
                        :class="['pill-btn', { active: imgSize === s.value }]"
                        @click="imgSize = s.value">{{ s.label }}</button>
              </div>
            </div>

            <div class="opt-group">
              <span class="lbl">生成数量</span>
              <div class="pill-btns">
                <button v-for="n in [1, 2, 3, 4]" :key="n"
                        :class="['pill-btn', { active: imgCount === n }]"
                        @click="imgCount = n">{{ n }} 张</button>
              </div>
            </div>

            <div class="opt-group">
              <span class="lbl">真实度</span>
              <div class="pill-btns">
                <button v-for="f in fidelityOptions" :key="f.value"
                        :class="['pill-btn', { active: imgFidelity === f.value }]"
                        :title="f.hint"
                        @click="imgFidelity = f.value">{{ f.label }}</button>
              </div>
            </div>
          </div>

          <label class="verify-toggle">
            <input type="checkbox" v-model="imgVerify" :disabled="!referenceImages.length" />
            <span>
              生成后自动一致性质检
              <em v-if="referenceImages.length">（不像原产品会按修正建议自动重生成一次，耗时 +20~40 秒）</em>
              <em v-else class="muted">（需先选择带原图的商品）</em>
            </span>
          </label>

          <div class="gen-actions">
            <button class="btn-generate" @click="generateImages"
                    :disabled="imgGenerating || !imgPrompt.trim()">
              <span v-if="imgGenerating" class="spin">⟳</span>
              {{ imgGenerating ? genProgressText : (selectedPid ? '生成并存入商品图库' : 'AI 生图') }}
            </button>
            <button class="btn-preview" @click="previewPrompt"
                    v-if="selectedPid" :disabled="previewing"
                    title="查看实际发给生图模型的 prompt，确认商品标题/品牌名没被喂进去。不调用生图接口，不消耗额度">
              <span v-if="previewing" class="spin">⟳</span>
              {{ previewing ? '读取中...' : '预览 Prompt（不耗额度）' }}
            </button>
          </div>
        </div>

        <!-- Prompt 预览：零成本验证「商品标题是否已被隔离」——失真治理的核心检查点 -->
        <div class="prompt-preview" v-if="promptPreview">
          <div class="pp-head">
            <span class="pp-flag" :class="promptOk ? 'ok' : 'bad'">
              {{ promptOk ? '标题已隔离' : '存在失真风险' }}
            </span>
            <span class="pp-msg">{{ promptPreview.message }}</span>
            <button class="btn-xs" @click="promptPreview = null">收起</button>
          </div>
          <div class="pp-row">
            <span>实际模型 <b>{{ promptPreview.model }}</b></span>
            <span v-if="promptPreview.model_switched_from" class="pp-switch">
              已自动从 {{ promptPreview.model_switched_from }} 升级（产品保持力更强）
            </span>
            <span>参考图 {{ promptPreview.reference_count }} 张</span>
            <span class="muted">{{ promptPreview.resolution_note }}</span>
          </div>
          <div class="pp-title">
            污染源 · 原始标题：<code>{{ promptPreview.raw_title }}</code>
          </div>
          <div class="pp-item" v-for="(p, i) in promptPreview.prompts" :key="i">
            <div class="pp-item-head">
              <b>{{ p.label }}</b>
              <span class="pp-badge" :class="p.title_isolated ? 'ok' : 'bad'">
                {{ p.title_isolated ? '无标题泄漏' : '泄漏：' + p.title_leak.join(' / ') }}
              </span>
              <span class="muted">{{ p.length }} 字符</span>
            </div>
            <pre class="pp-prompt">{{ p.prompt }}</pre>
          </div>
        </div>

        <!-- 生图失败归因提示（额度/参数/超时），替代笼统的「生成失败」 -->
        <div class="gen-error" v-if="genError">
          <b>{{ genErrorTitle }}</b>
          <div class="gen-error-hint">{{ genError.hint || genError.error }}</div>
          <div class="gen-error-detail" v-if="genError.error_detail">{{ genError.error_detail }}</div>
        </div>

        <!-- 质检汇总 -->
        <div class="qc-summary" v-if="qcSummary">
          <span class="qc-chip" :class="qcSummary.avg_score >= 75 ? 'ok' : (qcSummary.avg_score >= 60 ? 'warn' : 'bad')">
            一致性均分 {{ qcSummary.avg_score }}
          </span>
          <span class="qc-text">
            已检 {{ qcSummary.checked }} 张 · 达标 {{ qcSummary.passed }} · 不达标 {{ qcSummary.failed }}
            （阈值 {{ qcSummary.min_score }}）
          </span>
        </div>

        <!-- 结果区 -->
        <div class="img-results" v-if="generatedImages.length">
          <div v-for="(img, i) in generatedImages" :key="i"
               class="img-result-card" :class="qcClass(img)">
            <img :src="imgSrc(img)" referrerpolicy="no-referrer" />
            <span v-if="img.qc_score !== undefined && img.qc_score !== null"
                  class="qc-badge" :class="qcClass(img)"
                  :title="(img.qc_issues && img.qc_issues.length) ? img.qc_issues.join('；') : '与原产品一致'">
              一致性 {{ img.qc_score }}
            </span>
            <div class="img-meta">
              <span>{{ selectedPid ? '已入库 · OSS' : imgSize }}</span>
              <div class="img-ops">
                <button class="btn-xs" @click="verifyOne(img, i)"
                        v-if="referenceImages.length" :disabled="img.verifying">
                  {{ img.verifying ? '检测中' : '复检' }}
                </button>
                <button class="btn-xs" @click="downloadImage(img, i)">下载</button>
                <a v-if="img.url" :href="img.url" target="_blank" class="img-link">原图</a>
              </div>
            </div>
            <div class="qc-issues" v-if="img.qc_issues && img.qc_issues.length">
              {{ img.qc_issues.slice(0, 2).join('；') }}
            </div>
          </div>
        </div>
        <div class="gen-meta" v-if="selectedPid">
          <span class="gen-meta-tag" v-if="referenceImages.length">已加载 {{ referenceImages.length }} 张参考图（保持产品一致）</span>
          <span class="gen-meta-tag warning" v-else>未找到参考图，生成结果可能与原产品不一致</span>
          <span class="gen-meta-tag">{{ fidelityLabel }}</span>
        </div>
        <div class="result-actions" v-if="generatedImages.length && selectedPid">
          <router-link to="/products" class="btn-sm btn-outline">查看商品库图库</router-link>
          <button class="btn-sm btn-primary" @click="goToListingWithRefresh">去上架审核（刷新图库）→</button>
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
      // 06 营销文案
      copywriting: {},
      cwInputText: '',
      // 07 热门标签
      hotTags: {},
      // 08 AI 生图（简化版：模型 / 尺寸 / 数量 + Prompt）
      imgPrompt: '',
      imgCount: 1,
      imgSize: '1:1',
      imgModel: 'gpt-image-2',
      referenceImages: [], // 当前选中商品的原始采集图 URL，用于图生图保持产品一致
      imgModels: [
        { label: 'GPT-Image-2', value: 'gpt-image-2' },
        { label: 'Nano Banana Pro', value: 'nano-banana-pro' },
        { label: 'Nano Banana Pro-CL', value: 'nano-banana-pro-cl' },
        { label: 'Nano Banana 2-Lite', value: 'nano-banana-2-lite' },
      ],
      sizeOptions: [
        { label: '1:1', value: '1:1' },
        { label: '3:2', value: '3:2' },
        { label: '2:3', value: '2:3' },
        { label: '16:9', value: '16:9' },
        { label: '9:16', value: '9:16' },
        { label: '4:3', value: '4:3' },
        { label: '3:4', value: '3:4' },
      ],
      fidelityOptions: [
        { label: '严格还原', value: 'strict', hint: '产品必须像素级还原，禁止出现人物/虚构道具，适合主图与详情图' },
        { label: '标准', value: 'balanced', hint: '产品保持一致，允许换背景、光线与角度' },
        { label: '创意场景', value: 'creative', hint: '允许场景化演绎，仅保证品类与主色一致，适合营销氛围图' },
      ],
      imgFidelity: 'strict',
      imgVerify: true,
      // 俄语卖点/标签自动叠加到生图 prompt
      imgOverlayEnabled: true,
      imgOverlayCustom: '',
      qcSummary: null,
      imgGenerating: false,
      generatedImages: [],
      costReport: null,   // 生图花费对账（GET /api/ai-workbench/cost-report）
      savingProduct: false,
      // Prompt 预览（零额度自查：确认商品标题/品牌名没被喂给模型）
      previewing: false,
      promptPreview: null,
      genError: null,   // {error_type, error, hint, error_detail}
      workflowSnapshot: null,
      checkpointSaveTimer: null,
      _checkpointCompletedSteps: [],
      // 08-1 智能图片分析（Vision → 生图提示词）
      analyzeImages: [],        // 参考图 base64 列表（≤5）
      autoLoadingImages: false, // 防止选择商品时自动带图并发重复
      analyzeInterface: 'default',  // default | opus
      seedKeywords: '',
      analyzing: false,
      analyzeProgress: 0,       // 0-100 分析进度条
      showAnalysisJson: false,  // 查看原始 JSON
      imageAnalysis: null,      // {features, target_audience, style_tags, seed_prompt, description}
      // Toast
      toast: { show: false, message: '', type: 'success' },
      // UI 优化：步骤导航 + 完成度
      steps: [
        { key: 'upload-analyze', num: '01', label: '上传分析' },
        { key: 'keywords', num: '02', label: '关键词' },
        { key: 'analyze', num: '03', label: '产品分析' },
        { key: 'scenes', num: '04', label: '场景识别' },
        { key: 'copywriting', num: '05', label: '营销文案' },
        { key: 'tags', num: '06', label: '热门标签' },
        { key: 'image-gen', num: '07', label: 'AI 生图' },
      ],
      activeStep: 'upload-analyze',
    }
  },
  computed: {
    filteredKeywords() {
      if (!this.heatFilter) return this.keywords
      return this.keywords.filter(kw => kw.heat === this.heatFilter)
    },
    fidelityLabel() {
      const f = this.fidelityOptions.find(x => x.value === this.imgFidelity)
      return f ? `真实度：${f.label}` : ''
    },
    // 只有「标题已隔离 + 确实带了参考图」才算真正规避了失真
    promptOk() {
      const p = this.promptPreview
      return !!(p && p.title_isolated && p.reference_count > 0)
    },
    genErrorTitle() {
      const map = {
        quota: '生图额度已用尽（账号问题，非参数问题）',
        invalid_param: '生图参数被模型拒绝',
        timeout: '生图任务超时',
        auth: '生图 API Key 无效',
      }
      return map[this.genError?.error_type] || '生成失败'
    },
    genProgressText() {
      return this.imgVerify && this.referenceImages.length
        ? '生成 + 一致性质检中（约 60~150 秒）...'
        : '生成中（约 30~90 秒）...'
    },
    // UI 优化：各步骤完成度 + 选中商品摘要
    stepDone() {
      return {
        'upload-analyze': !!this.imageAnalysis,
        'keywords': this.selectedKeywords.length > 0,
        'analyze': !!(this.analysis && this.analysis.features && this.analysis.features.length),
        'scenes': !!(this.scenes && this.scenes.scenes),
        'copywriting': !!(this.copywriting && this.copywriting.title_cn),
        'tags': !!(this.hotTags && this.hotTags.tags),
        'image-gen': this.generatedImages.length > 0,
      }
    },
    completedCount() {
      return Object.values(this.stepDone).filter(Boolean).length
    },
    progressPct() {
      return Math.round((this.completedCount / 7) * 100)
    },
    selectedProduct() {
      return this.products.find(p => p.id === this.selectedPid) || null
    },
    refCount() {
      return this.referenceImages.length
    },
    // 自动聚合可叠加到图片上的俄语卖点/标签
    autoOverlayText() {
      const parts = []
      const cw = this.copywriting || {}
      if (cw.title_ru) parts.push(cw.title_ru)
      if (cw.desc_ru) {
        const short = cw.desc_ru.split(/[.!?。！？\n]/).filter(s => s.trim()).slice(0, 2).join('. ')
        if (short) parts.push(short)
      }
      if (this.hotTags && this.hotTags.tags) {
        const ruTags = this.hotTags.tags.map(t => t.ru).filter(Boolean).slice(0, 5)
        if (ruTags.length) parts.push(ruTags.join(' · '))
      }
      return parts.join(' | ')
    },
    // 最终实际叠加的文字（用户可追加自定义）
    effectiveOverlayText() {
      const base = this.imgOverlayEnabled ? this.autoOverlayText : ''
      const custom = (this.imgOverlayCustom || '').trim()
      if (!base && !custom) return ''
      if (!custom) return base
      if (!base) return custom
      return base + ' | ' + custom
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
    this.loadSettings()
    this.$nextTick(() => this.setupStepSpy())
  },
  // keep-alive 缓存页二次进入时 mounted 不再触发，用 activated 兜底
  activated() {
    this.applyPid(this.$route.query.pid)
  },
  methods: {
    applyPid(pid) {
      const id = parseInt(pid, 10)
      if (!id || id === this.selectedPid) return
      const apply = () => {
        this.selectedPid = id
        this.onSelectProduct()
      }
      if (this.products.length) {
        if (this.products.some(p => p.id === id)) {
          apply()
        } else {
          // URL 带过来的商品可能不在当前分页/列表里，单独兜底拉取
          this.ensureProductInList(id).then(ok => ok && apply())
        }
      } else {
        this.loadProducts().then(() => {
          if (this.products.some(p => p.id === id)) {
            apply()
          } else {
            this.ensureProductInList(id).then(ok => ok && apply())
          }
        })
      }
    },
    async loadProducts() {
      try {
        const res = await axios.get('/api/products?page_size=100')
        const items = res.data?.items || []
        this.products = items
        console.log('[AIWorkbench] 加载商品:', items.length, '个')
      } catch (e) {
        console.error('加载商品失败:', e)
        this.showToast('商品列表加载失败，请刷新页面重试', 'error')
      }
    },
    async loadSettings() {
      try {
        const res = await axios.get('/api/settings')
        const m = res.data?.image_model
        if (m && this.imgModels.some(x => x.value === m)) {
          this.imgModel = m   // 尊重「系统设置」里配置的默认生图模型
        }
      } catch (e) {
        console.error('加载设置失败:', e)
      }
    },
    async onSelectProduct() {
      if (!this.selectedPid) return
      // 切换商品时清空上次的分析结果，避免串到别的商品上
      this.imageAnalysis = null
      this.analysis = {}
      this.scenes = {}
      this.copywriting = {}
      this.hotTags = {}
      this.keywords = []
      this.selectedKeywords = []
      this.generatedImages = []
      this.imgPrompt = ''
      this.workflowSnapshot = null
      const p = this.products.find(x => x.id === this.selectedPid)
      if (p) {
        this.productDescription = p.description_ru || p.description_cn || p.title_cn || ''
        this.cwInputText = p.title_ru || p.title_cn || ''
        // 回载已保存的图片分析结果（之前在 05 跑过并保存过），让用户能看到/复用
        if (p.image_analysis && Object.keys(p.image_analysis).length) {
          this.imageAnalysis = p.image_analysis
        }
        // 回载已生成的 AI 图（避免花钱重生成）：商品库里 source=ai 的图直接显示到 07 区
        this.restoreGeneratedImages(p)
        // 回载已保存的俄语文案/标签（05/06 区），避免重复调用模型
        this.restoreCopywriting(p)
        // 提取商品原始采集图作为生图参考（跳过 AI 图和非法 URL）
        this.referenceImages = this.extractProductReferenceImages(p)
        // 切换商品时清空 01 分析区，避免旧商品图残留；再自动带入新商品采集图
        this.analyzeImages = []
        await this.loadWorkbenchState(this.selectedPid)
        this.autoLoadProductImages(p)
        await this.loadWorkflow(this.selectedPid)
        this.loadCostReport(this.selectedPid)   // 进工作台即拉取生图花费对账
      } else {
        this.referenceImages = []
      }
    },
    async loadWorkbenchState(productId) {
      try {
        const res = await axios.get(`/api/ai-workbench/state/${productId}`)
        if (!res.data || res.data.success === false) return
        const state = res.data
        if (Array.isArray(state.selected_keywords)) this.selectedKeywords = state.selected_keywords
        if (Array.isArray(state.completed_steps)) {
          // 结果对象优先恢复；completed_steps 只作为兼容旧检查点的提示。
          this._checkpointCompletedSteps = state.completed_steps
        }
        if (state.image_analysis) this.imageAnalysis = state.image_analysis
        if (state.scenes) this.scenes = state.scenes
        if (state.copywriting) this.copywriting = state.copywriting
        if (Array.isArray(state.tags) && state.tags.length) this.hotTags = { tags: state.tags }
        if (typeof state.img_prompt === 'string' && state.img_prompt) this.imgPrompt = state.img_prompt
        // 08 生图参数回载：只用「确实保存过的值」覆盖，避免新商品被默认值覆盖系统设置
        if (state.img_model) this.imgModel = state.img_model
        if (state.img_size) this.imgSize = state.img_size
        if (state.img_fidelity) this.imgFidelity = state.img_fidelity
        if (typeof state.img_count === 'number') this.imgCount = state.img_count
        if (typeof state.img_verify === 'boolean') this.imgVerify = state.img_verify
        if (typeof state.selected_scene === 'number') this.selectedScene = state.selected_scene
        if (Array.isArray(state.keywords) && state.keywords.length) this.keywords = state.keywords
        if (typeof state.img_overlay_enabled === 'boolean') this.imgOverlayEnabled = state.img_overlay_enabled
        if (state.img_overlay_custom) this.imgOverlayCustom = state.img_overlay_custom
        this.showToast('已恢复上次 AI 工作台进度', 'info')
      } catch (e) {
        console.warn('加载 AI 工作台检查点失败:', e)
      }
    },
    async loadWorkflow(productId) {
      try {
        const res = await axios.get(`/api/products/${productId}/workflow`)
        this.workflowSnapshot = res.data
      } catch (e) {
        console.warn('加载商品 workflow 失败:', e)
      }
    },
    async loadCostReport(productId) {
      if (!productId) return
      try {
        const res = await axios.get(`/api/ai-workbench/cost-report?product_id=${productId}`)
        if (res.data && res.data.success) this.costReport = res.data
      } catch (e) {
        console.warn('加载生图花费对账失败:', e)
      }
    },
    checkpointPayload() {
      return {
        completed_steps: Object.entries(this.stepDone).filter(([, done]) => done).map(([key]) => key),
        selected_keywords: this.selectedKeywords,
        image_analysis: this.imageAnalysis || null,
        scenes: this.scenes && Object.keys(this.scenes).length ? this.scenes : null,
        copywriting: this.copywriting && Object.keys(this.copywriting).length ? this.copywriting : null,
        tags: this.hotTags?.tags || [],
        img_prompt: this.imgPrompt || '',
        // 08 生图参数：切商品/刷新后恢复，避免重新选模型/尺寸/保真度/数量
        img_model: this.imgModel,
        img_size: this.imgSize,
        img_fidelity: this.imgFidelity,
        img_count: this.imgCount,
        img_verify: this.imgVerify,
        selected_scene: (typeof this.selectedScene === 'number') ? this.selectedScene : null,
        keywords: this.keywords && this.keywords.length ? this.keywords : [],
        img_overlay_enabled: this.imgOverlayEnabled,
        img_overlay_custom: this.imgOverlayCustom || '',
      }
    },
    async saveWorkbenchState() {
      if (!this.selectedPid) return
      try {
        const res = await axios.put(`/api/ai-workbench/state/${this.selectedPid}`, this.checkpointPayload())
        if (res.data?.workflow) this.workflowSnapshot = res.data.workflow
      } catch (e) {
        console.warn('保存 AI 工作台检查点失败:', e)
      }
    },
    queueCheckpointSave() {
      clearTimeout(this.checkpointSaveTimer)
      this.checkpointSaveTimer = setTimeout(() => this.saveWorkbenchState(), 300)
    },
    // 从商品库回载已生成的 AI 图到 07 区（这些图已上传 OSS、已花钱，不应重生成）
    restoreGeneratedImages(p) {
      if (!p || !p.images) return
      let imgs = p.images
      if (typeof imgs === 'string') {
        try { imgs = JSON.parse(imgs) } catch (e) { return }
      }
      if (!Array.isArray(imgs)) return
      const aiImgs = imgs
        .filter(img => img && img.source === 'ai' && img.url)
        .map(img => ({ url: img.url, qc_score: img.qc_score, qc_verdict: img.qc_verdict }))
      if (aiImgs.length) {
        this.generatedImages = aiImgs
        this.showToast(`已回载 ${aiImgs.length} 张已生成的图片（无需重新花钱）`, 'info')
      }
    },
    // 从商品库回载已保存的俄语文案/标签到 05/06 区
    restoreCopywriting(p) {
      if (!p) return
      const cw = { ...(this.copywriting || {}) }
      let restored = false
      if (p.title_ru) { cw.title_ru = p.title_ru; restored = true }
      if (p.title_ru_cn) { cw.title_cn = p.title_ru_cn; restored = true }
      if (p.description_ru) { cw.desc_ru = p.description_ru; restored = true }
      if (p.description_ru_cn) { cw.desc_cn = p.description_ru_cn; restored = true }
      if (restored) this.copywriting = cw
      // 标签：把已保存的 keywords 解析成 hotTags 展示
      if (p.keywords && (!this.hotTags || !this.hotTags.tags || !this.hotTags.tags.length)) {
        const ruArr = String(p.keywords).split(',').map(s => s.trim()).filter(Boolean)
        if (ruArr.length) {
          this.hotTags = { tags: ruArr.map(ru => ({ ru, cn: '' })) }
          restored = true
        }
      }
    },
    extractProductReferenceImages(p) {
      if (!p || !p.images) return []
      let imgs = p.images
      if (typeof imgs === 'string') {
        try { imgs = JSON.parse(imgs) } catch (e) { return [] }
      }
      if (!Array.isArray(imgs)) return []
      // 只拿原始采集图；AI 生成图/参考图不重复进入参考池
      return imgs.filter(img => typeof img === 'string' || (img.source && img.source !== 'ai'))
        .map(img => (typeof img === 'string' ? img : img.url))
        .filter(url => typeof url === 'string' && url.startsWith('http'))
    },

    // 如果列表里缺少某个 pid（例如从商品库跳转过来但分页未加载），单独拉取并补进列表
    async ensureProductInList(pid) {
      try {
        const res = await axios.get(`/api/products/${pid}`)
        const p = res.data
        if (p && p.id) {
          if (!this.products.some(x => x.id === p.id)) {
            this.products.push(p)
          }
          return true
        }
      } catch (e) {
        console.error('兜底加载商品失败:', e)
      }
      return false
    },

    // 选择商品后，自动把原始采集图下载并填充到 01 分析区
    async autoLoadProductImages(p) {
      if (this.autoLoadingImages) return
      const urls = this.extractProductReferenceImages(p).slice(0, 5)
      if (!urls.length) return
      this.autoLoadingImages = true
      const startPid = this.selectedPid
      const loaded = []
      try {
        for (const url of urls) {
          try {
            const b64 = await this.urlToBase64(url)
            // 加载过程中用户切换了商品，就放弃旧图，避免串图
            if (this.selectedPid !== startPid) break
            if (b64 && !this.analyzeImages.includes(b64) && this.analyzeImages.length < 5) {
              this.analyzeImages.push(b64)
              loaded.push(url)
            }
          } catch (e) {
            console.warn('自动加载商品图失败:', url, e)
          }
        }
        if (loaded.length && this.selectedPid === startPid) {
          this.showToast(`已自动带入 ${loaded.length} 张商品采集图，可直接点击分析`, 'success')
        }
      } finally {
        this.autoLoadingImages = false
      }
    },

    // 把远程图片 URL 转为 base64 dataURL（用于 /api/images/analyze）
    urlToBase64(url) {
      return new Promise((resolve, reject) => {
        const img = new Image()
        img.crossOrigin = 'anonymous'
        img.onload = () => {
          try {
            const canvas = document.createElement('canvas')
            canvas.width = img.naturalWidth
            canvas.height = img.naturalHeight
            const ctx = canvas.getContext('2d')
            ctx.drawImage(img, 0, 0)
            resolve(canvas.toDataURL('image/jpeg', 0.92))
          } catch (e) {
            reject(e)
          }
        }
        img.onerror = () => reject(new Error('图片加载失败，可能存在跨域限制'))
        img.src = url
      })
    },

    // ---- 模式切换 ----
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
        if (res.data.success) {
          this.keywords = res.data.keywords || []
          this.queueCheckpointSave()
        }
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
          this.queueCheckpointSave()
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
          // 若生图 Prompt 为空，自动填入场景识别的 master_prompt
          if (!this.imgPrompt.trim() && res.data.master_prompt) {
            this.imgPrompt = res.data.master_prompt
          }
          this.selectedScene = null
          this.queueCheckpointSave()
          return true
        } else {
          console.error('场景识别失败:', res.data.error)
          this.showToast(res.data.error || '场景识别失败', 'error')
          return false
        }
      } catch (e) { console.error('场景识别失败:', e); this.showToast('场景识别失败', 'error'); return false }
    },
    selectScene(i) {
      const scene = this.scenes.scenes && this.scenes.scenes[i]
      if (!scene) return
      this.selectedScene = i
      if (scene.prompt) {
        this.imgPrompt = scene.prompt
        this.showToast(`已选用「${scene.name}」场景 Prompt`, 'success')
      }
    },
    async fetchCopywriting(overrideTitle, overrideDesc, overrideKeywords) {
      try {
        const title = overrideTitle !== undefined ? overrideTitle : ''
        const desc = overrideDesc !== undefined ? overrideDesc : this.productDescription
        const keywords = overrideKeywords !== undefined
          ? overrideKeywords
          : this.selectedKeywords.map(k => k.word).join(', ')
        const payload = { product_id: this.selectedPid, title, desc, keywords }
        // 图片分析联动时只传描述没有 product_id，让后端基于描述生成
        if (overrideTitle !== undefined || overrideDesc !== undefined) {
          payload.product_id = null
        }
        const res = await axios.post('/api/ai-workbench/copywriting', payload)
        if (res.data.success) {
          this.copywriting = res.data
          this.queueCheckpointSave()
          return true
        } else {
          console.error('文案生成失败:', res.data.error)
          this.showToast(res.data.error || '文案生成失败', 'error')
          return false
        }
      } catch (e) { console.error('文案生成失败:', e); this.showToast('文案生成失败', 'error'); return false }
    },
    async fetchTags(overrideTitle, overrideDesc) {
      try {
        const title = overrideTitle !== undefined ? overrideTitle : ''
        const desc = overrideDesc !== undefined ? overrideDesc : this.productDescription
        const payload = { product_id: this.selectedPid, title, desc, count: 15 }
        if (overrideTitle !== undefined || overrideDesc !== undefined) {
          payload.product_id = null
        }
        const res = await axios.post('/api/ai-workbench/tags', payload)
        if (res.data.success) {
          this.hotTags = res.data
          this.queueCheckpointSave()
          return true
        } else {
          console.error('标签生成失败:', res.data.error)
          this.showToast(res.data.error || '标签生成失败', 'error')
          return false
        }
      } catch (e) { console.error('标签生成失败:', e); this.showToast('标签生成失败', 'error'); return false }
    },

    // ---- 关键词交互 ----
    isKwSelected(kw) {
      return this.selectedKeywords.some(s => s.word === kw.word)
    },
    toggleKeyword(kw) {
      const idx = this.selectedKeywords.findIndex(s => s.word === kw.word)
      if (idx >= 0) this.selectedKeywords.splice(idx, 1)
      else this.selectedKeywords.push(kw)
      this.queueCheckpointSave()
    },
    selectAllKeywords() {
      this.selectedKeywords = [...this.filteredKeywords]
      this.queueCheckpointSave()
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

    // 把后端结构化错误落到面板上：额度不足要说"去充值"，而不是笼统"生成失败"
    setGenError(data) {
      const d = data || {}
      this.genError = {
        error_type: d.error_type || '',
        error: d.error || d.message || '生成失败',
        hint: d.hint || '',
        error_detail: d.error_detail || '',
      }
      this.showToast(d.hint || d.error || d.message || '生成失败', 'error')
    },

    // 零额度自查：看清楚实际发给模型的 prompt，确认商品标题/品牌名没被喂进去。
    // 这是失真治理的核心检查点 —— 标题一旦泄漏，模型就会把品牌字样画到产品上。
    async previewPrompt() {
      if (!this.selectedPid) { this.showToast('请先选择商品', 'warning'); return }
      this.previewing = true
      try {
        const refs = this.referenceImages.slice(0, 3)
        const res = await axios.post('/api/ai-workbench/preview-prompt', {
          product_id: this.selectedPid,
          custom_prompts: this.imgPrompt.trim()
            ? Array(this.imgCount).fill(this.imgPrompt)
            : null,
          n_images: this.imgCount,
          use_reference: refs.length > 0,
          reference_images: refs,
          fidelity: this.imgFidelity,
          model: this.imgModel,
        }, { timeout: 30000 })
        if (res.data.success) {
          this.promptPreview = res.data
          this.showToast(res.data.message, res.data.title_isolated && res.data.reference_count ? 'success' : 'warning')
        } else {
          this.showToast(res.data.error || '预览失败', 'error')
        }
      } catch (e) {
        this.showToast('预览失败: ' + (e.response?.data?.error || e.message), 'error')
      } finally {
        this.previewing = false
      }
    },

    // ---- AI 生图（简化版：Prompt + 模型 + 尺寸 + 数量） ----
    async generateImages() {
      if (!this.imgPrompt.trim()) { this.showToast('请填写 Prompt', 'warning'); return }
      this.imgGenerating = true
      this.generatedImages = []
      this.qcSummary = null
      this.genError = null
      try {
        let res
        const refs = this.referenceImages.slice(0, 3)
        // 质检需要参考图作基准；没有参考图时强制关闭，避免白等一轮视觉调用
        const verify = this.imgVerify && refs.length > 0
        // 分辨率：nano-banana-2-lite 仅支持 1K，其余模型统一 2K 提升质感（后端会按模型能力再规范化）
        const resolution = this.imgModel === 'nano-banana-2-lite' ? '1K' : '2K'
        const common = {
          size: this.imgSize,
          model: this.imgModel,
          reference_images: refs,
          fidelity: this.imgFidelity,
          verify,
          min_score: 70,
          resolution,
          max_retries: 1,
        }
        // 质检会额外跑视觉模型（含失败重生成），超时上调到 5 分钟
        const timeout = verify ? 300000 : 180000
        // 自动把俄语卖点/标签拼入每个 prompt，让模型在图上渲染文字
        const overlay = this.effectiveOverlayText
        const basePrompt = this.imgPrompt.trim()
        const finalPrompt = overlay
          ? `${basePrompt}\n\nAdditionally, overlay the following Russian text clearly and legibly on the image without changing spelling: "${overlay}". The text must be readable and match the product style.`
          : basePrompt
        if (this.selectedPid) {
          // 有商品：走 listing 模式，生成后 OSS 上传并入库
          // 传参考图保持产品一致；custom_prompts 让每个角色都基于用户 prompt
          res = await axios.post('/api/ai-workbench/generate-image', {
            mode: 'listing',
            product_id: this.selectedPid,
            custom_prompts: Array(this.imgCount).fill(finalPrompt),
            n_images: this.imgCount,
            use_reference: refs.length > 0,
            ...common,
          }, { timeout })
          if (res.data.success) {
            // 后端 images 带 qc_score，兼容只返回 urls 的旧结构
            this.generatedImages = (res.data.images && res.data.images.length)
              ? res.data.images.map(o => ({ ...o }))
              : (res.data.urls || []).map(u => ({ url: u }))
            this.qcSummary = res.data.qc || null
            this.showToast(res.data.message || `成功生成 ${res.data.generated} 张，已存入商品图库`, 'success')
            await this.saveWorkbenchState()
            await this.loadWorkflow(this.selectedPid)
          } else {
            this.setGenError(res.data)
          }
        } else {
          // 无商品：走 free 模式，仅返回图片可下载
          res = await axios.post('/api/ai-workbench/generate-image', {
            mode: 'free',
            prompt: finalPrompt,
            n: this.imgCount,
            ...common,
          }, { timeout })
          if (res.data.success) {
            this.generatedImages = (res.data.images || []).map(o => ({ ...o }))
            this.qcSummary = res.data.qc || null
            this.showToast(`成功生成 ${this.generatedImages.length} 张图片`, 'success')
            this.queueCheckpointSave()
          } else {
            this.setGenError(res.data)
          }
        }
      } catch (e) {
        this.setGenError(e.response?.data || { error: e.message })
      } finally {
        this.imgGenerating = false
      }
    },

    // ---- 一致性质检：单张复检 ----
    qcClass(img) {
      const s = img && img.qc_score
      if (s === undefined || s === null) return ''
      if (s >= 75) return 'ok'
      if (s >= 60) return 'warn'
      return 'bad'
    },
    async verifyOne(img, i) {
      if (!img.url) { this.showToast('该图无公网 URL，无法复检', 'warning'); return }
      this.generatedImages[i] = { ...img, verifying: true }
      try {
        const res = await axios.post('/api/ai-workbench/verify-image', {
          generated_image: img.url,
          reference_image: this.referenceImages[0] || '',
          product_id: this.selectedPid || null,
        }, { timeout: 120000 })
        if (res.data.success) {
          this.generatedImages[i] = {
            ...img,
            verifying: false,
            qc_score: res.data.score,
            qc_verdict: res.data.verdict,
            qc_issues: res.data.issues || [],
          }
          const tip = res.data.score >= 75 ? '与原产品一致' : (res.data.score >= 60 ? '基本一致，有细节偏差' : '与原产品差异较大')
          this.showToast(`一致性 ${res.data.score} 分 · ${tip}`, res.data.score >= 60 ? 'success' : 'warning')
        } else {
          this.generatedImages[i] = { ...img, verifying: false }
          this.showToast(res.data.error || '复检失败', 'error')
        }
      } catch (e) {
        this.generatedImages[i] = { ...img, verifying: false }
        this.showToast('复检失败: ' + (e.response?.data?.error || e.message), 'error')
      }
    },
    goToListingWithRefresh() {
      if (!this.selectedPid) return
      // 跳转前先 flush 检查点，避免「去上架」后切回工作台时生图参数/中间态丢失
      this.saveWorkbenchState()
      this.$router.push({ path: '/listing', query: { product_id: this.selectedPid, refresh: '1' } })
    },

  // ---- 把 AI 工作台产出的俄语信息沉淀到商品表（PM: 数据沉淀，对应 P1-6） ----
  // 保存前若模型没返回 title_ru，用描述第一句兜底，避免上架页俄语标题为空
  normalizeCopywritingForSave() {
    const cw = { ...(this.copywriting || {}) }
    if (!cw.title_ru && cw.desc_ru) {
      cw.title_ru = this.extractFirstSentence(cw.desc_ru, 140)
    }
    return cw
  },
  extractFirstSentence(text, maxLen = 140) {
    if (!text) return ''
    const first = text.split(/[.!?。！？\n]/).map(s => s.trim()).filter(Boolean)[0] || text
    return first.length > maxLen ? first.slice(0, maxLen) : first
  },
  async saveToProduct() {
    if (!this.selectedPid) { this.showToast('请先在顶部选择商品', 'warning'); return }
    const cw = this.normalizeCopywritingForSave()
    const tags = (this.hotTags && this.hotTags.tags) || []
    if (!cw.title_ru && !cw.desc_ru && !tags.length && !this.imageAnalysis) {
      this.showToast('还没有可保存的 AI 结果（先生成 05 图片分析 / 06 文案 / 07 标签 任意一项）', 'warning'); return
    }
    this.savingProduct = true
    try {
      const res = await axios.post('/api/ai-workbench/save-to-product', {
        product_id: this.selectedPid,
        copywriting: cw,
        tags: tags,
        image_analysis: this.imageAnalysis || {},
      })
      if (res.data.success) {
        await this.saveWorkbenchState()
        this.workflowSnapshot = res.data.workflow || this.workflowSnapshot
        this.showToast(res.data.message || '已保存到商品', 'success')
      } else {
        this.showToast(res.data.error || '保存失败', 'error')
      }
    } catch (e) {
      this.showToast('保存失败: ' + (e.response?.data?.error || e.message), 'error')
    } finally {
      this.savingProduct = false
    }
  },
  async saveToProductAndGo() {
    if (!this.selectedPid) { this.showToast('请先在顶部选择商品', 'warning'); return }
    const cw = this.normalizeCopywritingForSave()
    const tags = (this.hotTags && this.hotTags.tags) || []
    if (!cw.title_ru && !cw.desc_ru && !tags.length && !this.imageAnalysis) {
      this.showToast('还没有可保存的 AI 结果（先生成 05 图片分析 / 06 文案 / 07 标签 任意一项）', 'warning'); return
    }
    this.savingProduct = true
    try {
      const res = await axios.post('/api/ai-workbench/save-to-product', {
        product_id: this.selectedPid,
        copywriting: cw,
        tags: tags,
        image_analysis: this.imageAnalysis || {},
      })
      if (res.data.success) {
        await this.saveWorkbenchState()
        this.showToast((res.data.message || '已保存') + '，正在打开上架页…', 'success')
        // 清除该商品在上架页的旧草稿，避免本地空草稿覆盖刚保存的 AI 数据
        try { localStorage.removeItem('ozon_listing_draft_' + this.selectedPid) } catch (e) {}
        // 直达上架功能：打开后 openReview 会克隆商品的 description_ru / keywords 进属性框
        this.$router.push({ path: '/listing', query: { product_id: this.selectedPid } })
      } else {
        this.showToast(res.data.error || '保存失败', 'error')
      }
    } catch (e) {
      this.showToast('保存失败: ' + (e.response?.data?.error || e.message), 'error')
    } finally {
      this.savingProduct = false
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
      this.analyzeProgress = 0
      this.showAnalysisJson = false
      // 模拟进度：后端一次性返回，前端按时间推进到 95%，完成后到 100
      const progressTimer = setInterval(() => {
        if (this.analyzeProgress < 95) {
          this.analyzeProgress += this.analyzeProgress < 60 ? 2 : 1
        }
      }, 600)
      try {
        const res = await axios.post('/api/images/analyze', {
          images: this.analyzeImages.map(b64 => ({ b64_json: b64 })),
          seed_keywords: this.seedKeywords,
          interface: this.analyzeInterface,
        }, { timeout: 120000 })
        clearInterval(progressTimer)
        this.analyzeProgress = 100
        if (res.data.success) {
          this.imageAnalysis = res.data
          this.showToast('图片分析完成，正在联动各模块…', 'success')
          // 联动 02 智能关键词
          this.applyImageAnalysisToKeywords(res.data)
          // 联动 04 产品分析
          this.applyImageAnalysisToAnalysis(res.data)

          // 如果视觉模型返回的字段全是空的，提醒用户，避免后面全白
          const hasContent = (res.data.features?.length || 0) + (res.data.style_tags?.length || 0) + (res.data.target_audience?.length || 0) > 0
          if (!hasContent) {
            this.showToast('图片分析返回内容为空，请检查视觉模型配置或重试', 'warning')
          }

          // 先兜底把 seed_prompt 填入生图 Prompt，避免场景识别失败时 08 也空着
          if (res.data.seed_prompt && !this.imgPrompt.trim()) {
            this.imgPrompt = res.data.seed_prompt
          }

          // 联动 05 场景识别 / 06 营销文案 / 07 热门标签（并行，都用图片描述驱动）
          const descParts = [
            res.data.description || '',
            ...(res.data.style_tags || []).map(t => `风格标签: ${t}`),
            ...(res.data.target_audience || []).map(a => `目标人群: ${a}`),
          ]
          if (this.seedKeywords.trim()) {
            descParts.push(`种子关键词(卖家指定方向): ${this.seedKeywords.trim()}`)
          }
          const sceneDesc = descParts.filter(Boolean).join('\n')
          const title = (res.data.description || res.data.seed_prompt || '产品').slice(0, 80)
          const desc = res.data.description || sceneDesc
          const keywords = (res.data.style_tags || []).concat(res.data.features || []).slice(0, 10).join(', ')

          const results = await Promise.allSettled([
            this.fetchScenes(sceneDesc),
            this.fetchCopywriting(title, desc, keywords),
            this.fetchTags(title, desc),
          ])
          const failed = []
          if (!results[0].value) failed.push('场景识别')
          if (!results[1].value) failed.push('营销文案')
          if (!results[2].value) failed.push('热门标签')
          if (failed.length) {
            this.showToast(`${failed.join('、')} 联动失败，可手动点「一键生成全部」重试`, 'error')
          }
          await this.saveWorkbenchState()
          await this.loadWorkflow(this.selectedPid)
        } else {
          this.showToast(res.data.error || '分析失败', 'error')
        }
      } catch (err) {
        clearInterval(progressTimer)
        this.analyzeProgress = 0
        this.showToast('分析失败: ' + (err.response?.data?.error || err.message), 'error')
      } finally {
        setTimeout(() => { this.analyzing = false }, 400)
      }
    },
    useAnalysisPrompt() {
      if (!this.imageAnalysis?.seed_prompt) return
      this.imgPrompt = this.imageAnalysis.seed_prompt
      this.showToast('已填入生图 Prompt', 'success')
    },

    // 联动 04 产品分析：直接把图分析结果填入
    applyImageAnalysisToAnalysis(analysis) {
      this.analysis = {
        features: analysis.features || [],
        target_audience: analysis.target_audience || [],
        style_tags: analysis.style_tags || [],
        description: analysis.description || analysis.seed_prompt || '',
      }
      if (this.analysis.description) {
        this.productDescription = this.analysis.description
      }
    },

    // 把图片分析结果转成 02 智能关键词，并自动全选
    applyImageAnalysisToKeywords(analysis) {
      const raw = [
        ...(analysis.style_tags || []).map(w => ({ word: w, heat: 'high' })),
        ...(analysis.features || []).map(w => ({ word: w, heat: 'medium' })),
        ...(analysis.target_audience || []).map(w => ({ word: w, heat: 'low' })),
      ]
      // 去重（以 word 为准）并保留第一次出现的热度
      const seen = new Set()
      this.keywords = raw.filter(k => {
        if (!k.word || seen.has(k.word)) return false
        seen.add(k.word)
        return true
      })
      // 自动全选，方便用户直接「填充到输入框」或后续步骤使用
      this.selectedKeywords = [...this.keywords]
      if (this.keywords.length) {
        this.showToast(`已根据图片分析生成 ${this.keywords.length} 个关键词并全选`, 'success')
      }
    },

    // ---- UI 优化：步骤导航 ----
    scrollToStep(key) {
      const el = document.getElementById(key)
      if (el) {
        el.scrollIntoView({ behavior: 'smooth', block: 'start' })
        this.activeStep = key
      }
    },
    setupStepSpy() {
      if (typeof IntersectionObserver === 'undefined') return
      const obs = new IntersectionObserver((entries) => {
        entries.forEach((e) => {
          if (e.isIntersecting) this.activeStep = e.target.id
        })
      }, { rootMargin: '-90px 0px -55% 0px', threshold: 0 })
      this.steps.forEach((s) => {
        const el = document.getElementById(s.key)
        if (el) obs.observe(el)
      })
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
.product-count { font-size: 12px; color: #6b7280; white-space: nowrap; }
.product-count.muted { color: #9ca3af; }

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

/* ===== 生成操作区：预览 + 生成 ===== */
.gen-actions {
  display: flex; gap: 8px; margin-top: 12px;
}
.btn-preview {
  flex: 0 0 auto; padding: 14px 16px; background: #fff;
  border: 1px solid #3b82f6; color: #3b82f6; border-radius: 8px;
  font-size: 14px; font-weight: 600; cursor: pointer; transition: background 0.2s, color 0.2s;
}
.btn-preview:hover:not(:disabled) { background: #eff6ff; }
.btn-preview:disabled { opacity: 0.5; cursor: not-allowed; }
.gen-actions .btn-generate { margin-top: 0; }
.spin { display: inline-block; animation: pp-spin 0.8s linear infinite; }
@keyframes pp-spin { from { transform: rotate(0); } to { transform: rotate(360deg); } }

/* ===== Prompt 预览面板（零额度自查） ===== */
.prompt-preview {
  margin: 12px 0 0; padding: 14px 16px;
  background: #f8fafc; border: 1px solid #e5e7eb; border-radius: 10px;
  font-size: 13px; line-height: 1.7;
}
.pp-head { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; margin-bottom: 10px; }
.pp-flag {
  display: inline-block; padding: 2px 10px; border-radius: 999px;
  font-size: 12px; font-weight: 700;
}
.pp-flag.ok { background: #dcfce7; color: #15803d; }
.pp-flag.bad { background: #fee2e2; color: #b91c1c; }
.pp-msg { color: #374151; flex: 1 1 auto; }
.pp-row { display: flex; flex-wrap: wrap; gap: 6px 18px; color: #4b5563; margin-bottom: 6px; }
.pp-switch { color: #b45309; font-weight: 600; }
.pp-title { font-size: 12px; color: #6b7280; margin: 10px 0 6px; }
.pp-title code { background: #fff; padding: 1px 6px; border-radius: 4px; border: 1px solid #e5e7eb; color: #b91c1c; }
.pp-item { border-top: 1px dashed #e5e7eb; padding-top: 8px; margin-top: 8px; }
.pp-item:first-of-type { border-top: none; padding-top: 0; margin-top: 4px; }
.pp-item-head { display: flex; align-items: center; gap: 8px; margin-bottom: 4px; }
.pp-badge {
  font-size: 11px; padding: 1px 8px; border-radius: 999px; font-weight: 600;
}
.pp-badge.clean { background: #dcfce7; color: #15803d; }
.pp-badge.leak { background: #fee2e2; color: #b91c1c; }
.pp-prompt {
  white-space: pre-wrap; word-break: break-word; background: #fff;
  border: 1px solid #e5e7eb; border-radius: 6px; padding: 8px 10px;
  font-size: 12px; color: #374151; max-height: 180px; overflow: auto;
}
.muted { color: #9ca3af; }

/* ===== 生成错误面板 ===== */
.gen-error {
  margin: 12px 0 0; padding: 12px 16px; border-radius: 10px;
  background: #fff1f2; border: 1px solid #fecdd3; font-size: 13px; line-height: 1.7;
}
.gen-error b { color: #be123c; display: block; margin-bottom: 4px; font-size: 14px; }
.gen-error-hint { color: #9f1239; }
.gen-error-detail { color: #6b7280; margin-top: 4px; font-size: 12px; word-break: break-word; }

/* ===== 智能图片分析 ===== */
.analyze-block {
  background: #f8fafc; border: 1px solid #eef1f5; border-radius: 10px;
  padding: 16px 18px; margin-bottom: 18px;
}
.analyze-block-head { display: flex; align-items: baseline; gap: 10px; margin-bottom: 12px; }
.analyze-title { font-size: 15px; font-weight: 700; color: #1f2937; }
.analyze-sub { font-size: 12px; color: #6b7280; }
.step-hint {
  font-size: 12px; color: #6b7280; line-height: 1.6; margin: 0 0 14px;
  background: #eef4ff; border: 1px solid #dbe7ff; border-radius: 8px; padding: 8px 12px;
}
.ar-next {
  font-size: 12px; color: #16a34a; line-height: 1.6; margin: 8px 0 0;
  background: rgba(34,197,94,0.08); border: 1px solid rgba(34,197,94,0.25);
  border-radius: 8px; padding: 6px 10px;
}
.analyze-empty { margin-top: 12px; }
.analyze-progress { margin-top: 12px; }
.ap-bar { height: 8px; background: #e5e7eb; border-radius: 4px; overflow: hidden; }
.ap-fill { height: 100%; background: linear-gradient(90deg, #3b82f6, #60a5fa); transition: width 0.3s ease; }
.ap-text { font-size: 11px; color: #6b7280; text-align: right; margin-top: 4px; }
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
.ar-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }
.ar-head-title { font-size: 14px; font-weight: 700; color: #1f2937; }
.ar-json {
  background: #f8fafc; border: 1px solid #e5e7eb; border-radius: 8px;
  padding: 12px; font-size: 11px; line-height: 1.5; color: #4b5563;
  max-height: 260px; overflow: auto; white-space: pre-wrap; word-break: break-word;
  margin-bottom: 12px;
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

/* ===== 03 产品卖点精炼 ===== */
.analysis-desc { margin-bottom: 16px; }
.analysis-desc .lbl { display: block; margin-bottom: 6px; }
.analysis-points { margin-top: 10px; }
.selling-list li {
  display: flex; align-items: flex-start; gap: 8px;
  padding: 6px 0; font-size: 13px; color: #374151;
  border-bottom: 1px dashed #e5e7eb;
}
.sp-marker {
  flex-shrink: 0; width: 18px; height: 18px; display: flex; align-items: center; justify-content: center;
  background: #3b82f6; color: #fff; border-radius: 50%; font-size: 11px; font-weight: 600;
}
.sp-text { flex: 1; line-height: 1.5; }
.col-title { font-size: 12px; font-weight: 700; color: #3b82f6; margin-bottom: 8px; text-transform: uppercase; letter-spacing: 0.5px; }
.col-list { list-style: none; padding: 0; margin: 0; }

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

/* ===== 08 AI 生图（简化版） ===== */
.gen-options-simple { display: flex; gap: 32px; flex-wrap: wrap; }
.opt-group { display: flex; flex-direction: column; gap: 6px; margin-bottom: 14px; }

/* 生成区分组卡片 */
.gen-card {
  background: #fff; border: 1px solid #eef2f7; border-radius: 12px;
  padding: 16px 18px; margin-bottom: 16px;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}
.gen-card-title {
  display: flex; align-items: center; gap: 8px;
  font-size: 14px; font-weight: 700; color: #1e293b;
  margin-bottom: 14px; padding-bottom: 10px; border-bottom: 1px solid #f1f5f9;
}
.gc-ico { font-size: 15px; }

/* 俄语卖点叠加区 */
.overlay-card {
  background: #f8fafc; border: 1px solid #e6edf5; border-radius: 10px;
  padding: 14px; margin-top: 14px; transition: all .2s;
}
.overlay-card.on { background: #f0f9ff; border-color: #bae6fd; }
.overlay-top {
  display: flex; align-items: center; justify-content: space-between;
  gap: 12px; flex-wrap: wrap;
}
.overlay-switch { display: inline-flex; align-items: center; gap: 9px; cursor: pointer; }
.overlay-switch input { position: absolute; opacity: 0; width: 0; height: 0; }
.os-track {
  width: 38px; height: 22px; border-radius: 999px; background: #cbd5e1;
  position: relative; transition: background .2s; flex-shrink: 0;
}
.os-dot {
  position: absolute; top: 2px; left: 2px; width: 18px; height: 18px;
  border-radius: 50%; background: #fff; box-shadow: 0 1px 3px rgba(0,0,0,.25);
  transition: transform .2s;
}
.overlay-switch input:checked + .os-track { background: #0284c7; }
.overlay-switch input:checked + .os-track .os-dot { transform: translateX(16px); }
.os-text { font-size: 13px; font-weight: 600; color: #334155; }
.overlay-sources { display: flex; gap: 6px; flex-wrap: wrap; }
.src-chip {
  font-size: 11px; color: #0369a1; background: #e0f2fe;
  border: 1px solid #bae6fd; border-radius: 999px; padding: 2px 9px;
}
.overlay-empty {
  margin-top: 12px; font-size: 12px; color: #94a3b8;
  background: #fff; border: 1px dashed #e2e8f0; border-radius: 8px; padding: 10px 12px;
}
.overlay-empty b { color: #64748b; }
.overlay-content { margin-top: 12px; }
.overlay-content textarea { margin-top: 10px; }
.overlay-preview {
  background: #0f172a; border-radius: 8px; padding: 12px 14px;
}
.op-head {
  display: flex; align-items: center; justify-content: space-between;
  margin-bottom: 8px;
}
.op-label { font-size: 11px; letter-spacing: .5px; color: #7dd3fc; text-transform: uppercase; }
.op-count { font-size: 11px; color: #64748b; }
.op-text {
  font-size: 14px; line-height: 1.5; color: #e2e8f0; word-break: break-word;
  font-family: 'Courier New', monospace;
}
.pill-btns { display: flex; gap: 6px; flex-wrap: wrap; }
.pill-btn {
  padding: 6px 12px; border-radius: 5px; font-size: 12px; cursor: pointer;
  border: 1px solid #e5e7eb; background: #ffffff; color: #6b7280; transition: all 0.15s;
}
.pill-btn:hover { border-color: #93c5fd; color: #3b82f6; }
.pill-btn.active { border-color: #3b82f6; color: #3b82f6; background: rgba(59,130,246,0.08); }

.img-results {
  display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
  gap: 12px; margin-top: 16px;
}
.img-result-card {
  background: #f8fafc; border: 1px solid #e5e7eb; border-radius: 8px; overflow: hidden;
  position: relative;
}
.img-result-card.ok { border-color: #86efac; }
.img-result-card.warn { border-color: #fdba74; }
.img-result-card.bad { border-color: #fca5a5; box-shadow: 0 0 0 1px rgba(239,68,68,0.15); }

/* 一致性质检 */
.verify-toggle {
  display: flex; align-items: flex-start; gap: 8px; margin: 2px 0 14px;
  font-size: 12px; color: #374151; cursor: pointer;
}
.verify-toggle input { margin-top: 2px; }
.verify-toggle em { font-style: normal; color: #6b7280; }
.verify-toggle em.muted { color: #9ca3af; }
.qc-summary {
  display: flex; align-items: center; gap: 10px; margin-top: 14px;
  padding: 8px 12px; background: #f8fafc; border: 1px solid #e5e7eb; border-radius: 6px;
}
.qc-text { font-size: 12px; color: #6b7280; }
.qc-chip, .qc-badge {
  font-size: 11px; padding: 2px 8px; border-radius: 10px; font-weight: 600;
  border: 1px solid transparent;
}
.qc-chip.ok, .qc-badge.ok { background: #dcfce7; color: #15803d; border-color: #86efac; }
.qc-chip.warn, .qc-badge.warn { background: #fff7ed; color: #b45309; border-color: #fdba74; }
.qc-chip.bad, .qc-badge.bad { background: #fee2e2; color: #b91c1c; border-color: #fca5a5; }
.qc-badge { position: absolute; top: 8px; left: 8px; backdrop-filter: blur(2px); }
.qc-issues {
  padding: 0 10px 8px; font-size: 11px; color: #b91c1c; line-height: 1.5;
}
.img-result-card img { width: 100%; aspect-ratio: 1; object-fit: cover; display: block; background: #e5e7eb; }
.img-meta {
  display: flex; justify-content: space-between; align-items: center; padding: 6px 10px;
  font-size: 11px; color: #6b7280;
}
.img-ops { display: flex; gap: 6px; align-items: center; }
.img-link { color: #3b82f6; text-decoration: none; font-size: 11px; }
.img-link:hover { text-decoration: underline; }
.result-actions { margin-top: 12px; display: flex; justify-content: center; gap: 10px; }
.gen-meta { margin-top: 10px; display: flex; justify-content: center; }
.gen-meta-tag {
  font-size: 12px; color: #374151; background: #f0fdf4;
  border: 1px solid #bbf7d0; border-radius: 12px;
  padding: 4px 12px;
}
.gen-meta-tag.warning { background: #fff7ed; border-color: #fed7aa; color: #9a3412; }

/* ===== 生图花费对账卡片 ===== */
.cost-report {
  background: linear-gradient(180deg, #f0f7ff 0%, #eaf3ff 100%);
  border: 1px solid #d6e6ff; border-radius: 12px;
  padding: 12px 16px; margin-bottom: 16px;
}
.cost-report .cr-head { display: flex; align-items: center; gap: 8px; margin-bottom: 10px; }
.cost-report .cr-ico { font-size: 16px; }
.cost-report .cr-title { font-weight: 600; font-size: 14px; color: #1f2937; }
.cost-report .cr-spent {
  margin-left: auto; font-size: 12px; padding: 2px 10px; border-radius: 999px;
  background: #e5e7eb; color: #6b7280;
}
.cost-report .cr-spent.on { background: #fef2f2; color: #dc2626; }
.cost-report .cr-body { display: flex; flex-wrap: wrap; gap: 18px; }
.cost-report .cr-item { display: flex; flex-direction: column; }
.cost-report .cr-num { font-size: 18px; font-weight: 700; color: #1d4ed8; }
.cost-report .cr-num.warn { color: #d97706; }
.cost-report .cr-label { font-size: 12px; color: #6b7280; }
.cost-report .cr-msg { margin-top: 10px; font-size: 12px; color: #4b5563; }
.cost-report .cr-quota {
  margin-top: 8px; font-size: 12px; color: #b45309;
  background: #fffbeb; border: 1px solid #fde68a; border-radius: 8px; padding: 6px 10px;
}

/* 沉淀到商品：保存 AI 俄语信息按钮 */
.save-to-product {
  margin-top: 16px; padding-top: 16px; border-top: 1px dashed #e5e7eb;
  display: flex; align-items: center; gap: 12px; flex-wrap: wrap;
}
.btn-save {
  padding: 10px 20px; border-radius: 8px; font-size: 14px; font-weight: 600; cursor: pointer;
  border: 1px solid #16a34a; background: #16a34a; color: #fff; transition: all 0.15s;
  display: inline-flex; align-items: center; gap: 6px;
}
.btn-save:hover:not(:disabled) { background: #15803d; border-color: #15803d; }
.btn-save:disabled { opacity: 0.6; cursor: not-allowed; }
.save-hint { font-size: 12px; color: #6b7280; }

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
  .wb-header { flex-direction: column; gap: 12px; }
  .gen-options-simple { flex-direction: column; gap: 14px; }
  .overlay-top { flex-direction: column; align-items: flex-start; gap: 8px; }
}

/* ===== UI 优化：商品上下文 + 完成度状态条 ===== */
.wb-status {
  display: flex; align-items: center; justify-content: space-between; gap: 16px;
  flex-wrap: wrap;
  background: #ffffff;
  border: 1px solid #e5e7eb; border-left: 4px solid #3b82f6; border-radius: 12px;
  padding: 12px 18px; margin-bottom: 14px;
  transition: border-color .3s, background .3s;
}
.wb-status.complete { border-left-color: #10b981; background: #f0fdf4; }
.ws-left { display: flex; align-items: center; gap: 9px; min-width: 0; flex: 1 1 auto; }
.ws-dot {
  width: 9px; height: 9px; border-radius: 50%; background: #cbd5e1;
  flex-shrink: 0; transition: all .2s;
}
.ws-dot.on { background: #10b981; box-shadow: 0 0 0 3px rgba(16,185,129,.18); }
.ws-name {
  font-size: 14px; font-weight: 600; color: #1f2937;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 320px;
}
.ws-meta { font-size: 12px; color: #6b7280; flex-shrink: 0; }
.ws-ref { font-size: 12px; color: #2563eb; background: rgba(59,130,246,.08); padding: 2px 8px; border-radius: 999px; }
.ws-right { display: flex; align-items: center; gap: 12px; flex: 0 0 auto; }
.ws-progress-bar {
  width: 160px; height: 8px; background: #e5e7eb; border-radius: 999px; overflow: hidden;
}
.ws-progress-fill {
  height: 100%; width: 0;
  background: linear-gradient(90deg, #3b82f6, #60a5fa);
  border-radius: 999px; transition: width .5s ease;
}
.wb-status.complete .ws-progress-fill { background: linear-gradient(90deg, #10b981, #34d399); }
.ws-progress-text { font-size: 12px; color: #374151; font-weight: 600; white-space: nowrap; }
.ws-progress-text em { font-style: normal; color: #16a34a; }

/* 空状态：未选商品 */
.wb-empty {
  background: #ffffff; border: 1px dashed #cbd5e1; border-radius: 12px;
  padding: 48px 24px; margin-bottom: 16px; text-align: center;
}
.we-icon { font-size: 44px; margin-bottom: 10px; line-height: 1; }
.we-title { font-size: 18px; font-weight: 700; color: #1f2937; margin: 0 0 8px; }
.we-desc { font-size: 13px; color: #6b7280; line-height: 1.7; max-width: 520px; margin: 0 auto 18px; }
.we-select { display: inline-flex; }
.we-select .ipt { width: 320px; }

/* ===== UI 优化：吸顶步骤导航 ===== */
.wb-steps {
  position: sticky; top: 68px; z-index: 20;
  display: flex; align-items: center; gap: 6px; flex-wrap: wrap;
  background: rgba(255,255,255,.92); backdrop-filter: blur(8px);
  border: 1px solid #e5e7eb; border-radius: 12px;
  padding: 8px 10px; margin-bottom: 16px;
}
.wb-step {
  display: inline-flex; align-items: center; gap: 6px;
  padding: 6px 13px; border-radius: 999px; cursor: pointer;
  border: 1px solid #e5e7eb; background: #fff; color: #6b7280;
  font-size: 12px; transition: all .2s; white-space: nowrap;
}
.wb-step:hover { border-color: #93c5fd; color: #3b82f6; }
.wb-step.active { border-color: #3b82f6; color: #fff; background: #3b82f6; font-weight: 600; box-shadow: 0 2px 8px rgba(59,130,246,.25); }
.wb-step.done:not(.active) { border-color: #bbf7d0; color: #16a34a; background: #f0fdf4; }
.ws-num { font-family: 'Courier New', monospace; font-weight: 700; font-size: 11px; }
.ws-check { font-size: 11px; }
.ws-nav-progress {
  flex-basis: 100%; height: 3px; background: #eef2f7; border-radius: 999px;
  overflow: hidden; margin-top: 4px;
}
.ws-nav-fill {
  height: 100%; width: 0;
  background: linear-gradient(90deg, #3b82f6, #34d399);
  border-radius: 999px; transition: width .5s ease;
}

/* ===== UI 优化：section 完成态 ===== */
.wb-section.is-done { border-color: #d1fae5; }
.wb-section.is-done .sec-num { color: #16a34a; }
.wb-section.is-done .sec-header { background: #f0fdf4; border-bottom-color: #d1fae5; }

/* 步骤导航 / 状态条在小屏不换行溢出 */
@media (max-width: 900px) {
  .wb-status { flex-direction: column; align-items: flex-start; gap: 10px; }
  .ws-right { width: 100%; }
  .ws-progress-bar { flex: 1; width: auto; }
  .wb-steps { top: 60px; flex-wrap: nowrap; overflow-x: auto; }
  .wb-step { flex-shrink: 0; }
}

@media (max-width: 900px) {
  .wb-actions { flex-wrap: wrap; }
}
</style>
