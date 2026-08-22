<template>
  <div class="i2i-page">
    <!-- Hero 头部 -->
    <header class="i2i-hero">
      <div class="hero-main">
        <div class="hero-icon">🎨</div>
        <div class="hero-text">
          <h1 class="hero-title">图改图 <span class="hero-en">Image&nbsp;to&nbsp;Image</span></h1>
          <p class="hero-sub">上传一张产品原图，AI 保持产品主体不变，按你选的风格重绘成 Ozon 可用的主图 / 场景图 / 卖点图。无需先建商品。</p>
        </div>
      </div>
      <div class="hero-steps">
        <div class="hstep" :class="{ done: !!i2iImage }"><span>1</span>上传原图</div>
        <div class="harrow">→</div>
        <div class="hstep" :class="{ done: !!i2iImage && !!i2iPrompt.trim() }"><span>2</span>调整参数</div>
        <div class="harrow">→</div>
        <div class="hstep" :class="{ done: i2iGenerated.length > 0 }"><span>3</span>生成下载</div>
      </div>
    </header>

    <div class="i2i-grid">
      <!-- 左侧：上传 + 参数 -->
      <section class="i2i-panel">
        <div class="panel-block">
          <div class="block-head">
            <span class="block-idx">01</span>
            <h3>上传产品原图</h3>
          </div>
          <div
            class="dropzone"
            :class="{ drag: dragging, filled: !!i2iImage || !!i2iPreview, uploading: i2iUploading }"
            @click="triggerFile"
            @dragover.prevent="dragging = true"
            @dragleave.prevent="dragging = false"
            @drop.prevent="onDrop"
          >
            <input ref="fileInput" type="file" accept="image/*" hidden @change="onFilePicked" />
            <template v-if="!i2iImage && !i2iPreview">
              <div class="dz-icon">⬆</div>
              <div class="dz-title">点击或拖拽图片到此</div>
              <div class="dz-hint">支持 JPG / PNG，单张 ≤ 5MB</div>
            </template>
            <div v-else class="dz-preview">
              <img :src="i2iPreview || i2iImage" referrerpolicy="no-referrer" />
              <button class="dz-reupload" @click.stop="resetI2i">重新上传</button>
              <div class="dz-status" v-if="i2iUploading">上传中…</div>
            </div>
          </div>
        </div>

        <div class="panel-block">
          <div class="block-head">
            <span class="block-idx">02</span>
            <h3>生成参数</h3>
          </div>
          <div class="form-grid">
            <label class="fld">
              <span class="fld-label">风格</span>
              <select v-model="i2iStyle" class="ipt">
                <option v-for="s in i2iStyleOptions" :key="s.value" :value="s.value">{{ s.label }}</option>
              </select>
            </label>
            <label class="fld">
              <span class="fld-label">数量</span>
              <input type="number" v-model.number="i2iCount" min="1" max="8" class="ipt" />
            </label>
            <label class="fld">
              <span class="fld-label">尺寸</span>
              <select v-model="i2iSize" class="ipt">
                <option v-for="s in sizeOptions" :key="s.value" :value="s.value">{{ s.label }}</option>
              </select>
            </label>
            <label class="fld">
              <span class="fld-label">模型</span>
              <select v-model="i2iModel" class="ipt">
                <option v-for="m in imgModels" :key="m.value" :value="m.value">{{ m.label }}</option>
              </select>
            </label>
            <label class="fld fld-wide">
              <span class="fld-label">真实度</span>
              <div class="seg">
                <button
                  v-for="f in fidelityOptions" :key="f.value"
                  :class="{ active: i2iFidelity === f.value }"
                  @click="i2iFidelity = f.value"
                  :title="f.hint"
                >{{ f.label }}</button>
              </div>
            </label>
          </div>
          <label class="fld fld-block">
            <span class="fld-label">补充描述（可选，英文效果更好）</span>
            <textarea v-model="i2iPrompt" rows="3" class="ipt" placeholder="例如：professional product photography, soft studio lighting, clean white background, high detail"></textarea>
          </label>
        </div>

        <button class="gen-btn" @click="runI2iGenerate" :disabled="i2iLoading || i2iUploading || !i2iImage">
          <span v-if="i2iLoading" class="spin">⟳</span>
          {{ i2iLoading ? '图改图中…' : '开始图改图' }}
        </button>
        <transition name="fade">
          <div class="gen-err" v-if="i2iError">{{ i2iError }}</div>
        </transition>
      </section>

      <!-- 右侧：结果 -->
      <section class="i2i-result">
        <div class="result-head">
          <h3>生成结果</h3>
          <span class="result-count" v-if="i2iGenerated.length">{{ i2iGenerated.length }} 张 · {{ i2iSize }}</span>
        </div>
        <div class="result-body">
          <!-- 骨架屏 -->
          <div class="skeletons" v-if="i2iLoading">
            <div class="skel" v-for="n in i2iCount" :key="n"></div>
          </div>
          <!-- 空状态 -->
          <div class="result-empty" v-else-if="!i2iGenerated.length">
            <div class="empty-illu">🖼️</div>
            <p>上传原图并点击「开始图改图」<br />生成结果会显示在这里</p>
          </div>
          <!-- 结果网格 -->
          <div class="result-grid" v-else>
            <div v-for="(img, i) in i2iGenerated" :key="i" class="rcard">
              <img :src="imgSrc(img)" referrerpolicy="no-referrer" loading="lazy" />
              <div class="rcard-ops">
                <button class="op" @click="downloadImage(img, i)">下载</button>
                <a v-if="img.url" :href="img.url" target="_blank" class="op op-link">原图</a>
              </div>
            </div>
          </div>
        </div>
      </section>
    </div>

    <transition name="fade">
      <div v-if="toast.show" class="toast" :class="toast.type">{{ toast.message }}</div>
    </transition>
  </div>
</template>

<script>
import axios from 'axios'

export default {
  name: 'ImageToImage',
  data() {
    return {
      // 上传 + 生成状态
      dragging: false,
      i2iImage: '',      // 上传后的 OSS URL
      i2iPreview: '',    // 本地 base64 预览
      i2iUploading: false,
      i2iPrompt: '',
      i2iStyle: 'white_bg',
      i2iCount: 4,
      i2iModel: 'nano-banana-pro',
      i2iFidelity: 'balanced',
      i2iSize: '1:1',
      i2iLoading: false,
      i2iGenerated: [],
      i2iError: null,
      // 下拉选项（与后端 image_gen 配置对齐）
      i2iStyleOptions: [
        { label: '纯白底（主图）', value: 'white_bg', suffix: 'Pure white background, studio lighting, product centered, e-commerce style, high detail, 4K' },
        { label: '温馨家居场景', value: 'home_scene', suffix: 'Warm natural lighting, cozy home interior, lifestyle photography, soft shadows' },
        { label: '户外自然场景', value: 'outdoor', suffix: 'Outdoor, golden hour lighting, cinematic, natural environment, depth of field' },
        { label: 'Instagram 风格', value: 'instagram', suffix: 'Warm tones, flat lay composition, trendy aesthetic, bokeh background, Instagram style' },
        { label: '极简高级感', value: 'minimalist', suffix: 'Minimalist, neutral gray background, clean composition, premium product photography' },
        { label: '俄罗斯本土场景', value: 'russia', suffix: 'Moscow cityscape background, winter atmosphere, snow, Russian architecture, cinematic' },
      ],
      sizeOptions: [
        { label: '1:1', value: '1:1' },
        { label: '3:2', value: '3:2' },
        { label: '2:3', value: '2:3' },
        { label: '16:9', value: '16:9' },
        { label: '9:16', value: '9:16' },
        { label: '4:3', value: '4:3' },
        { label: '3:4', value: '3:4' },
      ],
      imgModels: [
        { label: 'GPT-Image-2', value: 'gpt-image-2' },
        { label: 'Nano Banana Pro', value: 'nano-banana-pro' },
        { label: 'Nano Banana Pro-CL', value: 'nano-banana-pro-cl' },
        { label: 'Nano Banana 2-Lite', value: 'nano-banana-2-lite' },
      ],
      fidelityOptions: [
        { label: '严格还原', value: 'strict', hint: '产品必须像素级还原，禁止人物/虚构道具，适合主图与详情图' },
        { label: '标准', value: 'balanced', hint: '产品保持一致，允许换背景、光线与角度' },
        { label: '创意场景', value: 'creative', hint: '允许场景化演绎，仅保证品类与主色一致，适合营销氛围图' },
      ],
      // toast
      toast: { show: false, message: '', type: 'success' },
      _toastTimer: null,
    }
  },
  methods: {
    showToast(message, type = 'success') {
      this.toast = { show: true, message, type }
      if (this._toastTimer) clearTimeout(this._toastTimer)
      this._toastTimer = setTimeout(() => { this.toast.show = false }, 3000)
    },
    triggerFile() {
      if (this.i2iUploading) return
      this.$refs.fileInput.click()
    },
    onFilePicked(e) {
      const f = e.target.files && e.target.files[0]
      if (f) this.readAndUpload(f)
      e.target.value = ''
    },
    onDrop(e) {
      this.dragging = false
      const f = e.dataTransfer.files && e.dataTransfer.files[0]
      if (f) this.readAndUpload(f)
    },
    readAndUpload(f) {
      if (f.size > 5 * 1024 * 1024) { this.showToast('图片超过 5MB，请压缩后重试', 'warning'); return }
      const reader = new FileReader()
      reader.onload = async () => {
        this.i2iPreview = reader.result
        this.i2iUploading = true
        this.i2iError = null
        try {
          const res = await axios.post('/api/images/upload', { image_b64: reader.result }, { timeout: 120000 })
          if (res.data.success && res.data.public_urls && res.data.public_urls[0]) {
            this.i2iImage = res.data.public_urls[0]
            this.showToast('原图已上传，可调参生成', 'success')
          } else {
            this.i2iError = res.data.message || '上传失败'
            this.showToast(this.i2iError, 'error')
          }
        } catch (err) {
          this.i2iError = err.response?.data?.message || err.message || '上传失败'
          this.showToast('上传失败: ' + this.i2iError, 'error')
        } finally {
          this.i2iUploading = false
        }
      }
      reader.readAsDataURL(f)
    },
    resetI2i() {
      this.i2iImage = ''
      this.i2iPreview = ''
      this.i2iGenerated = []
      this.i2iError = null
    },
    async runI2iGenerate() {
      if (!this.i2iImage) { this.showToast('请先上传原图', 'warning'); return }
      this.i2iLoading = true
      this.i2iGenerated = []
      this.i2iError = null
      try {
        const sizeMap = { '1:1': '1024x1024', '3:2': '1536x1024', '2:3': '1024x1536', '16:9': '1536x1024', '9:16': '1024x1536', '4:3': '1536x1024', '3:4': '1024x1536' }
        const style = this.i2iStyleOptions.find(s => s.value === this.i2iStyle) || this.i2iStyleOptions[0]
        const prompt = [this.i2iPrompt.trim(), style.suffix].filter(Boolean).join('. ')
        const res = await axios.post('/api/ai-workbench/generate-image', {
          mode: 'free',
          prompt,
          n: this.i2iCount,
          size: sizeMap[this.i2iSize] || '1024x1024',
          model: this.i2iModel,
          resolution: '1K',
          reference_images: [this.i2iImage],
          use_reference: true,
          fidelity: this.i2iFidelity,
          verify: false,
        }, { timeout: 300000 })
        if (res.data.success) {
          this.i2iGenerated = (res.data.images || []).map(o => ({ ...o }))
          this.showToast(`成功生成 ${this.i2iGenerated.length} 张`, 'success')
        } else {
          this.i2iError = res.data.error || res.data.message || '生成失败'
          this.showToast(this.i2iError, 'error')
        }
      } catch (err) {
        this.i2iError = err.response?.data?.error || err.message || '生成失败'
        this.showToast('生成失败: ' + this.i2iError, 'error')
      } finally {
        this.i2iLoading = false
      }
    },
    imgSrc(img) {
      return img.url || `data:image/png;base64,${img.b64_json}`
    },
    downloadImage(img, i) {
      if (img.b64_json) {
        const a = document.createElement('a')
        a.href = `data:image/png;base64,${img.b64_json}`
        a.download = `i2i_${Date.now()}_${i + 1}.png`
        a.click()
      } else if (img.url) {
        window.open(img.url, '_blank')
      }
    },
  },
}
</script>

<style scoped>
.i2i-page {
  max-width: 1280px;
  margin: 0 auto;
  padding: 8px 0 40px;
}

/* ===== Hero ===== */
.i2i-hero {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
  flex-wrap: wrap;
  background: linear-gradient(120deg, #ffffff 0%, #f0f6ff 100%);
  border: 1px solid #e6effd;
  border-radius: 20px;
  padding: 26px 30px;
  box-shadow: 0 6px 24px rgba(37, 99, 235, 0.06);
}
.hero-main { display: flex; align-items: center; gap: 18px; }
.hero-icon {
  width: 56px; height: 56px; border-radius: 16px;
  display: flex; align-items: center; justify-content: center;
  font-size: 28px;
  background: linear-gradient(135deg, #3b82f6, #06b6d4);
  box-shadow: 0 8px 18px rgba(59, 130, 246, 0.35);
}
.hero-title { font-size: 24px; font-weight: 700; color: #0f172a; letter-spacing: -0.3px; }
.hero-en { font-size: 14px; font-weight: 600; color: #3b82f6; margin-left: 6px; }
.hero-sub { margin-top: 6px; font-size: 13.5px; color: #64748b; line-height: 1.6; max-width: 560px; }

.hero-steps { display: flex; align-items: center; gap: 10px; }
.hstep {
  display: flex; align-items: center; gap: 8px;
  font-size: 13px; color: #94a3b8;
  padding: 8px 14px; border-radius: 999px;
  background: #f8fafc; border: 1px solid #e2e8f0;
  transition: all .25s;
}
.hstep span {
  width: 20px; height: 20px; border-radius: 50%;
  background: #e2e8f0; color: #94a3b8;
  display: inline-flex; align-items: center; justify-content: center;
  font-size: 12px; font-weight: 700;
}
.hstep.done { color: #047857; background: #ecfdf5; border-color: #a7f3d0; }
.hstep.done span { background: #10b981; color: #fff; }
.harrow { color: #cbd5e1; font-size: 14px; }

/* ===== 布局 ===== */
.i2i-grid {
  display: grid;
  grid-template-columns: 400px 1fr;
  gap: 24px;
  margin-top: 24px;
  align-items: start;
}

/* ===== 左侧面板 ===== */
.i2i-panel { display: flex; flex-direction: column; gap: 18px; }
.panel-block {
  background: #fff;
  border: 1px solid #eef2f7;
  border-radius: 16px;
  padding: 20px;
  box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
}
.block-head { display: flex; align-items: center; gap: 10px; margin-bottom: 16px; }
.block-idx {
  font-family: 'Courier New', monospace; font-weight: 700; font-size: 13px;
  color: #3b82f6; background: #eff6ff; border-radius: 8px; padding: 3px 8px;
}
.block-head h3 { font-size: 15px; font-weight: 600; color: #1e293b; }

/* 拖拽上传 */
.dropzone {
  border: 2px dashed #cbd5e1;
  border-radius: 14px;
  min-height: 200px;
  display: flex; align-items: center; justify-content: center;
  background: #f8fafc;
  cursor: pointer;
  transition: all .2s;
  position: relative;
  overflow: hidden;
}
.dropzone:hover { border-color: #60a5fa; background: #f0f7ff; }
.dropzone.drag { border-color: #3b82f6; background: #eff6ff; transform: scale(1.01); }
.dropzone.filled { border-style: solid; border-color: #e2e8f0; background: #fff; cursor: default; }
.dropzone.uploading { border-color: #93c5fd; }
.dz-icon {
  width: 52px; height: 52px; border-radius: 50%;
  background: #eff6ff; color: #3b82f6;
  display: flex; align-items: center; justify-content: center;
  font-size: 24px; margin-bottom: 12px;
}
.dz-title { font-size: 15px; font-weight: 600; color: #334155; }
.dz-hint { font-size: 12px; color: #94a3b8; margin-top: 4px; }
.dz-preview { width: 100%; padding: 14px; position: relative; }
.dz-preview img { width: 100%; max-height: 280px; object-fit: contain; border-radius: 10px; }
.dz-reupload {
  position: absolute; top: 20px; right: 20px;
  background: rgba(255,255,255,.92); border: 1px solid #e2e8f0; border-radius: 8px;
  padding: 6px 12px; font-size: 12px; cursor: pointer; color: #475569;
  box-shadow: 0 2px 6px rgba(0,0,0,.08);
}
.dz-reupload:hover { color: #2563eb; border-color: #93c5fd; }
.dz-status {
  position: absolute; left: 50%; bottom: 22px; transform: translateX(-50%);
  background: rgba(37,99,235,.92); color: #fff; font-size: 12px;
  padding: 5px 14px; border-radius: 999px;
}

/* 表单 */
.form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
.fld { display: flex; flex-direction: column; gap: 6px; }
.fld-wide { grid-column: 1 / -1; }
.fld-block { margin-top: 14px; }
.fld-label { font-size: 12.5px; color: #64748b; font-weight: 500; }
.ipt {
  border: 1px solid #dbe3ec; border-radius: 10px;
  padding: 9px 12px; font-size: 13.5px; color: #1e293b;
  background: #fff; transition: all .15s; width: 100%; font-family: inherit;
  outline: none;
}
.ipt:focus { border-color: #3b82f6; box-shadow: 0 0 0 3px rgba(59,130,246,.15); }
textarea.ipt { resize: vertical; line-height: 1.5; }

/* 真实度分段 */
.seg { display: flex; gap: 6px; }
.seg button {
  flex: 1; padding: 9px 6px; border-radius: 10px;
  border: 1px solid #dbe3ec; background: #fff; color: #64748b;
  font-size: 12.5px; cursor: pointer; transition: all .15s;
}
.seg button:hover { border-color: #93c5fd; color: #3b82f6; }
.seg button.active { background: #3b82f6; border-color: #3b82f6; color: #fff; font-weight: 600; }

/* 生成按钮 */
.gen-btn {
  width: 100%; padding: 14px; border: none; border-radius: 14px;
  background: linear-gradient(135deg, #3b82f6, #06b6d4);
  color: #fff; font-size: 15px; font-weight: 600; cursor: pointer;
  box-shadow: 0 8px 20px rgba(59,130,246,.3);
  transition: all .2s;
}
.gen-btn:hover:not(:disabled) { transform: translateY(-1px); box-shadow: 0 10px 26px rgba(59,130,246,.4); }
.gen-btn:disabled { opacity: .5; cursor: not-allowed; box-shadow: none; }
.gen-err {
  background: #fef2f2; color: #dc2626; border: 1px solid #fecaca;
  border-radius: 10px; padding: 10px 14px; font-size: 13px;
}

/* ===== 右侧结果 ===== */
.i2i-result {
  background: #fff; border: 1px solid #eef2f7; border-radius: 16px;
  box-shadow: 0 2px 10px rgba(15,23,42,.04);
  min-height: 520px; display: flex; flex-direction: column;
  overflow: hidden;
}
.result-head {
  display: flex; align-items: center; justify-content: space-between;
  padding: 18px 22px; border-bottom: 1px solid #f1f5f9;
}
.result-head h3 { font-size: 15px; font-weight: 600; color: #1e293b; }
.result-count { font-size: 12.5px; color: #64748b; }
.result-body { flex: 1; padding: 22px; }

/* 空状态 */
.result-empty {
  height: 100%; min-height: 440px;
  display: flex; flex-direction: column; align-items: center; justify-content: center;
  color: #94a3b8; gap: 14px; text-align: center; line-height: 1.7;
}
.empty-illu {
  width: 84px; height: 84px; border-radius: 24px;
  background: linear-gradient(135deg, #f1f5f9, #e2e8f0);
  display: flex; align-items: center; justify-content: center;
  font-size: 40px;
}

/* 骨架屏 */
.skeletons { display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); gap: 16px; }
.skel {
  aspect-ratio: 1; border-radius: 12px;
  background: linear-gradient(100deg, #f1f5f9 30%, #e2e8f0 50%, #f1f5f9 70%);
  background-size: 200% 100%;
  animation: shimmer 1.3s infinite linear;
}
@keyframes shimmer { from { background-position: 200% 0; } to { background-position: -200% 0; } }

/* 结果网格 */
.result-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); gap: 16px; }
.rcard {
  border-radius: 12px; overflow: hidden; background: #f8fafc;
  border: 1px solid #eef2f7; transition: all .2s;
}
.rcard:hover { transform: translateY(-3px); box-shadow: 0 10px 24px rgba(15,23,42,.1); }
.rcard img { width: 100%; aspect-ratio: 1; object-fit: cover; display: block; }
.rcard-ops {
  display: flex; gap: 8px; padding: 10px;
}
.op {
  flex: 1; text-align: center; padding: 7px; border-radius: 8px;
  border: 1px solid #e2e8f0; background: #fff; color: #475569;
  font-size: 12.5px; cursor: pointer; text-decoration: none; transition: all .15s;
}
.op:hover { color: #2563eb; border-color: #93c5fd; background: #f0f7ff; }
.op-link { color: #3b82f6; }

/* Toast */
.toast {
  position: fixed; left: 50%; bottom: 36px; transform: translateX(-50%);
  padding: 12px 22px; border-radius: 12px; font-size: 14px; font-weight: 500;
  color: #fff; z-index: 999; box-shadow: 0 10px 30px rgba(0,0,0,.2);
}
.toast.success { background: #10b981; }
.toast.error { background: #ef4444; }
.toast.warning { background: #f59e0b; }

.fade-enter-active, .fade-leave-active { transition: opacity .3s; }
.fade-enter, .fade-leave-to { opacity: 0; }

@media (max-width: 980px) {
  .i2i-grid { grid-template-columns: 1fr; }
  .hero-steps { width: 100%; justify-content: flex-start; }
}
</style>
