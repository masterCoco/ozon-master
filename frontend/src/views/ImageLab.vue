<template>
  <div class="img-lab">
    <PipelineStepper current="image" />

    <!-- 顶部状态条 -->
    <div class="status-bar">
      <div class="status-item">
        <span class="dot" :class="status.apimart ? 'on' : 'off'"></span>
        <span>apimart 生图:  {{ status.apimart ? '已配' : '未配' }}</span>
      </div>
      <div class="status-item">
        <span class="dot" :class="status.oss ? 'on' : 'off'"></span>
        <span>阿里 OSS:  {{ status.oss ? '已配' : '未配' }}</span>
      </div>
      <div class="status-item">
        <span class="dot" :class="status.ai ? 'on' : 'off'"></span>
        <span>千问 AI:  {{ status.ai ? '已配' : '未配' }}</span>
      </div>
      <div class="status-item right">
        <button class="btn-mini" @click="quickTest" :disabled="loading">
          一键健康检查
        </button>
      </div>
    </div>

    <!-- 模式选择 -->
    <div class="mode-tabs">
      <button v-for="m in modes" :key="m.key" :class="{active: mode === m.key}" @click="mode = m.key" class="mode-tab">
        {{ m.label }}
      </button>
    </div>

    <!-- 文生图 -->
    <div v-if="mode === 't2i'" class="panel">
      <div class="panel-head">文生图（单张测试）</div>
      <div class="panel-body">
        <label class="field">
          <span class="lbl">英文 prompt</span>
          <textarea v-model="t2i.prompt" rows="3" class="ipt area"
            placeholder="英文描述，例: A pair of professional welding gloves, cowhide leather, heat-resistant, on white background, e-commerce product photo"></textarea>
        </label>
        <div class="row2">
          <label class="field">
            <span class="lbl">模型</span>
            <select v-model="t2i.model" class="ipt">
              <option value="nano-banana-ext">nano-banana-ext（主）</option>
              <option value="nano-banana">nano-banana</option>
              <option value="gpt-image-2">gpt-image-2（兜底）</option>
            </select>
          </label>
          <label class="field">
            <span class="lbl">尺寸</span>
            <select v-model="t2i.size" class="ipt">
              <option value="1024x1024">1024x1024 (1: 1)</option>
              <option value="1024x1536">1024x1536 (2: 3)</option>
              <option value="1536x1024">1536x1024 (3: 2)</option>
              <option value="auto">auto</option>
            </select>
          </label>
          <label class="field">
            <span class="lbl">数量</span>
            <input v-model.number="t2i.n" type="number" min="1" max="4" class="ipt" />
          </label>
        </div>
        <div class="actions">
          <button class="btn-primary" @click="runT2i" :disabled="loading">
            {{ loading && mode==='t2i' ? '生成中...' : '生成图片' }}
          </button>
        </div>
        <div v-if="t2i.results.length" class="grid">
          <div v-for="(r, i) in t2i.results" :key="i" class="card">
            <img :src="r.url" referrerpolicy="no-referrer" @error="onImgError" />
            <div class="meta">
              <span>{{ r.model }}</span>
              <a :href="r.url" target="_blank">查看原图</a>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- Listing 组图（重新设计：步骤式 + 进度反馈） -->
    <div v-if="mode === 'listing'" class="panel">
      <div class="panel-head">
        Listing 组图（电商商品主图+细节+场景等）
        <button class="btn-mini" @click="resetListingConfig" style="float: right">清空配置</button>
      </div>
      <div class="panel-body">

        <!-- 步骤指示器 -->
        <div class="step-bar">
          <div v-for="(s, i) in listingSteps" :key="s.key" class="step-item" :class="{active: listingStep >= i, done: listingStep > i}">
            <span class="step-num">{{ i + 1 }}</span>
            <span class="step-label">{{ s.label }}</span>
          </div>
          <div class="step-line"><div class="step-line-fill" :style="{width: (listingStep / (listingSteps.length - 1) * 100) + '%'}"></div></div>
        </div>

        <!-- ===== Step 1: 选择商品 ===== -->
        <div class="step-block" :class="{active: listingStep === 0}">
          <div class="step-title" @click="listingStep = 0">
            <span class="step-badge" :class="listingStep > 0 ? 'done' : 'current'">{{ listingStep > 0 ? '完成' : '当前' }}</span>
            <span>选择商品</span>
            <span class="step-arrow">▼</span>
          </div>
          <div class="step-content" v-show="listingStep === 0">
            <div class="cfg-tip">配置和千问提示词会自动保存在本浏览器，刷新或失败后不丢失，可直接重新生成，无需重复调用千问、不白花钱。</div>
            <label class="field">
              <span class="lbl">选择商品（自动填充标题/关键词/描述）</span>
              <select v-model.number="selectedPid" @change="onSelectProduct" class="ipt">
                <option :value="null">-- 从商品库选择 --</option>
                <option v-for="p in products" :key="p.id" :value="p.id">
                  #{{ p.id }} {{ (p.title_cn || p.title_ru || '未命名').slice(0, 50) }}
                </option>
              </select>
            </label>
            <button class="btn-secondary" @click="loadAiImagesFromProduct(selectedPid)" :disabled="!selectedPid" style="margin: 0 0 12px">
              从 OSS 加载已生成图片（直接展示，不重新生图）
            </button>
            <label class="field">
              <span class="lbl">商品标题（中文或俄文）</span>
              <input v-model="listing.title" class="ipt" placeholder="选择商品后自动填充，或手动输入" />
            </label>
            <label class="field">
              <span class="lbl">商品卖点 / 关键词（逗号分隔）</span>
              <input v-model="listing.keywords" class="ipt" placeholder="耐磨, 防烫, 加厚, 劳保手套" />
            </label>
            <label class="field">
              <span class="lbl">商品描述</span>
              <textarea v-model="listing.desc" rows="2" class="ipt area" placeholder="商品详细描述，用于 AI 生图提示词"></textarea>
            </label>
            <!-- 参考图（始终显示在步骤1底部） -->
            <label class="field">
              <span class="lbl">参考图 URL（可选，图生图模式）</span>
              <input v-model="listing.ref" class="ipt" placeholder="选择商品后自动填入采集图，或手动输入URL；留空则纯文生图" />
            </label>
            <div class="actions">
              <button class="btn-primary" @click="nextStep" :disabled="!listing.title.trim()">
                下一步：配置提示词
              </button>
            </div>
          </div>
        </div>

        <!-- ===== Step 2: 配置提示词（千问AI生成） ===== -->
        <div class="step-block" :class="{active: listingStep === 1}">
          <div class="step-title" @click="listingStep = 1">
            <span class="step-badge" :class="[listingStep > 1 ? 'done' : 'current', listing.prompts.length ? 'has-data' : '']">
              {{ listingStep > 1 ? (listing.prompts.length ? '已生成' : '跳过') : '当前' }}
            </span>
            <span>配置提示词</span>
            <span class="step-arrow">▼</span>
          </div>
          <div class="step-content" v-show="listingStep === 1">
            <div class="ai-prompt-config">
              <label class="field check">
                <input type="checkbox" v-model="listing.useAiPrompt" />
                <span><strong>用千问自动生成提示词</strong> — 根据选品信息自动写一组丰富 prompt，生图更贴合商品</span>
              </label>

              <!-- AI 生成按钮区（带进度反馈） -->
              <div v-if="listing.useAiPrompt" class="ai-gen-area">
                <div class="ai-gen-header">
                  <button class="btn-secondary btn-gen-prompts" @click="genAiPrompts" :disabled="loadingPrompts || loading || !listing.title.trim()">
                    <span v-if="loadingPrompts" class="spin">⟳</span>
                    {{ loadingPrompts ? '千问正在生成提示词...' : '用千问生成 '+listing.nImages+' 条提示词' }}
                  </button>
                  <span class="hint" v-if="!loadingPrompts && listing.prompts.length">
                    已生成 {{ listing.prompts.length }} 条，可逐条修改后再生图
                  </span>
                  <span class="hint hint-warn" v-else-if="!loadingPrompts && !listing.prompts.length">
                    点击按钮自动生成
                  </span>
                  <!-- 进度条 -->
                  <div v-if="loadingPrompts" class="progress-wrap">
                    <div class="progress-bar"><div class="progress-fill prompt-progress"></div></div>
                    <span class="progress-text">正在调用千问 AI 生成专业提示词...</span>
                  </div>
                </div>

                <!-- 生成的提示词列表 -->
                <div v-if="listing.prompts.length" class="prompt-list">
                  <div class="prompt-list-head">
                    <span>生成的提示词（{{ listing.prompts.length }} 条）</span>
                    <button class="btn-mini" @click="listing.prompts = []">清空重新生成</button>
                  </div>
                  <div v-for="(p, i) in listing.prompts" :key="i" class="prompt-row">
                    <span class="prompt-label">{{ p.label }}</span>
                    <textarea v-model="p.prompt" rows="2" class="ipt area" :placeholder="'第'+(i+1)+'条提示词'"></textarea>
                  </div>
                </div>
              </div>

              <!-- 不用AI时的提示 -->
              <div v-else class="ai-skip-hint">
                <span class="hint">未开启千问生成，将使用商品标题/关键词直接生图</span>
              </div>
            </div>

            <!-- 风格借鉴（折叠高级选项） -->
            <details class="advanced-section">
              <summary><strong>高级选项</strong>：风格借鉴 / 参考图设置</summary>
              <div class="advanced-body">
                <label class="field check">
                  <input type="checkbox" v-model="listing.useStyleRef" />
                  <span><strong>借鉴图片风格</strong> — 上传参考图做风格克隆</span>
                </label>
                <template v-if="listing.useStyleRef">
                  <div class="field">
                    <span class="lbl">风格参考图来源</span>
                    <div class="seg">
                      <button :class="{active: listing.styleSrc==='upload'}" @click="listing.styleSrc='upload'" class="seg-btn">本地上传</button>
                      <button :class="{active: listing.styleSrc==='url'}" @click="listing.styleSrc='url'" class="seg-btn">图片URL</button>
                    </div>
                  </div>
                  <div v-if="listing.styleSrc==='upload'" class="field">
                    <span class="lbl">选择风格参考图（最多 4 张）</span>
                    <input type="file" accept="image/*" multiple :disabled="loading" @change="onListingStyleRefChange" class="ipt" />
                    <div v-if="listing.stylePreviews.length" class="thumb-row">
                      <div v-for="(p,i) in listing.stylePreviews" :key="i" class="thumb">
                        <img :src="p" referrerpolicy="no-referrer" />
                        <button class="thumb-x" @click="removeListingStyleRef(i)">删除</button>
                      </div>
                    </div>
                  </div>
                  <div v-if="listing.styleSrc==='url'" class="field">
                    <span class="lbl">风格参考图 URL（多个用逗号分隔）</span>
                    <input v-model="listing.styleUrl" class="ipt" :disabled="loading" placeholder="https://... 多个用逗号分隔" />
                  </div>
                  <label class="field">
                    <span class="lbl">参考强度 {{ listing.strength }}</span>
                    <input v-model.number="listing.strength" type="range" min="0" max="1" step="0.05" class="ipt" :disabled="loading" />
                  </label>
                </template>
              </div>
            </details>

            <div class="actions">
              <button class="btn-mini" @click="listingStep = 0">上一步</button>
              <button class="btn-primary" @click="nextStep">下一步：生成图片</button>
            </div>
          </div>
        </div>

        <!-- ===== Step 3: 生成参数 + 执行 ===== -->
        <div class="step-block" :class="{active: listingStep === 2}">
          <div class="step-title" @click="listingStep = 2">
            <span class="step-badge" :class="[listingStep > 2 ? 'done' : 'current', listing.results.length ? 'has-data' : '']">
              {{ listingStep > 2 ? (listing.results.length ? '已完成' : '待执行') : '当前' }}
            </span>
            <span>生成图片</span>
            <span class="step-arrow">▼</span>
          </div>
          <div class="step-content" v-show="listingStep === 2">
            <div class="row2">
              <label class="field">
                <span class="lbl">生成数量</span>
                <select v-model.number="listing.nImages" class="ipt">
                  <option :value="1">1 张</option>
                  <option :value="3">3 张</option>
                  <option :value="5">5 张（推荐）</option>
                  <option :value="8">8 张</option>
                </select>
              </label>
              <label class="field">
                <span class="lbl">模型</span>
                <select v-model="listing.model" class="ipt">
                  <option value="nano-banana-ext">nano-banana-ext（快，推荐）</option>
                  <option value="gpt-image-2">gpt-image-2（兜底）</option>
                </select>
              </label>
            </div>

            <!-- 高保真模式提示 -->
            <div class="fidelity-notice" v-if="selectedPid">
              <span class="fidelity-icon">H</span>
              <div>
                <strong>高保真图生图模式已启用</strong>
                <span class="fidelity-desc">全部图片均以1688真品图为参考生成（strength 0.75~0.82），保留商品原貌。每张图独立优化：白底主图 / 45度角 / 材质细节 / 使用场景等。</span>
              </div>
            </div>

            <!-- 主生成按钮（大 + 带进度） -->
            <div class="gen-main-area">
              <button class="btn-primary btn-large" @click="runListing" :disabled="loading">
                <span v-if="loading" class="spin">⟳</span>
                {{ loading ? '正在生成第 '+listingGenProgress+'/'+listing.nImages+' 张...' : '生成 '+listing.nImages+' 张 listing 图并上传 OSS' }}
              </button>

              <!-- 生成进度条 -->
              <div v-if="loading" class="progress-wrap">
                <div class="progress-bar"><div class="progress-fill gen-progress" :style="{width: listingGenPct+'%'}"></div></div>
                <span class="progress-text">
                  {{ listingGenStatus || ('正在调用 apimart.ai 生成高质量商品图...') }}
                </span>
              </div>

              <!-- 完成摘要 -->
              <div v-if="!loading && listing.results.length" class="gen-summary ok">
                生成完成！共 {{ listing.results.length }} 张图片，已自动上传 OSS
              </div>
              <div v-if="!loading && listing.genError" class="gen-summary err">
                {{ listing.genError }}
              </div>
            </div>

            <!-- 生成结果：图片展示 + 公网链接 -->
            <div v-if="listing.results.length" class="result-section">
              <div class="ph">生成结果（{{ listing.results.length }} 张，已自动上传 OSS）：</div>
              <div class="grid">
                <div v-for="(r, i) in listing.results" :key="i" class="card result-card">
                  <div class="card-img-wrap">
                    <img :src="r.url" referrerpolicy="no-referrer" @error="onImgError" />
                    <span class="card-badge">{{ r.slot_label }}</span>
                  </div>
                  <div class="meta">
                    <span>{{ r.slot_label }} · {{ r.model || listing.model }}</span>
                    <a :href="r.url" target="_blank">查看原图</a>
                  </div>
                  <div v-if="r.publicUrl" class="card-url">
                    <input :value="r.publicUrl" readonly class="ipt url-ipt" @focus="$event.target.select()" />
                    <button class="btn-mini" @click="copy(r.publicUrl)">复制链接</button>
                  </div>
                </div>
              </div>
            </div>

            <div class="actions">
              <button class="btn-mini" @click="listingStep = 1">上一步</button>
              <button class="btn-mini" v-if="listing.results.length" @click="listingStep = 3">查看结果</button>
            </div>
          </div>
        </div>

        <!-- ===== Step 4: 结果汇总（可选） ===== -->
        <div v-if="listingStep === 3 || listing.results.length" class="step-block" :class="{active: listingStep === 3}">
          <div class="step-title" @click="listingStep = 3">
            <span class="step-badge" :class="listing.results.length ? 'done' : (listingGenError ? 'err' : 'current')">
              {{ listing.results.length ? '已完成' : (listingGenError ? '失败' : '待查看') }}
            </span>
            <span>结果汇总</span>
            <span class="step-arrow">▼</span>
          </div>
          <div class="step-content" v-show="listingStep === 3">
            <div v-if="listing.publicUrls.length" class="public-urls">
              <div class="ph">公网URL（OSS，可直接用于 Ozon）：</div>
              <div v-for="(u, i) in listing.publicUrls" :key="i" class="url-line">
                <span class="url-no">#{{ i + 1 }}</span>
                <input :value="u" readonly class="ipt url-ipt" @focus="$event.target.select()" />
                <button class="btn-mini" @click="copy(u)">复制</button>
              </div>
            </div>
            <div v-else class="gen-summary warn">暂无结果，请先执行生成</div>
            <div class="actions">
              <button class="btn-mini" @click="listingStep = 2">返回修改参数重新生成</button>
            </div>
          </div>
        </div>

      </div>
    </div>

    <!-- 单独上传 -->
    <div v-if="mode === 'upload'" class="panel">
      <div class="panel-head">单图上传到 OSS（公网URL）</div>
      <div class="panel-body">
        <label class="field">
          <span class="lbl">图片URL</span>
          <input v-model="upload.url" class="ipt" placeholder="https: //..." />
        </label>
        <div class="actions">
          <button class="btn-primary" @click="runUpload" :disabled="loading">上传</button>
        </div>
        <div v-if="upload.publicUrl" class="public-urls">
          <div class="ph">公网URL：</div>
          <div class="url-line">
            <input :value="upload.publicUrl" readonly class="ipt url-ipt" @focus="$event.target.select()" />
            <button class="btn-mini" @click="copy(upload.publicUrl)">复制</button>
          </div>
        </div>
      </div>
    </div>

    <!-- 风格克隆组图 -->
    <div v-if="mode === 'style'" class="panel">
      <div class="panel-head">风格克隆组图（上传参考图，生成一套风格统一的商品图）</div>
      <div class="panel-body">
        <div class="field">
          <span class="lbl">参考图来源</span>
          <div class="seg">
            <button :class="{active: stylePack.refSrc==='upload'}" @click="stylePack.refSrc='upload'" class="seg-btn">本地上传</button>
            <button :class="{active: stylePack.refSrc==='url'}" @click="stylePack.refSrc='url'" class="seg-btn">图片URL</button>
          </div>
        </div>

        <div v-if="stylePack.refSrc==='upload'" class="field">
          <span class="lbl">选择参考图（可多选，最多 4 张）</span>
          <input type="file" accept="image/*" multiple:disabled="loading" @change="onStyleRefChange" class="ipt" />
          <div v-if="stylePack.refPreviews.length" class="thumb-row">
            <div v-for="(p,i) in stylePack.refPreviews" :key="i" class="thumb">
              <img :src="p" referrerpolicy="no-referrer" />
              <button class="thumb-x" @click="removeStyleRef(i)">删除</button>
            </div>
          </div>
        </div>

        <div v-if="stylePack.refSrc==='url'" class="field">
          <span class="lbl">参考图 URL（可多个，逗号分隔）</span>
          <input v-model="stylePack.refUrl" class="ipt" :disabled="loading" placeholder="https: //... 多个用逗号分隔" />
        </div>

        <label class="field">
          <span class="lbl">生成主体描述（建议英文，例: modern wooden door with glass）</span>
          <input v-model="stylePack.subject" class="ipt" :disabled="loading" placeholder="modern wooden interior door with glass panel" />
        </label>

        <div class="row2">
          <label class="field">
            <span class="lbl">生成张数</span>
            <select v-model.number="stylePack.nImages" class="ipt" :disabled="loading">
              <option :value="2">2 张</option>
              <option :value="3">3 张</option>
              <option :value="4">4 张</option>
              <option :value="5">5 张</option>
              <option :value="6">6 张</option>
            </select>
          </label>
          <label class="field">
            <span class="lbl">模型</span>
            <select v-model="stylePack.model" class="ipt" :disabled="loading">
              <option value="nano-banana-ext">nano-banana-ext（主）</option>
              <option value="gpt-image-2">gpt-image-2（兜底）</option>
            </select>
          </label>
          <label class="field">
            <span class="lbl">参考强度 {{ stylePack.strength }}</span>
            <input v-model.number="stylePack.strength" type="range" min="0" max="1" step="0.05" class="ipt" :disabled="loading" />
          </label>
        </div>

        <label class="field check">
          <input type="checkbox" v-model="stylePack.analyzeStyle" :disabled="loading" />
          <span>自动分析参考图风格（vision 抽取风格DNA，让组图更统一）</span>
        </label>

        <div class="actions">
          <button class="btn-primary" @click="runStylePack" :disabled="loading">
            {{ loading && mode==='style' ? '生成中（'+stylePack.nImages+'张）...' : '生成风格克隆组图' }}
          </button>
        </div>

        <div v-if="stylePack.styleDna" class="dna-box">
          <div class="ph">识别到的风格DNA：</div>
          <pre class="dna-json">{{ JSON.stringify(stylePack.styleDna, null, 2) }}</pre>
        </div>

        <div v-if="stylePack.results.length" class="grid">
          <div v-for="(r, i) in stylePack.results" :key="i" class="card">
            <img :src="r.url" referrerpolicy="no-referrer" @error="onImgError" />
            <div class="meta">
              <span>{{ r.label }}</span>
              <a :href="r.url" target="_blank">原图</a>
            </div>
          </div>
        </div>

        <div v-if="stylePack.publicUrls.length" class="public-urls">
          <div class="ph">公网URL（OSS，可直接用于 Ozon）：</div>
          <div v-for="(u, i) in stylePack.publicUrls" :key="i" class="url-line">
            <span class="url-no">#{{ i + 1 }}</span>
            <input :value="u" readonly class="ipt url-ipt" @focus="$event.target.select()" />
            <button class="btn-mini" @click="copy(u)">复制</button>
          </div>
        </div>
      </div>
    </div>

    <!-- 日志 -->
    <div class="panel">
      <div class="panel-head">
        调用日志
        <button class="btn-mini" @click="logs = []" style="float: right">清空</button>
      </div>
      <div class="log-area">
        <div v-for="(l, i) in logs" :key="i" class="log-line" :class="l.level">
          <span class="log-time">{{ l.time }}</span>
          <span class="log-tag">{{ l.tag }}</span>
          <span class="log-msg">{{ l.msg }}</span>
        </div>
        <div v-if="!logs.length" class="log-empty">暂无日志</div>
      </div>
    </div>
  </div>
</template>

<script>
import axios from 'axios'
import PipelineStepper from '../components/PipelineStepper.vue'
const ts = () => new Date().toTimeString().slice(0, 8)
const LS_KEY = 'ozon_listing_cfg_v1'
export default {
  name: 'ImageLab',
  components:  { PipelineStepper },
  data() {
    return {
      loading: false,
      status:  { apimart: false, oss: false, ai: false },
      modes: [
        { key: 't2i', label: '文生图（单张）' },
        { key: 'listing', label: 'Listing 组图' },
        { key: 'style', label: '风格克隆组图' },
        { key: 'upload', label: '上传到OSS' },
      ],
      mode: 't2i',
      t2i:  {
        prompt: '',
        model: 'nano-banana-ext',
        size: '1024x1024',
        n: 1,
        results: [],
      },
      listing:  {
        title: '',
        keywords: '',
        desc: '',
        ref: '',
        // 千问生成的提示词
        useAiPrompt: false,       // 是否使用千问生成的提示词
        prompts: [],              // [{role,label,prompt}]
        loadingPrompts: false,
        // 新增：风格借鉴
        useStyleRef: false,
        styleSrc: 'upload',       // 'upload' | 'url'
        styleB64: [],             // 本地上传的 base64
        stylePreviews: [],        // 预览用 dataURL
        styleUrl: '',             // URL 模式
        strength: 0.6,
        nImages: 5,               // 生成数量（可调）
        model: 'nano-banana-ext',
        results: [],
        publicUrls: [],
      },
      // 商品选择器
      products: [],
      selectedPid: null,
      // Listing 步骤式
      listingStep: 0,
      listingSteps: [
        { key: 'product', label: '选商品' },
        { key: 'prompt',  label: '配提示词' },
        { key: 'generate', label: '生图' },
        { key: 'result', label: '看结果' },
      ],
      listingGenProgress: 0,   // 当前生成到第几张
      listingGenPct: 0,         // 进度百分比
      listingGenStatus: '',     // 状态文字
      listingGenError: '',      // 错误信息
      upload:  { url: '', publicUrl: '' },
      stylePack:  {
        refSrc: 'upload',          // 'upload' 本地上传 | 'url' 公网URL
        refB64: [],               // 本地上传的 base64 列表
        refPreviews: [],          // 预览用的 objectURL/dataURL
        refUrl: '',               // URL 模式下的逗号分隔地址
        subject: '',
        nImages: 4,
        model: 'nano-banana-ext',
        strength: 0.6,
        analyzeStyle: true,
        results: [],
        publicUrls: [],
        styleDna: null,
      },
      logs: [],
    }
  },
  mounted() {
    this.loadStatus()
    this.loadProducts()
    this.loadListingConfig()
  },
  watch: {
    selectedPid() { this.saveListingConfig() },
    listing: { deep: true, handler() { this.saveListingConfig() } },
  },
  methods:  {
    log(level, tag, msg) {
      this.logs.unshift({ time: ts(), level, tag, msg })
      if (this.logs.length > 100) this.logs.length = 100
    },
    async loadStatus() {
      try {
        const r = await axios.get('/api/images/test-apimart')
        this.status.apimart = r.data?.ok === true
        this.log(this.status.apimart ? 'ok' : 'err', 'apimart', r.data?.message || 'OK')
      } catch (e) {
        this.status.apimart = false
        this.log('err', 'apimart', '未配置或不可达')
      }
      try {
        const r = await axios.get('/api/images/test-oss')
        this.status.oss = r.data?.success === true
        this.log(this.status.oss ? 'ok' : 'err', 'oss', r.data?.bucket ? `bucket=${r.data.bucket}` : '未配置')
      } catch (e) {
        this.status.oss = false
        this.log('err', 'oss', '未配置')
      }
      try {
        const r = await axios.get('/api/settings')
        const s = r.data || {}
        this.status.ai = !!s.ai_api_key
      } catch (e) {}
    },
    async loadProducts() {
      try {
        const r = await axios.get('/api/products?limit=50')
        this.products = (r.data?.items || r.data || []).filter(p => p && p.id)
        // 商品列表加载完后，若已恢复选中的商品，自动拉取其 OSS 上已生成的图
        if (this.selectedPid) this.loadAiImagesFromProduct(this.selectedPid)
      } catch (e) {
        this.log('err', 'products', '加载商品列表失败: ' + e.message)
      }
    },
    onSelectProduct() {
      if (!this.selectedPid) return
      const p = this.products.find(x => x.id === this.selectedPid)
      if (!p) return
      // 自动填充
      this.listing.title = p.title_ru || p.title_cn || ''
      this.listing.keywords = p.keywords || ''
      this.listing.desc = p.description_ru || p.description_cn || ''
      // 自动取采集图作为参考图（取第一张有效商品图）
      const imgs = this._parseImages(p.images)
      const validImg = imgs.find(img => {
        const url = typeof img === 'string' ? img: (img.url || '')
        return url && !url.includes('.svg') && url.startsWith('http')
      })
      if (validImg) {
        const refUrl = typeof validImg === 'string' ? validImg:validImg.url
        this.listing.ref = refUrl
        this.log('ok', 'product', `已填充 #${p.id} 数据，自动设置参考图`)
      } else {
        this.listing.ref = ''
        this.log('ok', 'product', `已填充 #${p.id} 数据，无可用参考图`)
      }
      // 自动加载该商品在 OSS 上已生成的图（已存库，无需重新生图、不浪费 token）
      this.loadAiImagesFromProduct(p.id)
    },
    _parseImages(images) {
      if (!images) return []
      try { const arr = typeof images === 'string' ? JSON.parse(images) : images; return Array.isArray(arr) ? arr: [] }
      catch { return [] }
    },
    async quickTest() {
      this.loading = true
      try {
        await this.loadStatus()
        this.log('ok', 'health', 'apimart=' + this.status.apimart + ' oss=' + this.status.oss)
      } finally {
        this.loading = false
      }
    },
    onImgError(e) {
      e.target.style.opacity = '0.3'
    },
    // 从商品已存储的 OSS 图片中加载 AI 生成的图（不重新生图，省 token）
    loadAiImagesFromProduct(pid) {
      if (!pid) { this.log('warn', 'oss', '请先选择商品'); return }
      const p = this.products.find(x => x.id === pid)
      if (!p) { this.log('warn', 'oss', '未找到商品 #' + pid + '，无法加载已有图'); return }
      const imgs = this._parseImages(p.images)
      const aiImgs = imgs.filter(i => {
        const o = typeof i === 'string' ? { url: i } : i
        return o && o.url && (o.source === 'ai' || (o.role && o.role !== 'original'))
      })
      if (!aiImgs.length) {
        this.log('info', 'oss', '该商品在 OSS 上暂无已生成的图，可点“生成图片”创建')
        return
      }
      this.listing.results = aiImgs.map((i, idx) => {
        const o = typeof i === 'string' ? { url: i } : i
        const label = (o.role && o.role !== 'ai') ? o.role : ('AI图' + (idx + 1))
        return { url: o.url, slot_label: label, model: this.listing.model, publicUrl: o.url }
      })
      this.listing.publicUrls = this.listing.results.map(r => r.url)
      this.log('ok', 'oss', `已从 OSS 加载 ${this.listing.results.length} 张已生成图片，无需重新生成`)
      if (this.listingStep < 3) this.listingStep = 3
    },
    copy(text) {
      navigator.clipboard?.writeText(text).then(() => this.log('ok', 'clip', '已复制'))
    },
    // 持久化 Listing 配置（含千问提示词），避免刷新/失败后白做功、重复花钱
    saveListingConfig() {
      const l = this.listing
      const cfg = {
        title: l.title,
        keywords: l.keywords,
        desc: l.desc,
        ref: l.ref,
        useAiPrompt: l.useAiPrompt,
        prompts: l.prompts,            // 千问生成的提示词——核心保留，不再重调 API
        useStyleRef: l.useStyleRef,
        styleSrc: l.styleSrc,
        styleUrl: l.styleUrl,
        strength: l.strength,
        nImages: l.nImages,
        model: l.model,
        results: l.results,          // 已生成的 OSS 图片也持久化，刷新不丢
        publicUrls: l.publicUrls,
      }
      try {
        localStorage.setItem(LS_KEY, JSON.stringify({ selectedPid: this.selectedPid, listing: cfg }))
      } catch (e) { /* 容量超限时忽略（注意：styleB64 不入库，避免爆存储） */ }
    },
    loadListingConfig() {
      try {
        const raw = localStorage.getItem(LS_KEY)
        if (!raw) return
        const saved = JSON.parse(raw)
        if (saved.selectedPid !== undefined && saved.selectedPid !== null) this.selectedPid = saved.selectedPid
        if (saved.listing) Object.assign(this.listing, saved.listing)
        // 恢复后根据实际数据决定步骤位置，不盲目跳转
        const n = this.listing.prompts ? this.listing.prompts.length : 0
        const hasResults = this.listing.results && this.listing.results.length > 0
        if (hasResults) {
          this.listingStep = 3   // 有结果才跳到结果页
          this.log('info', '配置', `已自动恢复：${n}条提示词 + ${this.listing.results.length}张结果图，可直接查看`)
        } else if (n > 0) {
          this.listingStep = Math.min(this.listingStep, 2)  // 有提示词但无结果，最多到生图步骤
          this.log('info', '配置', `已自动恢复上次配置，含 ${n} 条千问提示词，可直接点"生成图片"`)
        } else if (this.listing.title) {
          this.listingStep = 0
          this.log('info', '配置', `已自动恢复上次商品配置：${this.listing.title.slice(0, 30)}`)
        }
      } catch (e) {}
    },
    resetListingConfig() {
      try { localStorage.removeItem(LS_KEY) } catch (e) {}
      this.selectedPid = null
      this.listing = {
        title: '', keywords: '', desc: '', ref: '',
        useAiPrompt: false, prompts: [], loadingPrompts: false,
        useStyleRef: false, styleSrc: 'upload', styleB64: [], stylePreviews: [], styleUrl: '', strength: 0.6,
        nImages: 5, model: 'nano-banana-ext', results: [], publicUrls: [],
      }
      this.listingStep = 0
      this.log('info', '配置', '已清空配置，回到初始状态')
    },
    async runT2i() {
      if (!this.t2i.prompt.trim()) {
        this.log('warn', 't2i', 'prompt 不能为空')
        return
      }
      this.loading = true
      try {
        this.log('info', 't2i', '生成中: ' + this.t2i.model)
        const r = await axios.post('/api/images/generate', {
          prompt: this.t2i.prompt,
          model: this.t2i.model,
          size: this.t2i.size,
          n: this.t2i.n,
        })
        if (r.data.success) {
          this.t2i.results = r.data.images.map(u => ({ url: u, model: this.t2i.model }))
          this.log('ok', 't2i', `生成 ${this.t2i.results.length} 张`)
        } else {
          this.log('err', 't2i', r.data.message || '生成失败')
        }
      } catch (e) {
        this.log('err', 't2i', e.response?.data?.detail || e.message)
      } finally {
        this.loading = false
      }
    },
    async runListing() {
      if (!this.listing.title.trim()) {
        this.log('warn', 'listing', '标题不能为空')
        return
      }
      // 风格借鉴模式校验
      if (this.listing.useStyleRef) {
        const hasUpload = this.listing.styleSrc === 'upload' && this.listing.styleB64.length > 0
        const hasUrl = this.listing.styleSrc === 'url' &&
          this.listing.styleUrl.split(',').map(s => s.trim()).filter(Boolean).length > 0
        if (!hasUpload && !hasUrl) {
          this.log('warn', 'listing', '开启风格借鉴后，请上传参考图或填写URL')
          return
        }
      }
      // 初始化进度
      this.loading = true
      this.listingGenProgress = 0
      this.listingGenPct = 0
      this.listingGenStatus = '准备生成参数...'
      this.listingGenError = ''
      this.listing.results = []
      this.listing.publicUrls = []
      try {
        const n = this.listing.nImages
        this.log('info', 'listing', `生成 ${n} 张 listing 图（模型=${this.listing.model}, 风格借鉴=${this.listing.useStyleRef}）并自动上传 OSS...`)
        this.listingGenStatus = `正在调用 AI 生图服务（${n}张）...`
        this.listingGenPct = 10

        // 构建请求体
        const body = {
          product_id: this.selectedPid || null,   // 后端 generate-listing-v2 必须有 product_id
          title: this.listing.title,
          keywords: this.listing.keywords,
          description: this.listing.desc,
          n_images: n,
          model: this.listing.model,
          upload_to_oss: true,  // 始终自动上传，不再单独按钮
        }

        // 千问生成的提示词：作为 custom_prompts 交给 v2 端点（普通 listing 模式才用）
        if (!this.listing.useStyleRef && this.listing.useAiPrompt && this.listing.prompts.length) {
          body.custom_prompts = this.listing.prompts.slice(0, n).map(p => p.prompt)
        }

        if (this.listing.useStyleRef) {
          // 风格克隆模式 → 调用 style-pack 端点
          body.subject = this.listing.title + ', ' + this.listing.keywords
          body.strength = this.listing.strength
          body.analyze_style = true
          body.analyze_model = 'gpt-4o'
          body.size = '1024x1024'
          if (this.listing.styleSrc === 'upload') {
            body.ref_images_b64 = this.listing.styleB64
          } else {
            body.reference_urls = this.listing.styleUrl.split(',').map(s => s.trim()).filter(Boolean)
          }
        } else {
          // 普通 listing 模式 → 调用 generate-listing 或 generate-listing-v2
          body.ref_image_url = this.listing.ref || null
        }

        // 根据模式选择端点
        const endpoint = this.listing.useStyleRef
          ? '/api/images/style-pack'
          : '/api/images/generate-listing-v2'

        const r = await axios.post(endpoint, body)

        if (r.data.success) {
          this.listingGenPct = 80
          this.listingGenStatus = '图片生成完成，正在处理结果...'
          // 统一解析结果
          const imgs = r.data.images || []
          const publicUrls = r.data.urls || r.data.public_urls || []

          // 角色标签池（高保真模式中文标签，循环使用）
          const roleLabels = ['白底主图', '45度角展示', '材质细节特写', '功能卖点特写', '工作场景', '生活氛围', '尺寸参考', '套装展示']

          this.listing.results = imgs.map((it, i) => {
            const url = typeof it === 'string' ? it: (it.public_url || it.url || (it.image && (it.image.url || it.image.b64_json)) || '')
            return {
              url,
              publicUrl: publicUrls[i] || url,
              slot_label: (typeof it === 'object' && (it.label || it.role)) || roleLabels[i] || `图${i+1}`,
              model: this.listing.model,
            }
          })
          // 也存一份 flat 的 publicUrls 用于兼容
          this.listing.publicUrls = this.listing.results.map(r => r.publicUrl).filter(Boolean)

          this.log('ok', 'listing', `生成 ${this.listing.results.length}/${n} 张, OSS链接 ${this.listing.publicUrls.length} 张`)
          this.listingGenPct = 100
          this.listingGenStatus = '全部完成！'
          this.listingGenProgress = n
          // 自动跳到结果步骤
          if (this.listingStep < 3) this.listingStep = 3
        } else {
          const errMsg = r.data.message || r.data.error || '生成失败'
          this.log('err', 'listing', errMsg)
          this.listingGenError = errMsg
          this.listingGenStatus = '生成失败'
        }
      } catch (e) {
        const errMsg = e.response?.data?.detail || e.response?.data?.message || e.message
        this.log('err', 'listing', errMsg)
        this.listingGenError = errMsg
        this.listingGenStatus = '请求失败'
      } finally {
        this.loading = false
      }
    },
    // ---- Listing 步骤导航 ----
    nextStep() {
      if (this.listingStep < this.listingSteps.length - 1) {
        this.listingStep++
        // 自动滚动到当前步骤
        this.$nextTick(() => {
          const el = document.querySelector('.step-block.active')
          if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' })
        })
      }
    },
    // ---- Listing 千问生成提示词（增强反馈） ----
    async genAiPrompts() {
      if (!this.listing.title.trim()) {
        this.log('warn', 'ai', '请先选择商品或填写标题')
        return
      }
      // 清空旧结果
      this.listing.prompts = []
      this.listingGenError = ''
      this.listing.loadingPrompts = true
      try {
        const body = {
          title: this.listing.title,
          keywords: this.listing.keywords,
          desc: this.listing.desc,
          n_images: this.listing.nImages,
        }
        if (this.selectedPid) body.product_id = this.selectedPid
        this.log('info', 'ai', `千问生成 ${this.listing.nImages} 条提示词...`)
        const r = await axios.post('/api/images/ai-listing-prompts', body)
        if (r.data.success) {
          this.listing.prompts = r.data.prompts
          this.saveListingConfig()   // 千问结果立即落盘，防止刷新/失败后白做功、重复花钱
          this.log('ok', 'ai', `千问生成 ${r.data.count} 条提示词，已自动保存，可编辑后生成`)
        } else {
          this.log('err', 'ai', r.data.error || '生成失败')
        }
      } catch (e) {
        this.log('err', 'ai', e.response?.data?.detail || e.response?.data?.message || e.message)
      } finally {
        this.listing.loadingPrompts = false
      }
    },
    async uploadListing() {
      this.loading = true
      try {
        const urls = this.listing.results.map(r => r.url).filter(Boolean)
        this.log('info', 'oss', `上传 ${urls.length} 张到 OSS...`)
        const r = await axios.post('/api/images/upload', { urls })
        if (r.data.success) {
          this.listing.publicUrls = r.data.public_urls || []
          this.log('ok', 'oss', `上传 ${this.listing.publicUrls.length} 张`)
        } else {
          this.log('err', 'oss', r.data.message || '上传失败')
        }
      } catch (e) {
        this.log('err', 'oss', e.response?.data?.detail || e.message)
      } finally {
        this.loading = false
      }
    },
    async runUpload() {
      if (!this.upload.url) {
        this.log('warn', 'upload', 'URL 不能为空')
        return
      }
      this.loading = true
      try {
        const r = await axios.post('/api/images/upload', { urls: [this.upload.url] })
        if (r.data.success) {
          this.upload.publicUrl = r.data.public_urls?.[0] || ''
          this.log('ok', 'oss', '上传成功')
        } else {
          this.log('err', 'oss', r.data.message || '上传失败')
        }
      } catch (e) {
        this.log('err', 'oss', e.response?.data?.detail || e.message)
      } finally {
        this.loading = false
      }
    },
    onStyleRefChange(e) {
      const files = Array.from(e.target.files || [])
      for (const f of files) {
        if (this.stylePack.refB64.length >= 4) {
          this.log('warn', 'style', '参考图最多 4 张，已忽略多余文件')
          break
        }
        const reader = new FileReader()
        reader.onload = () => {
          const dataUrl = reader.result
          this.stylePack.refB64.push(dataUrl.split(',')[1]) // 去掉 data: ...;base64, 前缀
          this.stylePack.refPreviews.push(dataUrl)
        }
        reader.onerror = () => this.log('err', 'style', '读取文件失败: ' + f.name)
        reader.readAsDataURL(f)
      }
      e.target.value = '' // 允许重复选同一文件
    },
    removeStyleRef(i) {
      this.stylePack.refB64.splice(i, 1)
      this.stylePack.refPreviews.splice(i, 1)
    },
    // ---- Listing 风格借鉴参考图 ----
    onListingStyleRefChange(e) {
      const files = Array.from(e.target.files || [])
      for (const f of files) {
        if (this.listing.styleB64.length >= 4) {
          this.log('warn', 'listing', '风格参考图最多 4 张，已忽略多余文件')
          break
        }
        const reader = new FileReader()
        reader.onload = () => {
          const dataUrl = reader.result
          this.listing.styleB64.push(dataUrl.split(',')[1])
          this.listing.stylePreviews.push(dataUrl)
        }
        reader.onerror = () => this.log('err', 'listing', '读取文件失败: ' + f.name)
        reader.readAsDataURL(f)
      }
      e.target.value = ''
    },
    removeListingStyleRef(i) {
      this.listing.styleB64.splice(i, 1)
      this.listing.stylePreviews.splice(i, 1)
    },
    async runStylePack() {
      // 校验
      if (!this.stylePack.subject.trim()) {
        this.log('warn', 'style', '请填写生成主体描述')
        return
      }
      const hasUpload = this.stylePack.refSrc === 'upload' && this.stylePack.refB64.length > 0
      const hasUrl = this.stylePack.refSrc === 'url' &&
        this.stylePack.refUrl.split(',').map(s => s.trim()).filter(Boolean).length > 0
      if (!hasUpload && !hasUrl) {
        this.log('warn', 'style', '请上传参考图或填写参考图URL')
        return
      }
      this.loading = true
      this.stylePack.results = []
      this.stylePack.publicUrls = []
      this.stylePack.styleDna = null
      try {
        this.log('info', 'style', `生成 ${this.stylePack.nImages} 张风格克隆图, 模型=${this.stylePack.model}`)
        const body = {
          subject: this.stylePack.subject,
          n_images: this.stylePack.nImages,
          model: this.stylePack.model,
          size: '1024x1024',
          strength: this.stylePack.strength,
          analyze_style: this.stylePack.analyzeStyle,
          analyze_model: 'gpt-4o',
          extra_hint: '',
          upload_to_oss: true,
          save_to_product: false,
        }
        if (this.stylePack.refSrc === 'upload') {
          body.ref_images_b64 = this.stylePack.refB64
        } else {
          body.reference_urls = this.stylePack.refUrl.split(',').map(s => s.trim()).filter(Boolean)
        }
        const r = await axios.post('/api/images/style-pack', body)
        if (r.data.success) {
          this.stylePack.styleDna = r.data.style || null
          const imgs = r.data.images || []
          this.stylePack.results = imgs.map(it => ({
            url: it.public_url || (it.image && (it.image.url || it.image.b64_json)) || '',
            label: it.label || it.role || '',
          }))
          this.stylePack.publicUrls = imgs
            .map(it => it.public_url || (it.image && it.image.url))
            .filter(Boolean)
          const dna = this.stylePack.styleDna
            ? ` 风格=${dna.style||''} 色调=${(dna.colors||[]).join('/')}`
            : ''
          this.log('ok', 'style', `生成 ${this.stylePack.results.length} 张, 上传OSS ${this.stylePack.publicUrls.length} 张${dna}`)
        } else {
          this.log('err', 'style', r.data.message || '生成失败')
        }
      } catch (e) {
        this.log('err', 'style', e.response?.data?.detail || e.response?.data?.message || e.message)
      } finally {
        this.loading = false
      }
    },
  },
}
</script>

<style scoped>
.img-lab { max-width: 1280px; }
.status-bar {
  display: flex; align-items: center; gap: 16px; padding: 10px 16px;
  background: #ffffff; border: 1px solid #e5e7eb; border-radius: 8px;
  margin-bottom: 16px;
}
.status-item { display: flex; align-items: center; gap: 6px; font-size: 13px; color: #374151; }
.status-item.right { margin-left: auto; }
.dot { width: 8px; height: 8px; border-radius: 50%; }
.dot.on { background: #4caf50; box-shadow: 0 0 6px rgba(76,175,80,0.6); }
.dot.off { background: #ef5350; }

.mode-tabs { display: flex; gap: 4px; margin-bottom: 16px; border-bottom: 1px solid #e5e7eb; }
.mode-tab {
  background: transparent; border: none; color: #374151; padding: 10px 18px;
  cursor: pointer; font-size: 14px; border-bottom: 2px solid transparent;
}
.mode-tab.active { color: #0284c7; border-bottom-color: #4fc3f7; font-weight: 600; }

.panel {
  background: #ffffff; border: 1px solid #e5e7eb; border-radius: 10px;
  margin-bottom: 16px; overflow: hidden;
}
.panel-head {
  padding: 12px 16px; background: #ffffff; border-bottom: 1px solid #e5e7eb;
  font-size: 14px; color: #0284c7; font-weight: 600;
}
.panel-body { padding: 16px; }
.cfg-tip {
  background: #eff6ff; border: 1px solid #bfdbfe; color: #1e40af;
  padding: 8px 12px; border-radius: 6px; font-size: 12px; line-height: 1.6; margin-bottom: 14px;
}
.fidelity-notice {
  display: flex; gap: 10px; align-items: flex-start;
  background: #ecfdf5; border: 1px solid #a7f3d0; color: #065f46;
  padding: 10px 14px; border-radius: 8px; font-size: 12px; line-height: 1.6; margin-bottom: 14px;
}
.fidelity-icon {
  width: 28px; height: 28px; background: #10b981; color: white;
  border-radius: 50%; display: flex; align-items: center; justify-content: center;
  font-weight: 700; font-size: 13px; flex-shrink: 0;
}
.fidelity-desc { display: block; margin-top: 2px; opacity: 0.85; }
.field { display: block; margin-bottom: 12px; }
.lbl { display: block; font-size: 12px; color: #374151; margin-bottom: 4px; }
.ipt {
  background: #ffffff; border: 1px solid #e5e7eb; color: #1f2937;
  padding: 8px 12px; border-radius: 6px; font-size: 13px; outline: none; width: 100%;
}
.ipt:focus { border-color: #4fc3f7; }
.area { resize: vertical; font-family: inherit; }
.row2 { display: grid; grid-template-columns: 2fr 1fr 0.5fr; gap: 12px; }
.actions { display: flex; gap: 8px; margin-top: 12px; }
.btn-primary {
  background: #4fc3f7; border: none; color: #9ca3af; padding: 8px 18px;
  border-radius: 6px; cursor: pointer; font-weight: 600; font-size: 13px;
}
.btn-primary:disabled { background: #2d4a6b; cursor:not-allowed; }
.btn-secondary {
  background: transparent; border: 1px solid #2d4a6b; color: #374151;
  padding: 8px 18px; border-radius: 6px; cursor: pointer; font-size: 13px;
}
.btn-secondary:disabled { opacity: 0.5; cursor:not-allowed; }
.btn-mini {
  background: transparent; border: 1px solid #2d4a6b; color: #374151;
  padding: 4px 10px; border-radius: 4px; cursor: pointer; font-size: 11px;
}
.grid {
  display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
  gap: 12px; margin-top: 12px;
}
.card {
  border: 1px solid #e5e7eb; border-radius: 8px; overflow: hidden; background: #ffffff;
}
.card img { width: 100%; aspect-ratio: 1; object-fit: cover; display: block; }
.meta { display: flex; justify-content: space-between; padding: 6px 10px; font-size: 11px; color: #374151; }
.meta a { color: #0284c7; text-decoration: none; }

.public-urls { margin-top: 12px; padding: 10px; background: #ffffff; border-radius: 6px; }
.ph { font-size: 12px; color: #0284c7; margin-bottom: 6px; }
.url-line { display: flex; align-items: center; gap: 6px; margin-bottom: 6px; }
.url-no { color: #374151; font-size: 11px; min-width: 24px; }
.url-ipt { font-family: monospace; font-size: 11px; }

.log-area {
  max-height: 220px; overflow-y: auto; padding: 10px;
  font-family: 'Consolas', monospace; font-size: 12px;
}
.log-line { padding: 3px 0; display: flex; gap: 8px; }
.log-time { color: #374151; }
.log-tag { min-width: 60px; }
.log-msg { color: #1f2937; word-break: break-all; }
.log-line.ok .log-tag { color: #4caf50; }
.log-line.err .log-tag { color: #ef5350; }
.log-line.warn .log-tag { color: #ffc107; }
.log-line.info .log-tag { color: #0284c7; }
.log-empty { color: #374151; text-align: center; padding: 20px; }

.seg { display: inline-flex; border: 1px solid #e5e7eb; border-radius: 6px; overflow: hidden; }
.seg-btn {
  background: transparent; border: none; color: #374151; padding: 7px 16px;
  cursor: pointer; font-size: 13px;
}
.seg-btn.active { background: #2d4a6b; color: #1f2937; }

.thumb-row { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 10px; }
.thumb { position: relative; width: 88px; height: 88px; border: 1px solid #e5e7eb; border-radius: 8px; overflow: hidden; background: #ffffff; }
.thumb img { width: 100%; height: 100%; object-fit: cover; display: block; }
.thumb-x {
  position: absolute; top: 2px; right: 2px; background: #ffffff;
  border: 1px solid #e5e7eb; color: #ef5350; font-size: 10px; padding: 1px 6px;
  border-radius: 4px; cursor: pointer;
}

.field.check { display: flex; align-items: center; gap: 8px; }
.field.check input { width: auto; }
.field.check span { font-size: 12px; color: #374151; }

.dna-box { margin-top: 12px; padding: 10px; background: #ffffff; border-radius: 6px; border: 1px solid #e5e7eb; }
.dna-json {
  margin: 6px 0 0; font-family: 'Consolas', monospace; font-size: 12px; color: #1f2937;
  white-space: pre-wrap; word-break: break-all; max-height: 240px; overflow-y: auto;
}

/* Listing 结果区 */
.result-section { margin-top: 16px; }
.result-card { display: flex; flex-direction: column; }
.card-img-wrap { position: relative; }
.card-badge {
  position: absolute; top: 6px; left: 6px;
  background: rgba(59, 130, 246, 0.9); color: #9ca3af;
  font-size: 11px; font-weight: 600; padding: 2px 8px; border-radius: 4px;
}
.card-url {
  padding: 6px 10px; border-top: 1px solid #e5e7eb;
  display: flex; align-items: center; gap: 6px;
}
.hint { font-size: 11px; color: #374151; margin-left: 8px; }

/* 千问提示词列表 */
.prompt-list { margin-top: 12px; border-top: 1px dashed #e5e7eb; padding-top: 10px; }
.prompt-row { display: flex; gap: 10px; align-items: flex-start; margin-bottom: 10px; }
.prompt-label {
  flex: 0 0 64px; font-size: 12px; color: #0284c7; padding-top: 8px;
  text-align: right; font-weight: 600;
}
.prompt-row .area { flex: 1; }

/* ===== 步骤式布局 ===== */
.step-bar {
  display: flex; align-items: center; gap: 0; position: relative;
  margin-bottom: 20px; padding: 0 8px;
}
.step-item {
  display: flex; align-items: center; gap: 6px; z-index: 1;
  padding: 6px 12px; border-radius: 20px; font-size: 13px;
  color: #9ca3af; background: #f3f4f6; transition: all 0.3s;
}
.step-item.active { color: #ffffff; background: #3b82f6; font-weight: 600; }
.step-item.done { color: #10b981; background: #ecfdf5; }
.step-num {
  width: 22px; height: 22px; border-radius: 50%; display: flex;
  align-items: center; justify-content: center; font-size: 11px; font-weight: 700;
  background: rgba(255,255,255,0.3); color: inherit;
}
.step-item.done .step-num { background: #10b981; color: #fff; }
.step-label { white-space: nowrap; }
.step-line {
  position: absolute; top: 50%; left: 40px; right: 40px;
  height: 3px; background: #e5e7eb; border-radius: 2px; transform: translateY(-50%);
  z-index: 0;
}
.step-line-fill {
  height: 100%; background: #3b82f6; border-radius: 2px;
  transition: width 0.4s ease;
}

/* 步骤块 */
.step-block { margin-bottom: 8px; border: 1px solid #e5e7eb; border-radius: 10px; overflow: hidden; background: #fafbfc; }
.step-block.active { border-color: #3b82f6; background: #ffffff; box-shadow: 0 2px 8px rgba(59,130,246,0.08); }
.step-title {
  display: flex; align-items: center; gap: 10px; padding: 12px 16px;
  cursor: pointer; user-select: none; font-size: 14px; font-weight: 600;
  color: #374151; background: #f9fafb; border-bottom: 1px solid transparent;
  transition: background 0.2s;
}
.step-block.active .step-title { background: #eff6ff; border-bottom-color: #bfdbfe; color: #1d4ed8; }
.step-title:hover { background: #f3f4f6; }
.step-arrow { margin-left: auto; font-size: 10px; color: #9ca3af; transition: transform 0.2s; }
.step-block.active .step-arrow { transform: rotate(180deg); }

.step-badge {
  display: inline-flex; align-items: center; padding: 2px 10px;
  border-radius: 12px; font-size: 11px; font-weight: 700;
  background: #fef3c7; color: #d97706;
}
.step-badge.done { background: #d1fae5; color: #059669; }
.step-badge.current { background: #dbeafe; color: #2563eb; }
.step-badge.err { background: #fee2e2; color: #dc2626; }
.step-badge.has-data { background: #c7d2fe; color: #4338ca; }

.step-content { padding: 16px; }

/* AI 提示词生成区 */
.ai-prompt-config { margin-bottom: 12px; }
.ai-gen-area { margin-top: 10px; padding: 14px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; }
.ai-gen-header { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.btn-gen-prompts {
  display: inline-flex; align-items: center; gap: 6px;
  padding: 10px 20px; font-size: 14px; font-weight: 600;
  background: #3b82f6 !important; color: #ffffff !important;
  border: none; border-radius: 8px; cursor: pointer;
  transition: all 0.2s; box-shadow: 0 2px 6px rgba(59,130,246,0.25);
}
.btn-gen-prompts:hover:not(:disabled) { background: #2563eb !important; box-shadow: 0 4px 12px rgba(59,130,246,0.35); }
.btn-gen-prompts:disabled { opacity: 0.6; cursor: not-allowed; }
.hint-warn { color: #f59e0b; }

/* 进度条 */
.progress-wrap { margin-top: 10px; width: 100%; }
.progress-bar {
  width: 100%; height: 8px; background: #e5e7eb; border-radius: 4px; overflow: hidden;
}
.progress-fill {
  height: 100%; border-radius: 4px; transition: width 0.5s ease;
  background: linear-gradient(90deg, #3b82f6, #60a5fa);
  animation: progress-pulse 1.5s ease-in-out infinite;
}
.prompt-progress { width: 30%; animation-duration: 2s; }
.gen-progress { width: 0%; }
@keyframes progress-pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.7; }
}
.progress-text { display: block; margin-top: 6px; font-size: 12px; color: #6b7280; }

/* 提示词列表头 */
.prompt-list-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
.prompt-list-head span { font-size: 13px; font-weight: 600; color: #374151; }

/* 高级折叠选项 */
.advanced-section { margin-top: 12px; border: 1px dashed #d1d5db; border-radius: 8px; }
.advanced-details summary { cursor: pointer; padding: 10px 14px; font-size: 13px; color: #4b5563; }
.advanced-body { padding: 0 14px 14px; }
.advanced-section summary { list-style: none; display: flex; align-items: center; gap: 6px; font-weight: 500; }
.advanced-section summary::-webkit-details-marker { display: none; }
.advanced-section summary::before { content: '▶'; font-size: 10px; transition: transform 0.2s; }
.advanced-section[open] summary::before { transform: rotate(90deg); }
.ai-skip-hint { padding: 8px 12px; background: #fefce8; border-radius: 6px; }

/* 主生成按钮（大） */
.gen-main-area { margin: 16px 0; padding: 20px; background: #f0fdf4; border: 1px solid #bbf7d0; border-radius: 10px; text-align: center; }
.btn-large {
  display: inline-flex; align-items: center; gap: 8px;
  padding: 14px 32px; font-size: 15px; font-weight: 700;
  background: #10b981 !important; color: #ffffff !important;
  border: none; border-radius: 10px; cursor: pointer;
  box-shadow: 0 4px 14px rgba(16,185,129,0.3);
  transition: all 0.2s;
}
.btn-large:hover:not(:disabled) { background: #059669 !important; box-shadow: 0 6px 20px rgba(16,185,129,0.4); transform: translateY(-1px); }
.btn-large:disabled { opacity: 0.6; cursor: not-allowed; transform: none; }

/* 完成摘要 */
.gen-summary { padding: 10px 16px; border-radius: 8px; font-size: 13px; font-weight: 600; margin-top: 10px; }
.gen-summary.ok { background: #ecfdf5; color: #059669; border: 1px solid #a7f3d0; }
.gen-summary.err { background: #fef2f2; color: #dc2626; border: 1px solid #fecaca; }
.gen-summary.warn { background: #fffbeb; color: #d97706; border: 1px solid #fde68a; }

/* 旋转动画 */
.spin { display: inline-block; animation: spin 1s linear infinite; }
@keyframes spin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }
</style>
