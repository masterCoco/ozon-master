<template>
  <div class="listing-page">
    <div class="page-header">
      <h2>Ozon 上架</h2>
      <p class="page-subtitle">将优化好的商品发布到 Ozon 店铺 · 左侧编辑，右侧实时预览</p>
    </div>

    <PipelineStepper current="listing" />

    <!-- Ozon API 状态条 -->
    <div class="ozon-api-status" :class="ozonStatus.valid ? 'ok' : (ozonStatus.has_credentials ? 'invalid' : 'missing')">
      <span class="status-dot"></span>
      <span class="status-text">
        <template v-if="ozonStatus.valid">Ozon API 已连接 — 真实上架模式</template>
        <template v-else-if="ozonStatus.has_credentials">Ozon API 凭证无效:  {{ ozonStatus.error }}</template>
        <template v-else>
          未配置 Ozon API — 当前为<strong>模拟上架模式</strong>
          <a href="https: //seller.ozon.ru/app/settings/api-keys" target="_blank" class="ozon-link">获取 API 密钥</a>
        </template>
      </span>
      <button @click="checkOzonStatus" :disabled="checkingStatus" class="btn-status-refresh">
        {{ checkingStatus ? '检测中…' : '重新检测' }}
      </button>
    </div>

    <!-- 工具栏 -->
    <div class="toolbar">
      <div class="toolbar-left">
        <span class="toolbar-info" v-if="products.length">
          <b>{{ optimizedCount }}</b> 个已优化 · <b>{{ listedCount }}</b> 个已上架
        </span>
        <span class="toolbar-info muted" v-else>还没有已优化的商品，请先去「AI 优化」处理</span>
      </div>
      <div class="toolbar-right">
        <span class="mode-badge" :class="ozonStatus.valid ? 'real' : 'mock'">
          {{ ozonStatus.valid ? '真实 API' : '模拟模式' }}
        </span>
        <button @click="batchList" :disabled="!selected.length || listing" class="btn-primary">
          批量上架 ({{ selected.length }})
        </button>
      </div>
    </div>

    <!-- 上架记录 -->
    <div class="records-section" v-if="records.length">
      <div class="section-header" @click="showRecords = !showRecords">
        <span>上架记录 ({{ records.length }})</span>
        <span class="expand-icon">{{ showRecords ? '收起' : '展开' }}</span>
      </div>
      <div v-if="showRecords" class="records-list">
        <div class="record-item" v-for="r in records.slice(0, 10)" :key="r.id">
          <span class="record-sku">{{ r.ozon_sku }}</span>
          <span class="record-status" :class="r.listing_status">
            {{ r.listing_status === 'success' ? '成功' : '失败' }}
          </span>
          <span class="record-time">{{ formatTime(r.created_at) }}</span>
        </div>
      </div>
    </div>

    <!-- 商品列表 -->
    <div v-if="products.length" class="products-table-wrap">
      <table class="products-table">
        <thead>
          <tr>
            <th class="col-check"><input type="checkbox" @change="toggleAll" :checked="allSelected" /></th>
            <th class="col-id">ID</th>
            <th class="col-title">商品</th>
            <th class="col-price">售价</th>
            <th class="col-status">状态</th>
            <th class="col-action">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="p in products" :key="p.id" :class="{ listed: p.status === 'listed' }">
            <td>
              <input type="checkbox" :value="p.id" v-model="selected" :disabled="p.status !== 'optimized'" />
            </td>
            <td class="id-cell">#{{ p.id }}</td>
            <td>
              <div class="product-title">{{ p.title_cn || p.title_ru || '未命名' }}</div>
              <div class="product-title-ru" v-if="p.title_ru">{{ p.title_ru }}</div>
            </td>
            <td class="price-cell">
              <template v-if="p.price_rub">{{ p.price_rub }} ₽</template>
              <template v-else>—</template>
            </td>
            <td>
              <span class="status-badge" :class="statusClass(p.status)">
                {{ statusLabel(p.status) }}
              </span>
            </td>
            <td>
              <div class="action-btns">
                <button v-if="p.status === 'optimized'" @click="openReview(p)" class="btn-sm btn-primary-sm" :disabled="listing">
                  {{ hasDraft(p.id) ? '继续编辑' : '审核上架' }}
                </button>
                <span v-else-if="p.status === 'listed'" class="listed-label">已上架</span>
                <span v-else class="hint">需先优化</span>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-else class="empty-state">
      <div class="empty-text">还没有商品。流程：1688 选品 → 快速入库 → AI 优化 → 上架</div>
    </div>

    <!-- Toast -->
    <div v-if="toast.show" class="toast" :class="toast.type">{{ toast.message }}</div>

    <!-- ============================================================
         上架前审核 — 重做样式：左侧垂直导航 + 中间编辑 + 右侧预览
         ============================================================ -->
    <div v-if="reviewProduct" class="review-modal-mask" @click.self="closeReview">
      <div class="review-modal review-modal-wide">

        <!-- 草稿恢复提示条 -->
        <div v-if="draftRestored" class="draft-banner">
          <span class="draft-banner-text">已恢复上次未完成的草稿（{{ formatDraftTime(lastDraftSavedAt) }}保存），可继续编辑或直接上架</span>
          <button @click="discardDraft" class="draft-discard">放弃草稿</button>
        </div>

        <!-- 顶部状态栏：合规进度 + 关闭 -->
        <div class="review-topbar">
          <div class="topbar-left">
            <div class="progress-ring" :class="compliancePass ? 'pass' : 'fail'">
              <svg viewBox="0 0 36 36">
                <path class="ring-bg" d="M18 2.5a15.5 15.5 0 1 1 0 31 15.5 15.5 0 1 1 0 -31"/>
                <path class="ring-fg" :class="compliancePass ? 'pass' : 'fail'"
                      :stroke-dasharray="`${compliancePct}, 100`"
                      d="M18 2.5a15.5 15.5 0 1 1 0 31 15.5 15.5 0 1 1 0 -31"/>
              </svg>
              <span class="ring-text">{{ compliancePass ? 'OK' : complianceDoneCount + '/6' }}</span>
            </div>
            <div class="topbar-info">
              <div class="topbar-title">上架前审核</div>
              <div class="topbar-sub">
                {{ reviewProduct.title_cn }}
                <span class="dim" v-if="reviewProduct.title_ru"> · {{ reviewProduct.title_ru }}</span>
              </div>
            </div>
          </div>
          <div class="topbar-right">
            <span class="topbar-meta">
              必填 {{ complianceDoneCount }}/{{ complianceTotal }}
              · <span :class="compliancePass ? 'text-ok' : 'text-bad'">{{ compliancePass ? '可上架' : '待补全' }}</span>
            </span>
            <button @click="closeReview" class="btn-close" title="关闭">关闭</button>
          </div>
        </div>

        <div class="review-body review-split">

          <!-- 左侧：垂直 Tab 导航 -->
          <nav class="review-sidebar">
            <button v-for="t in tabs" :key="t.id" class="side-tab" :class="{active:activeTab===t.id}"
                    @click="activeTab=t.id">
              <span class="side-tab-label">{{ t.label }}</span>
              <span v-if="tabIssues[t.id]" class="side-tab-warn">{{ tabIssues[t.id] }}</span>
              <span v-else-if="tabDone[t.id]" class="side-tab-ok">完成</span>
            </button>
          </nav>

          <!-- 中间：编辑区（按 Tab 切换） -->
          <main class="review-main">

            <!-- Tab 1: 基础信息（标题生成核心） -->
            <section v-show="activeTab==='basic'" class="pane">
              <div class="pane-header">
                <h3>基础信息</h3>
                <p class="pane-sub">标题是核心曝光位。点击右侧「AI 一键生成」按 Ozon 9 法则自动出 3 个候选</p>
              </div>

              <!-- 标题区块 — AI 生成入口 -->
              <div class="field-block highlight">
                <div class="field-label-row">
                  <label class="field-label">俄语标题 <span class="req">*</span></label>
                  <span class="char-count" :class="titleLenWarn ? 'warn' : 'ok'">
                    {{ (reviewProduct.title_ru||'').length }} / 500
                  </span>
                </div>
                <div class="title-row">
                  <textarea v-model="reviewProduct.title_ru" class="map-textarea title-input" rows="2"
                            placeholder="俄语商品标题 · 50-200 字符效果最佳"></textarea>
                  <div class="title-ai-panel">
                    <button @click="generateTitle" :disabled="generatingTitle" class="btn-ai-generate">
                      <span v-if="!generatingTitle">AI 一键生成</span>
                      <span v-else>生成中…</span>
                    </button>
                    <p class="ai-panel-hint">基于 9 法则教程<br/>3 个候选版本</p>
                  </div>
                </div>

                <!-- 候选抽屉 -->
                <transition name="slide">
                  <div v-if="titleVariants.length" class="variants-drawer">
                    <div class="drawer-header">
                      <span class="drawer-title">候选标题（点击采用）</span>
                      <span class="drawer-meta">{{ titleVariants.length }} 个候选 · {{ titleMethod === 'ai' ? 'AI 生成' : '本地模板' }}</span>
                      <button @click="titleVariants=[]" class="drawer-close">收起</button>
                    </div>
                    <div v-if="titleTips" class="drawer-tips">{{ titleTips }}</div>
                    <div class="variants-list">
                      <div v-for="v in titleVariants" :key="v.id" class="variant-card"
                           :class="{selected: reviewProduct.title_ru === v.title}">
                        <div class="variant-header">
                          <span class="variant-strategy">{{ strategyLabel(v.strategy) }}</span>
                          <span class="variant-len" :class="v.char_count > 200 ? 'warn' : 'ok'">{{ v.char_count }} 字</span>
                          <button class="variant-apply" @click="applyTitle(v.title)">采用</button>
                        </div>
                        <div class="variant-title">{{ v.title }}</div>
                        <div class="variant-tags">
                          <span v-for="h in v.highlights" :key="h" class="hl-tag">{{ h }}</span>
                          <span v-for="l in v.law_applied" :key="l" class="law-tag">{{ l }}</span>
                        </div>
                      </div>
                    </div>

                    <!-- AI 标签区 -->
                    <div v-if="titleTags.length" class="tags-section">
                      <div class="tags-header">
                        <span class="tags-title">AI 搜索标签（{{ titleTags.length }} 个）</span>
                        <button @click="applyTags" class="btn-apply-tags">全部填入关键词</button>
                      </div>
                      <div class="tags-cloud">
                        <span v-for="(t, idx) in titleTags" :key="idx" class="tag-chip" :class="'tag-'+t.type"
                              @click="toggleTag(t.value)" :title="tagTypeLabel(t.type)">
                          {{ t.value }}
                          <span class="tag-type-badge">{{ tagTypeLabel(t.type) }}</span>
                        </span>
                      </div>
                      <div class="tags-legend">
                        <span class="legend-item"><span class="legend-dot tag-category"></span>品类词</span>
                        <span class="legend-item"><span class="legend-dot tag-attribute"></span>属性词</span>
                        <span class="legend-item"><span class="legend-dot tag-scenario"></span>场景词</span>
                        <span class="legend-item"><span class="legend-dot tag-synonym"></span>同义词</span>
                        <span class="legend-item"><span class="legend-dot tag-longtail"></span>长尾词</span>
                      </div>
                    </div>
                  </div>
                </transition>
              </div>

              <!-- 其他基础字段 -->
              <div class="field-grid two-col">
                <div class="field-block">
                  <label class="field-label">商家 SKU (offer_id) <span class="req">*</span></label>
                  <input v-model="reviewProduct.offer_id" class="map-input" placeholder="唯一标识，建议拼音+数字" />
                </div>
                <div class="field-block">
                  <label class="field-label">条形码 (barcode)</label>
                  <input v-model="reviewProduct.barcode" class="map-input" placeholder="EAN-13 / Code-128，选填" />
                </div>
              </div>

              <div class="field-block">
                <label class="field-label">俄语描述（HTML/富文本）</label>
                <textarea v-model="reviewProduct.description_ru" class="map-textarea" rows="3"
                          placeholder="俄语商品描述，支持基础 HTML"></textarea>
              </div>

              <div class="field-block">
                <label class="field-label">俄语关键词（逗号分隔）</label>
                <input v-model="reviewProduct.keywords" class="map-input" placeholder="搜索关键词1, 关键词2, ..." />
              </div>

              <div class="field-grid two-col">
                <div class="field-block readonly">
                  <label class="field-label">1688 进价</label>
                  <div class="readonly-val">¥{{ reviewProduct.price_cny || '—' }}
                    <a v-if="reviewProduct.source_url" :href="reviewProduct.source_url" target="_blank" class="info-link">查看</a>
                  </div>
                </div>
                <div class="field-block readonly">
                  <label class="field-label">预估重量</label>
                  <div class="readonly-val">{{ reviewProduct.weight_kg ? reviewProduct.weight_kg + ' kg' : '—' }}</div>
                </div>
              </div>
            </section>

            <!-- Tab 2: 价格 & 税务 -->
            <section v-show="activeTab==='price'" class="pane">
              <div class="pane-header">
                <h3>价格 & 税务</h3>
                <p class="pane-sub">按反向定价公式自动计算：卖价 = (成本 + 佣金 + 运费) / (1 - 平台扣减 - 利润率)</p>
              </div>
              <div class="field-grid two-col">
                <div class="field-block">
                  <label class="field-label">Ozon 售价 (₽) <span class="req">*</span></label>
                  <input v-model.number="reviewProduct.price_rub" type="number" class="map-input" placeholder="不含税售价" />
                </div>
                <div class="field-block">
                  <label class="field-label">划线价 old_price (₽)</label>
                  <input v-model.number="reviewProduct.old_price" type="number" class="map-input" placeholder="选填，显示折扣" />
                </div>
                <div class="field-block">
                  <label class="field-label">目标利润率 %</label>
                  <input v-model.number="reviewProduct.profit_margin" type="number" step="0.1" class="map-input" />
                </div>
                <div class="field-block">
                  <label class="field-label">增值税 VAT</label>
                  <select v-model="reviewProduct.vat" class="map-select">
                    <option value="0">0 — 不含税</option>
                    <option value="0.1">10%</option>
                    <option value="0.2">20% — 默认</option>
                  </select>
                </div>
                <div class="field-block" v-if="oldPriceDiscountPct > 0">
                  <label class="field-label">折扣效果</label>
                  <div class="readonly-val success">显示 -{{ oldPriceDiscountPct }}% 折扣</div>
                </div>
              </div>

              <!-- 利润预估已移至运营分析页 -->
            </section>

            <!-- Tab 3: 类目 & 属性 -->
            <section v-show="activeTab==='category'" class="pane">
              <div class="pane-header">
                <h3>Ozon 类目 & 属性</h3>
                <p class="pane-sub">系统已根据标题自动推荐最佳类目，可手动调整</p>
              </div>
              <div class="field-block">
                <label class="field-label">
                  Ozon 类目 <span class="req">*</span>
                  <span class="auto-badge" v-if="categoryAutoFilled">自动推荐</span>
                  <span v-if="categoryTreeSource" class="hint-inline" :class="categoryTreeSource">· {{ categoryTreeSource === 'api' ? '实时API' : categoryTreeSource === 'cache' ? '本地缓存' : '内置表' }}</span>
                </label>

                <!-- 增强类目选择器 -->
                <div class="category-picker" :class="{expanded: categoryPickerExpanded}">
                  <!-- 搜索栏 -->
                  <div class="cat-search-bar">
                    <input
                      v-model="categorySearchKeyword"
                      type="text"
                      class="map-input cat-search-input"
                      placeholder="输入中文/俄语关键词搜索类目（如：手套、перчатки、防护）"
                      @input="onCategorySearch"
                      @keydown.enter="doCategorySearch"
                    />
                    <button
                      class="btn-sm btn-primary-sm cat-search-btn"
                      @click="doCategorySearch"
                      :disabled="categorySearchLoading || !categorySearchKeyword.trim()"
                    >
                      {{ categorySearchLoading ? '搜索中...' : '搜索' }}
                    </button>
                    <button
                      class="btn-sm cat-toggle-btn"
                      @click="categoryPickerExpanded = !categoryPickerExpanded"
                      :title="categoryPickerExpanded ? '收起' : '展开更多选项'"
                    >
                      {{ categoryPickerExpanded ? '收起' : '展开' }}
                    </button>
                  </div>

                  <!-- AI 推荐结果（搜索结果 or 自动推荐） -->
                  <div v-if="categorySearchResults.length > 0" class="cat-results">
                    <div class="cat-results-header">
                      找到 {{ categorySearchResults.length }} 个匹配类目（点击选择）
                    </div>
                    <div
                      v-for="(r, idx) in categorySearchResults"
                      :key="r.type_id"
                      class="cat-result-item"
                      :class="{selected: reviewProduct.ozon_type_id === r.type_id, best: idx === 0}"
                      @click="selectCategoryFromSearch(r)"
                    >
                      <div class="cat-result-path-cn">{{ r.path_cn }}</div>
                      <div class="cat-result-path-ru">{{ r.path_ru }}</div>
                      <div class="cat-result-ids">
                        type_id=<strong>{{ r.type_id }}</strong> · desc_cat=<strong>{{ r.description_category_id }}</strong>
                        <span v-if="idx === 0" class="best-tag">最佳匹配</span>
                      </div>
                    </div>
                  </div>

                  <!-- 无结果提示 -->
                  <div v-else-if="categorySearchKeyword && !categorySearchLoading && categorySearchResults.length === 0" class="cat-no-results">
                    未找到匹配类目，请换关键词或展开选择内置类目
                  </div>

                  <!-- 展开时显示传统下拉 + 内置列表 -->
                  <div v-if="categoryPickerExpanded" class="cat-fallback-list">
                    <select v-model="reviewProduct.ozon_type_id" class="map-select" @change="onCategoryChange">
                      <option :value="null">— 内置类目（兜底） —</option>
                      <option v-for="c in categorySuggestions" :key="c.category_id" :value="c.category_id">
                        {{ c.name_cn }} · ID {{ c.category_id }} · 佣金 ≈{{ c.commission_pct }}%
                      </option>
                    </select>
                  </div>

                  <!-- 当前选中信息 -->
                  <div v-if="reviewProduct.ozon_type_id" class="match-info">
                    <span class="match-label">已选: </span>
                    <span class="match-val">{{ bestMatchInfo ? bestMatchInfo.name_cn : ('ID ' + reviewProduct.ozon_type_id) }}</span>
                    <span v-if="bestMatchInfo && bestMatchInfo.requires_cert" class="cert-warn">需 EAC 认证证书</span>
                  </div>
                  <div class="hint-text">
                    type_id = {{ reviewProduct.ozon_type_id || '—' }} · description_category_id = {{ reviewProduct.ozon_category_id || '—' }}
                  </div>
                </div>
              </div>

              <div class="field-block">
                <label class="field-label">Ozon 类目属性
                  <span v-if="categoryAttributes.length" class="attr-count-badge">{{ categoryAttributes.length }} 项</span>
                  <span class="hint-inline">（已自动翻译为中文，俄语值与 Ozon 后台一致）</span>
                </label>

                <!-- 加载中 / 空状态 -->
                <div v-if="!categoryAttributes.length" class="attr-empty-hint">
                  <span v-if="_restoring" class="hint-loading">正在加载属性...</span>
                  <span v-else class="hint-error">属性未加载（请按 F12 打开控制台查看 [属性加载] 日志）</span>
                  <button class="btn-sm btn-primary-sm" @click="loadCategoryAttributes(reviewProduct.ozon_category_id)" style="margin-left:8px">
                    重新加载
                  </button>
                </div>

                <!-- 分组渲染 -->
                <div v-for="(label, groupKey) in attrGroupLabels" :key="groupKey">
                  <div v-if="groupedAttrs[groupKey].length" class="attr-group-card"
                       :class="{collapsed: collapsedGroups.has(groupKey), 'is-advanced': groupKey==='advanced'}">

                    <!-- 组标题栏 -->
                    <div class="attr-group-header" @click="toggleGroup(groupKey)">
                      <span class="group-title">{{ label.title }}</span>
                      <span v-if="label.icon" class="group-icon">{{ label.icon }}</span>
                      <span class="group-desc">{{ label.desc }}</span>
                      <span class="group-count">{{ groupedAttrs[groupKey].length }}项</span>
                      <span class="toggle-arrow">{{ collapsedGroups.has(groupKey) ? '展开' : '收起' }}</span>
                    </div>

                    <!-- 属性列表 -->
                    <div v-show="!collapsedGroups.has(groupKey)" class="attr-group-body">
                      <div v-for="attr in groupedAttrs[groupKey]" :key="attr.id" class="attr-row-modern">
                        <!-- 左侧：标签 -->
                        <div class="attr-label-col">
                          <span class="attr-cn-name">{{ attrNameCN(attr.name) || attr.name }}</span>
                          <span class="attr-ru-name">{{ attr.name }}</span>
                          <span v-if="attr.is_required" class="req-dot">必填</span>
                          <span class="type-tag">{{ attr.type }}</span>
                        </div>
                        <!-- 右侧：输入控件 -->
                        <div class="attr-input-col">
                          <!-- 多选芯片（优先用 API 字典，fallback 到硬编码） -->
                          <div v-if="getAttrIsCollection(attr) && getAttrOptions(attr).length" class="multi-chips">
                            <button v-for="opt in getAttrOptions(attr)" :key="opt.value" type="button"
                                   :class="['chip', {active: isAttrSelected(attr.id, opt.value)}]"
                                   @click.stop.prevent="toggleAttrSelect(attr.id, opt.value)">
                              {{ opt.label || opt.value }}
                            </button>
                          </div>
                          <!-- 下拉选择（字典类属性：优先 API dictionary，fallback 硬编码） -->
                          <select v-else-if="getAttrIsDict(attr) && getAttrOptions(attr).length"
                                  v-model="attrFilled[attr.id]" class="mod-select">
                            <option :value="null">— 请选择 —</option>
                            <option v-for="opt in getAttrOptions(attr)" :key="opt.value" :value="opt.value">{{ opt.label || opt.value }}</option>
                          </select>
                          <!-- 文本输入 -->
                          <input v-else-if="attr.type==='String'||attr.type==='Integer'||attr.type==='Decimal'"
                                 v-model="attrFilled[attr.id]" class="mod-input"
                                 :placeholder="'请填写' + (attrNameCN(attr.name)||attr.name)" />
                          <!-- URL 输入 -->
                          <input v-else-if="attr.type==='URL'" v-model="attrFilled[attr.id]" class="mod-input"
                                 placeholder="https://..." />
                          <!-- Boolean 开关 -->
                          <label v-else-if="attr.type==='Boolean'" class="bool-switch">
                            <input type="checkbox" v-model="attrFilled[attr.id]" :true-value="'true'" :false-value="''" />
                            <span>是</span>
                          </label>
                          <!-- Enum 下拉 -->
                          <select v-else-if="attr.type==='Enum'" v-model="attrFilled[attr.id]" class="mod-select">
                            <option :value="null">— 请选择 —</option>
                            <option v-for="d in attr.dictionary" :key="d.id" :value="d.value">{{ d.value }}</option>
                          </select>
                          <!-- 兜底 -->
                          <input v-else v-model="attrFilled[attr.id]" class="mod-input" placeholder="—" />
                        </div>
                      </div>
                    </div>
                  </div>
                </div>

                <!-- 底部操作栏 -->
                <div class="attr-actions-bar">
                  <button class="btn-sm btn-primary-sm" @click="autoFillAttrs">
                    [智能填充] 根据产品自动填入默认值
                  </button>
                  <button class="btn-sm btn-outline" @click="expandAllGroups">[全部展开]</button>
                  <span class="fill-hint">已填 {{ filledAttrCount }} / {{ categoryAttributes.length }} 项</span>
                </div>
              </div>
            </section>

            <!-- Tab 4: 图片 & 包材 -->
            <section v-show="activeTab==='media'" class="pane">
              <div class="pane-header">
                <h3>图片 & 包材</h3>
                <p class="pane-sub">主图（首图）最影响点击，建议白底高清 900×1200</p>
              </div>
              <div class="field-block">
                <div class="field-label-row">
                  <label class="field-label">商品图片 <span class="req">*</span></label>
                  <span class="char-count">{{ (reviewProduct.images||[]).length }}/10</span>
                </div>

                <!-- SKU 分组切换 -->
                <div class="img-group-tabs" v-if="(reviewProduct.skus||[]).length">
                  <button :class="['img-group-tab', {active: imgGroup==='all'}]" @click="imgGroup='all'">全部</button>
                  <button :class="['img-group-tab', {active: imgGroup==='none'}]" @click="imgGroup='none'">未分组</button>
                  <button v-for="s in (reviewProduct.skus||[])" :key="s.sku_id"
                          :class="['img-group-tab', {active: imgGroup===s.sku_id}]" @click="imgGroup=s.sku_id">
                    {{ s.name }}
                  </button>
                </div>

                <!-- 来源筛选 -->
                <div class="img-source-filter">
                  <button :class="['src-chip', {active: imgSource==='all'}]" @click="imgSource='all'">全部来源</button>
                  <button :class="['src-chip', {active: imgSource==='1688'}]" @click="imgSource='1688'">1688采集</button>
                  <button :class="['src-chip', {active: imgSource==='ai'}]" @click="imgSource='ai'">AI生成</button>
                </div>

                <!-- AI 补图工具栏（图片不足或不满意时直接补，不跳出弹窗） -->
                <div class="ai-gen-bar">
                  <div class="ai-gen-info">
                    <span class="ai-gen-label">AI 补图</span>
                    <span class="ai-gen-count">
                      当前 {{ (reviewProduct.images||[]).length }}/10 张 ·
                      <template v-if="(reviewProduct.images||[]).length < 3">建议补 5 张白底电商图</template>
                      <template v-else>图够上架，也可继续补 AI 图</template>
                    </span>
                  </div>
                  <div class="ai-gen-styles">
                    <button v-for="s in genStylePresets" :key="s.key"
                            :class="['gen-style', { active: genStyle === s.key }]"
                            @click="genStyle = s.key">
                      {{ s.name }}
                    </button>
                  </div>
                  <button class="btn-ai-gen" @click="generateListingImages"
                          :disabled="generatingImages">
                    <span v-if="generatingImages" class="spin">⟳</span>
                    {{ generatingImages ? '生成中（约 30~60 秒）...' : '⚡ AI 补图' }}
                  </button>
                </div>

                <div class="image-list">
                  <div v-for="item in filteredImages" :key="item.img.url" class="image-card" :class="{primary: item.idx===0}">
                    <img :src="item.img.url" class="thumb" referrerpolicy="no-referrer" @error="$event.target.style.display='none'" />
                    <span v-if="item.img.source==='ai'" class="ai-badge">AI</span>
                    <span v-if="item.img.sku_id" class="sku-tag" :title="skuName(item.img.sku_id)">{{ skuName(item.img.sku_id) }}</span>
                    <div class="image-actions">
                      <span v-if="item.idx===0" class="primary-badge">主图</span>
                      <button v-else @click="setPrimaryImage(item.idx)" class="img-btn" title="设为主图">主图</button>
                      <button @click="moveImage(item.idx, -1)" :disabled="item.idx===0" class="img-btn" title="上移">上移</button>
                      <button @click="moveImage(item.idx, 1)" :disabled="item.idx===(reviewProduct.images.length-1)" class="img-btn" title="下移">下移</button>
                      <button @click="removeImage(item.idx)" class="img-btn danger" title="删除">删除</button>
                    </div>
                  </div>
                  <div v-if="!filteredImages.length" class="image-empty">
                    该分组 / 来源下暂无图片
                  </div>
                </div>
              </div>

              <div class="field-grid two-col">
                <div class="field-block">
                  <label class="field-label">包装重量 (g) <span class="req">*</span></label>
                  <input v-model.number="reviewProduct.weight_g" type="number" class="map-input" placeholder="含包装，克" />
                </div>
                <div class="field-block">
                  <label class="field-label">尺寸单位</label>
                  <select v-model="reviewProduct.dimension_unit" class="map-select">
                    <option value="mm">毫米 mm</option>
                    <option value="cm">厘米 cm</option>
                  </select>
                </div>
                <div class="field-block">
                  <label class="field-label">长（打包袋固定）</label>
                  <div class="readonly-val">330 mm</div>
                </div>
                <div class="field-block">
                  <label class="field-label">宽（打包袋固定）</label>
                  <div class="readonly-val">170 mm</div>
                </div>
                <div class="field-block">
                  <label class="field-label">高（打包袋固定）</label>
                  <div class="readonly-val">50 mm</div>
                </div>
              </div>
            </section>

            <!-- Tab 5: 标题法则速查（重做的图库参考） -->
            <section v-show="activeTab==='gallery'" class="pane">
              <div class="pane-header">
                <h3>Ozon 标题 9 法则速查</h3>
                <p class="pane-sub">写俄语标题时按这 9 条对照检查，可点击图片放大查看教程原文</p>
              </div>

              <div class="rules-grid">
                <div v-for="(rule, idx) in titleRulesList" :key="idx" class="rule-card" :class="rule.cls">
                  <div class="rule-num">{{ idx + 1 }}</div>
                  <div class="rule-body">
                    <div class="rule-title">{{ rule.title }}</div>
                    <div class="rule-desc">{{ rule.desc }}</div>
                    <div class="rule-example" v-if="rule.example">{{ rule.example }}</div>
                  </div>
                </div>
              </div>

              <!-- 教程图库缩略图 -->
              <div class="tutorial-thumbs">
                <div v-for="img in galleryImages" :key="img.id" class="thumb-card" @click="openGalleryPreview(img)">
                  <img :src="img.url" :alt="img.title" referrerpolicy="no-referrer" />
                  <div class="thumb-title">{{ img.title }}</div>
                </div>
              </div>
            </section>

            <!-- Tab 6: 合规 & 风险 -->
            <section v-show="activeTab==='compliance'" class="pane">
              <div class="pane-header">
                <h3>合规 & 风险检查</h3>
                <p class="pane-sub">以下所有项必须通过才能上架</p>
              </div>
              <div class="compliance-list">
                <div class="compliance-item" :class="complianceChecks.title? 'ok':'bad'">
                  <span class="compliance-label">俄语标题长度</span>
                  <span class="compliance-val">{{ (reviewProduct.title_ru||'').length }} / 500 {{ complianceChecks.title ? '[通过] OK' : '需 1-500 字符' }}</span>
                </div>
                <div class="compliance-item" :class="complianceChecks.price? 'ok':'bad'">
                  <span class="compliance-label">售价</span>
                  <span class="compliance-val">{{ reviewProduct.price_rub ? reviewProduct.price_rub+' ₽' : '未填' }} {{ complianceChecks.price ? '[通过] OK' : '必填且 ≥ 0.01' }}</span>
                </div>
                <div class="compliance-item" :class="complianceChecks.category? 'ok':'bad'">
                  <span class="compliance-label">类目</span>
                  <span class="compliance-val">{{ reviewProduct.ozon_category_id ? '已选 (ID '+reviewProduct.ozon_category_id+')' : '未选' }} {{ complianceChecks.category ? '[通过]' : '' }}</span>
                </div>
                <div class="compliance-item" :class="complianceChecks.images? 'ok':'bad'">
                  <span class="compliance-label">图片数量</span>
                  <span class="compliance-val">{{ (reviewProduct.images||[]).length }} 张 {{ complianceChecks.images ? '[通过] OK' : '至少 1 张主图' }}</span>
                </div>
                <div class="compliance-item" :class="complianceChecks.weight? 'ok':'bad'">
                  <span class="compliance-label">重量</span>
                  <span class="compliance-val">{{ reviewProduct.weight_g ? reviewProduct.weight_g+' g' : '未填' }} {{ complianceChecks.weight ? '[通过] OK' : '必填' }}</span>
                </div>
                <div class="compliance-item" :class="complianceChecks.sku? 'ok':'bad'">
                  <span class="compliance-label">SKU</span>
                  <span class="compliance-val">{{ reviewProduct.offer_id || '未填' }} {{ complianceChecks.sku ? '[通过] OK' : '必填' }}</span>
                </div>
                <div class="compliance-item warn" v-if="bestMatchInfo?.requires_cert">
                  <span class="compliance-label">EAC 认证</span>
                  <span class="compliance-val">该类目需要 EAC 证书，无证书将被拒</span>
                </div>
                <div class="compliance-item warn">
                  <span class="compliance-label">禁用词扫描</span>
                  <span class="compliance-val" v-if="forbiddenWords.length === 0">[通过] 未发现敏感词</span>
                  <span class="compliance-val" v-else>命中 {{ forbiddenWords.length }} 个：{{ forbiddenWords.join(', ') }}</span>
                </div>
              </div>
            </section>
          </main>

          <!-- 右侧：Ozon 后台预览（固定） -->
          <aside class="review-preview">
            <div class="preview-sticky">
              <div class="preview-header">
                <div>
                  <div class="preview-title">Ozon 后台预览</div>
                  <div class="preview-meta">type_id {{ reviewProduct.ozon_type_id || reviewProduct.ozon_category_id || '—' }} · {{ bestMatchInfo?.name_cn || '类目未选' }}</div>
                </div>
              </div>

              <div class="preview-card">
                <div class="preview-images">
                  <img v-if="previewMainImg" :src="previewMainImg"
                       class="preview-main-img" referrerpolicy="no-referrer" @error="$event.target.style.display='none'" />
                  <div v-else class="preview-no-img">主图</div>
                  <div class="preview-thumbs" v-if="previewThumbs.length">
                    <img v-for="(img, idx) in previewThumbs" :key="idx" :src="img"
                         class="preview-thumb" referrerpolicy="no-referrer" @error="$event.target.style.display='none'" />
                  </div>
                </div>
                <div class="preview-info">
                  <div class="preview-title-text">{{ reviewProduct.title_ru || '俄语标题' }}</div>
                  <div class="preview-rating">
                    <span class="stars">评分 0.0</span>
                    <span class="reviews">0 отзывов</span>
                  </div>
                  <div class="preview-price-row">
                    <div v-if="reviewProduct.old_price && reviewProduct.old_price > (reviewProduct.price_rub||0)" class="preview-old-price">
                      <s>{{ reviewProduct.old_price }} ₽</s>
                      <span class="discount-badge">-{{ oldPriceDiscountPct }}%</span>
                    </div>
                    <div class="preview-price">
                      {{ reviewProduct.price_rub || '—' }} ₽
                      <span class="vat-badge">VAT {{ Math.round((parseFloat(reviewProduct.vat||'0')*100)) }}%</span>
                    </div>
                  </div>
                  <div class="preview-meta-row">
                    <div class="preview-meta-item">
                      <span class="meta-label">SKU</span>
                      <span class="meta-val">{{ reviewProduct.offer_id || '—' }}</span>
                    </div>
                    <div class="preview-meta-item">
                      <span class="meta-label">重量</span>
                      <span class="meta-val">{{ reviewProduct.weight_g ? reviewProduct.weight_g+' g' : '—' }}</span>
                    </div>
                    <div class="preview-meta-item" v-if="reviewProduct.depth && reviewProduct.width && reviewProduct.height">
                      <span class="meta-label">尺寸</span>
                      <span class="meta-val">{{ reviewProduct.depth }}×{{ reviewProduct.width }}×{{ reviewProduct.height }} {{ reviewProduct.dimension_unit }}</span>
                    </div>
                  </div>
                  <div v-if="reviewProduct.barcode" class="preview-barcode">
                    <div class="barcode-stripes">{{ '▌▌▌▌▌▌▌▌▌▌▌▌▌' }}</div>
                    <div class="barcode-num">{{ reviewProduct.barcode }}</div>
                  </div>
                  <div class="preview-cta">
                    <button class="preview-cart-btn">В корзину · 加入购物车</button>
                  </div>
                  <div class="preview-desc" v-if="reviewProduct.description_ru">
                    <details>
                      <summary>Описание · 商品描述</summary>
                      <div class="desc-content">{{ reviewProduct.description_ru }}</div>
                    </details>
                  </div>
                  <div class="preview-keywords" v-if="reviewProduct.keywords">
                    <span class="kw-label">Теги: </span>
                    <span v-for="(kw, idx) in reviewProduct.keywords.split(',').filter(k=>k.trim())" :key="idx" class="kw-chip">{{ kw.trim() }}</span>
                  </div>
                </div>
              </div>

              <!-- 紧凑 JSON -->
              <details class="payload-block">
                <summary>API Payload</summary>
                <pre class="payload-json">{{ ozonPayloadPreview }}</pre>
              </details>
            </div>
          </aside>
        </div>

        <!-- 底部固定操作栏 -->
        <div class="review-footer">
          <div class="footer-status">
            <span v-if="compliancePass" class="status-ok">所有必填项检查通过</span>
            <span v-else class="status-bad">有 {{ complianceFailCount }} 项必填未完成</span>
          </div>
          <div v-if="listErrorMsg" class="list-error-box">
            <span class="list-error-text">上架失败：{{ listErrorMsg }}。请修正后点击下方「确认上架到 Ozon」重试。</span>
          </div>
          <div class="footer-actions">
            <button @click="saveDraftNow" class="btn-secondary">保存草稿</button>
            <button @click="closeReview" class="btn-secondary">取消</button>
            <button @click="confirmAndList" class="btn-primary" :disabled="listing || !compliancePass">
              {{ listing ? '上架中…' : (listErrorMsg ? '重试上架' : '确认上架到 Ozon') }}
            </button>
          </div>
        </div>
      </div>
    </div>

    <!-- 图库全屏预览 -->
    <div v-if="galleryPreview" class="gallery-preview-mask" @click.self="closeGalleryPreview">
      <button @click="closeGalleryPreview" class="gallery-preview-close">关闭 (ESC)</button>
      <div class="gallery-preview-wrap">
        <img :src="galleryPreview.url" :alt="galleryPreview.title" class="gallery-preview-img" />
        <div class="gallery-preview-meta">
          <div class="gallery-preview-title">{{ galleryPreview.title }}</div>
          <div class="gallery-preview-desc">{{ galleryPreview.desc }}</div>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import axios from 'axios'
import { toast as toastBus } from '../utils/toast'
import PipelineStepper from '../components/PipelineStepper.vue'

export default {
  name: 'Listing',
  components:  { PipelineStepper },
  data() {
    return {
      products: [],
      records: [],
      selected: [],
      listing: false,
      showRecords: false,
      ozonStatus:  { has_credentials: false, valid: false, error: '', mode: '检测中...' },
      checkingStatus: false,
      toast:  { show: false, message: '', type: 'success' },
      listErrorMsg: '',

      // 上架审核
      reviewProduct: null,
      profitSummary: null,
      categorySuggestions: [],
      bestMatchInfo: null,
      categoryAutoFilled: false,
      categoryAttributes: [],
      attrFilled:  {},
      // ===== 上架草稿（localStorage 自动保存/恢复） =====
      // 需要持久化的可编辑字段白名单
      draftFields: ['title_ru','offer_id','barcode','description_ru','keywords','price_rub','old_price','profit_margin','vat','ozon_category_id','ozon_type_id','description_category_id','images','weight_g','dimension_unit','weight_unit'],
      draftRestored: false,        // 当前是否处于"已恢复草稿"状态
      lastDraftSavedAt: null,      // 最近一次恢复草稿的保存时间
      draftIds: new Set(),         // 哪些商品存在本地草稿（用于列表"继续编辑"标记）
      _pendingDraft: null,         // openReview 期间暂存的草稿（属性加载完成后恢复）
      _restoreAfterLoad: false,    // 属性加载完成后是否执行恢复
      _restoring: false,           // 恢复/初始化期间，抑制自动保存写入
      _dirty: false,               // 用户是否改动过内容
      _justListed: false,          // 刚成功上架，closeReview 时跳过保存
      _saveTimer: null,            // 防抖定时器
      // ===== 增强类目选择器 =====
      categorySearchKeyword: '',   // 搜索关键词
      categorySearchResults: [],   // 搜索结果（v2 接口返回）
      categorySearchLoading: false,// 搜索中
      categoryTreeSource: '',      // 数据来源 api/cache/fallback
      categoryPickerExpanded: false,// 是否展开完整选择器
      _catSearchTimer: null,       // 搜索防抖定时器
      // Ozon 常见属性预设下拉选项（俄语值 = Ozon 后台实际接受的值）
      ozonAttrDicts: {
        // === 品牌 ===
        'Бренд': [
          { value: 'Нет бренда', label: 'Нет бренда（无品牌）' },
          { value: 'Ozon Global', label: 'Ozon Global' },
          { value: 'Unbranded', label: 'Unbranded（通用无牌）' },
        ],
        // === 产品特性（多选） ===
        'Особенности': [
          { value: 'Антистатические', label: 'Антистатические（防静电）' },
          { value: 'Влагостойкие', label: 'Влагостойкие（防水）' },
          { value: 'Ветрозащитные', label: 'Ветрозащитные（防风）' },
          { value: 'Износостойкие', label: 'Износостойкие（耐磨）' },
          { value: 'На пальцах', label: 'На пальцах（半指/露指）' },
          { value: 'Огнестойкие', label: 'Огнестойкие（防火/耐高温）' },
          { value: 'Противоскользящие', label: 'Противоскользящие（防滑）' },
          { value: 'Разрезоустойчивые', label: 'Разрезоустойчивые（防割）' },
          { value: 'С подкладкой', label: 'С подкладкой（带内衬）' },
          { value: 'Теплые', label: 'Теплые（保暖）' },
          { value: 'Усиленные', label: 'Усиленные（加固/加厚）' },
          { value: 'Морозостойкие', label: 'Морозостойкие（抗寒/防冻）' },
        ],
        // === 手套类型 ===
        'Тип': [
          { value: 'Сварочные', label: 'Сварочные（焊接防护手套）' },
          { value: 'Рабочие защитные', label: 'Рабочие защитные（劳保防护手套）' },
          { value: 'Механические', label: 'Механические（机械防护手套）' },
          { value: 'Строительные', label: 'Строительные（建筑防护手套）' },
          { value: 'Зимние', label: 'Зимние（冬季保暖手套）' },
          { value: 'Мотоциклетные', label: 'Мотоциклетные（摩托车骑行手套）' },
          { value: 'Садовые', label: 'Садовые（园艺手套）' },
        ],
        // === 材质 ===
        'Материал': [
          { value: 'Кожа', label: 'Кожа（牛皮/皮革）' },
          { value: 'Кожа сплит', label: 'Кожа сплит（二层皮）' },
          { value: 'Кевлар', label: 'Кевлар（凯夫拉/芳纶）' },
          { value: 'Хлопок', label: 'Хлопок（棉）' },
          { value: 'Нитрил', label: 'Нитрил（丁腈橡胶）' },
          { value: 'Латекс', label: 'Латекс（乳胶）' },
          { value: 'Полиэстер', label: 'Полиэстер（聚酯纤维）' },
          { value: 'Нейлон', label: 'Нейлон（尼龙）' },
          { value: 'Кожа + Кевлар', label: 'Кожа + Кевлар（皮+凯夫拉）' },
          { value: 'Кожа + Огнестойкая нить', label: 'Кожа + Огнестойкая нить（皮+防火线缝制）' },
        ],
        // === 尺码 ===
        'Размер': [
          { value: 'S', label: 'S' }, { value: 'M', label: 'M' }, { value: 'L', label: 'L' },
          { value: 'XL', label: 'XL' }, { value: 'XXL', label: 'XXL' },
          { value: 'Универсальный', label: 'Универсальный（均码/不分码）' },
          { value: 'L/XL', label: 'L/XL（大号均码）' },
        ],
        // === 颜色（兼容 API 返回 Цвет 或 Цвет товара 两种名称）===
        'Цвет': [
          { value: 'Желтый', label: 'Желтый（黄色/姜黄）' },
          { value: 'Коричневый', label: 'Коричневый（棕色/黄褐）' },
          { value: 'Черный', label: 'Черный（黑色）' },
          { value: 'Красный', label: 'Красный（红色）' },
          { value: 'Синий', label: 'Синий（蓝色）' },
          { value: 'Белый', label: 'Белый（白色）' },
          { value: 'Зеленый', label: 'Зеленый（绿色）' },
          { value: 'Оранжевый', label: 'Оранжевый（橙色）' },
          { value: 'Серый', label: 'Серый（灰色）' },
          { value: 'Разноцветный', label: 'Разноцветный（多色/混色）' },
        ],
        'Цвет товара': [
          { value: 'Желтый', label: 'Желтый（黄色/姜黄）' },
          { value: 'Коричневый', label: 'Коричневый（棕色/黄褐）' },
          { value: 'Черный', label: 'Черный（黑色）' },
          { value: 'Красный', label: 'Красный（红色）' },
          { value: 'Синий', label: 'Синий（蓝色）' },
          { value: 'Белый', label: 'Белый（白色）' },
          { value: 'Зеленый', label: 'Зеленый（绿色）' },
          { value: 'Оранжевый', label: 'Оранжевый（橙色）' },
          { value: 'Серый', label: 'Серый（灰色）' },
          { value: 'Разноцветный', label: 'Разноцветный（多色/混色）' },
        ],
        'Название цвета': [
          { value: 'Желтый', label: 'Желтый（黄色）' },
          { value: 'Коричневый', label: 'Коричневый（棕色）' },
          { value: 'Черный', label: 'Черный（黑色）' },
          { value: 'Красный', label: 'Красный（红色）' },
          { value: 'Синий', label: 'Синий（蓝色）' },
          { value: 'Белый', label: 'Белый（白色）' },
          { value: 'Оранжевый', label: 'Оранжевый（橙色）' },
          { value: 'Серый', label: 'Серый（灰色）' },
        ],
        // === 手套款式 ===
        'Вид краг': [
          { value: 'Пятипалые', label: 'Пятипалые（五指手套）' },
          { value: 'Двухпалые', label: 'Двухпалые（两指/露指手套）' },
          { value: 'Без пальцев', label: 'Без пальцев（无指/半掌手套）' },
          { value: 'Варежки', label: 'Варежки（连指/并指手套）' },
        ],
        // === 用途 ===
        'Назначение': [
          { value: 'Для сварки', label: 'Для сварки（焊接作业用）' },
          { value: 'Для работы', label: 'Для работы（通用劳保用）' },
          { value: 'Для строительства', label: 'Для строительства（建筑工地用）' },
          { value: 'Для автосервиса', label: 'Для автосервиса（汽修机械用）' },
          { value: 'Для садовых работ', label: 'Для садовых работ（园艺农作用）' },
          { value: 'Для защиты от холода', label: 'Для защиты от холода（防寒保暖用）' },
        ],
        // === 原产国 ===
        'Страна-изготовитель': [
          { value: 'Китай', label: 'Китай（中国）' },
          { value: 'Россия', label: 'Россия（俄罗斯）' },
          { value: 'Германия', label: 'Германия（德国）' },
          { value: 'Турция', label: 'Турция（土耳其）' },
          { value: 'Беларусь', label: 'Беларусь（白俄罗斯）' },
        ],
        // === 质保期 ===
        'Гарантия': [
          { value: '12 месяцев', label: '12 месяцев（12个月质保）' },
          { value: '6 месяцев', label: '6 месяцев（6个月质保）' },
          { value: '3 месяца', label: '3 месяца（3个月质保）' },
          { value: 'Нет гарантии', label: 'Нет гарантии（无质保）' },
          { value: '24 месяца', label: '24 месяца（24个月质保）' },
        ],
        // === 目标受众 ===
        'Целевая аудитория': [
          { value: 'Мужчины', label: 'Мужчины（男性用户）' },
          { value: 'Женщины', label: 'Женщины（女性用户）' },
          { value: 'Унисекс', label: 'Унисекс（通用/不限性别）' },
          { value: 'Профессионалы', label: 'Профессионалы（专业从业者）' },
        ],
        // === 制造商 ===
        'Производитель': [
          { value: 'Нет бренда', label: 'Нет бренда（无品牌/OEM代工）' },
          { value: 'OEM', label: 'OEM（代工生产）' },
        ],
        // === 套装内容 ===
        'Комплектация': [
          { value: '1 пара', label: '1 пара（1双/1对）' },
          { value: '2 пары', label: '2 пары（2双）' },
          { value: '3 пары', label: '3 пары（3双）' },
          { value: 'Набор из 5 пар', label: 'Набор из 5 пар（5双套装）' },
          { value: 'Набор из 10 пар', label: 'Набор из 10 пар（10双套装）' },
        ],
        // === 每包数量 ===
        'Количество пар в упаковке': [
          { value: '1', label: '1（单双装）' },
          { value: '2', label: '2（2双装）' },
          { value: '5', label: '5（5双装）' },
          { value: '10', label: '10（10双装）' },
          { value: '12', label: '12（整打/12双装）' },
        ],
        // === 型号用途（合并卡片）===
        'Назначение модели (для объединения в одну карточку)': [
          { value: 'Размер', label: 'Размер（按尺码合并）' },
          { value: 'Цвет', label: 'Цвет（按颜色合并）' },
          { value: 'Размер и цвет', label: 'Размер и цвет（按尺码+颜色合并）' },
        ],
      },
      // 支持多选的属性名（Ozon 后台允许多值，用逗号分隔存储）
      // 注意：Ozon API 不同类目可能返回 Цвет 或 Цвет товара，两者都兼容
      ozonMultiAttrs: new Set(['Особенности', 'Цвет', 'Цвет товара', 'Комплектация']),
      // 属性分组折叠状态（默认只折叠"高级选项"）
      collapsedGroups: new Set(['advanced']),
      activeTab: 'basic',
      tabs: [
        { id: 'basic', label: '基础信息' },
        { id: 'price', label: '价格税务' },
        { id: 'category', label: '类目属性' },
        { id: 'media', label: '图片包材' },
        { id: 'gallery', label: '标题法则' },
        { id: 'compliance', label: '合规检查' },
      ],
      forbiddenWords: [],

      // AI 标题生成
      generatingTitle: false,
      titleVariants: [],
      titleTags: [],
      titleTips: '',
      titleMethod: '',

      // 图库（缩略图，用于法则速查 Tab）
      galleryImages: [
        { id: 1, url: '/gallery/01-intro.png', title: '引言', desc: '标题是核心曝光位' },
        { id: 2, url: '/gallery/02-kurtka-search.png', title: '范例 · 羽绒服', desc: '品类+品牌+季节+型号' },
        { id: 3, url: '/gallery/03-three-questions.png', title: '三问法则', desc: '卖什么/是不是/凭什么' },
        { id: 4, url: '/gallery/04-coffee-search.png', title: '范例 · 咖啡机', desc: '类别+属性+场景' },
        { id: 5, url: '/gallery/05-four-steps.png', title: '四步构造法', desc: '基础名/属性/动机/参数' },
        { id: 6, url: '/gallery/06-airfryer.png', title: '范例 · 空气炸锅', desc: '标题模板示例' },
        { id: 7, url: '/gallery/07-pitfalls.png', title: '避坑三雷区', desc: '堆砌/夸张/漏参数' },
        { id: 8, url: '/gallery/08-keywords-data.png', title: '热搜词数据', desc: '萌啦数据看榜' },
        { id: 9, url: '/gallery/09-formula.png', title: '高转化公式', desc: '品类+属性+优势+场景' },
      ],
      galleryPreview: null,

      // 图片区：SKU 分组 + 来源筛选（#41）
      imgGroup: 'all',    // 'all' | 'none' | sku_id
      imgSource: 'all',   // 'all' | '1688' | 'ai'

      // AI 补图（media tab 内直接调用，不跳出弹窗）
      generatingImages: false,
      genStyle: 'white_bg',
      genStylePresets: [
        { key: 'white_bg',   name: '纯白底电商图' },
        { key: 'home_scene', name: '温馨家居场景' },
        { key: 'outdoor',    name: '户外自然场景' },
        { key: 'instagram',  name: 'Instagram风格' },
        { key: 'minimalist', name: '极简高级感' },
        { key: 'russia',     name: '俄罗斯本土场景' },
      ],

      // 标题 9 法则（重做后的速查卡片）
      titleRulesList: [
        { title: '基础名称', desc: '标题开头用搜索量最高的通用品类词', example: 'Электробритва / Куртка зимняя', cls: 'law-base' },
        { title: '关键属性', desc: '补充品牌 / 系列 / 型号', example: 'Braun Series 5 / Nike Air Zoom', cls: 'law-attr' },
        { title: '购买动机', desc: '用短语点出真正打动人的地方', example: 'для чувствительной кожи', cls: 'law-motive' },
        { title: '规格参数', desc: '尺寸/容量/重量放末尾（俄消费者带数字搜）', example: '1.7 л · 5000 мАч · 40 размер', cls: 'law-spec' },
        { title: '高转化公式', desc: '核心品类 + 关键属性 + 差异化优势 + (人群/场景)', example: 'Электрочайник Bosch, 1.7 л, нерж. сталь, быстрый нагрев, для дома и офиса', cls: 'law-formula' },
        { title: '避坑 · 不堆砌', desc: '禁止无意义关键词堆砌', example: '错误示例：男鞋跑步轻便透气耐磨舒适折扣热卖', cls: 'law-bad' },
        { title: '避坑 · 不夸张', desc: '禁止全大写/大量感叹号', example: '错误示例：СКИДКА!!! ХИТ!!! КАЧЕСТВО!!!', cls: 'law-bad' },
        { title: '避坑 · 不漏参数', desc: '卖背包必写容量、充电器必写功率', example: '错误示例：Рюкзак без объёма', cls: 'law-bad' },
        { title: '多色多款', desc: '颜色/款式多版本必须写明', example: 'цвет на выбор / несколько вариантов', cls: 'law-multi' },
      ],
    }
  },
  computed:  {
    allSelected() {
      const optimizable = this.products.filter(p => p.status === 'optimized')
      return optimizable.length > 0 && this.selected.length === optimizable.length
    },
    optimizedCount() {
      return this.products.filter(p => p.status === 'optimized' || p.status === 'listed').length
    },
    listedCount() {
      return this.products.filter(p => p.status === 'listed').length
    },
    complianceChecks() {
      const p = this.reviewProduct || {}
      return {
        title: !!(p.title_ru && p.title_ru.length >= 1 && p.title_ru.length <= 500),
        price: !!(p.price_rub && Number(p.price_rub) >= 0.01),
        category: !!p.ozon_category_id,
        images: !!(p.images && p.images.length >= 1),
        weight: !!p.weight_g,
        sku: !!p.offer_id,
        eac: !(this.bestMatchInfo && this.bestMatchInfo.requires_cert),
      }
    },
    compliancePass() {
      const c = this.complianceChecks
      return c.title && c.price && c.category && c.images && c.weight && c.sku
    },
    complianceTotal() {
      return 6
    },
    complianceDoneCount() {
      const c = this.complianceChecks
      return [c.title, c.price, c.category, c.images, c.weight, c.sku].filter(Boolean).length
    },
    compliancePct() {
      return Math.round((this.complianceDoneCount / this.complianceTotal) * 100)
    },
    complianceFailCount() {
      return Object.entries(this.complianceChecks).filter(([k, v]) => k !== 'eac' && !v).length
    },
    tabIssues() {
      const c = this.complianceChecks
      return {
        basic: (!c.title || !c.sku) ? '!' : '',
        price: !c.price ? '!' : '',
        category: !c.category ? '!' : '',
        media: (!c.images || !c.weight) ? '!' : '',
        compliance: this.complianceFailCount > 0 ? String(this.complianceFailCount) : '',
      }
    },
    // 属性分组：把36个属性分成4组，隐藏不常用的营销属性
    groupedAttrs() {
      if (!this.categoryAttributes.length) return { core: [], spec: [], pack: [], advanced: [] }

      // 需要折叠到"高级选项"里的属性（视频/PDF/富文本/标记代码等）
      const advancedNames = new Set([
        'Rich-контент JSON', 'Озон.Видео: название', 'Озон.Видео: товары на видео',
        'Озон.Видео: ссылка', 'Озон.Видеообложка: ссылка',
        'Название файла PDF', 'Документ PDF', 'Нужен код маркировки',
        'Объединить в похожие товары', 'Количество товара в УЕИ',
        'Количество заводских упаковок', '#Хештеги',
      ])

      const core = []     // 必填 + 核心规格
      const spec = []     // 产品详细参数
      const pack = []     // 包装/物流/合规
      const advanced = [] // 高级/可忽略

      for (const attr of this.categoryAttributes) {
        if (advancedNames.has(attr.name)) {
          advanced.push(attr)
        } else if (attr.is_required || ['Бренд','Тип','Особенности','Материал','Размер','Цвет товара','Страна-изготовитель'].includes(attr.name)) {
          core.push(attr)
        } else if (['Вес товара, г','Вес с упаковкой, г','Комплектация','Количество пар в упаковке','Гарантия','Срок годности в днях','ТН ВЭД коды ЕАЭС','Партномер','Код производителя','Производитель','Целевая аудитория'].includes(attr.name)) {
          pack.push(attr)
        } else {
          spec.push(attr)
        }
      }

      return { core, spec, pack, advanced }
    },
    attrGroupLabels() {
      return {
        core: { title: '核心属性', icon: '[必填]', desc: '品牌、类型、材质等上架必填项' },
        spec: { title: '产品规格', icon: '', desc: '颜色、尺码、款式、厚度等产品细节' },
        pack: { title: '包装与合规', icon: '', desc: '重量、数量、质保、海关编码' },
        advanced: { title: '高级选项', icon: '[选填]', desc: '视频、PDF、A+页等增强内容（一般可不填）' },
      }
    },
    filledAttrCount() {
      return Object.values(this.attrFilled).filter(v =>
        v !== null && v !== undefined && v !== '' && String(v).trim() !== ''
      ).length
    },
    tabDone() {
      const c = this.complianceChecks
      return {
        basic: (c.title && c.sku),
        price: c.price,
        category: c.category,
        media: (c.images && c.weight),
        compliance: this.compliancePass,
      }
    },
    titleLenWarn() {
      const len = (this.reviewProduct?.title_ru || '').length
      return len < 30 || len > 200
    },
    oldPriceDiscountPct() {
      const p = this.reviewProduct || {}
      if (p.old_price && p.price_rub && Number(p.old_price) > Number(p.price_rub)) {
        return Math.round((1 - Number(p.price_rub) / Number(p.old_price)) * 100)
      }
      return 0
    },
    // 图片区：按 SKU 分组 + 来源筛选后的展示列表（保留真实索引用于排序/删除）
    filteredImages() {
      const imgs = (this.reviewProduct?.images || [])
      const out = []
      imgs.forEach((img, idx) => {
        const o = (typeof img === 'string') ? { url: img, source: 'unknown', role: null, sku_id: null } : img
        // SKU 分组
        if (this.imgGroup === 'none' && o.sku_id) return
        if (this.imgGroup !== 'all' && this.imgGroup !== 'none' && o.sku_id !== this.imgGroup) return
        // 来源筛选
        if (this.imgSource === '1688' && o.source === 'ai') return
        if (this.imgSource === 'ai' && o.source !== 'ai') return
        out.push({ idx, img: o })
      })
      return out
    },
    previewMainImg() {
      const imgs = (this.reviewProduct?.images || [])
      const first = imgs[0]
      return first ? (typeof first === 'string' ? first: (first.url || '')) : ''
    },
    previewThumbs() {
      return (this.reviewProduct?.images || []).slice(1, 6).map(i => typeof i === 'string' ? i: (i.url || ''))
    },
    ozonPayloadPreview() {
      const p = this.reviewProduct || {}
      const payload = {
        items: [{
          offer_id: p.offer_id || '',
          name: (p.title_ru || '').slice(0, 500),
          price: String(p.price_rub || 0),
          old_price: p.old_price ? String(p.old_price) : undefined,
          vat: p.vat || '0.2',
          currency_code: 'RUB',
        type_id: p.ozon_type_id || 0,
        description_category_id: p.ozon_category_id || 0,
          images: (p.images || []).slice(0, 10),
          weight: p.weight_g || 300,
          weight_unit: 'g',
          depth: 330,
          width: 170,
          height: 50,
          dimension_unit: 'mm',
          barcode: p.barcode || '',
          attributes: Object.entries(this.attrFilled).filter(([_, v]) => v !== null && v !== '').map(([id, value]) => ({
            id: Number(id),
            complex_id: 0,
            values: [{ value: String(value) }],
          })),
        }],
      }
      const item = payload.items[0]
      Object.keys(item).forEach(k => item[k] === undefined && delete item[k])
      return JSON.stringify(payload, null, 2)
    },
  },
  async mounted() {
    await Promise.all([this.loadProducts(), this.loadRecords(), this.checkOzonStatus()])
    // PM P0-5 修复：商品列表带 product_id 跳转时，自动打开审核弹窗
    const pid = this.$route.query.product_id
    if (pid) {
      const p = this.products.find(x => x.id === Number(pid))
      if (p) this.openReview(p)
    }
  },
  methods:  {
    async checkOzonStatus() {
      this.checkingStatus = true
      try {
        const res = await axios.get('/api/listing/ozon-status')
        this.ozonStatus = res.data
      } catch (e) {
        this.ozonStatus = { has_credentials: false, valid: false, error: '检测失败', mode: '未知' }
      }
      this.checkingStatus = false
    },
    async loadProducts() {
      try {
        const res = await axios.get('/api/products', { params:  { page_size: 100 } })
        this.products = res.data.items || []
        this.scanDrafts()
      } catch (e) {
        this.showToast('加载商品失败', 'error')
      }
    },
    async loadRecords() {
      try {
        const res = await axios.get('/api/listing/records')
        this.records = res.data.items || []
      } catch (e) { /* ignore */ }
    },
    toggleAll(e) {
      this.selected = e.target.checked
        ? this.products.filter(p => p.status === 'optimized').map(p => p.id)
        : []
    },
    async listOne(id) {
      this.listing = true
      try {
        const res = await axios.post('/api/listing', { product_id: id })
        if (res.data.success) {
          const method = res.data.method === 'real' ? '真实发布到 Ozon' : '已录入本地记录'
          this.showToast(`${method}! SKU: ${res.data.ozon_offer_id}`, 'success')
          await Promise.all([this.loadProducts(), this.loadRecords()])
        } else {
          this.showToast('上架失败: ' + (res.data.error || '未知错误'), 'error')
        }
      } catch (e) {
        this.showToast('上架失败: ' + (e.response?.data?.detail || e.message), 'error')
      }
      this.listing = false
    },
    async batchList() {
      if (!this.selected.length) return
      this.listing = true
      try {
        const res = await axios.post('/api/listing/batch', { product_ids: this.selected })
        this.showToast(`批量上架：${res.data.success}/${res.data.total} 成功`, 'success')
        await Promise.all([this.loadProducts(), this.loadRecords()])
        this.selected = []
      } catch (e) {
        this.showToast('批量上架失败', 'error')
      }
      this.listing = false
    },
    statusClass(s) {
      return { draft: 'draft', optimized: 'optimized', listed: 'listed' }[s] || 'draft'
    },
    statusLabel(s) {
      return { draft: '待优化', optimized: '已优化', listed: '已上架' }[s] || '待优化'
    },
    // === 属性选项获取（优先 API 字典 > 硬编码 fallback） ===
    // 获取属性的可选值列表（用于下拉/多选芯片）
    getAttrOptions(attr) {
      // 1. 优先：API 返回的 dictionary（Ozon 真实合法值）
      const apiDict = attr.dictionary || []
      if (apiDict.length) {
        return apiDict.map(d => ({
          value: d.value,
          label: d.value,  // Ozon 值就是俄语，直接展示
          id: d.id,
        }))
      }
      // 2. Fallback：硬编码 ozonAttrDicts（兼容无凭证/缓存模式）
      const fallback = this.ozonAttrDicts[attr.name]
      if (fallback && fallback.length) {
        return fallback
      }
      return []
    },
    // 判断属性是否为字典类（应该渲染为下拉框）
    getAttrIsDict(attr) {
      return attr.is_dictionary || false
    },
    // 判断属性是否为多选集合（应该渲染为多选芯片）
    getAttrIsCollection(attr) {
      return (attr.is_collection || this.ozonMultiAttrs.has(attr.name)) && this.getAttrOptions(attr).length > 0
    },
    // Ozon 俄语属性名 → 中文翻译（全覆盖，与 Ozon 卖家后台一致）
    attrNameCN(ruName) {
      const map = {
        // === 必填核心（3个） ===
        'Бренд': '品牌',
        'Тип': '类型',
        'Назначение модели (для объединения в одну карточку)': '型号用途(合并卡片)',
        'Название модели (для объединения в одну карточку)': '型号名称(合并卡片)',
        // === 产品规格 ===
        'Особенности': '产品特性',
        'Материал': '材质',
        'Размер': '尺码',
        'Цвет товара': '商品颜色',
        'Название цвета': '颜色名称',
        'Вид краг': '手套款式',
        'Толщина, мм': '厚度(mm)',
        'Назначение': '用途',
        'Аннотация': '备注/注释',
        '#Хештеги': '话题标签',
        // === 包装 & 重量 ===
        'Вес товара, г': '商品重量(g)',
        'Вес с упаковкой, г': '含包装重量(g)',
        'Количество пар в упаковке': '每包数量(对)',
        'Количество товара в УЕИ': 'EAEU申报数量',
        'Количество заводских упаковок': '工厂包装箱数',
        'Комплектация': '套装内容',
        // === 编码 & 标识 ===
        'Страна-изготовитель': '原产国',
        'Производитель': '制造商',
        'Партномер': '厂家货号(P/N)',
        'Код продавца': '卖家SKU编码',
        'Код производителя': '厂家编码',
        'ТН ВЭД коды ЕАЭС': '海关HS编码(EAEU)',
        'Название': '商品名称',
        // === 质保 & 合规 ===
        'Гарантия': '质保期',
        'Срок годности в днях': '保质期(天)',
        'Целевая аудитория': '目标受众',
        'Нужен код маркировки': '需要标记代码',
        'Объединить в похожие товары': '合并到相似商品',
        // === 营销增强（可折叠） ===
        'Rich-контент JSON': '富文本内容(A+页)',
        'Озон.Видео: название': '视频标题',
        'Озон.Видео: товары на видео': '视频中商品',
        'Озон.Видео: ссылка': '视频链接',
        'Озон.Видеообложка: ссылка': '视频封面链接',
        'Название файла PDF': 'PDF文件名',
        'Документ PDF': 'PDF文档链接',
      }
      return map[ruName] || null
    },
    // 属性智能默认值提示（根据俄语属性名返回建议值）
    attrPlaceholder(ruName, attrType) {
      const hints = {
        'Особенности': '例：耐高温、防割、防滑、耐磨',
        'Размер': '例：L / XL / 均码 / M',
        'Размер перчатки': '例：L / XL / 均码',
        'Материал': '例：牛皮、凯夫拉、棉',
        'Материал перчатки': '例：牛皮+防火线',
        'Тип перчатки': '例：焊接防护、机械防护',
        'Гарантия': '例：12个月 / 无',
        'ТН ВЭД коды ЕАЭС': '例：6216.00.0000（海关编码）',
        'Вес с упаковокй, г': '例：400',
        'Вес с упаковкой': '例：400',
        'Ozon.Видео: название': '选填，留空即可',
        'Цвет': '例：黄色、棕色、黑色',
        'Страна-изготовитель': '例：Китай（中国）',
        'Бренд': '例：Нет бренда（无品牌）',
        'Производитель': '例：工厂名称',
      }
      return hints[ruName] || ('请填写' + (attrType === 'Integer' ? '整数' : attrType === 'Decimal' ? '数字' : attrType === 'Enum' ? '或选择' : ''))
    },
    formatTime(t) {
      if (!t) return ''
      return t.replace('T', ' ').substring(0, 19)
    },
    showToast(msg, type) {
      toastBus[type === 'success' ? 'success' : type === 'error' ? 'error' : type === 'warning' ? 'warning' : 'info'](msg)
    },
    skuName(skuId) {
      const s = (this.reviewProduct?.skus || []).find(x => x.sku_id === skuId)
      return s ? s.name: ''
    },
    imgUrl(x) {
      return typeof x === 'string' ? x: (x?.url || '')
    },

    // ===== 上架审核 =====
    openReview(p) {
      this._restoring = true
      const cloned = JSON.parse(JSON.stringify(p))
      cloned.offer_id = cloned.offer_id || `ozon-${cloned.id}-${Date.now().toString(36).slice(-4)}`
      cloned.vat = cloned.vat || '0.2'
      cloned.dimension_unit = cloned.dimension_unit || 'mm'
      cloned.weight_g = cloned.weight_g || (cloned.weight_kg ? Math.round(cloned.weight_kg * 1000) : 300)
      // 打包袋固定尺寸
      cloned.depth = 330
      cloned.width = 170
      cloned.height = 50
      this.listErrorMsg = ''
      this.reviewProduct = cloned
      this.profitSummary = null
      this.categorySuggestions = []
      this.bestMatchInfo = null
      this.categoryAutoFilled = false
      this.categoryAttributes = []
      this.attrFilled = {}
      this.activeTab = 'basic'
      this.forbiddenWords = this.scanForbiddenWords(cloned)
      this.titleVariants = []
      this.titleTags = []
      if (this.reviewProduct.price_cny) {
        this.calcProfitSummary()
      }
      // ===== 上架草稿：读取本地草稿，待类目属性加载完成后自动恢复 =====
      this._pendingDraft = this.loadDraftFromStorage(cloned.id)
      this._dirty = false
      this.draftRestored = false
      this.lastDraftSavedAt = null
      this._restoreAfterLoad = !!this._pendingDraft
      this._restoring = true
      this.suggestOzonCategory().finally(() => { this._restoring = false })
    },
    scanForbiddenWords(p) {
      const text = `${p.title_ru||''} ${p.description_ru||''}`.toLowerCase()
      const forbidden = ['бесплатно', 'гарантия 100%', 'лучший в мире', 'чудо', 'панацея', 'лечение', 'диета']
      return forbidden.filter(w => text.includes(w))
    },
    setPrimaryImage(idx) {
      if (!this.reviewProduct.images || idx <= 0) return
      const imgs = [...this.reviewProduct.images]
      const [moved] = imgs.splice(idx, 1)
      imgs.unshift(moved)
      this.reviewProduct.images = imgs
    },
    moveImage(idx, dir) {
      const imgs = [...(this.reviewProduct.images || [])]
      const target = idx + dir
      if (target < 0 || target >= imgs.length) return
      [imgs[idx], imgs[target]] = [imgs[target], imgs[idx]]
      this.reviewProduct.images = imgs
    },
    removeImage(idx) {
      if (!this.reviewProduct.images) return
      this.reviewProduct.images = this.reviewProduct.images.filter((_, i) => i !== idx)
    },
    async generateListingImages() {
      // media tab 内的 AI 补图：调统一生图端点，生成后自动 reload 当前商品图
      if (!this.reviewProduct || !this.reviewProduct.id) {
        this.showToast('未选择商品', 'error'); return
      }
      this.generatingImages = true
      try {
        const res = await axios.post('/api/images/generate-listing-v2', {
          product_id: this.reviewProduct.id,
          style_preset: this.genStyle,
        }, { timeout: 180000 })
        if (res.data.success) {
          this.showToast(res.data.message || `AI 补图完成！${res.data.generated || 0} 张已存入图库`, 'success')
          // 重新拉取商品，刷新图片
          const fresh = await axios.get(`/api/products/${this.reviewProduct.id}`)
          if (fresh.data) {
            // 保留 tab 草稿上下文，只更新图片字段
            this.reviewProduct.images = fresh.data.images || []
            this.reviewProduct.skus = fresh.data.skus || this.reviewProduct.skus
          }
        } else {
          this.showToast('补图失败：' + (res.data.message || res.data.error || '未知'), 'error')
        }
      } catch (e) {
        this.showToast('补图失败：' + (e.response?.data?.error || e.message), 'error')
      } finally {
        this.generatingImages = false
      }
    },
    async suggestOzonCategory() {
      try {
        console.log('[类目推荐] 请求:', { title: this.reviewProduct.title_cn, keyword: this.reviewProduct.keywords || this.reviewProduct.category })

        // 优先使用增强搜索（基于完整类目树）
        const kw = this.reviewProduct.title_cn || (this.reviewProduct.keywords || '') || (this.reviewProduct.category || '')
        if (kw) {
          try {
            const resV2 = await axios.post('/api/listing/search-category-v2', { keyword: kw, limit: 5 })
            if (resV2.data.success && resV2.data.results.length > 0) {
              this.categorySearchResults = resV2.data.results
              this.categoryTreeSource = resV2.data.source || ''
              // 自动选中最佳匹配
              const best = resV2.data.best_match || resV2.data.results[0]
              if (best) {
                this.selectCategoryFromSearch(best)
                console.log('[类目推荐] v2 命中:', best)
                return
              }
            }
          } catch (eV2) {
            console.warn('[类目推荐] v2 失败，降级到旧接口', eV2.message)
          }
        }

        // 降级：旧 suggest-category 接口
        const res = await axios.post('/api/listing/suggest-category', {
          title: this.reviewProduct.title_cn || '',
          keyword: this.reviewProduct.keywords || this.reviewProduct.category || '',
        })
        if (res.data.success) {
          this.categorySuggestions = res.data.suggestions || []
          if (res.data.best_match) {
            const bm = res.data.best_match
            // 始终用 API 最新值覆盖（旧 ID 如 17030600 已失效，必须刷新）
            // ⚠️ 字段映射：ozon_type_id=type_id, ozon_category_id=description_category_id（与 DB 模型一致）
            const oldId = this.reviewProduct.ozon_category_id
            const isNew = (bm.category_id !== oldId)
            this.reviewProduct.ozon_type_id = bm.category_id
            this.reviewProduct.ozon_category_id = bm.description_category_id || bm.category_id
            this.bestMatchInfo = bm
            this.categoryAutoFilled = true
            // 用最新的 description_category_id 加载属性
            const attrCatId = bm.description_category_id || bm.category_id
            console.log('[类目推荐] 最佳匹配(旧接口):', bm, '→ 加载属性 dcid=', attrCatId)
            this.loadCategoryAttributes(attrCatId)
            if (isNew && oldId) {
              console.log(`[类目刷新] ${oldId} → ${bm.category_id} (dcid=${attrCatId})`)
            }
          }
        }
      } catch (e) {
        console.error('类目推荐失败', e)
      }
    },
    onCategoryChange() {
      this.categoryAutoFilled = false
      const sel = this.categorySuggestions.find(c => c.category_id === this.reviewProduct.ozon_type_id)
      if (sel) {
        this.bestMatchInfo = sel
        // 正确映射：ozon_type_id=type_id, ozon_category_id=description_category_id
        this.reviewProduct.ozon_category_id = sel.description_category_id || sel.category_id
      }
      this.loadCategoryAttributes(this.reviewProduct.ozon_category_id)
    },
    // ===== 增强类目搜索（v2 接口） =====
    onCategorySearch() {
      // 防抖：输入时 500ms 后自动搜索
      if (this._catSearchTimer) clearTimeout(this._catSearchTimer)
      if (!this.categorySearchKeyword.trim()) {
        this.categorySearchResults = []
        return
      }
      this._catSearchTimer = setTimeout(() => this.doCategorySearch(), 500)
    },
    async doCategorySearch() {
      const kw = this.categorySearchKeyword.trim()
      if (!kw) {
        this.categorySearchResults = []
        return
      }
      this.categorySearchLoading = true
      try {
        console.log('[类目搜索 v2] 关键词:', kw)
        const res = await axios.post('/api/listing/search-category-v2', { keyword: kw, limit: 10 })
        if (res.data.success) {
          this.categorySearchResults = res.data.results || []
          this.categoryTreeSource = res.data.source || ''
          console.log(`[类目搜索 v2] 找到 ${this.categorySearchResults.length} 个结果, source=${this.categoryTreeSource}`)
          // 如果有最佳匹配且当前未选，自动选中第一个
          if (this.categorySearchResults.length > 0 && !this.reviewProduct.ozon_type_id) {
            this.selectCategoryFromSearch(this.categorySearchResults[0])
          }
        } else {
          this.categorySearchResults = []
        }
      } catch (e) {
        console.error('类目搜索失败', e)
        this.categorySearchResults = []
      } finally {
        this.categorySearchLoading = false
      }
    },
    selectCategoryFromSearch(r) {
      // 从搜索结果选择类目：同时设置 type_id 和 description_category_id
      this.reviewProduct.ozon_type_id = r.type_id
      this.reviewProduct.ozon_category_id = r.description_category_id
      this.bestMatchInfo = {
        name_cn: r.path_cn.split(' > ').pop() || r.type_name,
        name_ru: r.type_name,
        category_id: r.type_id,
        description_category_id: r.description_category_id,
        confidence: 'search',
      }
      this.categoryAutoFilled = true
      console.log('[选择类目]', r)
      // 加载属性
      this.loadCategoryAttributes(r.description_category_id)
    },
    async loadCategoryAttributes(categoryId) {
      if (!categoryId) {
        console.warn('[属性加载] categoryId 为空，跳过')
        this.categoryAttributes = []
        return
      }
      try {
        // categoryId = description_category_id（父类目ID），type_id = 商品类型ID
        const typeId = this.reviewProduct.ozon_type_id || this.reviewProduct.ozon_category_id || 0
        console.log('[属性加载] 请求:', { category_id: categoryId, type_id: typeId })
        const res = await axios.post('/api/listing/category-attributes', { category_id: categoryId, type_id: typeId })
        console.log('[属性加载] 响应:', res.data)
        if (res.data.success) {
          this.categoryAttributes = res.data.attributes || []
          console.log('[属性加载] 成功，共', this.categoryAttributes.length, '项')
          const newFilled = {}
          for (const attr of this.categoryAttributes) {
            // 保留用户已填的值，否则用默认值
            const existing = this.attrFilled[attr.id]
            newFilled[attr.id] = existing !== null && existing !== undefined && String(existing).trim() !== ''
              ? existing
              : this._attrDefaultValue(attr.name)
          }
          this.attrFilled = newFilled
          // 类目属性加载完成后，若是 openReview 流程则恢复草稿
          if (this._restoreAfterLoad) {
            this._restoreAfterLoad = false
            this.restoreDraft()
          }
        }
      } catch (e) {
        console.error('[属性加载] 失败:', e)
        this.categoryAttributes = []
        if (this._restoreAfterLoad) {
          this._restoreAfterLoad = false
          this.restoreDraft()
        }
      }
    },
    // 属性智能默认值（按俄语属性名返回 Ozon 接受的俄语值）
    _attrDefaultValue(ruName) {
      const defaults = {
        'Страна-изготовитель': 'Китай',
        'Бренд': 'Нет бренда',
        'Производитель': 'Нет бренда',
        // 型号名称（必填，用于合并同款不同色/码的 SKU 到一个卡片）
        'Название модели (для объединения в одну карточку)': 'Сварочные перчатки кожаные',
        // 商品名称 = AI优化过的俄语标题，自动回填
        'Название': this.reviewProduct ? (this.reviewProduct.title_ru || '') : '',
        // ⚠️ 每个包装的对数必须带 "пара" 单位（Ozon 校验严格）
        'Количество пар в упаковке': '1 пара',
      }
      return defaults[ruName] || null
    },
    // 属性分组折叠控制
    toggleGroup(groupKey) {
      if (this.collapsedGroups.has(groupKey)) {
        this.collapsedGroups = new Set([...this.collapsedGroups].filter(g => g !== groupKey))
      } else {
        this.collapsedGroups = new Set([...this.collapsedGroups, groupKey])
      }
    },
    expandAllGroups() {
      this.collapsedGroups = new Set()
    },
    // 多选属性辅助方法（值存为逗号分隔字符串）
    isAttrSelected(attrId, value) {
      const current = this.attrFilled[attrId] || ''
      return current.split(',').map(s => s.trim()).includes(value)
    },
    toggleAttrSelect(attrId, value) {
      const current = (this.attrFilled[attrId] || '').split(',').map(s => s.trim()).filter(Boolean)
      const idx = current.indexOf(value)
      if (idx >= 0) {
        current.splice(idx, 1) // 取消选中
      } else {
        current.push(value) // 选中
      }
      this.attrFilled[attrId] = current.join(', ')
    },

    // 智能填入属性默认值（根据产品标题/类目自动匹配，优先选下拉选项）
    autoFillAttrs() {
      const title = (this.reviewProduct.title_cn || '').toLowerCase()
      const titleRu = (this.reviewProduct.title_ru || '').toLowerCase()
      const isWelding = /焊接|weld|свар|защит|防护|рабоч|work|安全/.test(title + ' ' + titleRu)
      const isGlove = /手套|перчатк|glove/.test(title + ' ' + titleRu)

      // 期望值映射（中文意图 → 用于在 Ozon 字典选项里模糊匹配）
      const intentMap = {
        'Бренд': 'Нет бренда',
        'Страна-изготовитель': 'Китай',
        'Производитель': 'Нет бренда',
        'Название модели (для объединения в одну карточку)': 'Сварочные перчатки кожаные',
        'Название': this.reviewProduct.title_ru || '',
        // ⚠️ 必须带 "пара" 单位
        'Количество пар в упаковке': '1 пара',
        'Комплектация': '1 пара',
        // 焊接手套专属匹配意图
        'Материал': isWelding ? 'кожа' : (isGlove ? 'кожа' : ''),
        'Особенности': isWelding ? 'высоких температур' : 'прочности',
        'Назначение': isWelding ? 'сварочным' : 'работ',
        'Целевая аудитория': 'Взрослая',
        'Цвет': isWelding ? 'Желтый' : 'Коричневый',
        'Цвет товара': isWelding ? 'Желтый' : 'Коричневый',
        'Вид краг': 'Пятипалые',
        'Гарантия': '12',
        'Вес товара, г': String(this.reviewProduct.weight_g || 400),
        'Вес с упаковкой, г': String(Math.round((this.reviewProduct.weight_g || 400) * 1.05)),
      }

      // 辅助：在字典选项中找最佳匹配（精确 > 包含 > 首选项）
      function findBestMatch(options, intent) {
        if (!intent || !options.length) return null
        // 1. 精确匹配（忽略大小写）
        const exact = options.find(o => (o.value || '').toLowerCase() === intent.toLowerCase())
        if (exact) return exact.value
        // 2. 包含匹配
        const contains = options.find(o => (o.value || '').toLowerCase().includes(intent.toLowerCase()) ||
                                         intent.toLowerCase().includes((o.value || '').toLowerCase()))
        if (contains) return contains.value
        // 3. 兜底返回第一个选项
        return options[0].value
      }

      let filled = 0
      let skipped = 0
      for (const attr of this.categoryAttributes) {
        if (this.attrFilled[attr.id]) continue // 已填跳过

        const intent = intentMap[attr.name]
        if (!intent) continue

        const options = this.getAttrOptions(attr)
        if (options.length > 0) {
          // 字典属性：从真实选项中匹配
          const matched = findBestMatch(options, intent)
          if (matched) {
            this.attrFilled[attr.id] = matched
            filled++
          } else {
            skipped++
          }
        } else {
          // 非字典属性（文本/数字）：直接填
          this.attrFilled[attr.id] = intent
          filled++
        }
      }

      if (filled > 0) {
        this.showToast(`已智能填充 ${filled} 个属性值（${isWelding?'焊接手套模式':'通用模式'}，值均来自 Ozon 字典），请核对后提交`, 'success')
      } else {
        this.showToast('没有可自动填充的属性（可能已全部填写）', 'info')
      }
    },
    async calcProfitSummary() {
      try {
        const res = await axios.post('/api/sourcing/calc-profit', {
          keyword: this.reviewProduct.title_cn || this.reviewProduct.category || '',
          price_cny: this.reviewProduct.price_cny,
          title: this.reviewProduct.title_cn || '',
          weight_g: (this.reviewProduct.weight_kg || 0.1) * 1000,
        })
        if (res.data.success) {
          this.profitSummary = {
            selling_price: res.data.pricing.selling_price_rub,
            total_cost: res.data.cost_breakdown.total_cost_rub,
            first_mile: res.data.logistics.first_mile_rub,
            last_mile: res.data.logistics.last_mile_rub,
            commission: res.data.cost_breakdown.commission_rub,
            margin_pct: res.data.pricing.actual_margin_pct,
          }
        }
      } catch (e) { /* ignore */ }
    },

    // ===== AI 标题生成（核心新增） =====
    async generateTitle() {
      if (!this.reviewProduct) return
      this.generatingTitle = true
      try {
        const res = await axios.post('/api/listing/generate-title', {
          product_id: this.reviewProduct.id,
        })
        if (res.data.success) {
          this.titleVariants = res.data.variants || []
          this.titleTags = res.data.tags || []
          this.titleTips = res.data.tips || ''
          this.titleMethod = res.data.method || 'ai'
          if (this.titleVariants.length === 0 && this.titleTags.length === 0) {
            this.showToast('生成失败，请重试', 'error')
          } else {
            this.showToast(`已生成 ${this.titleVariants.length} 个标题 + ${this.titleTags.length} 个标签`, 'success')
          }
        } else {
          this.showToast('生成失败: ' + (res.data.error || '未知错误'), 'error')
        }
      } catch (e) {
        this.showToast('生成失败: ' + (e.response?.data?.detail || e.message), 'error')
      }
      this.generatingTitle = false
    },
    applyTitle(title) {
      this.reviewProduct.title_ru = title
      this.showToast('已采用候选标题', 'success')
    },
    applyTags() {
      const tags = this.titleTags.map(t => t.value).filter(Boolean)
      if (!tags.length) return
      // 合并已有关键词，去重
      const existing = (this.reviewProduct.keywords || '').split(',').map(k => k.trim()).filter(Boolean)
      const merged = [...new Set([...existing, ...tags])]
      this.reviewProduct.keywords = merged.join(', ')
      this.showToast(`已填入 ${tags.length} 个标签到关键词`, 'success')
    },
    toggleTag(value) {
      if (!value) return
      const existing = (this.reviewProduct.keywords || '').split(',').map(k => k.trim()).filter(Boolean)
      const idx = existing.indexOf(value)
      if (idx >= 0) {
        existing.splice(idx, 1)
        this.reviewProduct.keywords = existing.join(', ')
        this.showToast('已移除标签: ' + value, 'info')
      } else {
        existing.push(value)
        this.reviewProduct.keywords = existing.join(', ')
        this.showToast('已添加标签: ' + value, 'success')
      }
    },
    tagTypeLabel(type) {
      return { category: '品类', attribute: '属性', scenario: '场景', synonym: '同义', longtail: '长尾' }[type] || type
    },
    strategyLabel(s) {
      return { conservative: '稳健型', motivation: '动机型', params: '参数型' }[s] || s
    },

    openGalleryPreview(img) {
      this.galleryPreview = img
    },
    closeGalleryPreview() {
      this.galleryPreview = null
    },
    closeReview() {
      // 退出即保存草稿（刚成功上架的商品除外，避免把已上架内容再存回草稿）
      if (this.reviewProduct && !this._justListed) {
        this.saveDraft()
      }
      this._justListed = false
      this.reviewProduct = null
      this.profitSummary = null
      this.galleryPreview = null
      this.titleVariants = []
      this.titleTags = []
    },
    // ============ 上架草稿：localStorage 自动保存 / 恢复 ============
    draftKey(id) { return 'ozon_listing_draft_' + id },
    loadDraftFromStorage(id) {
      try {
        const raw = localStorage.getItem(this.draftKey(id))
        return raw ? JSON.parse(raw) : null
      } catch (e) { return null }
    },
    saveDraft() {
      if (!this.reviewProduct) return
      const id = this.reviewProduct.id
      const fields = {}
      for (const f of this.draftFields) {
        if (this.reviewProduct[f] !== undefined) fields[f] = this.reviewProduct[f]
      }
      const draft = { productId: id, fields, attrFilled: { ...this.attrFilled }, savedAt: Date.now() }
      try { localStorage.setItem(this.draftKey(id), JSON.stringify(draft)) } catch (e) {}
      const s = new Set(this.draftIds); s.add(id); this.draftIds = s
    },
    scheduleSaveDraft() {
      if (this._restoring || !this.reviewProduct) return
      this._dirty = true
      if (this._saveTimer) clearTimeout(this._saveTimer)
      this._saveTimer = setTimeout(() => {
        if (this._dirty && this.reviewProduct && !this._restoring) this.saveDraft()
      }, 800)
    },
    restoreDraft() {
      if (!this._pendingDraft || !this.reviewProduct) return
      const d = this._pendingDraft
      this._restoring = true
      // 恢复可编辑字段
      if (d.fields) {
        for (const f of this.draftFields) {
          if (d.fields[f] !== undefined) this.reviewProduct[f] = d.fields[f]
        }
      }
      // 恢复属性手填值（覆盖默认值）
      if (d.attrFilled) {
        const restored = { ...this.attrFilled }
        for (const attr of this.categoryAttributes) {
          const v = d.attrFilled[attr.id]
          if (v !== undefined && v !== null && String(v).trim() !== '') restored[attr.id] = v
        }
        this.attrFilled = restored
      }
      this._pendingDraft = null
      this.draftRestored = true
      this.lastDraftSavedAt = d.savedAt
      this.$nextTick(() => { this._restoring = false })
      this.showToast(`已恢复上次未完成的草稿（${this.formatDraftTime(d.savedAt)}保存），可继续编辑或直接上架`, 'info')
    },
    clearDraft(id) {
      try { localStorage.removeItem(this.draftKey(id)) } catch (e) {}
      const s = new Set(this.draftIds); s.delete(id); this.draftIds = s
    },
    discardDraft() {
      if (!this.reviewProduct) return
      const id = this.reviewProduct.id
      this.clearDraft(id)
      this._pendingDraft = null
      this.draftRestored = false
      this.attrFilled = {}
      this._restoring = true
      this.loadCategoryAttributes(this.reviewProduct.ozon_category_id)
        .finally(() => { this._restoring = false })
    },
    saveDraftNow() {
      this.saveDraft()
      this.showToast('草稿已保存，可随时退出再回来继续', 'success')
    },
    scanDrafts() {
      const ids = new Set()
      try {
        for (let i = 0; i < localStorage.length; i++) {
          const k = localStorage.key(i)
          if (k && k.indexOf('ozon_listing_draft_') === 0) {
            ids.add(Number(k.replace('ozon_listing_draft_', '')))
          }
        }
      } catch (e) {}
      this.draftIds = ids
    },
    formatDraftTime(ts) {
      if (!ts) return ''
      const m = Math.floor((Date.now() - ts) / 60000)
      if (m < 1) return '刚刚'
      if (m < 60) return m + ' 分钟前'
      const h = Math.floor(m / 60)
      if (h < 24) return h + ' 小时前'
      return Math.floor(h / 24) + ' 天前'
    },
    hasDraft(id) { return this.draftIds.has(id) },

    async confirmAndList() {
      if (!this.reviewProduct) return
      this.listing = true
      const id = this.reviewProduct.id
      try {
        // PM 第三轮 P0 修复：保存所有字段
        // 前端 weight_g（克）→ 后端 weight_kg（千克）
        // 前端 height/depth/width → 后端 package_size 字符串
        // 把前端 attrFilled（用户手填的属性）合并进 ozon_attributes
        const rawOzonAttrs = this.reviewProduct.ozon_attributes && typeof this.reviewProduct.ozon_attributes === 'object'
          ? this.reviewProduct.ozon_attributes : {}
        const manualAttrs = Object.entries(this.attrFilled)
          .filter(([_, v]) => v !== null && v !== '' && String(v).trim() !== '')
          .map(([id, value]) => {
            // 查找属性名判断是否多选
            const attr = this.categoryAttributes.find(a => Number(a.id) === Number(id))
            const isMulti = attr && this.ozonMultiAttrs.has(attr.name)
            const vals = isMulti
              ? String(value).split(',').map(s => s.trim()).filter(Boolean).map(v => ({ value: v }))
              : [{ value: String(value) }]
            return { id: Number(id), complex_id: 0, values: vals }
          })
        const mergedOzonAttrs = { ...rawOzonAttrs }
        if (manualAttrs.length > 0) {
          mergedOzonAttrs.manual = [...(mergedOzonAttrs.manual || []), ...manualAttrs]
        }

        const payload = {
          title_ru: this.reviewProduct.title_ru,
          description_ru: this.reviewProduct.description_ru,
          price_rub: this.reviewProduct.price_rub,
          profit_margin: this.reviewProduct.profit_margin,
          keywords: this.reviewProduct.keywords,
          offer_id: this.reviewProduct.offer_id,
          barcode: this.reviewProduct.barcode,
          vat: this.reviewProduct.vat,
          old_price_rub: this.reviewProduct.old_price,
          ozon_category_id: this.reviewProduct.ozon_category_id,
          ozon_type_id: this.reviewProduct.ozon_type_id || this.reviewProduct.ozon_category_id,
          images: this.reviewProduct.images,
          weight_kg: this.reviewProduct.weight_g ? Number(this.reviewProduct.weight_g) / 1000 : null,
          package_size: `50×330×170mm`,
          dimension_unit: this.reviewProduct.dimension_unit || 'mm',
          weight_unit: this.reviewProduct.weight_unit || 'g',
          ozon_attributes: mergedOzonAttrs,
        }
        await axios.put('/api/products/' + id, payload)
        const res = await axios.post('/api/listing', { product_id: id })
        if (res.data.success) {
          const method = res.data.method === 'real' ? '真实发布到 Ozon' : '已录入本地记录（mock）'
          const taskId = res.data.ozon_task_id ? `｜Ozon任务号 ${res.data.ozon_task_id}` : ''
          this.showToast(`${method}! SKU: ${res.data.ozon_offer_id}${taskId}`, 'success')
          // 成功上架后清除本地草稿，并标记 closeReview 跳过保存
          this.clearDraft(id)
          this._justListed = true
          this.closeReview()
          await Promise.all([this.loadProducts(), this.loadRecords()])
        } else {
          // 失败不关弹窗，保留现场供核对/修改后重试
          const errMsg = res.data.error || '未知错误'
          this.listErrorMsg = errMsg
          this.showToast('上架失败：' + errMsg, 'error')
        }
      } catch (e) {
        this.listErrorMsg = e.response?.data?.detail || e.message
        this.showToast('上架失败: ' + this.listErrorMsg, 'error')
      }
      this.listing = false
    },
  },
  watch: {
    reviewProduct: { deep: true, handler() { this.scheduleSaveDraft() } },
    attrFilled: { deep: true, handler() { this.scheduleSaveDraft() } },
  },
}
</script>

<style scoped>
/* ============================================================
   页面基础
   ============================================================ */
.listing-page { padding: 0; }
.page-header { margin-bottom: 20px; }
.page-header h2 { font-size: 20px; color: #1f2937; margin: 0 0 4px; font-weight: 600; }
.page-subtitle { color: #374151; font-size: 13px; margin: 0; }

/* ============================================================
   状态条 / 工具栏 / 列表 / 表格
   ============================================================ */
.ozon-api-status {
  display: flex; align-items: center; gap: 10px;
  padding: 10px 16px; margin-bottom: 16px;
  border-radius: 10px; font-size: 13px;
}
.status-dot {
  width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0;
}
.ozon-api-status.ok { background: rgba(76,175,80,0.08); border: 1px solid rgba(76,175,80,0.2); color: #a5d6a7; }
.ozon-api-status.ok .status-dot { background: #4caf50; box-shadow: 0 0 6px #4caf50; }
.ozon-api-status.invalid { background: rgba(239,83,80,0.08); border: 1px solid rgba(239,83,80,0.2); color: #ef9a9a; }
.ozon-api-status.invalid .status-dot { background: #ef5350; }
.ozon-api-status.missing { background: rgba(255,193,7,0.08); border: 1px solid rgba(255,193,7,0.2); color: #ffe082; }
.ozon-api-status.missing .status-dot { background: #ffc107; }
.status-text { flex: 1; }
.status-text strong { color: #ffc107; }
.ozon-link { color: #0284c7; text-decoration: underline; margin-left: 6px; font-size: 12px; }
.btn-status-refresh {
  padding: 4px 12px; border: 1px solid rgba(0, 0, 0, 0.05);
  background: transparent; color: #374151; border-radius: 6px;
  font-size: 12px; cursor: pointer; white-space: nowrap;
}
.btn-status-refresh:hover { background: rgba(0, 0, 0, 0.05); color: #1f2937; }
.btn-status-refresh:disabled { opacity: 0.4; }

.toolbar {
  display: flex; justify-content: space-between; align-items: center;
  margin-bottom: 16px; padding: 12px 16px;
  background: #ffffff; border-radius: 10px; border: 1px solid #e5e7eb;
}
.toolbar-info { font-size: 13px; color: #374151; }
.toolbar-info b { color: #1f2937; font-weight: 600; }
.toolbar-info.muted { color: #6b7280; }
.toolbar-right { display: flex; gap: 12px; align-items: center; }
.mode-badge { padding: 6px 14px; border-radius: 8px; font-size: 12px; font-weight: 600; }
.mode-badge.real { background: rgba(76, 175, 80, 0.15); color: #4caf50; }
.mode-badge.mock { background: rgba(255, 193, 7, 0.15); color: #ffc107; }
.btn-primary {
  padding: 10px 20px;
  background: linear-gradient(135deg, #4fc3f7, #29b6f6);
  border: none; border-radius: 10px;
  color: #9ca3af; font-size: 13px; font-weight: 600;
  cursor: pointer; transition: opacity 0.2s;
}
.btn-primary:hover { opacity: 0.9; }
.btn-primary:disabled { opacity: 0.5; cursor:not-allowed; }

.records-section { margin-bottom: 16px; }
.section-header {
  padding: 10px 16px;
  background: #ffffff; border: 1px solid #e5e7eb;
  border-radius: 10px; color: #374151; font-size: 13px;
  cursor: pointer; display: flex; justify-content: space-between;
}
.records-list {
  background: #ffffff; border: 1px solid #e5e7eb;
  border-top: none; border-radius: 0 0 10px 10px;
}
.record-item {
  display: flex; gap: 16px;
  padding: 8px 16px; border-bottom: 1px solid #e5e7eb;
  font-size: 12px;
}
.record-item:last-child { border-bottom: none; }
.record-sku { color: #0284c7; font-family: monospace; }
.record-status { color: #4caf50; }
.record-status.failed { color: #ef5350; }
.record-time { color: #6b7280; margin-left: auto; }

.products-table-wrap {
  background: #ffffff; border: 1px solid #e5e7eb;
  border-radius: 12px; overflow: hidden;
}
.products-table { width: 100%; border-collapse: collapse; }
.products-table th {
  text-align: left; padding: 12px 14px;
  font-size: 12px; color: #374151; font-weight: 600;
  border-bottom: 1px solid #e5e7eb;
  background: #ffffff;
}
.products-table td {
  padding: 12px 14px; border-bottom: 1px solid #e5e7eb; font-size: 13px;
  vertical-align: top;
}
.products-table tr:last-child td { border-bottom: none; }
.products-table tr.listed { background: rgba(76, 175, 80, 0.03); }
.col-check { width: 40px; }
.col-id { width: 60px; }
.col-price { width: 110px; }
.col-status { width: 100px; }
.col-action { width: 130px; }
.id-cell { font-family: monospace; color: #6b7280; }
.product-title { font-size: 13px; color: #1f2937; max-width: 380px;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.product-title-ru { font-size: 11px; color: #374151; margin-top: 2px;
  max-width: 380px;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.price-cell { font-weight: 700; color: #ffc107; }

.status-badge { padding: 3px 10px; border-radius: 6px; font-size: 11px; font-weight: 600; }
.status-badge.draft { background: #ffffff; color: #374151; }
.status-badge.optimized { background: rgba(59, 130, 246, 0.15); color: #0284c7; }
.status-badge.listed { background: rgba(76,175,80,0.15); color: #4caf50; }
.action-btns { display: flex; gap: 6px; }
.btn-sm { padding: 6px 14px; border-radius: 7px; font-size: 12px; font-weight: 600; cursor: pointer; border: none; transition: all 0.2s; }
.btn-outline { background: #fff; color: #3b82f6; border: 1.5px solid #3b82f6; }
.btn-outline:hover { background: #eff6ff; }
.btn-primary-sm { background: linear-gradient(135deg, #4fc3f7, #29b6f6); color: #9ca3af; }
.btn-primary-sm:hover { opacity: 0.9; }
.btn-primary-sm:disabled { opacity: 0.5; }
.listed-label { color: #4caf50; font-size: 12px; font-weight: 600; }
.hint { color: #6b7280; font-size: 12px; }
.hint-inline { color: #9ca3af; font-size: 11px; font-weight: 400; margin-left: 6px; }

.empty-state { text-align: center; padding: 80px 0; color: #374151; font-size: 15px; }

/* ============================================================
   Toast
   ============================================================ */
.toast {
  position: fixed; bottom: 30px; left: 50%; transform: translateX(-50%);
  padding: 12px 24px; border-radius: 10px; font-size: 14px;
  z-index: 300; animation: toastIn 0.3s ease;
}
.toast.success { background: rgba(76,175,80,0.95); color: white; }
.toast.error { background: rgba(239,83,80,0.95); color: white; }
@keyframes toastIn {
  from { opacity: 0; transform: translateX(-50%) translateY(20px); }
  to { opacity: 1; transform: translateX(-50%) translateY(0); }
}

/* ============================================================
   上架审核弹窗 — 重做样式
   ============================================================ */
.review-modal-mask {
  position: fixed; inset: 0; background: rgba(0,0,0,0.78);
  display: flex; align-items: center; justify-content: center;
  z-index: 100; animation: fadeIn 0.2s;
  padding: 16px;
}
.review-modal {
  background: #f4f6f8; border: 1px solid #e5e7eb; border-radius: 16px;
  display: flex; flex-direction: column;
  box-shadow: 0 20px 60px rgba(0,0,0,0.5), 0 0 0 1px rgba(59, 130, 246, 0.05);
  width: 1400px; max-width: 99vw; height: 94vh; max-height: 94vh;
}

/* 顶部状态栏 */
.review-topbar {
  display: flex; justify-content: space-between; align-items: center;
  padding: 14px 22px; border-bottom: 1px solid #e5e7eb;
  background: linear-gradient(180deg, rgba(59, 130, 246, 0.04), transparent);
}
.topbar-left { display: flex; align-items: center; gap: 14px; }
.topbar-info { display: flex; flex-direction: column; gap: 2px; }
.topbar-title { font-size: 15px; color: #1f2937; font-weight: 600; }
.topbar-sub { font-size: 12px; color: #374151; max-width: 700px;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.topbar-sub .dim { color: #374151; }
.topbar-right { display: flex; align-items: center; gap: 16px; }
.topbar-meta { font-size: 12px; color: #374151; }
.text-ok { color: #4caf50; font-weight: 600; }
.text-bad { color: #ef5350; font-weight: 600; }
.btn-close {
  height: 32px; padding: 0 12px; border-radius: 8px;
  background: transparent; border: 1px solid #e5e7eb;
  color: #374151; font-size: 13px; white-space: nowrap; cursor: pointer;
  display: flex; align-items: center; justify-content: center;
  transition: all 0.15s;
}
.btn-close:hover { background: rgba(239,83,80,0.1); border-color: #ef5350; color: #ef5350; }

/* 进度环 */
.progress-ring {
  width: 44px; height: 44px; position: relative; flex-shrink: 0;
}
.progress-ring svg { transform: rotate(-90deg); width: 100%; height: 100%; }
.progress-ring .ring-bg {
  fill: none; stroke: rgba(0, 0, 0, 0.05); stroke-width: 3;
}
.progress-ring .ring-fg {
  fill: none; stroke-width: 3; stroke-linecap: round;
  transition: stroke-dasharray 0.4s;
}
.progress-ring .ring-fg.pass { stroke: #4caf50; }
.progress-ring .ring-fg.fail { stroke: #ffc107; }
.progress-ring.pass .ring-bg { stroke: rgba(76,175,80,0.15); }
.ring-text {
  position: absolute; inset: 0;
  display: flex; align-items: center; justify-content: center;
  font-size: 12px; font-weight: 700; color: #1f2937;
}

/* 主体三栏 */
.review-body { flex: 1; overflow: hidden; }
.review-split {
  display: grid;
  grid-template-columns: 160px 1fr 440px;
  gap: 0; height: 100%;
}

/* 左侧垂直导航 */
.review-sidebar {
  background: #ffffff;
  border-right: 1px solid #e5e7eb;
  padding: 16px 10px;
  display: flex; flex-direction: column; gap: 4px;
  overflow-y: auto;
}
.side-tab {
  background: transparent; border: 1px solid transparent;
  color: #374151;
  padding: 10px 12px;
  border-radius: 8px;
  cursor: pointer;
  display: flex; align-items: center; gap: 10px;
  font-size: 13px;
  transition: all 0.15s;
  text-align: left;
  position: relative;
}
.side-tab:hover {
  background: rgba(59, 130, 246, 0.06);
  color: #374151;
}
.side-tab.active {
  background: linear-gradient(135deg, rgba(59, 130, 246, 0.15), rgba(59, 130, 246, 0.05));
  border-color: rgba(59, 130, 246, 0.3);
  color: #0284c7;
  box-shadow: 0 0 12px rgba(59, 130, 246, 0.08);
}
.side-tab-label { flex: 1; font-weight: 500; }
.side-tab-warn {
  background: rgba(239,83,80,0.2); color: #ef5350;
  padding: 1px 6px; border-radius: 8px;
  font-size: 10px; font-weight: 700;
}
.side-tab-ok {
  color: #4caf50;
  font-size: 10px;
  font-weight: 700;
}

/* 中间编辑区 */
.review-main {
  overflow-y: auto;
  padding: 20px 28px;
  background: #f4f6f8;
}
.pane-header { margin-bottom: 18px; }
.pane-header h3 {
  margin: 0 0 4px; color: #1f2937;
  font-size: 16px; font-weight: 600;
}
.pane-sub { margin: 0; color: #374151; font-size: 12px; line-height: 1.5; }

/* 字段块 */
.field-block { margin-bottom: 16px; }
.field-block.highlight {
  padding: 16px;
  background: linear-gradient(135deg, rgba(59, 130, 246, 0.04), rgba(59, 130, 246, 0.01));
  border: 1px solid rgba(59, 130, 246, 0.15);
  border-radius: 10px;
}
.field-block.highlight .field-label { color: #0284c7; }
.field-label-row {
  display: flex; justify-content: space-between; align-items: center;
  margin-bottom: 6px;
}
.field-label {
  display: block; font-size: 12px; color: #374151;
  font-weight: 500;
}
.field-label .req { color: #ef5350; font-weight: 700; margin-left: 2px; }
.auto-badge {
  margin-left: 8px;
  background: rgba(76,175,80,0.15); color: #4caf50;
  padding: 1px 6px; border-radius: 4px;
  font-size: 10px; font-weight: 600;
}
.char-count {
  font-size: 11px; color: #374151; font-weight: 500;
}
.char-count.warn { color: #ffc107; }
.char-count.ok { color: #4caf50; }

.readonly-val {
  padding: 8px 12px;
  background: #ffffff;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  color: #374151; font-size: 13px;
}
.readonly-val.success { color: #4caf50; font-weight: 600; }

.field-grid.two-col { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
.field-grid.two-col .field-block { margin-bottom: 0; }

.map-input, .map-textarea {
  width: 100%;
  background: #ffffff; border: 1px solid #e5e7eb;
  color: #1f2937; padding: 8px 12px; border-radius: 8px;
  font-size: 13px; outline: none; font-family: inherit;
  transition: border-color 0.15s, box-shadow 0.15s;
}
.map-input:focus, .map-textarea:focus {
  border-color: #4fc3f7;
  box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.08);
}
.map-textarea { resize: vertical; line-height: 1.5; }
.map-select {
  width: 100%;
  background: #ffffff; border: 1px solid #e5e7eb;
  color: #1f2937; padding: 8px 12px; border-radius: 8px;
  font-size: 13px; outline: none; cursor: pointer;
}
.map-select:focus { border-color: #4fc3f7; }

/* 标题输入 + AI 按钮行 */
.title-row {
  display: grid; grid-template-columns: 1fr 140px; gap: 12px; align-items: stretch;
}
.title-input { min-height: 60px; }
.title-ai-panel {
  display: flex; flex-direction: column; gap: 6px;
}
.btn-ai-generate {
  flex: 1;
  background: linear-gradient(135deg, #7c4dff, #536dfe);
  border: none; color: white;
  padding: 12px; border-radius: 8px;
  font-size: 13px; font-weight: 600; cursor: pointer;
  transition: all 0.2s;
  box-shadow: 0 2px 8px rgba(124,77,255,0.25);
}
.btn-ai-generate:hover:not(:disabled) {
  transform: translateY(-1px);
  box-shadow: 0 4px 14px rgba(124,77,255,0.35);
}
.btn-ai-generate:disabled { opacity: 0.6; cursor:not-allowed; }
.ai-panel-hint {
  margin: 0; padding: 8px 10px;
  background: rgba(124,77,255,0.06);
  border: 1px solid rgba(124,77,255,0.15);
  border-radius: 6px;
  font-size: 11px; color: #374151; line-height: 1.5;
  text-align: center;
}

/* 候选抽屉 */
.variants-drawer {
  margin-top: 14px;
  background: #ffffff;
  border: 1px solid rgba(59, 130, 246, 0.2);
  border-radius: 10px;
  overflow: hidden;
}
.drawer-header {
  display: flex; justify-content: space-between; align-items: center;
  padding: 10px 14px;
  background: rgba(59, 130, 246, 0.06);
  border-bottom: 1px solid rgba(59, 130, 246, 0.15);
  font-size: 12px;
}
.drawer-title { color: #0284c7; font-weight: 600; }
.drawer-meta { color: #374151; }
.drawer-close {
  background: transparent; border: 1px solid #e5e7eb;
  color: #374151; padding: 3px 10px; border-radius: 5px;
  font-size: 11px; cursor: pointer;
}
.drawer-close:hover { border-color: #ef5350; color: #ef5350; }
.drawer-tips {
  padding: 10px 14px;
  background: rgba(255,193,7,0.06);
  border-bottom: 1px solid rgba(255,193,7,0.15);
  font-size: 12px; color: #ffc107;
  line-height: 1.5;
}
.variants-list {
  padding: 10px;
  display: flex; flex-direction: column; gap: 8px;
  max-height: 380px; overflow-y: auto;
}
.variant-card {
  background: #ffffff;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  padding: 12px;
  transition: all 0.15s;
  cursor: pointer;
}
.variant-card:hover { border-color: rgba(59, 130, 246, 0.3); background: #ffffff; }
.variant-card.selected { border-color: #4caf50; background: rgba(76,175,80,0.04); }
.variant-header {
  display: flex; align-items: center; gap: 8px;
  margin-bottom: 8px;
}
.variant-strategy {
  padding: 2px 8px;
  background: rgba(124,77,255,0.15); color: #b39bff;
  border-radius: 4px;
  font-size: 11px; font-weight: 600;
}
.variant-len { font-size: 11px; color: #374151; }
.variant-len.warn { color: #ffc107; }
.variant-len.ok { color: #4caf50; }
.variant-apply {
  margin-left: auto;
  background: transparent; border: 1px solid #4fc3f7;
  color: #0284c7;
  padding: 3px 12px; border-radius: 5px;
  font-size: 11px; cursor: pointer; font-weight: 600;
}
.variant-apply:hover { background: #4fc3f7; color: #9ca3af; }
.variant-title {
  font-size: 13px; color: #1f2937; line-height: 1.5;
  margin-bottom: 8px;
  font-weight: 500;
}
.variant-tags { display: flex; gap: 4px; flex-wrap: wrap; }
.hl-tag {
  background: rgba(59, 130, 246, 0.08); color: #0284c7;
  padding: 1px 6px; border-radius: 3px;
  font-size: 10px;
}
.law-tag {
  background: rgba(124,77,255,0.08); color: #b39bff;
  padding: 1px 6px; border-radius: 3px;
  font-size: 10px;
}

.slide-enter-active, .slide-leave-active { transition: all 0.3s; }
.slide-enter-from { opacity: 0; transform: translateY(-10px); }
.slide-leave-to { opacity: 0; transform: translateY(-10px); }

/* AI 标签区 */
.tags-section {
  margin-top: 14px;
  padding: 14px;
  background: #ffffff;
  border: 1px solid rgba(124,77,255,0.15);
  border-radius: 10px;
}
.tags-header {
  display: flex; justify-content: space-between; align-items: center;
  margin-bottom: 10px;
}
.tags-title {
  font-size: 13px; font-weight: 600; color: #b39bff;
}
.btn-apply-tags {
  background: rgba(124,77,255,0.15);
  border: 1px solid rgba(124,77,255,0.3);
  color: #b39bff;
  padding: 5px 14px; border-radius: 6px;
  font-size: 12px; font-weight: 600; cursor: pointer;
  transition: all 0.15s;
}
.btn-apply-tags:hover {
  background: rgba(124,77,255,0.25);
  color: #d4c5ff;
}
.tags-cloud {
  display: flex; flex-wrap: wrap; gap: 6px;
  margin-bottom: 10px;
}
.tag-chip {
  display: inline-flex; align-items: center; gap: 4px;
  padding: 4px 10px;
  border-radius: 16px;
  font-size: 12px; font-weight: 500;
  cursor: pointer;
  transition: all 0.15s;
  user-select: none;
}
.tag-chip:hover { transform: translateY(-1px); }
.tag-type-badge {
  font-size: 9px;
  opacity: 0.6;
  padding: 1px 4px;
  border-radius: 3px;
  background: rgba(0, 0, 0, 0.05);
}
.tag-chip.tag-category {
  background: rgba(59, 130, 246, 0.12); color: #0284c7;
  border: 1px solid rgba(59, 130, 246, 0.2);
}
.tag-chip.tag-attribute {
  background: rgba(76,175,80,0.12); color: #81c784;
  border: 1px solid rgba(76,175,80,0.2);
}
.tag-chip.tag-scenario {
  background: rgba(255,193,7,0.12); color: #ffd54f;
  border: 1px solid rgba(255,193,7,0.2);
}
.tag-chip.tag-synonym {
  background: rgba(255,152,0,0.12); color: #ffb74d;
  border: 1px solid rgba(255,152,0,0.2);
}
.tag-chip.tag-longtail {
  background: rgba(124,77,255,0.12); color: #b39bff;
  border: 1px solid rgba(124,77,255,0.2);
}
.tags-legend {
  display: flex; gap: 12px; flex-wrap: wrap;
  padding-top: 8px;
  border-top: 1px solid rgba(0, 0, 0, 0.05);
}
.legend-item {
  display: flex; align-items: center; gap: 4px;
  font-size: 10px; color: #374151;
}
.legend-dot {
  width: 8px; height: 8px; border-radius: 50%;
}
.legend-dot.tag-category { background: #4fc3f7; }
.legend-dot.tag-attribute { background: #81c784; }
.legend-dot.tag-scenario { background: #ffd54f; }
.legend-dot.tag-synonym { background: #ffb74d; }
.legend-dot.tag-longtail { background: #b39bff; }

/* 匹配信息 */
.match-info {
  margin-top: 8px; padding: 8px 12px;
  background: rgba(59, 130, 246, 0.06); border: 1px solid rgba(59, 130, 246, 0.15);
  border-radius: 6px; font-size: 11px;
  display: flex; gap: 8px; align-items: center; flex-wrap: wrap;
}
.match-label { color: #374151; }
.match-val { color: #0284c7; font-weight: 600; }
.match-conf { padding: 1px 6px; border-radius: 4px; font-size: 10px; font-weight: 700; }
.match-conf.high { background: rgba(76,175,80,0.2); color: #4caf50; }
.match-conf.medium { background: rgba(255,193,7,0.2); color: #ffc107; }
.match-conf.low { background: rgba(239,83,80,0.2); color: #ef5350; }
.cert-warn {
  color: #ff9800; font-weight: 600;
  background: rgba(255,152,0,0.1); padding: 1px 6px; border-radius: 4px;
}
.info-link { color: #0284c7; font-size: 12px; text-decoration: none; margin-left: 6px; }
.info-link:hover { text-decoration: underline; }
.hint-text { font-size: 11px; color: #374151; margin-top: 4px; line-height: 1.5; }

/* 属性列表（旧版保留兼容） */
.attrs-list {
  background: #ffffff; border-radius: 8px;
  padding: 12px; display: flex; flex-direction: column; gap: 10px;
  max-height: 280px; overflow-y: auto;
}
.attr-row { display: grid; grid-template-columns: 200px 1fr; gap: 10px; align-items: center; }
.attr-name { font-size: 12px; color: #374151; display: flex; flex-wrap: wrap; align-items: center; gap: 3px 6px; }
.attr-name-cn { color: #1f2937; font-weight: 600; font-size: 13px; }
.attr-name-ru { color: #9ca3af; font-size: 10px; }
.attr-type { color: #374151; font-size: 10px; margin-left: 4px; }
.attr-input .map-input, .attr-input .map-select { width: 100%; }

/* ========== 新版：分组属性卡片 UI ========== */
.attr-count-badge {
  display: inline-block; padding: 2px 8px; border-radius: 10px;
  background: rgba(59,130,246,0.1); color: #3b82f6;
  font-size: 11px; font-weight: 600; margin-left: 6px;
}

/* 分组卡片 */
.attr-group-card {
  background: #ffffff; border: 1px solid #e5e7eb;
  border-radius: 10px; margin-bottom: 10px; overflow: hidden;
  transition: box-shadow 0.2s;
}
.attr-group-card:hover { box-shadow: 0 2px 8px rgba(0,0,0,0.06); }
.attr-group-card.is-advanced { opacity: 0.85; }
.attr-group-card.is-advanced:hover { opacity: 1; }

/* 组标题栏 */
.attr-group-header {
  display: flex; align-items: center; gap: 8px;
  padding: 10px 14px; cursor: pointer;
  background: linear-gradient(135deg, #f8fafc 0%, #f1f5f9 100%);
  border-bottom: 1px solid #e5e7eb;
  user-select: none; transition: background 0.15s;
}
.attr-group-header:hover { background: linear-gradient(135deg, #f1f5f9 0%, #e2e8f0 100%); }
.group-title { font-size: 13px; font-weight: 700; color: #1f2937; }
.group-icon {
  padding: 1px 6px; border-radius: 4px; font-size: 10px; font-weight: 600;
  background: rgba(239,68,68,0.1); color: #ef4444;
}
.group-desc { flex: 1; font-size: 11px; color: #9ca3af; }
.group-count {
  font-size: 10px; padding: 1px 7px; border-radius: 10px;
  background: #e5e7eb; color: #6b7280; font-weight: 500;
}
.toggle-arrow {
  font-size: 11px; color: #3b82f6; font-weight: 600; white-space: nowrap;
}

/* 组内容区 */
.attr-group-body { padding: 12px 14px; display: flex; flex-direction: column; gap: 10px; }

/* 现代化属性行 */
.attr-row-modern {
  display: grid; grid-template-columns: 180px 1fr; gap: 12px;
  align-items: center; padding: 8px 0;
  border-bottom: 1px dashed #f0f0f0;
}
.attr-row-modern:last-child { border-bottom: none; }

/* 左侧标签列 */
.attr-label-col { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 8px; }
.attr-cn-name { font-size: 13px; font-weight: 600; color: #1f2937; }
.attr-ru-name {
  font-size: 10px; color: #d1d5db; font-style: italic;
  max-width: 120px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.req-dot {
  font-size: 9px; padding: 1px 5px; border-radius: 3px;
  background: rgba(239,68,68,0.1); color: #ef4444; font-weight: 700;
}
.type-tag {
  font-size: 9px; padding: 1px 5px; border-radius: 3px;
  background: #f3f4f6; color: #9ca3af; font-weight: 500;
}

/* 右侧输入列 */
.attr-input-col { display: flex; align-items: center; }
.mod-input {
  width: 100%; padding: 8px 12px; border: 1.5px solid #e5e7eb;
  border-radius: 8px; font-size: 13px; color: #1f2937;
  background: #fafbfc; transition: all 0.15s;
  outline: none;
}
.mod-input:focus { border-color: #3b82f6; background: #fff; box-shadow: 0 0 0 3px rgba(59,130,246,0.08); }
.mod-input::placeholder { color: #c4cdd5; }
.mod-select {
  width: 100%; padding: 8px 12px; border: 1.5px solid #e5e7eb;
  border-radius: 8px; font-size: 13px; color: #1f2937;
  background: #fafbfc; cursor: pointer; outline: none;
  appearance: none; background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='10' height='6'%3E%3Cpath d='M0 0l5 6 5-6z' fill='%239ca3af'/%3E%3C/svg%3E");
  background-repeat: no-repeat; background-position: right 12px center;
  padding-right: 30px;
}
.mod-select:focus { border-color: #3b82f6; box-shadow: 0 0 0 3px rgba(59,130,246,0.08); }

/* Boolean 开关 */
.bool-switch { display: flex; align-items: center; gap: 6px; cursor: pointer; font-size: 13px; color: #374151; }
.bool-switch input[type="checkbox"] { width: 16px; height: 16px; accent-color: #3b82f6; }

/* 属性空状态提示 */
.attr-empty-hint {
  display: flex; align-items: center;
  padding: 16px; margin-top: 8px;
  background: #fefce8; border: 1px solid #fde68a; border-radius: 8px;
  font-size: 13px; color: #92400e;
}
.hint-loading { color: #2563eb; font-weight: 500; }
.hint-error { color: #dc2626; }

/* 底部操作栏 */
.attr-actions-bar {
  display: flex; align-items: center; gap: 10px;
  margin-top: 12px; padding: 10px 14px;
  background: linear-gradient(135deg, #eff6ff 0%, #f0fdf4 100%);
  border: 1px solid #dbeafe; border-radius: 8px;
}
.fill-hint { font-size: 12px; color: #6b7280; margin-left: auto; }

/* 多选属性 checkbox 芯片 */
.multi-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.chip {
  display: inline-flex; align-items: center; justify-content: center;
  padding: 5px 12px; border-radius: 20px;
  font-size: 12px; line-height: 1.4;
  cursor: pointer; user-select: none;
  transition: all 0.15s; border: 1.5px solid #e5e7eb;
  background: #f9fafb; color: #6b7280;
  /* button 元素样式重置 */
  appearance: none; -webkit-appearance: none;
  margin: 0; outline: none; font-family: inherit;
  box-sizing: border-box; white-space: nowrap;
}
.chip:hover { border-color: #93c5fd; background: #eff6ff; }
.chip.active {
  background: #3b82f6; color: #fff; border-color: #3b82f6;
  font-weight: 600;
}

/* 利润卡片 */
.profit-card {
  margin-top: 16px;
  background: #ffffff;
  border: 1px solid #e5e7eb;
  border-radius: 10px;
  padding: 14px;
}
.profit-card-title {
  font-size: 12px; color: #0284c7;
  margin-bottom: 10px; font-weight: 600;
  text-transform: uppercase; letter-spacing: 0.5px;
}
.profit-grid { display: grid; grid-template-columns: repeat(6, 1fr); gap: 6px; }
.profit-stat {
  background: #ffffff; border: 1px solid #e5e7eb;
  border-radius: 6px; padding: 8px; text-align: center;
}
.profit-stat span { display: block; font-size: 10px; color: #374151; margin-bottom: 3px; }
.profit-stat b { display: block; font-size: 13px; color: #1f2937; font-weight: 700; }
.profit-stat.highlight { background: rgba(76,175,80,0.1); border-color: rgba(76,175,80,0.3); }
.profit-stat.highlight b { color: #4caf50; font-size: 14px; }
.warning-text {
  margin-top: 10px; padding: 8px 12px;
  background: rgba(255,193,7,0.1);
  border: 1px solid rgba(255,193,7,0.3);
  border-radius: 6px; color: #ffc107; font-size: 12px;
}

/* AI 补图工具栏（media tab 内，浅色主题） */
.ai-gen-bar {
  margin: 12px 0; padding: 14px 16px;
  background: #f8fafc; border: 1px solid #e5e7eb; border-radius: 10px;
  display: flex; flex-direction: column; gap: 10px;
}
.ai-gen-info { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.ai-gen-label {
  padding: 3px 10px; border-radius: 4px; font-size: 12px; font-weight: 600;
  background: rgba(59,130,246,0.1); color: #3b82f6; border: 1px solid rgba(59,130,246,0.2);
}
.ai-gen-count { font-size: 12px; color: #6b7280; }
.ai-gen-styles { display: flex; flex-wrap: wrap; gap: 6px; }
.gen-style {
  padding: 5px 12px; border-radius: 14px; font-size: 12px; cursor: pointer;
  border: 1px solid #e5e7eb; background: #ffffff; color: #6b7280; transition: all 0.15s;
}
.gen-style:hover { border-color: #93c5fd; color: #3b82f6; }
.gen-style.active { border-color: #3b82f6; color: #3b82f6; background: rgba(59,130,246,0.08); font-weight: 600; }
.btn-ai-gen {
  align-self: flex-start; padding: 9px 22px; border-radius: 8px; font-size: 14px; font-weight: 600;
  background: #3b82f6; color: #fff; border: none; cursor: pointer; transition: background 0.2s;
  display: inline-flex; align-items: center; gap: 6px;
}
.btn-ai-gen:hover:not(:disabled) { background: #2563eb; }
.btn-ai-gen:disabled { opacity: 0.5; cursor: not-allowed; }
.spin { display: inline-block; animation: spin 1s linear infinite; }
@keyframes spin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }

/* 图片卡片 */
.image-list { display: grid; grid-template-columns: repeat(auto-fill, minmax(110px, 1fr)); gap: 10px; }
.image-card {
  position: relative; border-radius: 8px; overflow: hidden;
  border: 2px solid transparent; background: #ffffff;
}
.image-card.primary { border-color: #4fc3f7; box-shadow: 0 0 0 2px rgba(59, 130, 246, 0.15); }
.image-card .thumb { width: 100%; height: 110px; object-fit: cover; display: block; }
.image-actions {
  position: absolute; bottom: 0; left: 0; right: 0;
  display: flex; gap: 2px; padding: 4px;
  background: linear-gradient(transparent, rgba(0,0,0,0.85));
}
.primary-badge {
  background: #4fc3f7; color: #9ca3af;
  padding: 2px 6px; border-radius: 3px; font-size: 9px; font-weight: 700;
}
.img-btn {
  background: rgba(0, 0, 0, 0.05); border: none; color: #1f2937;
  padding: 3px 6px; border-radius: 3px; font-size: 10px; cursor: pointer;
}
.img-btn:hover { background: rgba(0, 0, 0, 0.05); }
.img-btn:disabled { opacity: 0.3; cursor:not-allowed; }
.img-btn.danger { background: rgba(239,83,80,0.2); }
.img-btn.danger:hover { background: rgba(239,83,80,0.4); }
.image-empty {
  grid-column: 1 / -1; padding: 30px; text-align: center;
  background: #ffffff; border: 1px dashed #2d4a6b;
  border-radius: 8px; color: #374151; font-size: 13px;
}

/* SKU 分组切换 + 来源筛选（#41） */
.img-group-tabs { display: flex; flex-wrap: wrap; gap: 6px; margin: 10px 0 8px; }
.img-group-tab {
  padding: 5px 12px; border: 1px solid #e5e7eb; border-radius: 16px;
  background: transparent; color: #374151; font-size: 12px; cursor: pointer;
  transition: all 0.15s;
}
.img-group-tab:hover { border-color: #4fc3f7; color: #374151; }
.img-group-tab.active {
  background: rgba(59, 130, 246, 0.15); border-color: #4fc3f7; color: #0284c7; font-weight: 600;
}
.img-source-filter { display: flex; gap: 6px; margin-bottom: 12px; }
.src-chip {
  padding: 4px 12px; border: 1px solid #e5e7eb; border-radius: 6px;
  background: transparent; color: #374151; font-size: 12px; cursor: pointer;
}
.src-chip:hover { border-color: #4fc3f7; color: #374151; }
.src-chip.active { background: rgba(29,158,117,0.15); border-color: #1d9e75; color: #1d9e75; }
.ai-badge {
  position: absolute; top: 4px; left: 4px;
  background: #1d9e75; color: #fff; font-size: 9px; font-weight: 700;
  padding: 1px 5px; border-radius: 3px; z-index: 2;
}
.sku-tag {
  position: absolute; top: 4px; right: 4px; max-width: 70%;
  background: rgba(59, 130, 246, 0.85); color: #9ca3af; font-size: 9px; font-weight: 600;
  padding: 1px 5px; border-radius: 3px; z-index: 2;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}

/* ============================================================
   9 法则速查（gallery Tab 重做）
   ============================================================ */
.rules-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 10px;
  margin-bottom: 18px;
}
.rule-card {
  display: flex; gap: 12px;
  padding: 12px 14px;
  background: #ffffff;
  border: 1px solid #e5e7eb;
  border-left-width: 3px;
  border-radius: 8px;
  transition: all 0.15s;
}
.rule-card:hover { transform: translateX(2px); background: #ffffff; }
.rule-num {
  flex-shrink: 0;
  width: 28px; height: 28px;
  border-radius: 50%;
  background: rgba(59, 130, 246, 0.15);
  color: #0284c7;
  display: flex; align-items: center; justify-content: center;
  font-size: 13px; font-weight: 700;
}
.rule-card.law-base .rule-num,
.rule-card.law-attr .rule-num,
.rule-card.law-motive .rule-num,
.rule-card.law-spec .rule-num,
.rule-card.law-formula .rule-num { background: rgba(76,175,80,0.15); color: #4caf50; }
.rule-card.law-bad { border-left-color: #ef5350; }
.rule-card.law-bad .rule-num { background: rgba(239,83,80,0.15); color: #ef5350; }
.rule-card.law-multi .rule-num { background: rgba(255,193,7,0.15); color: #ffc107; }
.rule-body { flex: 1; min-width: 0; }
.rule-title { font-size: 13px; color: #1f2937; font-weight: 600; margin-bottom: 2px; }
.rule-desc { font-size: 12px; color: #374151; line-height: 1.5; margin-bottom: 4px; }
.rule-example {
  font-size: 11px; color: #374151;
  padding: 4px 8px;
  background: #ffffff;
  border-radius: 4px;
  font-family: monospace;
  line-height: 1.4;
}

/* 教程图库缩略图 */
.tutorial-thumbs {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 10px;
}
.thumb-card {
  background: #ffffff;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  overflow: hidden;
  cursor: zoom-in;
  transition: all 0.2s;
}
.thumb-card:hover {
  border-color: #4fc3f7;
  transform: translateY(-2px);
}
.thumb-card img {
  width: 100%;
  aspect-ratio: 4/3;
  object-fit: cover;
  display: block;
  background: #fff;
}
.thumb-title {
  padding: 8px 10px;
  font-size: 12px;
  color: #374151;
  font-weight: 500;
}

/* 全屏图库预览 */
.gallery-preview-mask {
  position: fixed; inset: 0; background: rgba(0,0,0,0.92);
  display: flex; align-items: center; justify-content: center;
  z-index: 200; animation: fadeIn 0.15s;
}
.gallery-preview-wrap {
  max-width: 90vw; max-height: 90vh;
  display: flex; flex-direction: column; align-items: center;
}
.gallery-preview-img {
  max-width: 90vw; max-height: 80vh;
  object-fit: contain;
  background: #fff; border-radius: 8px;
}
.gallery-preview-meta {
  margin-top: 14px; padding: 10px 20px;
  background: #ffffff; border: 1px solid #e5e7eb;
  border-radius: 8px; text-align: center;
}
.gallery-preview-title { font-size: 14px; color: #0284c7; font-weight: 600; }
.gallery-preview-desc { font-size: 12px; color: #374151; margin-top: 4px; }
.gallery-preview-close {
  position: absolute; top: 16px; right: 16px;
  background: #ffffff; border: 1px solid #e5e7eb;
  color: #1f2937; padding: 6px 14px; border-radius: 6px;
  cursor: pointer; font-size: 13px;
}
.gallery-preview-close:hover { border-color: #4fc3f7; color: #0284c7; }

/* ============================================================
   合规检查
   ============================================================ */
.compliance-list { display: flex; flex-direction: column; gap: 8px; }
.compliance-item {
  display: flex; justify-content: space-between; align-items: center;
  padding: 12px 16px; border-radius: 8px;
  background: #ffffff;
  border-left: 3px solid #e5e7eb;
}
.compliance-item.ok { border-left-color: #4caf50; background: rgba(76,175,80,0.06); }
.compliance-item.bad { border-left-color: #ef5350; background: rgba(239,83,80,0.06); }
.compliance-item.warn { border-left-color: #ffc107; background: rgba(255,193,7,0.06); }
.compliance-label { font-size: 13px; color: #374151; font-weight: 500; }
.compliance-val { font-size: 12px; color: #374151; font-weight: 600; }

/* ============================================================
   右侧预览（Ozon 后台样式）
   ============================================================ */
.review-preview {
  background: #f4f6f8;
  border-left: 1px solid #e5e7eb;
  overflow-y: auto;
}
.preview-sticky { padding: 18px 20px; }
.preview-header {
  margin-bottom: 14px; padding-bottom: 12px;
  border-bottom: 1px solid #e5e7eb;
}
.preview-title { font-size: 13px; color: #0284c7; font-weight: 600; }
.preview-meta { font-size: 11px; color: #374151; margin-top: 4px; }

.preview-card {
  background: #fff; color: #9ca3af;
  border-radius: 12px;
  padding: 16px;
  box-shadow: 0 4px 16px rgba(0,0,0,0.3);
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
}
.preview-images {
  background: #ffffff; border-radius: 8px;
  padding: 8px; margin-bottom: 12px;
}
.preview-main-img {
  width: 100%; height: 260px;
  object-fit: contain;
  background: #fff; border-radius: 6px;
}
.preview-thumbs { display: flex; gap: 4px; margin-top: 6px; }
.preview-thumb {
  width: 44px; height: 44px; object-fit: cover;
  border-radius: 4px; border: 1px solid #e5e7eb; cursor: pointer;
}
.preview-no-img {
  width: 100%; height: 260px; background: #ffffff;
  display: flex; align-items: center; justify-content: center;
  color: #374151; font-size: 14px;
  border-radius: 6px; border: 1px dashed #e5e7eb;
}
.preview-info { padding: 4px 4px 0; }
.preview-title-text {
  font-size: 16px; font-weight: 600; color: #9ca3af;
  margin-bottom: 6px; line-height: 1.4;
}
.preview-rating { font-size: 12px; color: #374151; margin-bottom: 12px; }
.preview-rating .stars { color: #ff9800; margin-right: 6px; font-size: 12px; }
.preview-price-row {
  display: flex; gap: 12px; align-items: baseline;
  margin-bottom: 12px; flex-wrap: wrap;
}
.preview-old-price s { color: #374151; font-size: 13px; }
.preview-old-price .discount-badge {
  background: #ffffff; color: #d32f2f;
  padding: 1px 6px; border-radius: 3px;
  font-size: 11px; font-weight: 600; margin-left: 4px;
}
.preview-price {
  font-size: 22px; font-weight: 700; color: #9ca3af;
}
.preview-price .vat-badge {
  background: #ffffff; color: #1976d2;
  padding: 1px 6px; border-radius: 3px;
  font-size: 10px; margin-left: 6px; font-weight: 600;
}
.preview-meta-row {
  display: flex; gap: 14px; flex-wrap: wrap;
  padding: 10px 0;
  border-top: 1px solid #e5e7eb;
  border-bottom: 1px solid #e5e7eb;
  margin-bottom: 12px;
}
.preview-meta-item { font-size: 11px; }
.preview-meta-item .meta-label { color: #374151; margin-right: 4px; }
.preview-meta-item .meta-val { color: #9ca3af; font-weight: 600; }
.preview-barcode {
  margin: 8px 0; text-align: center; padding: 8px;
  background: #ffffff; border-radius: 4px;
}
.barcode-stripes { font-size: 18px; color: #9ca3af; letter-spacing: 1px; }
.barcode-num { font-size: 11px; color: #9ca3af; font-family: monospace; }
.preview-cta { margin: 12px 0; }
.preview-cart-btn {
  width: 100%; padding: 12px;
  background: #005bff; color: #fff; border: none;
  border-radius: 8px; font-size: 14px; font-weight: 600;
  cursor:not-allowed; opacity: 0.9;
}
.preview-desc { margin: 12px 0; font-size: 13px; }
.preview-desc summary {
  cursor: pointer; font-weight: 600; color: #9ca3af;
  padding: 6px 0; list-style: none;
}
.preview-desc summary::-webkit-details-marker { display: none; }
.preview-desc summary::before { content: "展开 "; color: #374151; }
.preview-desc[open] summary::before { content: "收起 "; }
.desc-content { padding: 8px 0; color: #6b7280; line-height: 1.6; white-space: pre-wrap; }
.preview-keywords { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
.preview-keywords .kw-label { font-size: 12px; color: #374151; margin-right: 4px; }
.kw-chip {
  background: #ffffff; color: #1976d2;
  padding: 2px 8px; border-radius: 12px;
  font-size: 11px; font-weight: 500;
}

/* 紧凑 JSON */
.payload-block {
  margin-top: 16px;
  background: #f4f6f8;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  overflow: hidden;
}
.payload-block summary {
  padding: 8px 12px;
  background: rgba(59, 130, 246, 0.06);
  font-size: 12px;
  color: #0284c7;
  font-weight: 600;
  cursor: pointer;
  list-style: none;
}
.payload-block summary::-webkit-details-marker { display: none; }
.payload-block summary::before { content: "展开 "; }
.payload-block[open] summary::before { content: "收起 "; }
.payload-json {
  margin: 0; padding: 12px;
  font-family: 'Consolas', 'Monaco', monospace; font-size: 11px;
  color: #374151; max-height: 240px; overflow: auto;
  line-height: 1.5;
}

/* ============================================================
   底部操作栏
   ============================================================ */
.review-footer {
  display: flex; justify-content: space-between; align-items: center;
  padding: 14px 24px;
  border-top: 1px solid #e5e7eb;
  background: #ffffff;
  flex-shrink: 0; gap: 10px;
}
.footer-status { font-size: 13px; }
.status-ok { color: #4caf50; font-weight: 600; }
.status-bad { color: #ef5350; font-weight: 600; }
.footer-actions { display: flex; gap: 10px; }
.btn-secondary {
  padding: 10px 20px; background: transparent;
  border: 1px solid #2d4a6b;
  color: #374151; border-radius: 8px;
  cursor: pointer; font-size: 13px;
}
.btn-secondary:hover { border-color: #4fc3f7; color: #0284c7; }

@keyframes fadeIn { from { opacity: 0; } to { opacity: 1; } }

/* ============================================================
   上架草稿提示条
   ============================================================ */
.draft-banner {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  padding: 10px 16px;
  background: #eff6ff;
  border-bottom: 1px solid #bfdbfe;
  font-size: 13px; color: #1f2937;
}
.draft-banner-text { flex: 1; line-height: 1.4; }
.draft-discard {
  flex-shrink: 0; padding: 5px 12px;
  background: #ffffff; border: 1px solid #e5e7eb;
  color: #6b7280; border-radius: 6px; cursor: pointer; font-size: 12px;
}
.draft-discard:hover { border-color: #ef4444; color: #ef4444; }

/* ============================================================
   增强类目选择器
   ============================================================ */
.category-picker {
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  overflow: hidden;
  background: #ffffff;
}
.cat-search-bar {
  display: flex;
  gap: 8px;
  padding: 10px;
  background: #f9fafb;
  border-bottom: 1px solid #e5e7eb;
  align-items: center;
}
.cat-search-input { flex: 1; }
.cat-search-btn { white-space: nowrap; flex-shrink: 0; }
.cat-toggle-btn {
  flex-shrink: 0;
  border: 1px solid #d1d5db;
  background: #fff;
  color: #6b7280;
  font-size: 12px;
  padding: 4px 10px;
  border-radius: 6px;
  cursor: pointer;
}
.cat-toggle-btn:hover { background: #f3f4f6; color: #374151; }

/* 搜索结果列表 */
.cat-results { max-height: 260px; overflow-y: auto; }
.cat-results-header {
  padding: 6px 14px;
  font-size: 11px;
  color: #6b7280;
  background: #f9fafb;
  border-bottom: 1px solid #f0f0f0;
}
.cat-result-item {
  padding: 10px 14px;
  cursor: pointer;
  border-bottom: 1px solid #f5f5f5;
  transition: background 0.15s;
}
.cat-result-item:hover { background: #eff6ff; }
.cat-result-item.selected {
  background: #dbeafe;
  border-left: 3px solid #3b82f6;
}
.cat-result-item.best { background: #fefce8; }
.cat-result-item.best.selected { background: #dbeafe; }
.cat-result-item.best .best-tag {
  display: inline-block;
  font-size: 10px;
  background: #f59e0b;
  color: #fff;
  padding: 1px 6px;
  border-radius: 8px;
  margin-left: 6px;
  vertical-align: middle;
}
.cat-result-path-cn {
  font-size: 13px;
  font-weight: 500;
  color: #1f2937;
  line-height: 1.3;
}
.cat-result-path-ru {
  font-size: 11px;
  color: #9ca3af;
  margin-top: 2px;
  line-height: 1.2;
}
.cat-result-ids {
  font-size: 11px;
  color: #6b7280;
  margin-top: 4px;
  font-family: monospace;
}

/* 无结果 */
.cat-no-results {
  padding: 16px 14px;
  text-align: center;
  color: #9ca3af;
  font-size: 13px;
}

/* 兜底下拉 */
.cat-fallback-list {
  padding: 10px 14px;
  border-top: 1px dashed #e5e7eb;
  background: #fafafa;
}

/* 数据来源标签颜色 */
.hint-inline.api { color: #10b981; font-weight: 600; }
.hint-inline.cache { color: #3b82f6; }
.hint-inline.fallback { color: #f59e0b; }

/* ============================================================
   滚动条
   ============================================================ */
.review-main::-webkit-scrollbar,
.review-sidebar::-webkit-scrollbar,
.review-preview::-webkit-scrollbar,
.variants-list::-webkit-scrollbar,
.attrs-list::-webkit-scrollbar { width: 6px; }
.review-main::-webkit-scrollbar-thumb,
.review-sidebar::-webkit-scrollbar-thumb,
.review-preview::-webkit-scrollbar-thumb,
.variants-list::-webkit-scrollbar-thumb,
.attrs-list::-webkit-scrollbar-thumb {
  background: rgba(0, 0, 0, 0.05); border-radius: 3px;
}
.review-main::-webkit-scrollbar-thumb:hover,
.review-sidebar::-webkit-scrollbar-thumb:hover,
.review-preview::-webkit-scrollbar-thumb:hover,
.variants-list::-webkit-scrollbar-thumb:hover,
.attrs-list::-webkit-scrollbar-thumb:hover { background: rgba(0, 0, 0, 0.05); }
</style>