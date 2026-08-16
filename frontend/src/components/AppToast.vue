<template>
  <transition-group name="toast-list" tag="div" class="app-toast">
    <div v-for="t in toasts" :key="t.id" :class="['toast', `toast-${t.type}`]">
      <span class="toast-icon">{{ labelOf(t.type) }}</span>
      <span class="toast-text">{{ t.message }}</span>
    </div>
  </transition-group>
</template>

<script>
import { registerToastHandler } from '../utils/toast'

let seed = 0

export default {
  name: 'AppToast',
  data() {
    return {
      toasts: [],
    }
  },
  mounted() {
    registerToastHandler((type, message) => {
      const id = ++seed
      this.toasts.push({ id, type, message })
      // 错误/警告停留长一点
      const duration = type === 'error' ? 6000: (type === 'warning' ? 5000 : 3500)
      setTimeout(() => {
        this.toasts = this.toasts.filter(x => x.id !== id)
      }, duration)
    })
  },
  methods:  {
    labelOf(type) {
      return { success: '成功', error: '错误', warning: '警告', info: '提示' }[type] || '提示'
    },
  },
}
</script>

<style scoped>
.app-toast {
  position: fixed;
  top: 20px;
  right: 20px;
  z-index: 9999;
  display: flex;
  flex-direction: column;
  gap: 10px;
  pointer-events: none;
}

.toast {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 260px;
  max-width: 440px;
  padding: 12px 16px;
  border-radius: 8px;
  font-size: 14px;
  font-weight: 500;
  background: #ffffff;
  border: 1px solid #e5e7eb;
  color: #1f2937;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.4);
  pointer-events: auto;
  word-break: break-word;
}

.toast-icon {
  flex-shrink: 0;
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.5px;
}

.toast-success {
  border-left: 3px solid #10b981;
}
.toast-success .toast-icon {
  color: #10b981;
}

.toast-error {
  border-left: 3px solid #ef4444;
}
.toast-error .toast-icon {
  color: #ef4444;
}

.toast-warning {
  border-left: 3px solid #f59e0b;
}
.toast-warning .toast-icon {
  color: #f59e0b;
}

.toast-info {
  border-left: 3px solid #3b82f6;
}
.toast-info .toast-icon {
  color: #3b82f6;
}

.toast-text {
  flex: 1;
  line-height: 1.5;
}

/* 动画 */
.toast-list-enter-active,
.toast-list-leave-active {
  transition: all 0.3s ease;
}
.toast-list-enter-from {
  opacity: 0;
  transform: translateX(30px);
}
.toast-list-leave-to {
  opacity: 0;
  transform: translateX(30px);
}
.toast-list-move {
  transition: transform 0.3s ease;
}
</style>
