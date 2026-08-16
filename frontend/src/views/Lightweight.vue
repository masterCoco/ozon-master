<template>
  <div class="lightweight-page">
    <!-- 顶部概览 -->
    <div class="hero-section">
      <div class="hero-info">
        <h3>智能轻小件选品 <span class="version-badge">v4</span></h3>
        <p>Ozon真实市场数据驱动 · 六维智能评分 · 1688精准匹配货源</p>
      </div>
      <div class="hero-stats" v-if="results.length">
        <div class="hero-stat"><b>{{ results.length }}</b><span>推荐</span></div>
        <div class="hero-stat"><b>{{ aPlusCount }}</b><span>A+强烈推荐</span></div>
        <div class="hero-stat"><b>{{ importedCount }}</b><span>已入库</span></div>
      </div>
    </div>

    <!-- 模式切换 -->
    <div class="mode-switcher">
      <button :class="['mode-btn', { active: scanMode === 'market' }]" @click="switchMode('market')">
        大盘选品 <span class="mode-tag-new">真·大盘</span>
      </button>
      <button :class="['mode-btn', { active: scanMode === 'store' }]" @click="switchMode('store')">
        店铺数据驱动 <span class="mode-tag">最安全</span>
      </button>
      <button :class="['mode-btn', { active: scanMode === '1688' }]" @click="switchMode('1688')">
        1688驱动选品 <span class="mode-tag-old">旧版</span>
      </button>
      <div class="mode-desc" v-if="scanMode === 'market'">
        AI驱动的品类市场分析 · 15个轻小件品类综合评分 · 需求/竞争/利润/趋势四维评估 · 直接给1688找货关键词
      </div>
      <div class="mode-desc" v-else-if="scanMode === 'store'">
        零爬取 · 零封号风险 · 100%官方API数据：基于你的店铺28天真实销量/搜索词/转化率，自动推荐轻小件扩品方向
      </div>
      <div class="mode-desc" v-else>
        从1688关键词出发 → 采集商品 → 模拟Ozon数据评分（旧版模式）
      </div>
    </div>

    <!-- 店铺数据驱动模式 -->
    <div v-if="scanMode === 'store'" class="store-analytics-section">
      <!-- API 连接测试 -->
      <div class="store-connection-bar">
        <button @click="testStoreApi" :disabled="testingStoreApi" class="btn-test-ozon">
          {{ testingStoreApi ? '测试中...' : '测试店铺API连接' }}
        </button>
        <span v-if="storeApiStatus" :class="['ozon-conn-status', storeApiStatus.success ? 'ok' : 'fail']">
          {{ storeApiStatus.message }}
        </span>
        <button v-if="storeApiStatus && storeApiStatus.success" @click="loadStoreData" :disabled="loadingStore" class="btn-load-store">
          {{ loadingStore ? '加载中...' : '加载店铺数据' }}
        </button>
      </div>

      <!-- 店铺概览 KPI -->
      <div v-if="storeOverview" class="store-kpi-row">
        <div class="kpi-card">
          <div class="kpi-value">{{ storeOverview.total_products }}</div>
          <div class="kpi-label">总商品数</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-value highlight">{{ storeOverview.active_products }}</div>
          <div class="kpi-label">有销商品</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-value highlight-green">{{ storeOverview.orders_28d }}</div>
          <div class="kpi-label">28天订单</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-value">{{ storeOverview.revenue_28d_rub.toLocaleString() }} ₽</div>
          <div class="kpi-label">28天收入</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-value">{{ storeOverview.avg_conversion_rate }}%</div>
          <div class="kpi-label">平均转化率</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-value">{{ storeOverview.avg_daily_orders }}</div>
          <div class="kpi-label">日均订单</div>
        </div>
      </div>

      <!-- 热销排行 + 搜索词 -->
      <div class="store-two-col">
        <!-- 28天热销排行 -->
        <div class="store-panel">
          <div class="panel-header">
            <h4>28天热销排行</h4>
            <span class="panel-badge">Seller API</span>
          </div>
          <div v-if="loadingStore" class="panel-loading">加载中...</div>
          <table v-else-if="storeHotRanking.length" class="store-table">
            <thead>
              <tr>
                <th>#</th>
                <th>商品名称</th>
                <th>28天销量</th>
                <th>日均</th>
                <th>转化率</th>
                <th>售价</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(item, i) in storeHotRanking" :key="i" :class="{ 'lw-item': item.is_lightweight }">
                <td>{{ i + 1 }}</td>
                <td class="name-cell" :title="item.name">{{ item.name || '(无名称)' }}</td>
                <td class="num-cell">{{ item.orders }}</td>
                <td class="num-cell">{{ item.daily_avg }}</td>
                <td class="num-cell" :class="{ 'good-conv': item.conversion_rate > 10 }">{{ item.conversion_rate }}%</td>
                <td class="num-cell">{{ item.price_rub }} ₽</td>
              </tr>
            </tbody>
          </table>
          <div v-else class="panel-empty">点击"加载店铺数据"查看</div>
        </div>

        <!-- 搜索词分析 -->
        <div class="store-panel">
          <div class="panel-header">
            <h4>高流量搜索词（去1688找货）</h4>
            <span class="panel-badge">Product Queries</span>
          </div>
          <div v-if="loadingStore" class="panel-loading">加载中...</div>
          <table v-else-if="storeSearchQueries.length" class="store-table">
            <thead>
              <tr>
                <th>#</th>
                <th>搜索词（俄语）</th>
                <th>订单数</th>
                <th>搜索量</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(q, i) in storeSearchQueries" :key="i">
                <td>{{ i + 1 }}</td>
                <td class="ru-query">{{ q.search_query }}</td>
                <td class="num-cell">{{ q.orders }}</td>
                <td class="num-cell">{{ q.views }}</td>
              </tr>
            </tbody>
          </table>
          <div v-else class="panel-empty">点击"加载店铺数据"查看</div>
        </div>
      </div>

      <!-- 扩品建议 -->
      <div class="store-panel full-width" v-if="storeOpportunities.length">
        <div class="panel-header">
          <h4>轻小件扩品建议</h4>
          <span class="panel-tip">基于你的真实销售数据 + 搜索词分析，推荐去1688找这些货</span>
        </div>
        <div class="opp-grid">
          <div v-for="(opp, i) in storeOpportunities.slice(0, 12)" :key="i" class="opp-card" :class="'opp-' + opp.source">
            <div class="opp-header">
              <span class="opp-source">{{ opp.source }}</span>
              <span class="opp-orders">{{ opp.orders_28d || '?' }}单/28天</span>
            </div>
            <div class="opp-name">{{ opp.name || opp.search_query || '' }}</div>
            <div class="opp-reason">{{ opp.reason }}</div>
            <div class="opp-suggestion" v-if="opp.suggestion">{{ opp.suggestion }}</div>
            <div v-if="opp.conversion_rate" class="opp-conv">转化率 {{ opp.conversion_rate }}%</div>
          </div>
        </div>
      </div>
    </div>

    <!-- 品类市场分析模式 -->
    <div v-if="scanMode === 'market'" class="market-analytics-section">
      <!-- 操作按钮 -->
      <div class="store-connection-bar">
        <button @click="analyzeCategories" :disabled="analyzingMarket" class="btn-analyze">
          {{ analyzingMarket ? '分析中…' : '分析15个品类机会' }}
        </button>
        <button @click="analyzeCategoriesAI" :disabled="analyzingMarket" class="btn-analyze-ai">
          {{ analyzingMarket ? '分析中…' : 'AI增强分析' }}
        </button>
        <span v-if="marketMode" class="analyze-mode-badge" :class="'mode-' + marketMode">
          {{ marketMode === 'ai' ? 'AI增强' : '本地规则引擎' }}
        </span>
      </div>

      <!-- AI分析结果横幅 -->
      <div v-if="aiAnalysis" class="ai-analysis-banner">
        <div class="ai-banner-header">DeepSeek AI 市场分析</div>
        <div class="ai-banner-body" v-if="aiAnalysis.market_commentary">
          <p>{{ aiAnalysis.market_commentary }}</p>
        </div>
        <div v-if="aiAnalysis.seasonal_strategy" class="ai-seasonal">
          <strong>季节策略：</strong>{{ aiAnalysis.seasonal_strategy }}
        </div>
        <div v-if="aiAnalysis.sourcing_tips && aiAnalysis.sourcing_tips.length" class="ai-tips">
          <strong>1688找货建议：</strong>
          <ul>
            <li v-for="(tip, ti) in aiAnalysis.sourcing_tips" :key="ti">{{ tip }}</li>
          </ul>
        </div>
      </div>

      <!-- AI Top5推荐 -->
      <div v-if="aiAnalysis && aiAnalysis.top5 && aiAnalysis.top5.length" class="ai-top5">
        <h4>AI最强推荐 Top 5</h4>
        <div class="ai-top5-grid">
          <div v-for="(rec, ri) in aiAnalysis.top5" :key="ri" class="ai-top5-card">
            <span class="ai-rank">#{{ rec.rank }}</span>
            <span class="ai-cat">{{ rec.category }}</span>
            <span class="ai-reason">{{ rec.reason }}</span>
          </div>
        </div>
      </div>

      <!-- AI 避坑建议 -->
      <div v-if="aiAnalysis && aiAnalysis.avoid && aiAnalysis.avoid.length" class="ai-avoid">
        <h4>AI建议避坑</h4>
        <div v-for="(av, avi) in aiAnalysis.avoid" :key="avi" class="ai-avoid-item">
          <span class="ai-avoid-cat">{{ av.category }}</span>：{{ av.reason }}
        </div>
      </div>

      <!-- 品类机会列表 -->
      <div v-if="marketOpportunities.length" class="market-opportunities">
        <h4>15个轻小件品类机会分析</h4>
        <div class="opp-grid market-grid">
          <div v-for="(opp, i) in marketOpportunities" :key="i" class="market-opp-card" :class="'grade-' + (opp.grade === 'A+' ? 'A-plus' : opp.grade)">
            <div class="mo-rank" :class="'rank-' + opp.grade">{{ i + 1 }}</div>
            <div class="mo-main">
              <div class="mo-header">
                <div class="mo-name-row">
                  <span class="mo-name">{{ opp.category_name }}</span>
                  <span class="mo-name-ru">{{ opp.category_name_ru }}</span>
                </div>
                <span class="mo-grade" :class="'g-' + (opp.grade === 'A+' ? 'A-plus' : opp.grade)">{{ opp.grade }}</span>
              </div>
              <div class="mo-stats-row">
                <div class="mo-stat">
                  <span class="mo-stat-val">{{ opp.opportunity_score }}分</span>
                  <span class="mo-stat-label">机会评分</span>
                </div>
                <div class="mo-stat">
                  <span class="mo-stat-val">{{ opp.demand_cn }}</span>
                  <span class="mo-stat-label">需求</span>
                </div>
                <div class="mo-stat">
                  <span class="mo-stat-val">¥{{ opp.avg_price_cny }}</span>
                  <span class="mo-stat-label">均价(约)</span>
                </div>
                <div class="mo-stat">
                  <span class="mo-stat-val" :class="'comp-' + opp.competition">{{ opp.competition_cn }}</span>
                  <span class="mo-stat-label">竞争度</span>
                </div>
                <div class="mo-stat">
                  <span class="mo-stat-val">{{ opp.margin_potential }}%</span>
                  <span class="mo-stat-label">利润空间</span>
                </div>
              </div>
              <!-- 核心洞察 -->
              <div class="mo-insight" v-if="opp.key_insight">
                {{ opp.key_insight }}
              </div>
              <!-- 评分理由 -->
              <div class="mo-reasons">
                <span v-for="(r, ri) in opp.reasons" :key="ri" class="mo-reason-tag">{{ r }}</span>
              </div>
              <!-- 警告 -->
              <div class="mo-warnings" v-if="opp.warnings && opp.warnings.length">
                <span v-for="(w, wi) in opp.warnings" :key="wi" class="mo-warning-tag">{{ w }}</span>
              </div>
              <!-- 1688关键词 -->
              <div class="mo-1688" v-if="opp.keywords_1688 && opp.keywords_1688.length">
                <span class="mo-1688-label">1688搜：</span>
                <span v-for="(kw, ki) in opp.keywords_1688" :key="ki" class="mo-1688-tag" @click="goSourcing(kw)">{{ kw }}</span>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- 空状态 -->
      <div v-if="!analyzingMarket && !marketOpportunities.length" class="empty-state">
        <h3>AI品类市场分析</h3>
        <p>15个轻小件品类 × 四维评分（需求/竞争/利润/趋势），告诉你该做什么品类、去1688找什么货</p>
        <div class="empty-features">
          <div class="feature-item">本地规则引擎 — 内置市场情报，点击即分析</div>
          <div class="feature-item">AI增强 — DeepSeek实时分析，给出Top5推荐+避坑建议</div>
          <div class="feature-item">四维评分 — 需求强度/竞争程度/利润空间/增长趋势</div>
          <div class="feature-item">1688直达 — 每个品类预置了最优搜索关键词</div>
          <div class="feature-item">零依赖 — 不需要Ozon API，不需要登录任何平台</div>
        </div>
        <div class="empty-cta">
          <button @click="analyzeCategories" class="btn-empty-cta">开始分析品类机会</button>
        </div>
      </div>
    </div>

    <!-- 操作区（非store非market模式） -->
    <div class="action-bar" v-if="scanMode !== 'store'">
      <div class="action-left">
        <label>每组扫描</label>
        <select v-model.number="itemsPerCat" class="select-sm">
          <option :value="2">2 个</option>
          <option :value="3">3 个</option>
          <option :value="4">4 个</option>
        </select>
        <label>最低评分</label>
        <select v-model.number="minScore" class="select-sm">
          <option :value="40">40 分</option>
          <option :value="50">50 分</option>
          <option :value="60">60 分</option>
          <option :value="70">70 分</option>
        </select>
        <label>目标利润</label>
        <select v-model.number="targetMargin" class="select-sm">
          <option :value="0.20">20%</option>
          <option :value="0.25">25%</option>
          <option :value="0.30">30%</option>
          <option :value="0.35">35%</option>
          <option :value="0.40">40%</option>
        </select>
        <label class="toggle-label">
          <input type="checkbox" v-model="useReal" class="toggle-input" />
          <span>真实采集</span>
        </label>
        <!-- Cookie状态指示 -->
        <span class="cookie-status" :class="{ active: cookieSet }">
          {{ cookieSet ? 'Cookie已配置' : '未配Cookie' }}
        </span>
      </div>
      <div class="action-right">
        <button @click="scanAllAsync" :disabled="scanning" class="btn-scan">
          {{ scanning ? '扫描中...' : '一键智能选品' }}
        </button>
      </div>
    </div>

    <!-- 扫描进度 -->
    <div v-if="scanning" class="scan-progress">
      <div class="progress-card">
        <div class="progress-header">
          <div class="scan-spinner"></div>
          <div class="progress-info">
            <h4>智能扫描</h4>
            <p>{{ progressText }}</p>
          </div>
          <div class="progress-pct">{{ scanProgress }}%</div>
        </div>
        <div class="progress-bar-wrap">
          <div class="progress-bar" :style="{ width: scanProgress + '%' }"></div>
        </div>
        <div class="progress-detail">
          <span>扫描模式：{{ scanModeLabel }}</span>
          <span>已找到 {{ scanItemCount }} 个推荐</span>
        </div>
      </div>
    </div>

    <!-- 数据源信息 -->
    <div v-if="dataSource && !scanning" class="data-source-badge">
      <span>数据源：{{ dataSource }}</span>
      <span class="source-tip">可信度 {{ avgConfidence }} | 扫描 {{ totalScanned }} 个关键词</span>
    </div>

    <!-- 结果列表 -->
    <div v-if="results.length > 0" class="results-section">
      <div class="results-header">
        <h3>选品结果 ({{ results.length }} 个推荐，{{ aPlusCount }} 个A+)</h3>
        <div class="results-actions">
          <span class="grade-legend">
            <span class="dot" style="background: #4caf50"></span>A+
            <span class="dot" style="background: #8bc34a"></span>A
            <span class="dot" style="background: #ffc107"></span>B
            <span class="dot" style="background: #ff9800"></span>C
          </span>
          <button @click="importAll" :disabled="importing" class="btn-import-all">
            一键导入全部({{ unimportedCount }})
          </button>
        </div>
      </div>

      <div class="results-table-wrap">
        <table class="results-table">
          <thead>
            <tr>
              <th style="width: 35px">#</th>
              <th style="width: 55px">图片</th>
              <th>商品信息</th>
              <th style="width: 75px">进货价</th>
              <th style="width: 85px">Ozon售价</th>
              <th style="width: 65px">利润率</th>
              <th style="width: 50px">重量</th>
              <th style="width: 65px">体积</th>
              <th style="width: 65px">物流</th>
              <th style="width: 60px">评分</th>
              <th style="width: 90px">评级</th>
              <th style="width: 90px">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(item, idx) in results" :key="idx" :class="'grade-row-' + item.grade">
              <td class="idx-cell">{{ idx + 1 }}</td>
              <td class="img-cell">
                <div class="product-thumb" :style="{ backgroundImage: 'url(' + item.image + ')' }"></div>
              </td>
              <td class="info-cell">
                <div class="product-title">{{ item.title_cn }}</div>
                <div class="product-meta">
                  <span class="tag group-tag">{{ item.group_name }}</span>
                  <span class="tag">{{ item.supplier }}</span>
                  <span class="tag">起订{{ item.moq }}</span>
                  <span v-if="item.sales" class="tag">销量{{ item.sales }}+</span>
                  <span v-if="item.rating" class="tag">评分{{ item.rating }}</span>
                  <span class="tag source-tag" :class="'src-' + getSourceClass(item.data_source)">
                    {{ item.data_source || '智能推理' }}
                  </span>
                </div>
              </td>
              <td class="price-cell">¥{{ item.price_cny }}</td>
              <td class="price-cell rub">{{ item.selling_price_rub }} ₽</td>
              <td class="profit-cell" :class="{ 'profit-high': item.profit_margin_pct >= 25 }">
                {{ item.profit_margin_pct }}%
              </td>
              <td class="weight-cell">{{ (item.weight_kg * 1000).toFixed(0) }}g</td>
              <td class="vol-cell">{{ (item.length_cm || 0).toFixed(0) }}×{{ (item.width_cm || 0).toFixed(0) }}×{{ (item.height_cm || 0).toFixed(0) }}</td>
              <td class="logistics-cell">{{ item.logistics_rub }} ₽</td>
              <td class="score-cell">{{ item.total_score }}</td>
              <td class="grade-cell">
                <span class="grade-badge" :style="{ background: item.grade_color }">
                  {{ item.grade }} {{ item.grade_text }}
                </span>
              </td>
              <td class="action-cell">
                <button @click="importOne(item, idx)" class="btn-import-one" :disabled="item._imported">
                  {{ item._imported ? '已入库' : '入库' }}
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- 详情弹窗 -->
      <div v-if="detailItem" class="detail-modal" @click.self="detailItem = null">
        <div class="detail-card">
          <button class="detail-close" @click="detailItem = null" title="关闭">关闭</button>
          <div class="detail-header">
            <div class="detail-img" :style="{ backgroundImage: 'url(' + detailItem.image + ')' }"></div>
            <div class="detail-title-area">
              <h4>{{ detailItem.title_cn }}</h4>
              <div class="detail-grade">
                <span class="grade-badge" :style="{ background: detailItem.grade_color }">
                  {{ detailItem.grade }} {{ detailItem.grade_text }} · {{ detailItem.total_score }}分
                </span>
                <span class="confidence-badge" :class="'conf-' + getConfClass(detailItem.data_confidence)">
                  可信度 {{ (detailItem.data_confidence * 100).toFixed(0) }}%
                </span>
              </div>
            </div>
          </div>
          <div class="detail-grid">
            <!-- 利润明细 -->
            <div class="detail-block">
              <h5>利润明细</h5>
              <div class="profit-calc">
                <div class="calc-row"><span>1688成本</span><span>¥{{ detailItem.price_cny }} → {{ detailItem.cost_rub }} ₽</span></div>
                <div class="calc-row"><span>物流费用</span><span>{{ detailItem.logistics_rub }} ₽</span></div>
                <div class="calc-row"><span>佣金({{ detailItem.commission_rate }}%)</span><span>{{ detailItem.commission_rub }} ₽</span></div>
                <div class="calc-row"><span>广告预算(5%)</span><span>{{ detailItem.ad_budget_rub || 0 }} ₽</span></div>
                <div class="calc-row"><span>退货损耗(3%)</span><span>{{ detailItem.return_loss_rub || 0 }} ₽</span></div>
                <div class="calc-row total-row"><span>Ozon售价</span><span class="rub">{{ detailItem.selling_price_rub }} ₽</span></div>
                <div class="calc-row profit-row"><span>毛利润</span><span class="profit-val">{{ detailItem.gross_profit_rub }} ₽ ({{ detailItem.profit_margin_pct }}% ROI {{ detailItem.roi_pct }}%)</span></div>
              </div>
            </div>
            <!-- 六维评分 -->
            <div class="detail-block">
              <h5>六维评分</h5>
              <div class="score-breakdown">
                <div class="score-row" v-for="(s, k) in detailItem.score_detail" :key="k">
                  <span class="score-label">{{ k }}</span>
                  <div class="score-bar-wrap">
                    <div class="score-bar" :style="{ width: (s / (detailItem.score_max[k] || 40)) * 100 + '%', background: scoreColors[k] || '#4fc3f7' }"></div>
                  </div>
                  <span class="score-val">{{ s }}</span>
                </div>
              </div>
              <div class="score-reasons">
                <div v-for="r in detailItem.reasons" :key="r" class="reason-item">{{ r }}</div>
              </div>
              <div v-if="detailItem.warnings && detailItem.warnings.length" class="score-warnings">
                <div v-for="w in detailItem.warnings" :key="w" class="warning-item">{{ w }}</div>
              </div>
            </div>
            <!-- 物流详情 -->
            <div class="detail-block">
              <h5>物流与参数</h5>
              <div class="info-list">
                <div><span>实际重量</span><b>{{ (detailItem.weight_kg * 1000).toFixed(0) }}g</b></div>
                <div><span>包装尺寸</span><b>{{ (detailItem.length_cm || 0).toFixed(0) }}×{{ (detailItem.width_cm || 0).toFixed(0) }}×{{ (detailItem.height_cm || 0).toFixed(0) }} cm</b></div>
                <div v-if="detailItem.logistics_detail">
                  <span>计费重量</span><b>{{ (detailItem.logistics_detail.chargeable_weight_kg * 1000).toFixed(0) }}g</b>
                </div>
                <div v-if="detailItem.logistics_detail">
                  <span>体积重</span><b>{{ (detailItem.logistics_detail.volumetric_weight_kg * 1000).toFixed(0) }}g
                    <span v-if="detailItem.logistics_detail.is_volumetric" class="vol-warn">泡货</span>
                  </b>
                </div>
                <div><span>头程(中国→俄)</span><b>{{ detailItem.logistics_detail?.first_mile?.cost_rub || '?' }} ₽</b></div>
                <div><span>尾程(Ozon派送)</span><b>{{ detailItem.logistics_detail?.last_mile?.total_delivery_rub || '?' }} ₽</b></div>
                <div><span>供应商</span><b>{{ detailItem.supplier }}</b></div>
                <div><span>起批量</span><b>{{ detailItem.moq }}</b></div>
                <div><span>数据来源</span><b>{{ detailItem.data_source || '智能推理' }}</b></div>
              </div>
            </div>
          </div>
          <!-- Ozon市场对比 -->
          <div class="detail-grid second" v-if="detailItem.ozon_market">
            <div class="detail-block full">
              <h5>Ozon市场情报</h5>
              <div class="market-grid">
                <div class="market-item">
                  <span class="market-val">{{ detailItem.ozon_market.competitors }}</span>
                  <span class="market-label">竞品数量</span>
                </div>
                <div class="market-item">
                  <span class="market-val">{{ detailItem.ozon_market.avg_price }} ₽</span>
                  <span class="market-label">市场均价</span>
                </div>
                <div class="market-item">
                  <span class="market-val">{{ detailItem.ozon_market.avg_reviews }}</span>
                  <span class="market-label">平均评价数</span>
                </div>
                <div class="market-item">
                  <span class="market-val" :class="'trend-' + detailItem.ozon_market.trend">{{ trendLabels[detailItem.ozon_market.trend] || detailItem.ozon_market.trend }}</span>
                  <span class="market-label">市场趋势</span>
                </div>
                <div class="market-item">
                  <span class="market-val">{{ (detailItem.ozon_market.growth * 100).toFixed(0) }}%</span>
                  <span class="market-label">年增长率</span>
                </div>
              </div>
            </div>
          </div>
          <div class="detail-actions">
            <button @click="importOne(detailItem, detailItem._idx); detailItem = null" class="btn-import-one"
              :disabled="detailItem._imported">
              {{ detailItem._imported ? '已入库' : '导入商品库' }}
            </button>
          </div>
        </div>
      </div>
    </div>

    <!-- 空状态（非store非market模式） -->
    <div v-else-if="!scanning && scanMode === '1688'" class="empty-state">
      <h3>智能轻小件选品 v3</h3>
      <p>一键扫描40+关键词，数据驱动自动发现轻小件产品</p>
      <div class="empty-features">
        <div class="feature-item">Cookie登录1688，采集真实价格/销量</div>
        <div class="feature-item">重量+体积双维精准物流计算</div>
        <div class="feature-item">六维智能评分</div>
        <div class="feature-item">Ozon市场数据对比</div>
      </div>
      <div class="cookie-hint" v-if="!cookieSet">
        提示：去「系统设置」粘贴1688 Cookie，可以解锁真实采集模式
      </div>
    </div>
  </div>
</template>

<script>
import axios from 'axios'

export default {
  name: 'Lightweight',
  data() {
    return {
      scanMode: 'market',
      groups: [],
      selectedGroup: '',
      itemsPerCat: 2,
      minScore: 50,
      targetMargin: 0.30,
      useReal: false,
      useReal1688: false,
      cookieSet: false,
      scanning: false,
      importing: false,
      results: [],
      detailItem: null,
      scannedCount: 0,
      importedCount: 0,
      dataSource: '',
      avgConfidence: 0,
      totalScanned: 0,
      scanModeLabel: '大盘选品',
      scanProgress: 0,
      scanItemCount: 0,
      scanTaskId: '',
      progressTimer: null,
      // 店铺数据驱动相关
      testingStoreApi: false,
      loadingStore: false,
      storeApiStatus: null,
      storeOverview: null,
      storeHotRanking: [],
      storeSearchQueries: [],
      storeOpportunities: [],
      // 品类市场分析
      analyzingMarket: false,
      marketMode: '',
      marketOpportunities: [],
      aiAnalysis: null,
      // 通用
      trendLabels:  { hot: '热门', growing: '增长', stable: '稳定', seasonal: '季节性', declining: '下降', very_high: '极强', high: '旺盛', medium: '一般', low: '较低', unknown: '未知' },
      demandLabels:  { very_high: '需求极强', high: '需求旺盛', medium: '需求一般', low: '需求较低', unknown: '' },
      scoreColors:  {
        '利润潜力': '#4caf50', '重量优势': '#4fc3f7', '体积效率': '#29b6f6',
        '价格竞争力': '#ffc107', '市场需求': '#ff9800', '供应商可靠': '#9c27b0',
      },
    }
  },
  computed:  {
    unimportedCount() {
      return this.results.filter(r => !r._imported).length
    },
    aPlusCount() {
      return this.results.filter(r => r.grade === 'A+').length
    },
    progressText() {
      if (this.scanProgress < 10) return '初始化引擎...'
      if (this.scanProgress < 30) return '扫描轻小件品类...'
      if (this.scanProgress < 60) return '计算物流与利润...'
      if (this.scanProgress < 85) return '六维评分排序...'
      return '生成推荐报告...'
    },
  },
  async mounted() {
    await this.checkCookieStatus()
    await this.loadGroups()
  },
  beforeDestroy() {
    if (this.progressTimer) clearInterval(this.progressTimer)
  },
  methods:  {
    async loadGroups() {
      try {
        const res = await axios.get('/api/lightweight/groups')
        this.groups = res.data.groups || []
      } catch (e) { console.error('加载分组失败', e) }
    },
    async checkCookieStatus() {
      try {
        const res = await axios.get('/api/lightweight/cookie-status')
        this.cookieSet = res.data.cookie_set
      } catch (e) { /* ignore */ }
    },
    getSourceClass(source) {
      if (!source) return 'infer'
      if (source.includes('Cookie')) return 'cookie'
      if (source.includes('百度')) return 'baidu'
      return 'infer'
    },
    getConfClass(conf) {
      if (conf >= 0.9) return 'high'
      if (conf >= 0.7) return 'mid'
      return 'low'
    },
    async scanAllAsync() {
      this.scanning = true
      this.results = []
      this.scanProgress = 0
      this.scanItemCount = 0
      this.dataSource = ''
      this.scanModeLabel = this.cookieSet && this.useReal ? 'Cookie真实采集' : (this.useReal ? '百度搜索+智能推理' : '智能推理')

      try {
        const res = await axios.post('/api/lightweight/scan-async', {
          items_per_category: this.itemsPerCat,
          target_margin: this.targetMargin,
          exchange_rate: 12.0,
          min_score: this.minScore,
          use_real: this.useReal,
        })
        this.scanTaskId = res.data.task_id
        this.pollProgress()
      } catch (e) {
        console.error('启动扫描失败', e)
        this.scanning = false
      }
    },
    async pollProgress() {
      if (!this.scanTaskId) return
      try {
        const res = await axios.get(`/api/lightweight/scan-status/${this.scanTaskId}`)
        const status = res.data
        this.scanProgress = status.progress || 0
        this.scanItemCount = status.scanned_count || 0

        if (status.status === 'done' && status.result) {
          const result = status.result
          this.results = result.items.map((item, idx) => ({ ...item, _idx: idx, _imported: false }))
          this.scannedCount = result.total_scanned
          this.dataSource = result.data_source || '智能推理'
          this.avgConfidence = ((result.avg_confidence || 0) * 100).toFixed(0) + '%'
          this.totalScanned = result.categories_count || 0
          this.scanning = false
          this.scanProgress = 100
          return
        }
        if (status.status === 'done') { this.scanning = false; return }
        this.progressTimer = setTimeout(() => this.pollProgress(), 1500)
      } catch (e) {
        if (this.scanProgress > 50) {
          this.progressTimer = setTimeout(() => this.pollProgress(), 2000)
        } else { this.scanning = false }
      }
    },

    async importOne(item, idx) {
      try {
        await axios.post('/api/lightweight/import', { items: [item] })
        this.results[idx]._imported = true
        this.importedCount++
      } catch (e) { console.error('导入失败', e) }
    },
    async importAll() {
      this.importing = true
      const unimported = this.results.filter(r => !r._imported)
      if (unimported.length === 0) { this.importing = false; return }
      try {
        const plainItems = unimported.map(r => {
          const { _idx, _imported, ...rest } = r; return rest
        })
        await axios.post('/api/lightweight/import', { items: plainItems })
        this.results.forEach(r => { r._imported = true })
        this.importedCount += unimported.length
      } catch (e) { console.error('批量导入失败', e) }
      finally { this.importing = false }
    },
    showDetail(item, idx) {
      this.detailItem = { ...item, _idx: idx }
    },

    // ===== 店铺数据驱动 =====
    switchMode(mode) {
      this.scanMode = mode
      if (mode === 'store') {
        // 清空旧结果，准备展示店铺数据
        this.results = []
        this.dataSource = ''
      }
    },

    async testStoreApi() {
      this.testingStoreApi = true
      this.storeApiStatus = null
      try {
        const res = await axios.post('/api/store-analytics/test-connection')
        this.storeApiStatus = res.data
      } catch (e) {
        this.storeApiStatus = {
          success: false,
          message: '请求失败: ' + (e.response?.data?.detail || e.message),
        }
      } finally {
        this.testingStoreApi = false
      }
    },

    async loadStoreData() {
      this.loadingStore = true
      try {
        // 并行请求所有数据
        const [overviewRes, hotRes, queriesRes, oppRes] = await Promise.all([
          axios.get('/api/store-analytics/overview').catch(() => ({ data:  {} })),
          axios.get('/api/store-analytics/hot-ranking', { params:  { limit: 20, max_price: 3000 } }).catch(() => ({ data:  {} })),
          axios.get('/api/store-analytics/search-queries', { params:  { days: 28 } }).catch(() => ({ data:  {} })),
          axios.get('/api/store-analytics/opportunities', { params:  { lightweight_only: true, max_price: 1000 } }).catch(() => ({ data:  {} })),
        ])

        this.storeOverview = overviewRes.data.success ? overviewRes.data: null

        if (hotRes.data.success) {
          this.storeHotRanking = hotRes.data.items || []
        }
        if (queriesRes.data.success) {
          this.storeSearchQueries = (queriesRes.data.queries || []).slice(0, 15)
        }
        if (oppRes.data.success) {
          this.storeOpportunities = oppRes.data.opportunities || []
        }
      } catch (e) {
        console.error('加载店铺数据失败', e)
      } finally {
        this.loadingStore = false
      }
    },

    // ========== 品类市场分析方法 ==========
    goSourcing(keyword) {
      // 清理关键词，去掉"跨境"等修饰词（1688是B2B平台，"跨境"不是商品属性）
      const cleaned = this.cleanKeyword1688(keyword)
      this.$router.push({ path: '/sourcing', query: { keyword: cleaned } })
    },
    cleanKeyword1688(keyword) {
      if (!keyword) return ''
      const stop = ['跨境', '跨境热销', '跨境爆款', '跨境货源', '跨境电商',
                    '俄罗斯', '俄语', 'ozon', 'wildberries',
                    '源头工厂', '实力厂家', '工厂直销',
                    '一件代发', '代发', '无货源',
                    '新款', '爆款', '热卖', '热销',
                    'ins风', 'ins', '网红同款', '同款',
                    '高品质', '高颜值', '高性价比']
      let cleaned = keyword
      for (const word of [...stop].sort((a, b) => b.length - a.length)) {
        cleaned = cleaned.replace(new RegExp(word, 'g'), '')
      }
      return cleaned.replace(/\s+/g, ' ').trim() || keyword
    },
    async analyzeCategories() {
      this.analyzingMarket = true
      this.marketOpportunities = []
      this.aiAnalysis = null
      this.marketMode = ''
      try {
        const res = await axios.get('/api/market-analytics/analyze', { params:  { use_ai: false } })
        if (res.data.success) {
          this.marketOpportunities = res.data.opportunities || []
          this.marketMode = res.data.mode || 'local'
        }
      } catch (e) {
        console.error('品类分析失败', e)
      } finally {
        this.analyzingMarket = false
      }
    },

    async analyzeCategoriesAI() {
      this.analyzingMarket = true
      this.marketOpportunities = []
      this.aiAnalysis = null
      this.marketMode = ''
      try {
        const res = await axios.post('/api/market-analytics/ai-analyze')
        if (res.data.success) {
          this.marketOpportunities = res.data.opportunities || []
          this.marketMode = res.data.mode || 'ai'
          this.aiAnalysis = res.data.ai_analysis || null
          if (!res.data.ai_analysis && res.data.ai_error) {
            // AI失败但基础分析可用
            console.warn('AI分析失败，使用本地分析: ', res.data.ai_error)
            this.marketMode = 'local'
          }
        } else if (res.data.fallback && res.data.result) {
          // AI Key没配，用fallback
          this.marketOpportunities = res.data.result.opportunities || []
          this.marketMode = 'local'
          console.warn(res.data.message)
        }
      } catch (e) {
        console.error('AI分析失败，尝试本地分析...', e)
        // 降级到本地分析
        await this.analyzeCategories()
      } finally {
        this.analyzingMarket = false
      }
    },
  },
}
</script>

<style scoped>
.lightweight-page { max-width: 1400px; }

/* Hero */
.version-badge { font-size: 11px; background: #4fc3f7; color: #9ca3af; padding: 1px 6px; border-radius: 8px; vertical-align: middle; margin-left: 6px; }
.hero-section { display: flex; justify-content: space-between; align-items: center; background: linear-gradient(135deg, #ffffff, #ffffff); border: 1px solid #e5e7eb; border-radius: 12px; padding: 24px 32px; margin-bottom: 16px; }
.hero-info h3 { font-size: 20px; margin-bottom: 6px; }
.hero-info p { color: #374151; font-size: 13px; }
.hero-stats { display: flex; gap: 32px; }
.hero-stat { text-align: center; }
.hero-stat b { display: block; font-size: 28px; color: #0284c7; }
.hero-stat span { font-size: 12px; color: #374151; }

/* Action Bar */
.action-bar { display: flex; justify-content: space-between; align-items: center; background: #ffffff; border: 1px solid #e5e7eb; border-radius: 10px; padding: 12px 20px; margin-bottom: 16px; gap: 16px; }
.action-left { display: flex; align-items: center; gap: 10px; font-size: 13px; color: #374151; flex-wrap: wrap; }
.select-sm { background: #f4f6f8; color: #1f2937; border: 1px solid #e5e7eb; border-radius: 6px; padding: 6px 12px; font-size: 13px; cursor: pointer; }
.toggle-label { display: flex; align-items: center; gap: 4px; cursor: pointer; color: #f9a825; font-size: 12px; }
.toggle-input { cursor: pointer; accent-color: #f9a825; }
.cookie-status { font-size: 11px; padding: 3px 8px; border-radius: 10px; background: rgba(255,152,0,0.15); color: #ff9800; }
.cookie-status.active { background: rgba(76,175,80,0.15); color: #4caf50; }
.btn-scan { background: linear-gradient(135deg, #4fc3f7, #29b6f6); color: #9ca3af; border: none; border-radius: 8px; padding: 10px 28px; font-size: 14px; font-weight: 600; cursor: pointer; white-space: nowrap; }
.btn-scan:hover:not(:disabled) { transform: translateY(-1px); box-shadow: 0 4px 16px rgba(59, 130, 246, 0.3); }
.btn-scan:disabled { opacity: 0.6; cursor:not-allowed; }

/* Progress */
.scan-progress { margin-bottom: 16px; }
.progress-card { background: #ffffff; border: 1px solid #e5e7eb; border-radius: 10px; padding: 20px 24px; }
.progress-header { display: flex; align-items: center; gap: 16px; margin-bottom: 12px; }
.scan-spinner { width: 32px; height: 32px; border: 3px solid #e5e7eb; border-top-color: #4fc3f7; border-radius: 50%; animation: spin 0.8s linear infinite; flex-shrink: 0; }
@keyframes spin { to { transform: rotate(360deg); } }
.progress-info { flex: 1; }
.progress-info h4 { font-size: 15px; margin-bottom: 4px; }
.progress-info p { color: #374151; font-size: 13px; }
.progress-pct { font-size: 24px; font-weight: 700; color: #0284c7; }
.progress-bar-wrap { height: 6px; background: #ffffff; border-radius: 3px; overflow: hidden; margin-bottom: 10px; }
.progress-bar { height: 100%; border-radius: 3px; background: linear-gradient(90deg, #29b6f6, #4fc3f7); transition: width 0.5s; }
.progress-detail { display: flex; justify-content: space-between; font-size: 12px; color: #374151; }

/* Data Source */
.data-source-badge { background: rgba(59, 130, 246, 0.06); border: 1px solid rgba(59, 130, 246, 0.15); border-radius: 8px; padding: 10px 16px; margin-bottom: 16px; font-size: 13px; color: #374151; }
.source-tip { color: #374151; margin-left: 12px; }

/* Results Table */
.results-section { margin-top: 8px; }
.results-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }
.results-header h3 { font-size: 16px; }
.results-actions { display: flex; align-items: center; gap: 16px; }
.grade-legend { display: flex; align-items: center; gap: 8px; font-size: 11px; color: #374151; }
.grade-legend .dot { width: 8px; height: 8px; border-radius: 50%; display: inline-block; }
.btn-import-all { background: #4caf50; color: #fff; border: none; border-radius: 8px; padding: 8px 20px; font-size: 13px; font-weight: 600; cursor: pointer; }
.btn-import-all:hover:not(:disabled) { background: #43a047; }
.btn-import-all:disabled { opacity: 0.5; cursor:not-allowed; }
.results-table-wrap { overflow-x: auto; background: #ffffff; border-radius: 10px; border: 1px solid #e5e7eb; }
.results-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.results-table th { background: #f4f6f8; padding: 10px 8px; text-align: left; color: #374151; font-weight: 600; font-size: 11px; white-space: nowrap; border-bottom: 1px solid #e5e7eb; }
.results-table td { padding: 8px; border-bottom: 1px solid #e5e7eb; vertical-align: middle; }
.product-thumb { width: 44px; height: 44px; border-radius: 6px; background-size: cover; background-position: center; background-color: #ffffff; }
.product-title { font-size: 12px; font-weight: 500; margin-bottom: 3px; color: #1f2937; max-width: 280px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.product-meta { display: flex; flex-wrap: wrap; gap: 3px; }
.tag { padding: 1px 5px; border-radius: 3px; font-size: 10px; background: rgba(59, 130, 246, 0.08); color: #7aaac0; }
.group-tag { background: rgba(156,39,176,0.1); color: #ce93d8; }
.source-tag { font-weight: 500; }
.src-cookie { background: rgba(76,175,80,0.12); color: #81c784; }
.src-baidu { background: rgba(255,193,7,0.12); color: #ffd54f; }
.src-infer { background: #ffffff; color: #374151; }
.price-cell { font-weight: 600; white-space: nowrap; font-size: 13px; }
.price-cell.rub { color: #0284c7; }
.profit-cell { font-weight: 600; color: #ff9800; font-size: 13px; }
.profit-cell.profit-high { color: #4caf50; }
.weight-cell { color: #374151; font-size: 11px; }
.vol-cell { color: #374151; font-size: 10px; white-space: nowrap; }
.logistics-cell { color: #ffc107; font-size: 12px; font-weight: 500; }
.score-cell { font-weight: 700; font-size: 16px; color: #0284c7; }
.grade-badge { padding: 3px 10px; border-radius: 12px; color: #fff; font-size: 12px; font-weight: 600; white-space: nowrap; }
.btn-import-one { background: rgba(59, 130, 246, 0.15); color: #0284c7; border: 1px solid rgba(59, 130, 246, 0.3); border-radius: 6px; padding: 5px 12px; font-size: 12px; cursor: pointer; white-space: nowrap; }
.btn-import-one:hover:not(:disabled) { background: rgba(59, 130, 246, 0.25); }
.btn-import-one:disabled { opacity: 0.6; cursor:not-allowed; }

/* Detail Modal */
.detail-modal { position: fixed; inset: 0; background: rgba(0,0,0,0.7); display: flex; align-items: center; justify-content: center; z-index: 200; }
.detail-card { background: #ffffff; border: 1px solid #e5e7eb; border-radius: 16px; max-width: 960px; width: 92%; max-height: 88vh; overflow-y: auto; padding: 28px; position: relative; }
.detail-close { position: absolute; top: 12px; right: 16px; background: none; border: none; color: #374151; font-size: 13px; padding: 4px 8px; border-radius: 6px; cursor: pointer; }
.detail-header { display: flex; gap: 16px; margin-bottom: 20px; }
.detail-img { width: 120px; height: 120px; border-radius: 10px; background-size: cover; background-position: center; background-color: #ffffff; flex-shrink: 0; }
.detail-title-area h4 { font-size: 18px; margin-bottom: 8px; }
.detail-grade { display: flex; gap: 8px; align-items: center; }
.confidence-badge { font-size: 11px; padding: 2px 8px; border-radius: 10px; }
.conf-high { background: rgba(76,175,80,0.15); color: #4caf50; }
.conf-mid { background: rgba(255,193,7,0.15); color: #ffc107; }
.conf-low { background: rgba(244,67,54,0.15); color: #f44336; }
.detail-grid { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 16px; margin-bottom: 16px; }
.detail-grid.second { grid-template-columns: 1fr; }
.detail-block { background: #f4f6f8; border-radius: 10px; padding: 16px; }
.detail-block.full { grid-column: 1/-1; }
.detail-block h5 { font-size: 14px; margin-bottom: 12px; color: #0284c7; }
.profit-calc .calc-row { display: flex; justify-content: space-between; padding: 5px 0; border-bottom: 1px solid #e5e7eb; font-size: 12px; }
.calc-row span:first-child { color: #374151; }
.total-row span { font-weight: 700; color: #0284c7 !important; }
.total-row { font-size: 14px !important; font-weight: 700; }
.profit-row span:last-child { color: #4caf50 !important; font-weight: 700; }
.profit-val { font-weight: 700; font-size: 13px; }
.score-breakdown { margin-bottom: 10px; }
.score-row { display: flex; align-items: center; gap: 6px; margin-bottom: 6px; }
.score-label { font-size: 10px; color: #374151; width: 64px; flex-shrink: 0; }
.score-bar-wrap { flex: 1; height: 6px; background: #ffffff; border-radius: 3px; overflow: hidden; }
.score-bar { height: 100%; border-radius: 3px; transition: width 0.5s; }
.score-val { font-size: 10px; color: #1f2937; font-weight: 600; width: 24px; text-align: right; }
.score-reasons { border-top: 1px solid #e5e7eb; padding-top: 8px; }
.reason-item { font-size: 11px; color: #81c784; padding: 2px 0; }
.score-warnings { border-top: 1px solid rgba(244,67,54,0.2); padding-top: 6px; margin-top: 4px; }
.warning-item { font-size: 11px; color: #ef9a9a; padding: 2px 0; }
.vol-warn { color: #ff9800; font-weight: 700; }
.info-list div { display: flex; justify-content: space-between; padding: 5px 0; border-bottom: 1px solid #e5e7eb; font-size: 12px; }
.info-list div span { color: #374151; }
.info-list div b { color: #1f2937; font-weight: 500; }
.market-grid { display: grid; grid-template-columns: repeat(5, 1fr); gap: 12px; }
.market-item { text-align: center; background: #ffffff; border-radius: 8px; padding: 12px 8px; }
.market-val { display: block; font-size: 18px; font-weight: 700; color: #1f2937; margin-bottom: 4px; }
.market-val.trend-hot { color: #f44336; }
.market-val.trend-growing { color: #4caf50; }
.market-label { font-size: 11px; color: #374151; }
.detail-actions { text-align: right; margin-top: 12px; }
.detail-actions .btn-import-one { padding: 10px 30px; font-size: 14px; }

/* Empty State */
.empty-state { text-align: center; padding: 48px 20px; background: #ffffff; border-radius: 12px; border: 1px solid #e5e7eb; }
.empty-state h3 { font-size: 18px; margin-bottom: 8px; }
.empty-state p { color: #374151; font-size: 14px; max-width: 500px; margin: 0 auto 24px; }
.empty-features { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; max-width: 600px; margin: 0 auto; }
.feature-item { background: #f4f6f8; border-radius: 8px; padding: 10px 14px; font-size: 12px; color: #374151; text-align: left; }
.cookie-hint { margin-top: 20px; padding: 12px 20px; background: rgba(255,152,0,0.08); border: 1px solid rgba(255,152,0,0.2); border-radius: 8px; font-size: 13px; color: #ffb74d; max-width: 550px; margin-left: auto; margin-right: auto; }

/* Mode Switcher */
.mode-switcher { display: flex; align-items: center; gap: 8px; margin-bottom: 12px; flex-wrap: wrap; }
.mode-btn { background: #ffffff; color: #374151; border: 1px solid #e5e7eb; border-radius: 8px; padding: 8px 20px; font-size: 13px; cursor: pointer; transition: all 0.2s; display: flex; align-items: center; gap: 6px; }
.mode-btn:hover { border-color: #e5e7eb; color: #1f2937; }
.mode-btn.active { background: rgba(59, 130, 246, 0.1); border-color: #4fc3f7; color: #0284c7; }
.mode-tag { font-size: 10px; background: #4caf50; color: #fff; padding: 1px 6px; border-radius: 8px; }
.mode-tag-old { font-size: 10px; background: rgba(255,152,0,0.2); color: #ff9800; padding: 1px 6px; border-radius: 8px; }
.mode-desc { font-size: 12px; color: #374151; padding: 4px 0; flex-basis: 100%; }

.btn-test-ozon { background: rgba(59, 130, 246, 0.1); color: #0284c7; border: 1px solid rgba(59, 130, 246, 0.3); border-radius: 6px; padding: 6px 16px; font-size: 12px; cursor: pointer; white-space: nowrap; }
.btn-test-ozon:hover:not(:disabled) { background: rgba(59, 130, 246, 0.2); }
.btn-test-ozon:disabled { opacity: 0.6; cursor:not-allowed; }
.ozon-conn-status { font-size: 12px; }
.ozon-conn-status.ok { color: #4caf50; }
.ozon-conn-status.fail { color: #f44336; }
.demand-very_high { color: #f44336; }
.demand-high { color: #4caf50; }
.demand-medium { color: #ffc107; }
.demand-low { color: #374151; }

/* ===== 店铺数据驱动 ===== */
.store-analytics-section { margin-bottom: 20px; }

.store-connection-bar {
  display: flex; align-items: center; gap: 12px; margin-bottom: 16px;
  padding: 12px 16px; background: #ffffff; border-radius: 8px; border: 1px solid #e5e7eb;
}
.btn-load-store {
  background: linear-gradient(135deg, #4fc3f7, #29b6f6); color: #9ca3af; border: none;
  border-radius: 6px; padding: 6px 20px; font-size: 12px; font-weight: 600; cursor: pointer;
  white-space: nowrap; margin-left: auto;
}
.btn-load-store:hover:not(:disabled) { transform: translateY(-1px); box-shadow: 0 4px 12px rgba(59, 130, 246, 0.3); }
.btn-load-store:disabled { opacity: 0.6; cursor:not-allowed; }

/* KPI Cards */
.store-kpi-row {
  display: grid; grid-template-columns: repeat(6, 1fr); gap: 12px; margin-bottom: 16px;
}
.kpi-card {
  background: #ffffff; border: 1px solid #e5e7eb; border-radius: 10px;
  padding: 16px; text-align: center;
}
.kpi-value { font-size: 22px; font-weight: 700; color: #1f2937; margin-bottom: 4px; }
.kpi-value.highlight { color: #0284c7; }
.kpi-value.highlight-green { color: #4caf50; }
.kpi-label { font-size: 11px; color: #374151; }

/* Two Column Layout */
.store-two-col { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 16px; }
.store-panel {
  background: #ffffff; border: 1px solid #e5e7eb; border-radius: 10px; overflow: hidden;
}

.store-panel.full-width { grid-column: 1/-1; }

.panel-header {
  display: flex; align-items: center; justify-content: space-between;
  padding: 14px 18px; background: #f4f6f8; border-bottom: 1px solid #e5e7eb;
}
.panel-header h4 { font-size: 14px; color: #1f2937; }
.panel-badge { font-size: 10px; background: rgba(59, 130, 246, 0.15); color: #0284c7; padding: 2px 8px; border-radius: 8px; }
.panel-tip { font-size: 11px; color: #374151; }
.panel-loading { padding: 32px; text-align: center; color: #374151; font-size: 13px; }
.panel-empty { padding: 32px; text-align: center; color: #374151; font-size: 13px; }

/* Store Tables */
.store-table { width: 100%; border-collapse: collapse; font-size: 12px; }
.store-table th {
  background: #f4f6f8; padding: 8px 10px; text-align: left; color: #374151;
  font-weight: 600; font-size: 10px; border-bottom: 1px solid #e5e7eb;
}
.store-table td {
  padding: 7px 10px; border-bottom: 1px solid #e5e7eb; vertical-align: middle; color: #1f2937;
}
.store-table .name-cell { max-width: 200px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.store-table .num-cell { text-align: right; font-weight: 600; font-variant-numeric: tabular-nums; }
.store-table .good-conv { color: #4caf50; }
.store-table .ru-query { color: #1f2937; font-size: 12px; }
.store-table tr.lw-item td { background: rgba(76,175,80,0.04); }
.store-table tr.lw-item td:first-child::after { content: ' 轻小件'; font-size: 10px; color: #4caf50; }

/* Opportunity Grid */
.opp-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; padding: 16px; }
.opp-card {
  background: #f4f6f8; border: 1px solid #e5e7eb; border-radius: 8px; padding: 12px;
  transition: border-color 0.2s;
}
.opp-card:hover { border-color: #e5e7eb; }
.opp-card.opp-热销商品 { border-left: 3px solid #4caf50; }
.opp-card.opp-搜索词 { border-left: 3px solid #4fc3f7; }
.opp-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; }
.opp-source { font-size: 11px; color: #374151; }
.opp-orders { font-size: 10px; color: #374151; }
.opp-name { font-size: 13px; font-weight: 600; color: #1f2937; margin-bottom: 4px;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.opp-reason { font-size: 11px; color: #81c784; margin-bottom: 4px; }
.opp-suggestion { font-size: 11px; color: #ffa726; }
.opp-conv { font-size: 10px; color: #0284c7; margin-top: 4px; }

/* ========== 大盘选品样式 ========== */
/* ========== 品类市场分析样式 ========== */
.btn-analyze {
  background: linear-gradient(135deg, #4fc3f7, #29b6f6); color: #9ca3af; border: none;
  border-radius: 8px; padding: 8px 24px; font-size: 14px; font-weight: 600; cursor: pointer;
}
.btn-analyze:hover:not(:disabled) { transform: translateY(-1px); box-shadow: 0 4px 16px rgba(59, 130, 246, 0.3); }
.btn-analyze:disabled { opacity: 0.6; cursor:not-allowed; }
.btn-analyze-ai {
  background: linear-gradient(135deg, #ab47bc, #7b1fa2); color: #fff; border: none;
  border-radius: 8px; padding: 8px 20px; font-size: 13px; font-weight: 600; cursor: pointer;
}
.btn-analyze-ai:hover:not(:disabled) { transform: translateY(-1px); box-shadow: 0 4px 16px rgba(171,71,188,0.3); }
.btn-analyze-ai:disabled { opacity: 0.6; cursor:not-allowed; }
.analyze-mode-badge {
  font-size: 11px; padding: 3px 12px; border-radius: 10px; margin-left: auto;
}
.analyze-mode-badge.mode-ai { background: rgba(171,71,188,0.15); color: #ce93d8; }
.analyze-mode-badge.mode-local { background: rgba(59, 130, 246, 0.15); color: #0284c7; }

/* AI Banner */
.ai-analysis-banner {
  background: linear-gradient(135deg, rgba(171,71,188,0.08), rgba(123,31,162,0.04));
  border: 1px solid rgba(171,71,188,0.2); border-radius: 10px; padding: 16px 20px; margin-bottom: 16px;
}
.ai-banner-header { font-size: 15px; font-weight: 700; color: #ce93d8; margin-bottom: 8px; }
.ai-banner-body p { color: #1f2937; font-size: 13px; line-height: 1.6; margin: 0; }
.ai-seasonal { margin-top: 10px; padding: 8px 12px; background: rgba(255,152,0,0.08); border-radius: 6px; font-size: 12px; color: #ffb74d; }
.ai-tips { margin-top: 8px; font-size: 12px; color: #81c784; }
.ai-tips ul { margin: 4px 0 0 16px; padding: 0; }
.ai-tips li { margin-bottom: 2px; }

/* AI Top5 */
.ai-top5 { margin-bottom: 16px; }
.ai-top5 h4 { font-size: 14px; color: #1f2937; margin-bottom: 8px; }
.ai-top5-grid { display: flex; flex-direction: column; gap: 6px; }
.ai-top5-card {
  display: flex; align-items: center; gap: 10px; padding: 10px 14px;
  background: #f4f6f8; border: 1px solid #e5e7eb; border-radius: 8px;
}
.ai-rank { font-size: 18px; font-weight: 700; color: #0284c7; min-width: 28px; }
.ai-cat { font-size: 13px; font-weight: 600; color: #1f2937; min-width: 120px; }
.ai-reason { font-size: 12px; color: #374151; flex: 1; }

/* AI Avoid */
.ai-avoid { margin-bottom: 16px; padding: 12px 16px; background: rgba(244,67,54,0.06); border: 1px solid rgba(244,67,54,0.15); border-radius: 8px; }
.ai-avoid h4 { font-size: 13px; color: #ef9a9a; margin-bottom: 6px; }
.ai-avoid-item { font-size: 12px; color: #1f2937; margin-bottom: 3px; }
.ai-avoid-cat { color: #f44336; font-weight: 600; }

/* Market Card updates */
.mo-name-row { display: flex; flex-direction: column; gap: 2px; }
.mo-name-ru { font-size: 11px; color: #374151; }
.mo-insight { font-size: 11px; color: #ffa726; margin: 6px 0; line-height: 1.5; padding: 6px 8px; background: rgba(255,152,0,0.06); border-radius: 6px; }
.mo-warnings { display: flex; flex-wrap: wrap; gap: 4px; margin-bottom: 6px; }
.mo-warning-tag { font-size: 10px; color: #ef9a9a; background: rgba(244,67,54,0.08); padding: 2px 6px; border-radius: 8px; }
.mo-grade.g-A-plus { background: rgba(76,175,80,0.2); color: #4caf50; }

.rank-A-plus, .rank-A\+ { color: #4caf50 !important; }
.rank-A { color: #0284c7 !important; }
.rank-B { color: #ff9800 !important; }
.rank-C { color: #f44336 !important; }

/* Empty CTA */
.empty-cta { margin-top: 24px; }
.btn-empty-cta {
  background: linear-gradient(135deg, #4fc3f7, #29b6f6); color: #9ca3af; border: none;
  border-radius: 10px; padding: 12px 32px; font-size: 15px; font-weight: 700; cursor: pointer;
}
.btn-empty-cta:hover { transform: translateY(-2px); box-shadow: 0 6px 24px rgba(59, 130, 246, 0.35); }

.mode-tag-new { font-size: 10px; background: linear-gradient(135deg, #ab47bc, #7b1fa2); color: #fff; padding: 1px 6px; border-radius: 8px; }
.market-opportunities h4 { font-size: 15px; margin-bottom: 12px; color: #1f2937; }
.market-grid { grid-template-columns: repeat(2, 1fr) !important; }

.market-opp-card {
  display: flex; gap: 12px; background: #f4f6f8; border: 1px solid #e5e7eb; border-radius: 10px; padding: 16px;
  transition: all 0.2s;
}
.market-opp-card:hover { border-color: #4fc3f7; transform: translateY(-1px); box-shadow: 0 4px 16px rgba(59, 130, 246, 0.1); }
.market-opp-card.grade-A-plus { border-left: 3px solid #4caf50; }
.market-opp-card.grade-A { border-left: 3px solid #4fc3f7; }
.market-opp-card.grade-B { border-left: 3px solid #ff9800; }
.market-opp-card.grade-C { border-left: 3px solid #f44336; }

.mo-rank { font-size: 20px; font-weight: 700; color: #0284c7; min-width: 30px; padding-top: 4px; }
.mo-main { flex: 1; min-width: 0; }
.mo-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }
.mo-name { font-size: 14px; font-weight: 600; color: #1f2937; }
.mo-grade { font-size: 11px; padding: 2px 8px; border-radius: 6px; font-weight: 600; }
.mo-grade.g-A-plus, .mo-grade.g-A\+ { background: rgba(76,175,80,0.2); color: #4caf50; }
.mo-grade.g-A { background: rgba(59, 130, 246, 0.2); color: #0284c7; }
.mo-grade.g-B { background: rgba(255,152,0,0.2); color: #ff9800; }
.mo-grade.g-C { background: rgba(244,67,54,0.2); color: #f44336; }

.mo-stats-row { display: flex; gap: 16px; margin-bottom: 8px; }
.mo-stat { text-align: center; }
.mo-stat-val { display: block; font-size: 15px; font-weight: 700; color: #1f2937; }
.mo-stat-val.comp-low { color: #4caf50; }
.mo-stat-val.comp-medium { color: #ff9800; }
.mo-stat-val.comp-high { color: #f44336; }
.mo-stat-val.demand-very_high { color: #4caf50; }
.mo-stat-val.demand-high { color: #0284c7; }
.mo-stat-val.demand-medium { color: #ff9800; }
.mo-stat-val.demand-low { color: #374151; }
.mo-stat-label { font-size: 10px; color: #374151; margin-top: 2px; }

.mo-reasons { display: flex; gap: 4px; flex-wrap: wrap; margin-bottom: 8px; }
.mo-reason-tag { font-size: 10px; background: rgba(0, 0, 0, 0.05); color: #374151; padding: 2px 8px; border-radius: 10px; }

.mo-top-products { margin-bottom: 6px; }
.mo-top-label { font-size: 11px; color: #888; }
.mo-top-item { font-size: 11px; color: #1f2937; margin-left: 6px; background: rgba(0, 0, 0, 0.05); padding: 2px 6px; border-radius: 4px; }
.mo-top-item small { color: #374151; margin-left: 4px; }

.mo-1688 { display: flex; align-items: center; gap: 4px; flex-wrap: wrap; }
.mo-1688-label { font-size: 11px; color: #f9a825; white-space: nowrap; }
.mo-1688-tag { font-size: 10px; background: rgba(249,168,37,0.1); color: #f9a825; padding: 2px 8px; border-radius: 10px; cursor: pointer; }
.mo-1688-tag:hover { background: rgba(249,168,37,0.2); }

/* Market Scan Progress */
.scan-progress-bar { height: 6px; background: #ffffff; border-radius: 3px; margin-bottom: 16px; overflow: hidden; position: relative; }
.progress-fill { height: 100%; background: linear-gradient(90deg, #ff6b6b, #ff8e53); border-radius: 3px; transition: width 0.3s; }
.progress-text { position: absolute; right: 0; top: -18px; font-size: 11px; color: #ff8e53; }

/* Keyword Grid */
.kw-grid { display: flex; flex-wrap: wrap; gap: 6px; padding: 12px 16px; }
.kw-tag { font-size: 12px; background: rgba(59, 130, 246, 0.1); color: #0284c7; padding: 4px 10px; border-radius: 6px; display: flex; align-items: center; gap: 6px; }
.kw-tag small { font-size: 10px; color: #374151; }
</style>
