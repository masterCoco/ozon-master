<template>
  <div class="app-layout">
    <!-- 侧边栏 -->
    <aside class="sidebar">
      <router-link to="/dashboard" class="logo">
        <span class="logo-text">运营大师</span>
      </router-link>
      <nav class="nav-menu">
        <template v-for="group in navGroups" :key="group.title || 'top'">
          <div class="nav-group-title" v-if="group.title">{{ group.title }}</div>
          <router-link
            v-for="item in group.items"
            :key="item.path"
            :to="item.path"
            class="nav-item"
            :class="{ active: isActive(item.path), sub: item.sub, home: item.home }"
          >
            <span class="nav-stage" v-if="item.stage && !item.sub">{{ item.stage }}</span>
            <span class="nav-label">{{ item.label }}</span>
          </router-link>
        </template>
      </nav>
      <div class="sidebar-footer">
        <div class="version">v1.0.0</div>
      </div>
    </aside>

    <!-- 主内容区 -->
    <main class="main-content">
      <header class="top-bar">
        <h2 class="page-title">{{ $route.meta.title || 'Ozon运营工具' }}</h2>
        <div class="top-actions">
          <!-- 全局利润参数摘要 -->
          <div class="profit-params-bar" v-if="paramsLoaded">
            <span class="pp-label">运费</span>
            <span class="pp-value">{{ params.base_freight }}+{{ params.weight_freight_rate }}/g</span>
            <span class="pp-sep">|</span>
            <span class="pp-label">利润率</span>
            <span class="pp-value">{{ params.target_margin_pct }}%</span>
            <span class="pp-sep">|</span>
            <span class="pp-label">换算</span>
            <span class="pp-value">&divide;{{ params.rub_conversion_divisor }}</span>
            <router-link to="/settings" class="pp-edit">改参数</router-link>
          </div>
          <span class="status-dot online"></span>
          <span class="status-text">本地服务运行中</span>
        </div>
      </header>
      <div class="content-area">
        <router-view v-slot="{ Component }">
          <keep-alive :include="cachedViews">
            <component :is="Component" />
          </keep-alive>
        </router-view>
      </div>
    </main>
    <app-toast />
  </div>
</template>

<script>
import AppToast from './components/AppToast.vue'
import axios from 'axios'

export default {
  name: 'App',
  components:  { AppToast },
  data() {
    return {
      navGroups: [
        {
          title: '',
          items: [
            { path: '/dashboard', label: '工作台 · 流程总览', home: true },
          ],
        },
        {
          title: '主流程（按 ①→④，状态决定下一步）',
          items: [
            { path: '/sourcing', label: '1688选品与采集', stage: 1 },
            { path: '/lightweight', label: '轻小件选品', stage: 1, sub: true },
            { path: '/products', label: '商品库（已入库）', stage: 2 },
            { path: '/ai-workbench', label: 'AI工作台（补全/生图）', stage: 3 },
            { path: '/image-to-image', label: '图改图', sub: true },
            { path: '/listing', label: '上架审核与提交', stage: 4 },
          ],
        },
        {
          title: '分析工具',
          items: [
            { path: '/profit', label: '利润分析' },
            { path: '/diagnosis', label: '商品诊断' },
            { path: '/settings', label: '系统设置' },
          ],
        },
      ],
      paramsLoaded: false,
      params: {
        base_freight: '-',
        weight_freight_rate: '-',
        target_margin_pct: '-',
        rub_conversion_divisor: '-',
      },
    }
  },
  mounted() {
    this.loadProfitParams()
  },
  methods:  {
    isActive(path) {
      if (this.$route.path === path) return true
      if (path === '/products' && this.$route.path.startsWith('/ozon-attributes')) return true
      return false
    },
    async loadProfitParams() {
      try {
        const res = await axios.get('/api/settings')
        const d = res.data
        this.params = {
          base_freight: d.base_freight ?? '-',
          weight_freight_rate: d.weight_freight_rate ?? '-',
          target_margin_pct: d.target_margin_pct ?? '-',
          rub_conversion_divisor: d.rub_conversion_divisor ?? '-',
        }
      } catch (e) {
        // 静默失败，保持占位符
      } finally {
        this.paramsLoaded = true
      }
    },
  },
  computed: {
    // keep-alive 缓存列表：有用户操作状态的业务页面，切页后保留数据
    cachedViews() {
      return [
        'Lightweight',   // 轻小件选品：scanMode/results/搜索词/店铺数据
        'Sourcing',      // 1688选品：搜索关键词/筛选/结果列表
        'Products',      // 商品库：筛选条件/选中状态/列表
        'AIWorkbench',   // AI工作台：关键词/分析/场景/文案/标签/图片
        'Listing',       // Ozon上架：上架状态/结果
      ]
    },
  },
}
</script>

<style>
* {
  margin: 0;
  padding: 0;
  box-sizing: border-box;
}

body {
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif;
  background: #f4f6f8;
  color: #1f2937;
  min-height: 100vh;
}

.app-layout {
  display: flex;
  min-height: 100vh;
}

/* 侧边栏 */
.sidebar {
  width: 220px;
  background: linear-gradient(180deg, #ffffff 0%, #f4f6f8 100%);
  border-right: 1px solid #e5e7eb;
  display: flex;
  flex-direction: column;
  position: fixed;
  top: 0;
  left: 0;
  bottom: 0;
  z-index: 100;
}

.logo {
  padding: 24px 20px;
  display: flex;
  align-items: center;
  gap: 10px;
  border-bottom: 1px solid #e5e7eb;
}

.logo-text {
  font-size: 20px;
  font-weight: 700;
  color: #1f2937;
}

.nav-menu {
  flex: 1;
  padding: 12px 8px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.nav-item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 16px;
  border-radius: 8px;
  color: #374151;
  text-decoration: none;
  font-size: 14px;
  transition: all 0.2s;
}

.nav-item:hover {
  background: rgba(59, 130, 246, 0.08);
  color: #374151;
}

.nav-item.active {
  background: rgba(59, 130, 246, 0.15);
  color: #3b82f6;
  font-weight: 600;
}

.nav-label {
  flex: 1;
}

.nav-group-title {
  padding: 14px 16px 6px;
  font-size: 11px;
  color: #6b7280;
  letter-spacing: 0.3px;
}
.nav-item.sub {
  padding-left: 34px;
  font-size: 13px;
}
.nav-stage {
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: rgba(59, 130, 246, 0.16);
  color: #3b82f6;
  font-size: 11px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.nav-item.home {
  color: #f59e0b;
  font-weight: 600;
}
.nav-item.home.active {
  background: rgba(245, 158, 11, 0.15);
  color: #f59e0b;
}
.logo {
  text-decoration: none;
}

.sidebar-footer {
  padding: 16px 20px;
  border-top: 1px solid #e5e7eb;
}

.version {
  font-size: 12px;
  color: #6b7280;
}

/* 主内容 */
.main-content {
  flex: 1;
  margin-left: 220px;
  display: flex;
  flex-direction: column;
  min-height: 100vh;
}

.top-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16px 32px;
  background: #ffffff;
  border-bottom: 1px solid #e5e7eb;
  position: sticky;
  top: 0;
  z-index: 50;
  backdrop-filter: blur(10px);
}

.page-title {
  font-size: 20px;
  font-weight: 600;
  color: #1f2937;
}

.top-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.status-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
}

.status-dot.online {
  background: #4caf50;
  box-shadow: 0 0 8px rgba(76, 175, 80, 0.5);
}

.status-text {
  font-size: 13px;
  color: #374151;
}

.content-area {
  flex: 1;
  padding: 24px 32px;
}

/* 全局利润参数状态条 */
.profit-params-bar {
  display: flex;
  align-items: center;
  gap: 4px;
  background: #f8fafc;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  padding: 5px 12px;
  font-size: 12px;
}
.pp-label {
  color: #6b7280;
  font-size: 11px;
  white-space: nowrap;
}
.pp-value {
  color: #1f2937;
  font-weight: 600;
  font-family: 'Menlo', 'Consolas', monospace;
  white-space: nowrap;
}
.pp-sep {
  color: #d1d5db;
  margin: 0 4px;
}
.pp-edit {
  color: #3b82f6;
  text-decoration: none;
  font-size: 11px;
  margin-left: 8px;
  white-space: nowrap;
  padding: 2px 8px;
  border-radius: 4px;
  background: rgba(59, 130, 246, 0.08);
  transition: background 0.15s;
}
.pp-edit:hover { background: rgba(59, 130, 246, 0.18); }
</style>
