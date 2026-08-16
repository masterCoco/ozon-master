<template>
  <div class="auto-sourcing">
    <!-- Zone A · 任务配置区 -->
    <section class="zone">
      <div class="zone-header">
        <span class="zone-title">选品任务</span>
        <div class="zone-header-right">
          <div class="filter-group">
            <button v-for="f in taskFilters" :key="f.value" :class="['filter-btn', { active: taskFilter === f.value }]" @click="taskFilter = f.value">
              {{ f.label }}
            </button>
          </div>
          <button class="btn-batch" @click="openNewTask">新建任务</button>
        </div>
      </div>

      <!-- 任务列表 Loading -->
      <div v-if="taskLoading" class="loading-state">
        <div class="spinner"></div>
        <span>任务加载中...</span>
      </div>
      <!-- 任务列表 Error -->
      <div v-else-if="taskError" class="zone-error">
        <span>任务加载失败</span>
        <button class="btn-text-link" @click="loadTasks">点击刷新</button>
      </div>
      <!-- 任务列表 Empty -->
      <div v-else-if="!filteredTasks.length" class="empty-state">
        <div class="empty-text">还没有选品任务，点「新建任务」配置关键词与评分卡</div>
      </div>
      <!-- 任务卡片行列表 -->
      <div v-else class="task-list">
        <div class="task-card" v-for="t in filteredTasks" :key="t.id">
          <div class="task-main">
            <div class="task-name">{{ t.name }}</div>
            <div class="task-meta">
              <span class="task-kw">关键词：{{ (t.keywords || []).join('、') || '—' }}</span>
              <span class="task-sep">·</span>
              <span>频率：{{ scheduleLabel(t.schedule_type) }}</span>
              <span class="task-sep">·</span>
              <span v-if="scorecard">阈值：≥{{ scorecard.candidate_threshold != null ? scorecard.candidate_threshold: '—' }}</span>
            </div>
            <div class="task-sources">
              <span class="badge badge-gray">Ozon 必开 · 锁</span>
              <span :class="['badge', healthAlibabaValid ? 'badge-blue' : 'badge-yellow']">1688比价：{{ healthAlibabaValid ? '已开启' : '已降级·种子库兜底' }}</span>
              <span :class="['badge', t.enabled ? 'badge-green' : 'badge-gray']">{{ t.enabled ? '启用' : '暂停' }}</span>
            </div>
          </div>
          <div class="task-actions">
            <button class="btn-action" :disabled="runningTaskId === t.id" @click="runTask(t.id)">
              {{ runningTaskId === t.id ? '扫描中…' : '立即扫描' }}
            </button>
            <button class="btn-action" @click="openEditTask(t)">编辑</button>
            <button class="btn-action" @click="toggleTask(t)">{{ t.enabled ? '暂停' : '启用' }}</button>
            <button class="btn-action btn-danger" @click="deleteTask(t)">删除</button>
          </div>
        </div>
      </div>
    </section>

    <!-- Zone C · 任务状态区 + 降级告警（放在候选表格上方） -->
    <section class="zone status-zone" v-if="selectedTask">
      <div class="status-row">
        <div class="status-item">
          <span class="status-label">上次运行</span>
          <span class="status-val">{{ selectedTask.last_run_at || '—' }}</span>
        </div>
        <div class="status-item">
          <span class="status-label">扫描商品</span>
          <span class="status-val">{{ selectedTask.total_candidates != null ? selectedTask.total_candidates: '—' }}</span>
        </div>
        <div class="status-item">
          <span class="status-label">候选数</span>
          <span class="status-val">{{ selectedTask.total_candidates != null ? selectedTask.total_candidates: '—' }}</span>
        </div>
        <button class="btn-primary-sm" :disabled="runningTaskId === selectedTask.id" @click="runTask(selectedTask.id)">
          {{ runningTaskId === selectedTask.id ? '扫描中…' : '立即扫描' }}
        </button>
      </div>
      <!-- 降级告警条（复用 Sourcing .real-task-hint 黄色样式） -->
      <div v-if="showDegraded" class="real-task-hint">
        已降级 · 种子库兜底（1688 真实比价不可用，利润按种子库估算，仅供参考）
      </div>
    </section>

    <!-- Zone B · 候选列表（核心） -->
    <section class="zone">
      <div class="zone-header">
        <span class="zone-title">候选商品</span>
        <div class="zone-header-right">
          <div class="filter-group">
            <button v-for="f in candFilters" :key="f.value" :class="['filter-btn', { active: candFilter === f.value }]" @click="candFilter = f.value">
              {{ f.label }}
            </button>
          </div>
          <div class="filter-group">
            <button v-for="t in tasks" :key="t.id" :class="['filter-btn', { active: selectedTaskId === t.id }]" @click="selectedTaskId = t.id">
              {{ t.name }}
            </button>
          </div>
          <span v-if="scorecard" class="threshold-hint">候选阈值 ≥{{ scorecard.candidate_threshold != null ? scorecard.candidate_threshold: '—' }}</span>
        </div>
      </div>

      <!-- 候选 Loading -->
      <div v-if="candLoading" class="loading-state">
        <div class="spinner"></div>
        <span>扫描结果加载中…</span>
      </div>
      <!-- 候选 Error -->
      <div v-else-if="candError" class="zone-error">
        <span>加载失败</span>
        <button class="btn-text-link" @click="loadCandidates">点击刷新</button>
      </div>
      <!-- 候选 Empty -->
      <div v-else-if="!candidates.length" class="empty-state">
        <div class="empty-text">该任务暂无候选商品，调低评分阈值或立即扫描</div>
      </div>
      <!-- 候选表格 -->
      <table class="data-table" v-else>
        <thead>
          <tr>
            <th>分数</th>
            <th>Ozon 商品名</th>
            <th>Ozon 价格</th>
            <th>Ozon 销量</th>
            <th>Ozon 评分</th>
            <th>1688 比价</th>
            <th>利润空间</th>
            <th>状态</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="c in sortedCandidates" :key="c.id" :class="{ 'row-dim': c.status === 'ignored' }">
            <td>
              <span v-if="c.score == null" class="badge badge-gray">--</span>
              <span v-else: class="['badge', scoreBadgeClass(c.score)]">{{ c.score }}</span>
            </td>
            <td>
              <a v-if="c.ozon_url" :href="c.ozon_url" target="_blank" class="ozon-title" :title="c.ozon_title">{{ c.ozon_title }}</a>
              <span v-else class="ozon-title" :title="c.ozon_title">{{ c.ozon_title }}</span>
            </td>
            <td class="price-cell">{{ c.ozon_price_rub != null ? c.ozon_price_rub + ' ₽' : '--' }}</td>
            <td class="price-cell">{{ c.ozon_sales != null ? formatSales(c.ozon_sales) : '--' }}</td>
            <td>{{ c.ozon_rating != null ? '评分 ' + c.ozon_rating: '--' }}</td>
            <td>
              <span v-if="c.price_1688_cny != null">¥{{ c.price_1688_cny }}<span v-if="c.supplier_1688" class="cmp-supplier"> · {{ c.supplier_1688 }}</span></span>
              <span v-else class="badge badge-gray">未比价</span>
            </td>
            <td>
              <span v-if="c.profit_margin == null" class="badge badge-gray">--</span>
              <span v-else-if="c.profit_margin < 0" class="badge badge-red">亏损</span>
              <span v-else: class="['badge', c.profit_margin >= 25 ? 'badge-green' : 'badge-yellow']">{{ c.profit_margin }}%</span>
            </td>
            <td>
              <span :class="['badge', statusClass(c.status)]">{{ statusLabel(c.status) }}</span>
            </td>
            <td>
              <div class="action-btns">
                <button class="btn-action btn-build" :disabled="c.status === 'converted'" @click="buildProduct(c)">建商品</button>
                <button v-if="c.status !== 'converted' && c.status !== 'ignored'" class="btn-action btn-subtle" @click="rejectCandidate(c)">忽略</button>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </section>

    <!-- 新建/编辑任务弹窗（复用 Products .modal-overlay/.modal-box） -->
    <div v-if="showTaskModal" class="modal-overlay" @click.self="showTaskModal = false">
      <div class="modal-box">
        <h3>{{ editingTask ? '编辑任务' : '新建选品任务' }}</h3>
        <div class="modal-body">
          <div class="form-row">
            <label class="form-label">任务名</label>
            <input v-model="form.name" class="search-input" placeholder="如：蓝牙耳机精选" />
          </div>
          <div class="form-row">
            <label class="form-label">关键词（逗号或空格分隔）</label>
            <input v-model="form.keywordsText" class="search-input" placeholder="蓝牙耳机, 无线耳机, 降噪耳机" />
          </div>
          <div class="form-row">
            <label class="form-label">扫描频率</label>
            <div class="price-mode">
              <label class="radio-label" :class="{ active: form.scheduleType === 'daily' }">
                <input type="radio" v-model="form.scheduleType" value="daily" /> 每日
              </label>
              <label class="radio-label" :class="{ active: form.scheduleType === 'hourly' }">
                <input type="radio" v-model="form.scheduleType" value="hourly" /> 每小时
              </label>
              <label class="radio-label" :class="{ active: form.scheduleType === 'custom' }">
                <input type="radio" v-model="form.scheduleType" value="custom" /> 自定义
              </label>
            </div>
            <input v-if="form.scheduleType === 'custom'" v-model="form.cron" class="search-input cron-input" placeholder="cron 表达式，如 0 9 * * *" />
          </div>
          <div class="form-row">
            <label class="form-label">评分阈值（全局配置，不可在任务级修改）</label>
            <div class="threshold-readonly">
              <span v-if="scorecard" class="threshold-val">≥ {{ scorecard.candidate_threshold != null ? scorecard.candidate_threshold: '—' }}</span>
              <span v-else class="threshold-val">—</span>
              <span class="threshold-tip">如需调整，请在「评分卡配置」中统一修改</span>
            </div>
          </div>
          <div class="form-row">
            <label class="form-label">数据源</label>
            <div class="source-row">
              <span class="badge badge-gray">Ozon 必开 · 锁</span>
              <span :class="['badge', healthAlibabaValid ? 'badge-blue' : 'badge-yellow']">1688 比价：{{ healthAlibabaValid ? '已开启' : '已降级·种子库兜底' }}</span>
            </div>
          </div>
          <div class="form-row" v-if="!editingTask">
            <label class="form-label">创建后状态</label>
            <div class="source-row">
              <button :class="['filter-btn', { active: form.enabled }]" @click="form.enabled = !form.enabled">
                {{ form.enabled ? '启用（按频率自动扫描）' : '暂停（仅手动扫描）' }}
              </button>
            </div>
          </div>
        </div>
        <div class="modal-actions">
          <button class="btn-cancel" @click="showTaskModal = false">取消</button>
          <button class="btn-confirm" @click="saveTask" :disabled="savingTask">
            {{ savingTask ? '保存中…' : '保存' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import axios from 'axios'
import { toast } from '../utils/toast'

export default {
  name: 'AutomationSourcing',
  data() {
    return {
      // Zone A 任务
      tasks: [],
      taskLoading: false,
      taskError: false,
      taskFilter: 'all',
      taskFilters: [
        { label: '全部', value: 'all' },
        { label: '启用', value: 'enabled' },
        { label: '暂停', value: 'paused' },
      ],
      // Zone B 候选
      candidates: [],
      candLoading: false,
      candError: false,
      candFilter: 'all',
      candFilters: [
        { label: '全部', value: 'all' },
        { label: '候选', value: 'candidate' },
        { label: '已建商品', value: 'converted' },
        { label: '已忽略', value: 'ignored' },
      ],
      selectedTaskId: null,
      // Zone C 状态
      runningTaskId: null,
      health: null,
      scorecard: null,
      // 弹窗
      showTaskModal: false,
      editingTask: null,
      savingTask: false,
      form: this.emptyForm(),
    }
  },
  computed:  {
    filteredTasks() {
      if (this.taskFilter === 'enabled') return this.tasks.filter(t => t.enabled)
      if (this.taskFilter === 'paused') return this.tasks.filter(t => !t.enabled)
      return this.tasks
    },
    selectedTask() {
      return this.tasks.find(t => t.id === this.selectedTaskId) || null
    },
    sortedCandidates() {
      // 默认按分数降序（score null 排末尾）
      return this.candidates.slice().sort((a, b) => {
        const sa = a.score == null ? -1: a.score
        const sb = b.score == null ? -1: b.score
        return sb - sa
      })
    },
    showDegraded() {
      if (this.selectedTask && this.selectedTask.status === 'degraded') return true
      if (this.health) {
        if (this.health.degraded) return true
        const al = this.health.alibaba
        if (al && al.status && al.status !== 'ok') return true
      }
      return false
    },
    healthAlibabaValid() {
      const al = this.health && this.health.alibaba
      return !!(al && al.valid)
    },
  },
  watch:  {
    selectedTaskId() { this.loadCandidates() },
    candFilter() { this.loadCandidates() },
  },
  async mounted() {
    await this.loadTasks()
    await this.loadCandidates()
    this.loadHealth()
    this.loadScorecard()
  },
  methods:  {
    emptyForm() {
      return {
        name: '',
        keywordsText: '',
        scheduleType: 'daily',
        cron: '',
        scoreThreshold: 70,
        enable1688: true,
        enabled: true,
      }
    },
    scheduleLabel(type) {
      return { daily: '每日', hourly: '每小时', custom: '自定义', manual: '手动' }[type] || type || '—'
    },
    scoreBadgeClass(score) {
      if (score >= 75) return 'badge-green'
      if (score >= 60) return 'badge-blue'
      return 'badge-gray'
    },
    statusClass(status) {
      const map = {
        scanned: 'badge-gray',
        candidate: 'badge-blue',
        converted: 'badge-green',
        ignored: 'badge-gray',
      }
      return map[status] || 'badge-gray'
    },
    statusLabel(status) {
      const map = {
        scanned: '已扫描',
        candidate: '候选',
        converted: '已建商品',
        ignored: '已忽略',
      }
      return map[status] || status || '—'
    },
    formatSales(num) {
      if (num >= 10000) return (num / 10000).toFixed(1) + '万'
      if (num >= 1000) return (num / 1000).toFixed(1) + 'k'
      return num
    },
    // ===== 数据加载 =====
    async loadTasks() {
      this.taskLoading = true
      this.taskError = false
      try {
        const res = await axios.get('/api/auto-sourcing/tasks')
        this.tasks = res.data.items || res.data || []
        if (!this.selectedTaskId && this.tasks.length) {
          const first = this.tasks.find(t => t.enabled) || this.tasks[0]
          this.selectedTaskId = first ? first.id: null
        }
      } catch (e) {
        this.taskError = true
        this.tasks = []
      }
      this.taskLoading = false
    },
    async loadCandidates() {
      this.candLoading = true
      this.candError = false
      try {
        const params = { sort: 'score' }
        if (this.selectedTaskId) params.task_id = this.selectedTaskId
        if (this.candFilter !== 'all') params.status = this.candFilter
        const res = await axios.get('/api/auto-sourcing/candidates', { params })
        this.candidates = res.data.items || res.data || []
      } catch (e) {
        this.candError = true
        this.candidates = []
      }
      this.candLoading = false
    },
    async loadHealth() {
      try {
        const res = await axios.get('/api/auto-sourcing/health')
        this.health = res.data
      } catch (e) {
        this.health = null
      }
    },
    async loadScorecard() {
      try {
        const res = await axios.get('/api/auto-sourcing/scorecard')
        this.scorecard = res.data
      } catch (e) {
        this.scorecard = null
      }
    },
    // ===== 任务操作 =====
    async runTask(id) {
      if (this.runningTaskId) return
      this.runningTaskId = id
      this.showToast('已触发扫描，稍后自动刷新候选', 'info')
      try {
        await axios.post(`/api/auto-sourcing/tasks/${id}/run`)
        this.pollTaskRun(id)
      } catch (e) {
        this.runningTaskId = null
        this.showToast('触发扫描失败：' + (e.response?.data?.detail || e.message), 'error')
      }
    },
    async pollTaskRun(id) {
      try {
        const res = await axios.get(`/api/auto-sourcing/tasks/${id}`)
        const t = res.data
        if (t.status === 'running') {
          setTimeout(() => this.pollTaskRun(id), 2000)
          return
        }
        this.runningTaskId = null
        if (t.status === 'failed') {
          this.showToast('扫描失败：' + (t.last_error || '未知错误'), 'error')
        } else {
          await this.loadCandidates()
          await this.loadTasks()
          this.showToast('扫描完成 · 候选已更新', 'success')
        }
      } catch (e) {
        this.runningTaskId = null
        this.showToast('查询扫描状态失败', 'error')
      }
    },
    async toggleTask(t) {
      try {
        await axios.patch(`/api/auto-sourcing/tasks/${t.id}`, { enabled: !t.enabled })
        this.showToast(t.enabled ? '已暂停' : '已启用', 'success')
        await this.loadTasks()
      } catch (e) {
        this.showToast('操作失败：' + (e.response?.data?.detail || e.message), 'error')
      }
    },
    async deleteTask(t) {
      if (!confirm(`确认删除任务「${t.name}」？该任务下的调度作业也会移除。`)) return
      try {
        await axios.delete(`/api/auto-sourcing/tasks/${t.id}`)
        this.showToast('已删除', 'success')
        if (this.selectedTaskId === t.id) this.selectedTaskId = null
        await this.loadTasks()
      } catch (e) {
        this.showToast('删除失败：' + (e.response?.data?.detail || e.message), 'error')
      }
    },
    // ===== 弹窗 =====
    openNewTask() {
      this.editingTask = null
      this.form = this.emptyForm()
      this.showTaskModal = true
    },
    openEditTask(t) {
      this.editingTask = t
      this.form = {
        name: t.name || '',
        keywordsText: (t.keywords || []).join('，'),
        scheduleType: t.schedule_type || 'daily',
        cron: (t.schedule_config && t.schedule_config.cron) || '',
        enabled: t.enabled !== false,
      }
      this.showTaskModal = true
    },
    async saveTask() {
      if (!this.form.name.trim()) {
        this.showToast('请填写任务名', 'warning')
        return
      }
      const keywords = this.form.keywordsText.split(/[,，\s]+/).map(s => s.trim()).filter(Boolean)
      if (!keywords.length) {
        this.showToast('请至少填写一个关键词', 'warning')
        return
      }
      const payload = {
        name: this.form.name.trim(),
        keywords,
        schedule_type: this.form.scheduleType,
        schedule_config: this.form.scheduleType === 'custom' ? { cron: this.form.cron } : {},
      }
      if (!this.editingTask) payload.enabled = this.form.enabled
      this.savingTask = true
      try {
        if (this.editingTask) {
          await axios.patch(`/api/auto-sourcing/tasks/${this.editingTask.id}`, payload)
          this.showToast('任务已更新', 'success')
        } else {
          const res = await axios.post('/api/auto-sourcing/tasks', payload)
          this.showToast('任务已创建', 'success')
          const newId = res.data?.id || res.data?.task_id
          if (newId && !this.selectedTaskId) this.selectedTaskId = newId
        }
        this.showTaskModal = false
        await this.loadTasks()
      } catch (e) {
        this.showToast('保存失败：' + (e.response?.data?.detail || e.message), 'error')
      }
      this.savingTask = false
    },
    // ===== 候选操作：建商品 / 忽略 =====
    async buildProduct(c) {
      // 走 convert 端点，保留后端 422 类目守卫（P0-4）：无类目不许静默建无类目商品
      try {
        const res = await axios.post(`/api/auto-sourcing/candidates/${c.id}/convert`, {})
        const newId = res.data?.product_id
        this.showToast(`已入库！${this.truncate(c.ozon_title, 20)}`, 'success')
        c.status = 'converted'
        const targetId = newId || 'latest'
        setTimeout(() => {
          this.$router.push({ path: '/products', query: { highlight: targetId } })
        }, 1200)
      } catch (e) {
        const code = e.response?.data?.code
        if (code === 42201) {
          // 类目未匹配：引导用户去商品库手动补类目（提供一次性类目输入重试）
          const input = prompt('类目未匹配。如需直接建商品，请填写 Ozon 类目 type_id（整数）；留空则仅去商品库手动补类目。')
          if (input && /^\d+$/.test(input.trim())) {
            try {
              const res2 = await axios.post(`/api/auto-sourcing/candidates/${c.id}/convert`, { ozon_type_id: Number(input.trim()) })
              const newId = res2.data?.product_id
              this.showToast(`已带类目入库！${this.truncate(c.ozon_title, 20)}`, 'success')
              c.status = 'converted'
              const targetId = newId || 'latest'
              setTimeout(() => {
                this.$router.push({ path: '/products', query: { highlight: targetId } })
              }, 1200)
              return
            } catch (e2) {
              this.showToast('带类目入库失败：' + (e2.response?.data?.detail || e2.message), 'error')
              return
            }
          }
          this.showToast('类目未匹配，请先到「商品库」为该候选补类目后再建商品', 'error')
          setTimeout(() => {
            this.$router.push({ path: '/products' })
          }, 1200)
          return
        }
        this.showToast('入库失败：' + (e.response?.data?.detail || e.message), 'error')
      }
    },
    async rejectCandidate(c) {
      try {
        await axios.post(`/api/auto-sourcing/candidates/${c.id}/reject`)
        c.status = 'ignored'
        this.showToast('已标记忽略', 'info')
      } catch (e) {
        this.showToast('忽略失败：' + (e.response?.data?.detail || e.message), 'error')
      }
    },
    truncate(str, n) {
      if (!str) return ''
      return str.length > n ? str.slice(0, n) + '…' : str
    },
    showToast(message, type = 'success') {
      const fn = toast[type] || toast.success
      fn(message)
    },
  },
}
</script>

<style scoped>
.auto-sourcing { display: flex; flex-direction: column; gap: 24px; }

.zone {
  background: #ffffff;
  border: 1px solid #e5e7eb;
  border-radius: 14px;
  padding: 20px;
}

.zone-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
  flex-wrap: wrap;
  gap: 12px;
}
.zone-header-right { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.zone-title { font-size: 16px; font-weight: 600; color: #1f2937; }

.filter-group { display: flex; gap: 4px; }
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

.btn-batch {
  padding: 8px 16px;
  background: rgba(59, 130, 246, 0.15);
  border: 1px solid #4fc3f7;
  border-radius: 8px;
  color: #0284c7;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}
.btn-batch:hover { background: rgba(59, 130, 246, 0.25); }

.threshold-hint {
  font-size: 12px;
  color: #374151;
  white-space: nowrap;
}

/* 任务卡片行 */
.task-list { display: flex; flex-direction: column; gap: 12px; }
.task-card {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
  padding: 14px 16px;
  background: #ffffff;
  border: 1px solid #e5e7eb;
  border-radius: 14px;
  transition: border-color 0.2s;
}
.task-card:hover { border-color: #4fc3f7; }
.task-main { flex: 1; min-width: 0; }
.task-name { font-size: 15px; font-weight: 600; color: #1f2937; margin-bottom: 6px; }
.task-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 13px;
  color: #374151;
  margin-bottom: 8px;
}
.task-kw { color: #374151; }
.task-sep { color: #374151; }
.task-sources { display: flex; gap: 6px; flex-wrap: wrap; }
.task-actions { display: flex; gap: 4px; flex-shrink: 0; }

/* 状态区 */
.status-zone { display: flex; flex-direction: column; gap: 12px; }
.status-row {
  display: flex;
  align-items: center;
  gap: 24px;
  flex-wrap: wrap;
}
.status-item { display: flex; flex-direction: column; gap: 2px; }
.status-label { font-size: 12px; color: #374151; }
.status-val { font-size: 15px; font-weight: 600; color: #1f2937; font-family: 'Monaco', 'Consolas', monospace; }

/* 降级告警（复用 Sourcing .real-task-hint 黄色） */
.real-task-hint {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 14px;
  background: rgba(255, 193, 7, 0.1);
  border: 1px solid rgba(255, 193, 7, 0.2);
  border-radius: 8px;
  font-size: 12px;
  color: #ffc107;
}

/* 表格 */
.data-table {
  width: 100%;
  border-collapse: collapse;
  background: #ffffff;
  border: 1px solid #e5e7eb;
  border-radius: 12px;
  overflow: hidden;
}
.data-table th {
  text-align: left;
  padding: 12px 14px;
  font-size: 13px;
  font-weight: 600;
  color: #374151;
  background: #ffffff;
  border-bottom: 1px solid #e5e7eb;
}
.data-table td {
  padding: 12px 14px;
  font-size: 13px;
  border-bottom: 1px solid #e5e7eb;
  vertical-align: top;
}
.data-table tr.row-dim { opacity: 0.5; }

.price-cell { font-weight: 600; font-family: 'Monaco', 'Consolas', monospace; white-space: nowrap; }
.ozon-title {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  color: #1f2937;
  text-decoration: none;
  line-height: 1.5;
  max-width: 280px;
}
a.ozon-title:hover { color: #0284c7; }
.cmp-supplier { color: #374151; }

/* 徽标（复用 Products .badge-* 取值） */
.badge { padding: 3px 10px; border-radius: 12px; font-size: 12px; font-weight: 600; white-space: nowrap; }
.badge-green { background: rgba(76, 175, 80, 0.15); color: #81c784; }
.badge-blue { background: rgba(59, 130, 246, 0.15); color: #0284c7; }
.badge-teal { background: rgba(29, 158, 117, 0.15); color: #1d9e75; border: 1px solid rgba(29, 158, 117, 0.3); }
.badge-yellow { background: rgba(255, 183, 77, 0.15); color: #ffb74d; }
.badge-gray { background: #ffffff; color: #374151; }
.badge-red { background: rgba(244, 67, 54, 0.15); color: #ef5350; }

/* 操作按钮（复用 Products .btn-action 取值） */
.action-btns { display: flex; gap: 4px; }
.btn-action {
  min-width: 40px;
  height: 28px;
  padding: 0 9px;
  border-radius: 8px;
  border: none;
  background: transparent;
  color: inherit;
  font-size: 12px;
  white-space: nowrap;
  cursor: pointer;
  transition: background 0.2s;
}
.btn-action:hover { background: rgba(59, 130, 246, 0.1); }
.btn-action:disabled { opacity: 0.5; cursor:not-allowed; }
.btn-danger:hover { background: rgba(244, 67, 54, 0.1); }
.btn-build { color: #0284c7; font-weight: 600; }
.btn-build:hover { background: rgba(59, 130, 246, 0.15); }
.btn-subtle { color: #374151; font-size: 11px; }
.btn-subtle:hover { background: #ffffff; }

.btn-primary-sm {
  padding: 10px 22px;
  background: linear-gradient(135deg, #4fc3f7, #29b6f6);
  border: none;
  border-radius: 12px;
  color: #9ca3af;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
  transition: opacity 0.2s, transform 0.1s;
}
.btn-primary-sm:hover { opacity: 0.9; }
.btn-primary-sm:active { transform: scale(0.97); }
.btn-primary-sm:disabled { opacity: 0.5; cursor:not-allowed; }

/* 加载 / 空 / 错误 */
.loading-state {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
  padding: 60px 0;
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

.empty-state { text-align: center; padding: 60px 0; color: #374151; }
.empty-text { font-size: 15px; }

.zone-error {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
  padding: 40px 0;
  color: #ef5350;
  font-size: 14px;
}
.btn-text-link {
  padding: 4px 12px;
  background: rgba(239, 83, 80, 0.12);
  border: 1px solid rgba(239, 83, 80, 0.3);
  border-radius: 6px;
  color: #ef5350;
  font-size: 12px;
  cursor: pointer;
}
.btn-text-link:hover { background: rgba(244, 67, 54, 0.2); }

/* 弹窗（复用 Products .modal-* 取值） */
.modal-overlay {
  position: fixed; top: 0; left: 0; right: 0; bottom: 0;
  background: rgba(0, 0, 0, 0.5);
  display: flex; align-items: center; justify-content: center;
  z-index: 300;
}
.modal-box {
  background: #ffffff;
  border: 1px solid #e5e7eb;
  border-radius: 16px;
  padding: 24px;
  width: 520px;
  max-width: 90vw;
  max-height: 90vh;
  overflow-y: auto;
}
.modal-box h3 { font-size: 16px; color: #1f2937; margin-bottom: 16px; }
.modal-body { margin-bottom: 20px; }
.form-row { margin-bottom: 16px; }
.form-label { display: block; font-size: 13px; color: #374151; margin-bottom: 8px; font-weight: 600; }

.search-input {
  width: 100%;
  padding: 12px 14px;
  background: #ffffff;
  border: 1px solid #e5e7eb;
  border-radius: 12px;
  color: #1f2937;
  font-size: 14px;
  outline: none;
  transition: border-color 0.2s, box-shadow 0.2s;
  box-sizing: border-box;
}
.search-input:focus {
  border-color: #4fc3f7;
  box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.15);
}
.search-input::placeholder { color: #374151; }
.cron-input { margin-top: 10px; }

.price-mode { display: flex; gap: 8px; }
.radio-label {
  flex: 1;
  padding: 10px;
  border-radius: 8px;
  border: 1px solid #e5e7eb;
  text-align: center;
  cursor: pointer;
  color: #374151;
  font-size: 13px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
}
.radio-label.active { border-color: #4fc3f7; color: #0284c7; background: rgba(59, 130, 246, 0.08); }

.threshold-row { display: flex; align-items: center; gap: 12px; }
.threshold-range {
  flex: 1;
  accent-color: #4fc3f7;
  height: 6px;
  cursor: pointer;
}
.threshold-num {
  width: 70px;
  padding: 8px 10px;
  background: #ffffff;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  color: #1f2937;
  font-size: 14px;
  text-align: center;
  outline: none;
}
.threshold-num:focus { border-color: #4fc3f7; }

.source-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }

.modal-actions { display: flex; gap: 10px; justify-content: flex-end; }
.btn-cancel {
  padding: 8px 20px;
  background: transparent;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  color: #374151;
  cursor: pointer;
}
.btn-confirm {
  padding: 8px 20px;
  background: #4fc3f7;
  border: none;
  border-radius: 8px;
  color: #9ca3af;
  font-weight: 600;
  cursor: pointer;
}
.btn-confirm:hover { background: #29b6f6; }
.btn-confirm:disabled { opacity: 0.5; cursor:not-allowed; }
</style>
