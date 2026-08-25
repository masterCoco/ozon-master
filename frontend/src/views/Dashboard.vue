<template>
  <div class="dashboard">
    <!-- 配置状态条 - 三件套就绪情况 -->
    <ConfigStatusBar />

    <!-- 利润概览卡片 -->
    <div class="kpi-row">
      <div class="kpi-card" v-for="kpi in kpis" :key="kpi.label" :style="{ borderLeftColor: kpi.color }">
        <div class="kpi-header">
          <span class="kpi-label">{{ kpi.label }}</span>
        </div>
        <div class="kpi-value">{{ kpi.value }}</div>
        <div class="kpi-sub" v-if="kpi.sub">{{ kpi.sub }}</div>
      </div>
    </div>

    <!-- 操作流程指引（新手先看这里） -->
    <div class="panel pipeline-guide">
      <h3 class="panel-title">操作流程 · 把一件商品送上 Ozon（按 ① → ⑤ 顺序）</h3>
      <div class="guide-steps">
        <div class="guide-step" v-for="(s, i) in pipelineSteps" :key="s.path">
          <div class="guide-no">{{ i + 1 }}</div>
          <div class="guide-body">
            <div class="guide-head">
              <span class="guide-name">{{ s.name }}</span>
              <button class="guide-go" @click="$router.push(s.path)">去这一步 →</button>
            </div>
            <div class="guide-desc">{{ s.desc }}</div>
          </div>
        </div>
      </div>
    </div>

    <!-- 两栏布局 -->
    <div class="content-row">
      <!-- 右栏: 成本结构 -->
      <div class="panel">
        <h3 class="panel-title">成本结构分析</h3>
        <div class="cost-bars">
          <div class="cost-bar-row" v-for="(val, name) in costBreakdown" :key="name">
            <span class="cost-name">{{ name }}</span>
            <div class="cost-bar-track">
              <div class="cost-bar-fill" :style="{ width: costPct(name) + '%', background: costColors[name] }"></div>
            </div>
            <span class="cost-val">{{ val }} ₽</span>
          </div>
        </div>
        <div class="cost-total">总成本:  {{ totalCost }} ₽ | 总营收:  {{ totalRevenue }} ₽</div>
      </div>
    </div>

    <!-- 品类销售排行 -->
    <div class="panel" v-if="categoryRanking.length">
      <h3 class="panel-title">品类利润排行</h3>
      <div class="category-grid">
        <div class="category-item" v-for="cat in categoryRanking.slice(0, 6)" :key="cat.name">
          <div class="cat-header">
            <span class="cat-name">{{ cat.name }}</span>
            <span class="cat-margin" :class="cat.margin_pct > 20 ? 'text-green' : 'text-yellow'">{{ cat.margin_pct }}%</span>
          </div>
          <div class="cat-bar-track">
            <div class="cat-bar-fill" :style="{ width: catMaxPct(cat.profit) + '%' }"></div>
          </div>
          <div class="cat-stats">
            <span>{{ cat.count }}件</span>
            <span>{{ cat.profit }}₽ 利润</span>
          </div>
        </div>
      </div>
    </div>

    <!-- 利润率Top商品 + 最近活动时间线 -->
    <div class="content-row">
      <div class="panel">
        <h3 class="panel-title">利润率TOP</h3>
        <div class="top-list" v-if="topProducts.length">
          <div class="top-item" v-for="p in topProducts" :key="p.id">
            <span class="top-title">{{ p.title }}</span>
            <span class="top-margin" :class="p.margin > 25 ? 'text-green' : 'text-yellow'">{{ p.margin }}%</span>
          </div>
        </div>
        <div v-else class="panel-empty">暂无数据</div>
      </div>

      <div class="panel">
        <h3 class="panel-title">最近活动</h3>
        <div class="timeline" v-if="activities.length">
          <div class="timeline-item" v-for="(a, i) in activities.slice(0, 8)" :key="i">
            <div class="timeline-dot"></div>
            <div class="timeline-content">
              <span class="timeline-action">{{ a.action }}</span>
              <span class="timeline-time">{{ formatTime(a.time) }}</span>
            </div>
          </div>
        </div>
        <div v-else class="panel-empty">暂无活动记录</div>
      </div>
    </div>

    <!-- 快捷操作 -->
    <div class="quick-actions">
      <div class="action-card" v-for="action in quickActions" :key="action.path" @click="$router.push(action.path)">
        <div class="action-title">{{ action.title }}</div>
        <div class="action-desc">{{ action.desc }}</div>
      </div>
    </div>
  </div>
</template>

<script>
import axios from 'axios'
import ConfigStatusBar from '../components/ConfigStatusBar.vue'

export default {
  name: 'Dashboard',
  components:  { ConfigStatusBar },
  data() {
    return {
      kpis: [
        { label: '商品总数', value: 0, color: '#4fc3f7', sub: '' },
        { label: '预估总利润', value: '0 ₽', color: '#10b981', sub: '' },
        { label: '平均利润率', value: '0%', color: '#f59e0b', sub: '' },
        { label: '已上架商品', value: 0, color: '#8b5cf6', sub: '' },
      ],
      funnel: [],
      costBreakdown:  {},
      totalCost: 0,
      totalRevenue: 0,
      categoryRanking: [],
      topProducts: [],
      activities: [],
      costColors:  {
        '进货成本': '#ef4444',
        '物流费用': '#f59e0b',
        '平台佣金': '#3b82f6',
        '广告支出': '#6366f1',
        '退货损耗': '#8b5cf6',
      },
      quickActions: [
        { title: '1688选品', desc: '搜索采集货源', path: '/sourcing' },
        { title: '轻小件选品', desc: '智能扫描选品', path: '/lightweight' },
        { title: 'AI 工作台', desc: '关键词/分析/文案/图片处理', path: '/ai-workbench' },
        { title: 'Ozon上架', desc: '批量发布', path: '/listing' },
        { title: '利润分析', desc: 'P&L明细', path: '/profit' },
        { title: '商品诊断', desc: '健康检查', path: '/diagnosis' },
        { title: '系统设置', desc: '配置管理', path: '/settings' },
      ],
      pipelineSteps: [
        { name: '选品采集', path: '/sourcing', desc: '在「1688选品」搜货源，一键入库。也可走「轻小件选品」智能扫描。' },
        { name: '商品库', path: '/products', desc: '所有商品在此管理，每行都能看到流水线进度和「下一步」按钮。' },
        { name: 'AI 工作台', path: '/ai-workbench', desc: '在 AI 工作台做关键词、产品分析、场景图、文案和标签处理。' },
        { name: 'AI 生图', path: '/ai-workbench', desc: '在 AI 工作台完成商品图生成与上传 OSS。' },
        { name: 'Ozon上架', path: '/listing', desc: '核对类目、属性、利润后一键发布。上架后系统轮询 Ozon 确认真实结果。' },
      ],
    }
  },
  async mounted() {
    try {
      // 旧API: 基础统计
      const statsRes = await axios.get('/api/products/stats/summary')
      const s = statsRes.data
      this.kpis[0].value = s.total || 0
      this.kpis[3].value = s.listed || 0

      // 新API: 运营分析看板
      const dashRes = await axios.get('/api/analytics/dashboard')
      const d = dashRes.data

      // 利润卡片
      this.kpis[1].value = this.formatMoney(d.profit_summary?.total_profit_rub || 0) + ' ₽'
      this.kpis[1].sub = '≈ ¥' + this.formatMoney(d.profit_summary?.total_profit_cny || 0)
      this.kpis[2].value = (d.profit_summary?.avg_margin_pct || 0) + '%'

      // 漏斗
      this.funnel = d.funnel || []

      // 成本结构
      this.costBreakdown = d.cost_breakdown || {}
      this.totalCost = Object.values(this.costBreakdown).reduce((a, b) => a + b, 0)
      this.totalRevenue = d.profit_summary?.total_revenue_rub || 0

      // 品类排行
      this.categoryRanking = d.category_ranking || []

      // Top利润率商品
      this.topProducts = d.top_margin_products || []

      // 活动时间线
      this.activities = d.activity_timeline || []

    } catch (e) {
      console.log('分析引擎加载中，使用基础数据', e)
      try {
        const statsRes = await axios.get('/api/products/stats/summary')
        this.kpis[0].value = statsRes.data.total || 0
        this.kpis[3].value = statsRes.data.listed || 0
        this.kpis[1].value = '0 ₽'
        this.kpis[2].value = '0%'
      } catch (e2) {
        console.log('后端离线')
      }
    }
  },
  methods:  {
    funnelWidth(i) {
      const max = Math.max(...this.funnel.map(f => f.count), 1)
      const pct = (this.funnel[i].count / max) * 100
      return Math.min(100, Math.max(20, pct)) + '%'
    },
    costPct(name) {
      if (!this.totalCost) return 0
      return ((this.costBreakdown[name] || 0) / this.totalCost) * 100
    },
    catMaxPct(profit) {
      const max = Math.max(...this.categoryRanking.map(c => c.profit), 1)
      return (profit / max) * 100
    },
    formatMoney(v) {
      return v >= 1000 ? (v / 1000).toFixed(1) + 'K' : Math.round(v)
    },
    formatTime(t) {
      if (!t) return ''
      return t.substring(0, 19).replace('T', ' ')
    },
  },
  computed:  {
    funnelRate() {
      const first = this.funnel[0]?.count || 1
      const last = this.funnel[3]?.count || 0
      if (first === 0) return 0
      return (last / first * 100).toFixed(1)
    }
  }
}
</script>

<style scoped>
/* KPI行 */
.kpi-row {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 16px;
  margin-bottom: 24px;
}
.kpi-card {
  background: #ffffff;
  border: 1px solid #e5e7eb;
  border-radius: 12px;
  padding: 18px 20px;
  border-left-width: 3px;
}
.kpi-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 10px;
}
.kpi-label { font-size: 13px; color: #374151; }
.kpi-value { font-size: 26px; font-weight: 700; color: #1f2937; }
.kpi-sub { font-size: 12px; color: #374151; margin-top: 4px; }

/* 两列 */
.content-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 20px;
  margin-bottom: 24px;
}

/* 面板 */
.panel {
  background: #ffffff;
  border: 1px solid #e5e7eb;
  border-radius: 12px;
  padding: 20px;
  margin-bottom: 24px;
}
.panel-title { font-size: 15px; font-weight: 600; color: #374151; margin-bottom: 16px; }
.panel-empty { text-align: center; color: #374151; padding: 30px 0; font-size: 13px; }

/* 操作流程指引 */
.pipeline-guide { margin-bottom: 24px; }
.guide-steps { display: flex; flex-direction: column; gap: 12px; }
.guide-step { display: flex; gap: 14px; align-items: flex-start; }
.guide-no {
  width: 30px; height: 30px; border-radius: 50%;
  background: rgba(59, 130, 246, 0.16); color: #3b82f6;
  font-size: 15px; font-weight: 700; flex-shrink: 0;
  display: inline-flex; align-items: center; justify-content: center;
}
.guide-body { flex: 1; }
.guide-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px; }
.guide-name { font-size: 15px; font-weight: 600; color: #1f2937; }
.guide-go {
  background: rgba(59, 130, 246, 0.12); color: #3b82f6;
  border: 1px solid rgba(59, 130, 246, 0.3); border-radius: 6px;
  padding: 5px 12px; font-size: 12px; cursor: pointer; transition: all 0.2s;
}
.guide-go:hover { background: rgba(59, 130, 246, 0.22); }
.guide-desc { font-size: 13px; color: #374151; line-height: 1.5; }

/* 漏斗 */
.funnel { display: flex; flex-direction: column; gap: 6px; align-items: center; }
.funnel-stage { margin-bottom: 2px; }
.funnel-bar {
  display: flex; justify-content: space-between; align-items: center;
  padding: 8px 14px; border-radius: 8px; min-width: 100px;
}
.funnel-label { font-size: 13px; color: #fff; font-weight: 600; }
.funnel-count { font-size: 16px; font-weight: 700; color: #fff; }
.funnel-legend {
  display: flex; justify-content: space-between;
  font-size: 12px; color: #374151; margin-top: 10px;
}
.funnel-rate { color: #0284c7; }

/* 成本结构 */
.cost-bars { display: flex; flex-direction: column; gap: 10px; }
.cost-bar-row { display: flex; align-items: center; gap: 10px; }
.cost-name { width: 70px; font-size: 12px; color: #374151; text-align: right; flex-shrink: 0; }
.cost-bar-track { flex: 1; height: 20px; background: #ffffff; border-radius: 4px; overflow: hidden; }
.cost-bar-fill { height: 100%; border-radius: 4px; transition: width 0.5s ease; }
.cost-val { width: 80px; font-size: 13px; color: #1f2937; text-align: right; flex-shrink: 0; font-variant-numeric: tabular-nums; }
.cost-total { text-align: right; font-size: 12px; color: #374151; margin-top: 12px; }

/* 品类排行 */
.category-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; }
.category-item { padding: 12px; background: #ffffff; border-radius: 8px; }
.cat-header { display: flex; justify-content: space-between; margin-bottom: 6px; }
.cat-name { font-size: 13px; color: #1f2937; }
.cat-margin { font-size: 13px; font-weight: 600; }
.text-green { color: #10b981; }
.text-yellow { color: #f59e0b; }
.cat-bar-track { height: 6px; background: #ffffff; border-radius: 3px; margin-bottom: 6px; overflow: hidden; }
.cat-bar-fill { height: 100%; background: linear-gradient(90deg, #6366f1, #8b5cf6); border-radius: 3px; }
.cat-stats { display: flex; justify-content: space-between; font-size: 11px; color: #374151; }

/* Top列表 */
.top-list { display: flex; flex-direction: column; gap: 8px; }
.top-item { display: flex; justify-content: space-between; align-items: center; padding: 8px 12px; background: #ffffff; border-radius: 6px; }
.top-title { font-size: 13px; color: #1f2937; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; flex: 1; }
.top-margin { font-size: 14px; font-weight: 600; margin-left: 12px; }

/* 时间线 */
.timeline { display: flex; flex-direction: column; gap: 10px; }
.timeline-item { display: flex; gap: 10px; align-items: flex-start; }
.timeline-dot {
  width: 8px; height: 8px; border-radius: 50%; background: #4fc3f7;
  margin-top: 4px; flex-shrink: 0;
}
.timeline-content { display: flex; justify-content: space-between; flex: 1; }
.timeline-action { font-size: 12px; color: #374151; }
.timeline-time { font-size: 11px; color: #374151; }

/* 快捷操作 */
.quick-actions {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 16px;
}
.action-card {
  background: #ffffff;
  border: 1px solid #e5e7eb;
  border-radius: 12px;
  padding: 20px 16px;
  cursor: pointer;
  transition: all 0.2s;
  text-align: center;
}
.action-card:hover {
  border-color: #4fc3f7;
  background: rgba(59, 130, 246, 0.08);
  transform: translateY(-2px);
}
.action-title { font-size: 14px; font-weight: 600; color: #1f2937; margin-bottom: 4px; }
.action-desc { font-size: 12px; color: #374151; }
</style>
