<template>
  <div class="profit-page">
    <div class="page-header">
      <h2>利润分析中心（v2公式）</h2>
      <div class="header-summary">
        <span class="summary-item">商品数: <b>{{ overall.total_products }}</b></span>
        <span class="summary-item">总成本: <b>{{ fmt(overall.total_cost_rub) }} </b></span>
        <span class="summary-item">总营收: <b>{{ fmt(overall.total_revenue_rub) }} &#8381;</b></span>
        <span class="summary-item" :class="overall.total_profit_rub > 0 ? 'text-green' : 'text-red'">
          总利润: <b>{{ fmt(overall.total_profit_rub) }} &#8381;</b>
        </span>
        <span class="summary-item">平均利润率: <b>{{ overall.avg_margin_pct }}%</b></span>
        <span class="summary-item">盈利商品: <b>{{ overall.profitable_count }}/{{ overall.total_products }}</b></span>
      </div>
    </div>

    <!-- 公式说明 -->
    <div class="formula-bar">
      <span>公式：成本价 = 进货价 + 每件运费 + 运费(起运价+重量&times;费率%)</span>
      <span class="sep">|</span>
      <span>售价 = 成本价 &divide; (1 - 利润率% - 佣金% - 退货% - 优惠券% - 推广%)</span>
      <span class="sep">|</span>
      <router-link to="/settings" class="link">调整参数</router-link>
    </div>

    <!-- 品类利润分布 -->
    <div class="panel" v-if="categorySummary.length">
      <h3 class="panel-title">品类利润对比</h3>
      <div class="cat-table-wrap">
        <table class="cat-table">
          <thead>
            <tr>
              <th>品类</th>
              <th>商品数</th>
              <th>总成本(元)</th>
              <th>总营收(&#8381;)</th>
              <th>总利润(&#8381;)</th>
              <th>平均利润率</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="cat in categorySummary" :key="cat.category">
              <td>{{ cat.category }}</td>
              <td>{{ cat.count }}</td>
              <td>{{ fmt(cat.total_cost) }}</td>
              <td>{{ fmt(cat.total_revenue) }} &#8381;</td>
              <td :class="cat.total_profit > 0 ? 'text-green' : 'text-red'">{{ fmt(cat.total_profit) }} &#8381;</td>
              <td>
                <span class="margin-badge" :class="cat.avg_margin > 20 ? 'green' : cat.avg_margin > 10 ? 'yellow' : 'red'">
                  {{ cat.avg_margin }}%
                </span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- 商品明细表 — v2 公式列 -->
    <div class="panel">
      <h3 class="panel-title">商品利润明细 (TOP 100)</h3>
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>商品</th>
              <th>进货<br/>(元)</th>
              <th>重量<br/>(g)</th>
              <th>每件运费<br/>(元)</th>
              <th>运费<br/>(元)</th>
              <th>成本价<br/>(元)</th>
              <th>佣金<br/>(%)</th>
              <th>退货<br/>(%)</th>
              <th>优惠券<br/>(%)</th>
              <th>推广<br/>(%)</th>
              <th>利润率<br/>(%)</th>
              <th>P售价<br/>(&#8381;)</th>
              <th>利润<br/>(&#8381;)</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in items" :key="item.id">
              <td class="title-cell">{{ item.title_cn }}</td>
              <td>{{ item.cost_cny }}</td>
              <td>{{ item.weight_g }}</td>
              <td>{{ item.per_item_freight }}</td>
              <td>{{ item.weight_freight }}</td>
              <td class="font-bold">{{ item.cost_price_cny }}</td>
              <td>--</td>
              <td>--</td>
              <td>--</td>
              <td>--</td>
              <td>
                <span class="margin-badge" :class="item.margin_pct > 25 ? 'green' : item.margin_pct > 15 ? 'yellow' : 'red'">
                  {{ item.margin_pct }}%
                </span>
              </td>
              <td class="font-bold">{{ fmt(item.selling_price_rub) }} &#8381;</td>
              <td :class="item.gross_profit_rub > 0 ? 'text-green' : 'text-red'">{{ fmt(item.gross_profit_rub) }} &#8381;</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-if="!items.length" class="empty-state">暂无商品数据</div>
    </div>

    <!-- 导出按钮 -->
    <div class="footer-actions">
      <button class="btn btn-secondary" @click="exportData">导出Excel</button>
    </div>
  </div>
</template>

<script>
import axios from 'axios'

export default {
  name: 'ProfitAnalysis',
  data() {
    return {
      overall:  { total_products: 0, total_cost_rub: 0, total_revenue_rub: 0, total_profit_rub: 0, avg_margin_pct: 0, profitable_count: 0, loss_count: 0 },
      categorySummary: [],
      items: [],
    }
  },
  async mounted() {
    try {
      const res = await axios.get('/api/analytics/profit')
      this.overall = res.data.overall
      this.categorySummary = res.data.category_summary
      this.items = res.data.items
    } catch (e) {
      console.error('利润分析加载失败', e)
    }
  },
  methods:  {
    fmt(v) {
      if (v == null) return '0'
      return v >= 1000 ? (v / 1000).toFixed(1) + 'K' : Math.round(v).toString()
    },
    exportData() {
      window.open('/api/export/products', '_blank')
    }
  }
}
</script>

<style scoped>
.page-header { margin-bottom: 16px; }
.page-header h2 { font-size: 20px; font-weight: 700; color: #1f2937; margin-bottom: 10px; }
.header-summary { display: flex; flex-wrap: wrap; gap: 16px; }
.summary-item { font-size: 13px; color: #374151; }
.summary-item b { color: #1f2937; font-size: 15px; }

.formula-bar {
  background: rgba(59, 130, 246, 0.06); border: 1px solid rgba(59, 130, 246, 0.15);
  border-radius: 8px; padding: 10px 16px; margin-bottom: 18px;
  font-size: 12.5px; color: #374151; display: flex; align-items: center; gap: 8px; flex-wrap: wrap;
}
.formula-bar .sep { color: #6b7280; }
.formula-bar .link { color: #0284c7; text-decoration: none; font-weight: 600; }
.formula-bar .link:hover { text-decoration: underline; }

.panel {
  background: #ffffff;
  border: 1px solid #e5e7eb;
  border-radius: 12px;
  padding: 20px;
  margin-bottom: 20px;
}
.panel-title { font-size: 15px; font-weight: 600; color: #374151; margin-bottom: 14px; }

/* 品类表 */
.cat-table-wrap { overflow-x: auto; }
.cat-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.cat-table th { text-align: center; padding: 10px 14px; color: #374151; font-weight: 600; border-bottom: 2px solid #d1d5db; white-space: nowrap; background: #f9fafb; }
.cat-table th:first-child { text-align: left; }
.cat-table td { padding: 10px 14px; border-bottom: 1px solid #f3f4f6; color: #374151; text-align: center; vertical-align: middle; }
.cat-table td:first-child { text-align: left; font-weight: 500; }

/* 明细表 */
.table-wrap { overflow-x: auto; -webkit-overflow-scrolling: touch; }
.data-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
  min-width: 1100px;
  table-layout: fixed;
}
.data-table th {
  text-align: center;
  padding: 10px 8px;
  color: #374151;
  font-weight: 600;
  border-bottom: 2px solid #d1d5db;
  white-space: nowrap;
  background: #f9fafb;
}
.data-table th:first-child { text-align: left; width: 22%; }
.data-table th:nth-child(2), .data-table th:nth-child(3),
.data-table th:nth-child(4), .data-table th:nth-child(5),
.data-table th:nth-child(6) { text-align: right; width: 7%; }
.data-table th:nth-child(7), .data-table th:nth-child(8),
.data-table th:nth-child(9), .data-table th:nth-child(10) { text-align: center; width: 6%; }
.data-table th:nth-child(11) { text-align: center; width: 7%; }
.data-table th:nth-child(12), .data-table th:nth-child(13) { text-align: right; width: 8%; }

.data-table td {
  padding: 9px 8px;
  border-bottom: 1px solid #f3f4f6;
  color: #374151;
  white-space: nowrap;
  vertical-align: middle;
}
.data-table td:first-child { text-align: left; }
.data-table td:nth-child(2), .data-table td:nth-child(3),
.data-table td:nth-child(4), .data-table td:nth-child(5),
.data-table td:nth-child(6) { text-align: right; font-variant-numeric: tabular-nums; }
.data-table td:nth-child(7), .data-table td:nth-child(8),
.data-table td:nth-child(9), .data-table td:nth-child(10),
.data-table td:nth-child(11) { text-align: center; }
.data-table td:nth-child(12), .data-table td:nth-child(13) { text-align: right; font-variant-numeric: tabular-nums; }

.title-cell { max-width: 220px; overflow: hidden; text-overflow: ellipsis; }

.font-bold { font-weight: 600; }

.text-green { color: #10b981; }
.text-red { color: #ef4444; }

.margin-badge { padding: 2px 8px; border-radius: 8px; font-size: 11px; font-weight: 700; }
.margin-badge.green { background: rgba(16, 185, 129, 0.12); color: #10b981; }
.margin-badge.yellow { background: rgba(245, 158, 11, 0.12); color: #f59e0b; }
.margin-badge.red { background: rgba(239, 68, 68, 0.12); color: #ef4444; }

.empty-state { text-align: center; color: #374151; padding: 40px 0; }

.footer-actions { display: flex; gap: 12px; margin-top: 8px; }
.btn { padding: 10px 20px; border: none; border-radius: 8px; font-size: 14px; cursor: pointer; font-weight: 600; transition: all 0.2s; }
.btn-secondary { background: #ffffff; color: #374151; border: 1px solid #e5e7eb; }
.btn-secondary:hover { border-color: #4fc3f7; color: #fff; }
</style>
