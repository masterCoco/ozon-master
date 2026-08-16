<template>
  <div class="config-status-bar">
    <div class="config-header">
      <span class="config-title">配置中心</span>
      <span class="config-summary" v-if="loaded">
        {{ okCount }}/{{ total }} 项就绪
        <span :class="['config-pill', okCount === total ? 'all-ok' : (okCount === 0 ? 'none-ok' : 'partial-ok')]">
          {{ okCount === total ? '全部就绪' : (okCount === 0 ? '全部待配置' : '部分就绪') }}
        </span>
      </span>
      <button @click="loadStatus" :disabled="loading" class="btn-refresh">
        {{ loading ? '检测中...' : '刷新' }}
      </button>
    </div>

    <div class="config-cards" v-if="loaded">
      <!-- 1688 Cookie -->
      <div :class="['config-card', statusClass(cookieStatus)]">
        <div class="card-header">
          <span class="card-name">1688 Cookie</span>
          <span :class="['card-status', statusClass(cookieStatus)]">{{ statusText(cookieStatus) }}</span>
        </div>
        <div class="card-desc">真实采集1688商品图片/价格/销量</div>
        <div class="card-action">
          <router-link to="/settings" class="card-link">去配置</router-link>
        </div>
      </div>

      <!-- DeepSeek AI -->
      <div :class="['config-card', statusClass(aiStatus)]">
        <div class="card-header">
          <span class="card-name">DeepSeek AI</span>
          <span :class="['card-status', statusClass(aiStatus)]">{{ statusText(aiStatus) }}</span>
        </div>
        <div class="card-desc">AI生成俄语标题/描述/关键词</div>
        <div class="card-action">
          <router-link to="/settings" class="card-link">去配置</router-link>
        </div>
      </div>

      <!-- Ozon Seller API -->
      <div :class="['config-card', statusClass(ozonStatus)]">
        <div class="card-header">
          <span class="card-name">Ozon Seller API</span>
          <span :class="['card-status', statusClass(ozonStatus)]">{{ statusText(ozonStatus) }}</span>
        </div>
        <div class="card-desc">真实上架商品到Ozon店铺</div>
        <div class="card-action">
          <router-link to="/listing" class="card-link">去检测</router-link>
        </div>
      </div>
    </div>

    <div v-else class="config-loading">
      <span class="loading-dot"></span>
      <span class="loading-text">正在检测配置状态...</span>
    </div>

    <!-- 提示条 -->
    <div v-if="loaded && okCount < total" class="config-tip">
      <span class="tip-icon">提示</span>
      <span class="tip-text">
        <template v-if="okCount === 0">
          三件套都未配置 — 当前可用本地兜底模式跑通流程(选品/优化/模拟上架),但质量受限。建议先配 DeepSeek AI(5分钟见效)。
        </template>
        <template v-else>
          还有 {{ total - okCount }} 项待配置,完整能力尚未解锁。
        </template>
      </span>
    </div>
  </div>
</template>

<script>
import axios from 'axios'

export default {
  name: 'ConfigStatusBar',
  data() {
    return {
      loading: false,
      loaded: false,
      cookieStatus: 'unknown',
      aiStatus: 'unknown',
      ozonStatus: 'unknown',
    }
  },
  computed:  {
    okCount() {
      return [this.cookieStatus, this.aiStatus, this.ozonStatus].filter(s => s === 'ok').length
    },
    total() {
      return 3
    },
  },
  mounted() {
    this.loadStatus()
  },
  methods:  {
    async loadStatus() {
      this.loading = true
      try {
        // 并发检测三件套
        const [cookieRes, settingsRes, ozonRes] = await Promise.allSettled([
          axios.get('/api/lightweight/cookie-status'),
          axios.get('/api/settings'),
          axios.get('/api/listing/ozon-status'),
        ])

        // 1688 Cookie
        if (cookieRes.status === 'fulfilled' && cookieRes.value.data.cookie_set) {
          this.cookieStatus = 'ok'
        } else {
          this.cookieStatus = 'missing'
        }

        // DeepSeek AI Key
        if (settingsRes.status === 'fulfilled') {
          const aiKey = settingsRes.value.data.ai_api_key || ''
          this.aiStatus = aiKey.trim() ? 'ok' : 'missing'
        } else {
          this.aiStatus = 'unknown'
        }

        // Ozon Seller API
        if (ozonRes.status === 'fulfilled') {
          const d = ozonRes.value.data
          if (d.valid) {
            this.ozonStatus = 'ok'
          } else if (d.has_credentials) {
            this.ozonStatus = 'invalid'
          } else {
            this.ozonStatus = 'missing'
          }
        } else {
          this.ozonStatus = 'unknown'
        }
      } catch (e) {
        console.error('配置检测失败', e)
      } finally {
        this.loading = false
        this.loaded = true
      }
    },
    statusClass(s) {
      return {
        ok: 'ok',
        missing: 'missing',
        invalid: 'invalid',
        unknown: 'unknown',
      }[s] || 'unknown'
    },
    statusText(s) {
      return {
        ok: '已就绪',
        missing: '未配置',
        invalid: '已配但无效',
        unknown: '检测中',
      }[s] || '未知'
    },
  },
}
</script>

<style scoped>
.config-status-bar {
  background: #ffffff;
  border: 1px solid #e5e7eb;
  border-radius: 12px;
  padding: 18px 20px;
  margin-bottom: 24px;
}

.config-header {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 14px;
}

.config-title {
  font-size: 15px;
  font-weight: 600;
  color: #1f2937;
}

.config-summary {
  font-size: 13px;
  color: #374151;
  display: flex;
  align-items: center;
  gap: 8px;
}

.config-pill {
  padding: 2px 10px;
  border-radius: 10px;
  font-size: 11px;
  font-weight: 600;
}
.config-pill.all-ok { background: rgba(76, 175, 80, 0.15); color: #4caf50; }
.config-pill.partial-ok { background: rgba(245, 158, 11, 0.15); color: #f59e0b; }
.config-pill.none-ok { background: rgba(239, 68, 68, 0.15); color: #ef4444; }

.btn-refresh {
  margin-left: auto;
  background: rgba(59, 130, 246, 0.1);
  border: 1px solid rgba(59, 130, 246, 0.3);
  color: #0284c7;
  border-radius: 6px;
  padding: 5px 12px;
  font-size: 12px;
  cursor: pointer;
  transition: all 0.2s;
}
.btn-refresh:hover:not(:disabled) { background: rgba(59, 130, 246, 0.2); }
.btn-refresh:disabled { opacity: 0.5; cursor:not-allowed; }

.config-cards {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
}

.config-card {
  background: #ffffff;
  border-radius: 8px;
  padding: 14px;
  border-left: 3px solid #e5e7eb;
  transition: all 0.2s;
}
.config-card.ok { border-left-color: #4caf50; background: rgba(76, 175, 80, 0.05); }
.config-card.missing { border-left-color: #ef4444; background: rgba(239, 68, 68, 0.05); }
.config-card.invalid { border-left-color: #f59e0b; background: rgba(245, 158, 11, 0.05); }
.config-card.unknown { border-left-color: #e5e7eb; }

.card-header {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
}
.card-name { font-size: 14px; font-weight: 600; color: #1f2937; flex: 1; }
.card-status {
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 10px;
  font-weight: 600;
}
.card-status.ok { background: rgba(76, 175, 80, 0.15); color: #4caf50; }
.card-status.missing { background: rgba(239, 68, 68, 0.15); color: #ef4444; }
.card-status.invalid { background: rgba(245, 158, 11, 0.15); color: #f59e0b; }
.card-status.unknown { background: #ffffff; color: #374151; }

.card-desc {
  font-size: 12px;
  color: #374151;
  margin-bottom: 8px;
}

.card-action {
  display: flex;
  justify-content: flex-end;
}
.card-link {
  font-size: 12px;
  color: #0284c7;
  text-decoration: none;
  transition: color 0.2s;
}
.card-link:hover { color: #0284c7; }

.config-loading {
  display: flex;
  align-items: center;
  gap: 10px;
  justify-content: center;
  padding: 20px;
  color: #374151;
  font-size: 13px;
}
.loading-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #4fc3f7;
  animation: pulse 1.4s ease-in-out infinite;
}
@keyframes pulse {
  0%, 100% { opacity: 0.3; }
  50% { opacity: 1; }
}

.config-tip {
  margin-top: 14px;
  padding: 10px 14px;
  background: rgba(59, 130, 246, 0.08);
  border-left: 3px solid #4fc3f7;
  border-radius: 6px;
  display: flex;
  gap: 8px;
  align-items: flex-start;
}
.tip-icon { font-size: 12px; font-weight: 700; color: #0284c7; flex-shrink: 0; }
.tip-text {
  font-size: 12px;
  color: #374151;
  line-height: 1.5;
}
</style>
