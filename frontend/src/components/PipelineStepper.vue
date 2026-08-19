<template>
  <div class="pipeline-stepper">
    <router-link
      v-for="(s, i) in stages"
      :key="s.key"
      :to="s.path"
      class="step"
      :class="{
        active: s.key === current,
        done: indexOf(current) > i,
        future: indexOf(current) < i,
      }"
    >
      <span class="step-no">{{ i + 1 }}</span>
      <span class="step-label">{{ s.label }}</span>
      <span class="step-arrow" v-if="i < stages.length - 1">→</span>
    </router-link>
  </div>
</template>

<script>
export default {
  name: 'PipelineStepper',
  props:  {
    current:  { type: String, required: true }, // sourcing|products|ai|image|listing
  },
  data() {
    return {
      stages: [
        { key: 'sourcing', label: '选品采集', path: '/sourcing' },
        { key: 'products', label: '商品库', path: '/products' },
        { key: 'ai', label: 'AI工作台', path: '/ai-workbench' },
        { key: 'image', label: '生成图片', path: '/ai-workbench' },
        { key: 'listing', label: 'Ozon上架', path: '/listing' },
      ],
    }
  },
  methods:  {
    indexOf(key) {
      return this.stages.findIndex((s) => s.key === key)
    },
  },
}
</script>

<style scoped>
.pipeline-stepper {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0;
  padding: 12px 18px;
  background: #ffffff;
  border: 1px solid #e5e7eb;
  border-radius: 12px;
  margin-bottom: 20px;
}
.step {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  text-decoration: none;
  padding: 6px 4px;
  color: #374151;
  font-size: 14px;
  transition: color 0.2s;
}
.step-no {
  width: 24px;
  height: 24px;
  border-radius: 50%;
  background: #ffffff;
  color: #374151;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 13px;
  font-weight: 700;
  flex-shrink: 0;
  transition: all 0.2s;
}
.step-label {
  white-space: nowrap;
}
.step-arrow {
  margin: 0 10px;
  color: #9ca3af;
  font-size: 16px;
}
.step.done .step-no {
  background: rgba(16, 185, 129, 0.18);
  color: #10b981;
}
.step.done {
  color: #10b981;
}
.step.active .step-no {
  background: #3b82f6;
  color: #fff;
  box-shadow: 0 0 0 4px rgba(59, 130, 246, 0.2);
}
.step.active {
  color: #1f2937;
  font-weight: 600;
}
.step.future:hover,
.step.done:hover {
  color: #374151;
}
.step.future .step-arrow {
  color: #9ca3af;
}
</style>
