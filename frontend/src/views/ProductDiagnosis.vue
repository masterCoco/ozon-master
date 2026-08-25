<template>
  <div class="diagnosis-page">
    <div class="page-header">
      <h2>商品健康诊断</h2>
      <div class="health-bar-wrap">
        <div class="health-bar">
          <div class="health-fill green" :style="{ width: healthPct + '%' }"></div>
          <div class="health-fill yellow" :style="{ width: warningPct + '%' }"></div>
          <div class="health-fill red" :style="{ width: criticalPct + '%' }"></div>
        </div>
        <div class="health-legend">
          <span class="dot-green"></span> 健康 {{ summary.healthy }}
          <span class="dot-yellow"></span> 需关注 {{ summary.warning }}
          <span class="dot-red"></span> 严重 {{ summary.critical }}
          <span class="health-score">健康度:  {{ summary.health_score }}%</span>
        </div>
      </div>
    </div>

    <!-- 问题类型统计 -->
    <div class="issue-tags" v-if="Object.keys(issueStats).length">
      <span class="issue-tag" v-for="(count, name) in issueStats" :key="name">
        {{ name }} ×{{ count }}
      </span>
    </div>

    <!-- 严重问题 -->
    <div class="panel panel-red" v-if="redAlerts.length">
      <h3 class="panel-title">严重问题 ({{ redAlerts.length }})</h3>
      <div class="alert-list">
        <div class="alert-item" v-for="item in redAlerts" :key="item.id">
          <div class="alert-header">
            <span class="alert-title">{{ item.title_cn }}</span>
            <span class="status-tag" :class="statusClassMap[item.status]">{{ statusMap[item.status] }}</span>
          </div>
          <div class="alert-body">
            <div class="alert-issue" v-for="(issue, j) in item.issues" :key="j" :class="issue.severity">
              <span class="issue-icon">{{ issue.severity === 'red' ? '严重' : '警告' }}</span>
              <span class="issue-msg">{{ issue.message }}</span>
              <a v-if="issue.action_url" :href="'#' + issue.action_url" class="issue-action">{{ issue.action }}</a>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- 需关注 -->
    <div class="panel panel-yellow" v-if="yellowAlerts.length">
      <h3 class="panel-title">需要关注 ({{ yellowAlerts.length }})</h3>
      <div class="alert-list">
        <div class="alert-item" v-for="item in yellowAlerts" :key="item.id">
          <div class="alert-header">
            <span class="alert-title">{{ item.title_cn }}</span>
            <span class="status-tag" :class="statusClassMap[item.status]">{{ statusMap[item.status] }}</span>
          </div>
          <div class="alert-body">
            <div class="alert-issue" v-for="(issue, j) in item.issues" :key="j" :class="issue.severity">
              <span class="issue-icon">{{ issue.severity === 'red' ? '严重' : '警告' }}</span>
              <span class="issue-msg">{{ issue.message }}</span>
              <a v-if="issue.action_url" :href="'#' + issue.action_url" class="issue-action">{{ issue.action }}</a>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- 健康商品 -->
    <div class="panel panel-green" v-if="greenItems.length">
      <h3 class="panel-title">健康商品 ({{ summary.healthy }})</h3>
      <div class="green-grid">
        <div class="green-item" v-for="item in greenItems" :key="item.id">
          <span class="gi-title">{{ item.title_cn }}</span>
          <span class="status-tag" :class="statusClassMap[item.status]">{{ statusMap[item.status] }}</span>
        </div>
      </div>
    </div>

    <!-- 空状态 -->
    <div v-if="summary.total === 0" class="empty-state">
      <div>还没有商品，<a href="#/sourcing">去选品</a>开始吧！</div>
    </div>
  </div>
</template>

<script>
import axios from 'axios'

export default {
  name: 'ProductDiagnosis',
  data() {
    return {
      summary:  { total: 0, healthy: 0, warning: 0, critical: 0, health_score: 0 },
      redAlerts: [],
      yellowAlerts: [],
      greenItems: [],
      issueStats:  {},
      statusMap:  { draft: '待 AI', optimized: '待补字段', listed: '已上架', archived: '已归档' },
      statusClassMap:  {
        draft: 'status-draft',
        optimized: 'status-fill-fields',
        listed: 'status-listed',
        archived: 'status-archived',
      },
    }
  },
  async mounted() {
    try {
      const res = await axios.get('/api/analytics/diagnosis')
      this.summary = res.data.summary
      this.redAlerts = res.data.red_alerts || []
      this.yellowAlerts = res.data.yellow_alerts || []
      this.greenItems = res.data.green_items || []
      this.issueStats = res.data.issue_stats || {}
    } catch (e) {
      console.error('诊断加载失败', e)
    }
  },
  computed:  {
    healthPct() {
      if (!this.summary.total) return 0
      return (this.summary.healthy / this.summary.total) * 100
    },
    warningPct() {
      if (!this.summary.total) return 0
      return (this.summary.warning / this.summary.total) * 100
    },
    criticalPct() {
      if (!this.summary.total) return 0
      return (this.summary.critical / this.summary.total) * 100
    },
  }
}
</script>

<style scoped>
.page-header {
  margin-bottom: 16px;
}
.page-header h2 {
  font-size: 20px; font-weight: 700; color: #1f2937; margin-bottom: 12px;
}

/* 健康条 */
.health-bar-wrap { margin-bottom: 16px; }
.health-bar {
  height: 24px; border-radius: 6px; background: #ffffff;
  display: flex; overflow: hidden;
}
.health-fill { height: 100%; transition: width 0.5s ease; }
.health-fill.green { background: #10b981; }
.health-fill.yellow { background: #f59e0b; }
.health-fill.red { background: #ef4444; }

.health-legend {
  display: flex; gap: 16px; align-items: center;
  margin-top: 8px; font-size: 12px; color: #374151;
}
.dot-green, .dot-yellow, .dot-red {
  width: 10px; height: 10px; border-radius: 50%; display: inline-block;
}
.dot-green { background: #10b981; }
.dot-yellow { background: #f59e0b; }
.dot-red { background: #ef4444; }
.health-score { margin-left: auto; font-weight: 600; color: #0284c7; }

/* 问题标签 */
.issue-tags {
  display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 16px;
}
.issue-tag {
  padding: 4px 12px; border-radius: 12px; font-size: 12px;
  background: rgba(239, 68, 68, 0.1); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.2);
}

/* 面板 */
.panel {
  background: #ffffff;
  border: 1px solid #e5e7eb;
  border-radius: 12px;
  padding: 20px;
  margin-bottom: 20px;
}
.panel-red { border-left: 3px solid #ef4444; }
.panel-yellow { border-left: 3px solid #f59e0b; }
.panel-green { border-left: 3px solid #10b981; }
.panel-title { font-size: 15px; font-weight: 600; color: #374151; margin-bottom: 14px; }

/* 告警列表 */
.alert-list { display: flex; flex-direction: column; gap: 12px; }
.alert-item { padding: 12px; background: #ffffff; border-radius: 8px; }
.alert-header { display: flex; justify-content: space-between; margin-bottom: 8px; }
.alert-title { font-size: 14px; font-weight: 600; color: #1f2937; }

.status-tag {
  padding: 2px 8px; border-radius: 10px; font-size: 11px; font-weight: 600;
}
.status-draft { background: #ffffff; color: #374151; }
.status-fill-fields { background: rgba(59, 130, 246, 0.15); color: #3b82f6; }
.status-listed { background: rgba(16, 185, 129, 0.15); color: #10b981; }
.status-archived { background: #ffffff; color: #374151; }

.alert-body { display: flex; flex-direction: column; gap: 6px; }
.alert-issue {
  display: flex; align-items: center; gap: 8px; padding: 6px 10px;
  border-radius: 6px; font-size: 12px;
}
.alert-issue.red { background: rgba(239, 68, 68, 0.08); }
.alert-issue.yellow { background: rgba(245, 158, 11, 0.06); }
.issue-icon { flex-shrink: 0; font-size: 11px; font-weight: 700; }
.issue-msg { flex: 1; color: #374151; }
.issue-action {
  color: #0284c7; text-decoration: none; flex-shrink: 0;
  padding: 2px 8px; border: 1px solid rgba(59, 130, 246, 0.3); border-radius: 4px;
}
.issue-action:hover { background: rgba(59, 130, 246, 0.1); }

/* 健康商品网格 */
.green-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; }
.green-item {
  padding: 10px; background: #ffffff; border-radius: 6px;
  display: flex; justify-content: space-between; align-items: center;
}
.gi-title { font-size: 13px; color: #374151; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

.empty-state {
  text-align: center; color: #374151; padding: 60px 0;
}
</style>
