<template>
  <div class="ozon-attr-page">
    <div class="oa-header">
      <button class="oa-back" @click="$router.push('/products')">返回商品库</button>
      <div class="oa-title-block">
        <h2 class="oa-title">{{ product.title_cn || product.title_ru || '未命名商品' }}</h2>
        <div class="oa-sub">
          <span class="oa-cat">类目：{{ categoryName || '未匹配' }}</span>
          <span class="oa-ids">type_id:  {{ typeId || '—' }} · category_id:  {{ categoryId || '—' }}</span>
          <button class="oa-link" @click="showCatModal = true">改类目</button>
        </div>
      </div>
      <div class="oa-progress">
        <div class="oa-progress-bar">
          <div class="oa-progress-fill" :style="{ width: completenessPct + '%' }"></div>
        </div>
        <span class="oa-progress-text">必填 {{ completeness.required_filled }} / {{ completeness.required_total }}</span>
      </div>
    </div>

    <div class="oa-error" v-if="errorMsg">{{ errorMsg }}</div>

    <div class="oa-body" v-if="!loading && attributes.length">
      <div class="oa-main">
        <!-- AI 属性建议（来自图片分析，可一键采纳） -->
        <div class="oa-ai" v-if="aiSuggestions.length">
          <div class="oa-ai-title">AI 属性建议<span class="oa-ai-sub">来自图片分析 · 一键采纳</span></div>
          <div class="oa-ai-item" v-for="s in aiSuggestions" :key="s.key">
            <div class="oa-ai-info">
              <span class="oa-ai-key">{{ s.zh }}</span>
              <span class="oa-ai-val">{{ s.value }}</span>
              <span class="oa-ai-attr" v-if="s.matched">→ {{ s.attr_name }}</span>
            </div>
            <div class="oa-ai-action">
              <span class="oa-ai-hint" v-if="!s.matched">{{ s.hint }}</span>
              <button v-else-if="isAdopted(s)" class="oa-ai-done" disabled>已采纳</button>
              <button v-else class="oa-ai-adopt" @click="adoptSuggestion(s)">采纳</button>
            </div>
          </div>
        </div>
        <div v-for="g in groups" :key="g.group_id" class="oa-group">
          <div class="oa-group-title">{{ zh(g.name) }}</div>
          <div v-for="attr in attrsByGroup(g.group_id)" :key="attr.id" class="oa-field" :class="{ 'oa-required-miss': attr.is_required && !hasValue(attr) }">
            <label class="oa-label">
              <span v-if="attr.is_required" class="oa-req">*</span>
              {{ zh(attr.name) }}
              <span class="oa-type" v-if="attr.type === 1">字典</span>
              <span class="oa-type" v-else-if="attr.type === 2">数字</span>
              <span class="oa-type" v-else>文本</span>
            </label>

            <!-- 字典类型 -->
            <div v-if="attr.type === 1" class="oa-dict">
              <div class="oa-dict-row" v-for="(entry, idx) in formValues(attr.id)" :key="idx">
                <input class="oa-input" :placeholder="'搜索并选择…'" :value="entry.value"
                       @focus="openDropdown(attr.id)" @input="onDictSearch(attr, $event)" />
                <button class="oa-opt-x" v-if="attr.is_collection" @click="removeValue(attr, idx)">删除</button>
              </div>
              <button class="oa-add" v-if="attr.is_collection && formValues(attr.id).length === 0" @click="addValue(attr)">添加</button>

              <div class="oa-dropdown" v-if="openDropdownId === attr.id">
                <input class="oa-search" v-model="searchText" placeholder="筛选选项…" @input="onDictSearchInput(attr)" autofocus />
                <div class="oa-opt" v-for="opt in filteredOptions(attr)" :key="opt.id" @click="selectOption(attr, opt)">{{ opt.value }}</div>
                <div class="oa-opt-empty" v-if="!filteredOptions(attr).length">无匹配 / 加载中…</div>
              </div>
              <div class="oa-hint" v-if="!attr.dictionary.length && !dictionaryOptions[attr.id]">
                <button class="oa-link" @click="loadOptions(attr)">加载官方选项</button>
              </div>
            </div>

            <!-- 文本 / 数字类型 -->
            <div v-else class="oa-text">
              <div class="oa-text-row" v-for="(entry, idx) in formValues(attr.id)" :key="idx">
                <input class="oa-input" :type="attr.type === 2 ? 'number' : 'text'"
                       v-model="entry.value"
                       :maxlength="attr.restrictions && attr.restrictions.max_length"
                       @input="touch(attr)" />
                <button class="oa-opt-x" v-if="attr.is_collection" @click="removeValue(attr, idx)">删除</button>
              </div>
              <button class="oa-add" v-if="attr.is_collection && formValues(attr.id).length === 0" @click="addValue(attr)">添加</button>
            </div>
          </div>
        </div>

        <!-- 变体（SKU 组合） -->
        <div class="oa-group" v-if="complexAttributes.length">
          <div class="oa-group-title">变体组合 (complex_attributes)</div>
          <div class="oa-complex-hint">SKU 维度的属性组合（如 颜色×尺寸），以 JSON 编辑：</div>
          <textarea class="oa-complex" v-model="complexJson" @input="touchComplex" spellcheck="false"></textarea>
          <div class="oa-complex-err" v-if="complexError">{{ complexError }}</div>
        </div>
      </div>

      <!-- 实时预览 -->
      <div class="oa-preview">
        <div class="oa-preview-head">
          <span>实时 Ozon Payload（所见即所传）</span>
          <button class="oa-link" @click="copyPreview">复制</button>
        </div>
        <pre class="oa-json">{{ previewJson }}</pre>
      </div>
    </div>

    <div class="oa-loading" v-if="loading">加载类目属性中…</div>

    <div class="oa-footer" v-if="!loading && attributes.length">
      <span class="oa-save-msg" :class="{ ok: saveOk, err: saveErr }">{{ saveMsg }}</span>
      <button class="oa-save" :disabled="saving" @click="save">{{ saving ? '保存中…' : '保存属性' }}</button>
    </div>

    <!-- 改类目弹窗 -->
    <div v-if="showCatModal" class="oa-modal-overlay" @click.self="showCatModal = false">
      <div class="oa-modal">
        <h3>修改 Ozon 类目</h3>
        <p class="oa-modal-tip">改完会自动重新拉取该类目的属性并覆盖当前编辑区。</p>
        <label>description_category_id</label>
        <input class="oa-input" v-model="newCatId" placeholder="如 17037060" />
        <label>type_id（商品类型 ID，可同 category_id）</label>
        <input class="oa-input" v-model="newTypeId" placeholder="如 17037443" />
        <div class="oa-modal-actions">
          <button class="oa-cancel" @click="showCatModal = false">取消</button>
          <button class="oa-confirm" :disabled="changing" @click="changeCategory">{{ changing ? '重拉中…' : '确定并拉取属性' }}</button>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import axios from 'axios'

// Ozon 属性名 → 中文（覆盖常见类目；未命中回退原文）
const OZON_ATTR_ZH = {
  // 通用
  'Название': '商品名称',
  'Бренд': '品牌',
  'Тип': '类型',
  'Модель': '型号',
  'Описание': '描述',
  'Производитель': '制造商',
  'Артикул': '货号',
  'Штрихкод': '条形码',
  'Серия': '系列',
  'Цвет': '颜色',
  'Цвет товара': '商品颜色',
  'Размер': '尺寸',
  'Размер товара': '商品尺寸',
  'Материал': '材质',
  'Состав': '成分',
  'Вес': '重量',
  'Вес с упаковкой, г': '含包装重量(克)',
  'Страна-изготовитель': '生产国',
  'Страна бренда': '品牌所属国',
  'Количество в упаковке': '每包数量',
  'Гарантия': '质保期',
  'Форма': '形状',
  'Объем': '容量',
  'Длина': '长度',
  'Ширина': '宽度',
  'Высота': '高度',
  'Толщина': '厚度',
  'Диаметр': '直径',
  'Мощность': '功率',
  'Напряжение': '电压',
  'Пол': '性别',
  'Возраст': '适用年龄',
  'Сезон': '季节',
  'Стиль': '风格',
  'Назначение': '用途',
  'Комплектация': '套装内容',
  'Особенности': '特点',
  'Размер упаковки': '包装尺寸',
  'Дата производства': '生产日期',
  'Срок годности': '保质期',
  'Сертификат': '认证',
  'EAC': 'EAC认证',
  'Вид товара': '商品类型',
  'Вид крап': '商品类型',
  'TH ВЭД код ЕАЭС': '海关HS编码(EAEU)',
  'Название файла PDF': 'PDF文件名',
  'Ozon.Выделоблочные ссылка': 'Ozon商品链接',
  // 分组名
  'Основные': '基础信息',
  'Характеристики': '产品参数',
  'Дополнительные': '附加信息',
  'Дополнительно': '其他信息',
}

export default {
  name: 'OzonAttributes',
  data() {
    return {
      productId: parseInt(this.$route.params.id, 10),
      product:  {},
      loading: true,
      errorMsg: '',
      attributes: [],
      groups: [],
      form:  {},          // { [attrId]: [{value, value_id}] }
      complexAttributes: [],
      complexJson: '[]',
      complexError: '',
      completeness:  { required_total: 0, required_filled: 0 },
      categoryId: null,
      typeId: null,
      categoryName: '',
      dictionaryOptions:  {},   // { [attrId]: [{id,value}] }
      openDropdownId: null,
      searchText: '',
      saving: false,
      saveMsg: '',
      saveOk: false,
      saveErr: false,
      showCatModal: false,
      newCatId: '',
      newTypeId: '',
      changing: false,
      aiSuggestions: [],
      adoptedKeys:  {},
    }
  },
  computed:  {
    completenessPct() {
      const t = this.completeness.required_total
      if (!t) return 100
      return Math.round((this.completeness.required_filled / t) * 100)
    },
    previewJson() {
      const attrs = this.attributes.map(a => ({
        id: a.id,
        complex_id: 0,
        values: this.formValues(a.id).map(v => v.value_id != null ? { value_id: v.value_id, value: v.value } : { value: v.value }),
      })).filter(a => a.values.length)
      const payload = {
        offer_id: this.product.offer_id || '',
        name: this.product.title_ru || this.product.title_cn || '',
        price: String(this.product.price_rub || 0),
        vat: String(this.product.vat || '0'),
        type_id: this.typeId,
        description_category_id: this.categoryId,
        barcode: this.product.barcode || '',
        attributes: attrs,
      }
      if (this.complexAttributes.length) payload.complex_attributes = this.complexAttributes
      return JSON.stringify(payload, null, 2)
    },
  },
  async mounted() {
    await this.load()
  },
  methods:  {
    zh(name) {
      return OZON_ATTR_ZH[name] || name
    },
    async load() {
      this.loading = true
      this.errorMsg = ''
      try {
        const [prod, attr] = await Promise.all([
          axios.get(`/api/products/${this.productId}`),
          axios.get(`/api/products/${this.productId}/ozon-attributes`),
        ])
        this.product = prod.data
        if (!attr.data.success) {
          this.errorMsg = attr.data.error || '类目属性加载失败'
          this.loading = false
          return
        }
        const d = attr.data
        this.attributes = d.attributes
        this.groups = d.groups
        this.categoryId = d.category_id
        this.typeId = d.type_id
        this.categoryName = d.category_name
        this.completeness = d.completeness
        this.complexAttributes = d.complex_attributes || []
        this.complexJson = JSON.stringify(this.complexAttributes, null, 2)
        // AI 工作台图片分析沉淀的属性建议（一键采纳）
        this.aiSuggestions = (d.ai_suggestions || []).filter(s => s && s.value)
        this.adoptedKeys = {}
        // 初始化 form：从 current 拷贝
        this.form = {}
        for (const a of d.attributes) {
          const cur = (a.current || []).map(v => ({ value: v.value || '', value_id: v.value_id != null ? v.value_id : null }))
          this.form[a.id] = cur.length ? cur: []
        }
        // 内联字典预填
        for (const a of d.attributes) {
          if (a.type === 1 && a.dictionary && a.dictionary.length) {
            this.dictionaryOptions[a.id] = a.dictionary
          }
        }
      } catch (e) {
        this.errorMsg = '加载失败：' + (e.response?.data?.detail || e.message)
      } finally {
        this.loading = false
      }
    },
    attrsByGroup(gid) {
      return this.attributes.filter(a => a.group_id === gid)
    },
    formValues(attrId) {
      return this.form[attrId] || []
    },
    hasValue(attr) {
      const vals = this.formValues(attr.id)
      return vals.some(v => (v.value_id != null) || (v.value || '').trim())
    },
    addValue(attr) {
      if (!this.form[attr.id]) this.form[attr.id] = []
      this.form[attr.id].push({ value: '', value_id: null })
    },
    removeValue(attr, idx) {
      this.form[attr.id].splice(idx, 1)
    },
    touch(attr) {
      // 更新完整度（仅必填项）
      this.recomputeCompleteness()
    },
    recomputeCompleteness() {
      const req = this.attributes.filter(a => a.is_required)
      const filled = req.filter(a => this.hasValue(a))
      this.completeness = { required_total: req.length, required_filled: filled.length }
    },
    async loadOptions(attr) {
      try {
        const r = await axios.get(`/api/products/${this.productId}/ozon-attributes/values?attribute_id=${attr.id}`)
        if (r.data.success) this.dictionaryOptions[attr.id] = r.data.values
      } catch (e) { /* 忽略，下拉里可重试 */ }
    },
    openDropdown(attrId) {
      this.openDropdownId = attrId
      this.searchText = ''
      const attr = this.attributes.find(a => a.id === attrId)
      if (attr && !this.dictionaryOptions[attrId] && (!attr.dictionary || !attr.dictionary.length)) {
        this.loadOptions(attr)
      }
    },
    onDictSearch(attr, e) {
      // 点击选项后回填；这里只同步当前值文本
      const vals = this.formValues(attr.id)
      if (vals[0]) vals[0].value = e.target.value
      this.openDropdown(attr.id)
    },
    onDictSearchInput() { /* searchText 已双向绑定，filteredOptions 实时过滤 */ },
    filteredOptions(attr) {
      const opts = this.dictionaryOptions[attr.id] || attr.dictionary || []
      if (!this.searchText) return opts
      const q = this.searchText.toLowerCase()
      return opts.filter(o => (o.value || '').toLowerCase().includes(q))
    },
    selectOption(attr, opt) {
      const vals = this.formValues(attr.id)
      if (attr.is_collection) {
        if (!vals.length) this.form[attr.id] = []
        this.form[attr.id].push({ value: opt.value, value_id: opt.id })
      } else {
        this.form[attr.id] = [{ value: opt.value, value_id: opt.id }]
      }
      this.openDropdownId = null
      this.searchText = ''
      this.recomputeCompleteness()
    },
    touchComplex() {
      try {
        const parsed = JSON.parse(this.complexJson)
        this.complexAttributes = parsed
        this.complexError = ''
      } catch (e) {
        this.complexError = 'JSON 格式错误：' + e.message
      }
    },
    isAdopted(s) {
      if (this.adoptedKeys[s.key]) return true
      // 用户已在该属性手填了值，也算已采纳
      if (s.matched && s.attr_id != null) {
        const a = this.attributes.find(x => x.id === s.attr_id)
        if (a && this.hasValue(a)) return true
      }
      return false
    },
    adoptSuggestion(s) {
      if (!s.matched || s.attr_id == null) return
      const a = this.attributes.find(x => x.id === s.attr_id)
      if (!a) return
      if (a.type === 1) {
        // 字典属性：预填搜索框，让用户从官方字典确认 value_id（避免误填非法值）
        this.form[s.attr_id] = [{ value: s.value, value_id: null }]
        this.openDropdown(s.attr_id)
        this.searchText = s.value
      } else {
        // 文本/数字属性：直接回填
        this.form[s.attr_id] = [{ value: s.value, value_id: null }]
      }
      this.$set(this.adoptedKeys, s.key, true)
      this.recomputeCompleteness()
      this.saveOk = true
      this.saveErr = false
      this.saveMsg = `已采纳 AI 建议「${s.zh}：${s.value}」，记得点「保存属性」落库`
    },
    async save() {
      this.saving = true
      this.saveMsg = ''
      this.saveOk = false
      this.saveErr = false
      // 组装 attributes（去除空值）
      const attributes = []
      for (const a of this.attributes) {
        const vals = (this.form[a.id] || []).filter(v => (v.value_id != null) || (v.value || '').trim())
        if (vals.length) attributes.push({ id: a.id, values: vals })
      }
      const body = { attributes, complex_attributes: this.complexError ? this.complexAttributes : this.complexAttributes }
      try {
        const r = await axios.put(`/api/products/${this.productId}/ozon-attributes`, body)
        if (r.data.success) {
          this.saveOk = true
          if (r.data.missing_required && r.data.missing_required.length) {
            this.saveMsg = `已保存 ${r.data.saved_count} 项，但 ${r.data.missing_required.length} 个必填仍未填：${r.data.missing_required.map(m => this.zh(m.name)).join('、')}`
            this.saveErr = true
            this.saveOk = false
          } else {
            this.saveMsg = `已保存 ${r.data.saved_count} 项，必填项齐全`
          }
          this.recomputeCompleteness()
        } else {
          this.saveErr = true
          this.saveMsg = r.data.error || '保存失败'
        }
      } catch (e) {
        this.saveErr = true
        this.saveMsg = '保存失败：' + (e.response?.data?.detail || e.message)
      } finally {
        this.saving = false
      }
    },
    copyPreview() {
      navigator.clipboard?.writeText(this.previewJson)
      this.saveMsg = '已复制 payload 到剪贴板'
      this.saveOk = true
    },
    async changeCategory() {
      this.changing = true
      try {
        const r = await axios.post(`/api/products/${this.productId}/change-ozon-category`, {
          ozon_category_id: parseInt(this.newCatId, 10),
          ozon_type_id: parseInt(this.newTypeId || this.newCatId, 10),
        })
        if (r.data.success) {
          this.showCatModal = false
          await this.load()
        } else {
          this.errorMsg = r.data.error || '改类目失败'
        }
      } catch (e) {
        this.errorMsg = '改类目失败：' + (e.response?.data?.detail || e.message)
      } finally {
        this.changing = false
      }
    },
  },
}
</script>

<style scoped>
.ozon-attr-page { max-width: 1180px; margin: 0 auto; padding: 18px 20px 80px; color: #9ca3af; }
.oa-header { display: flex; align-items: center; gap: 16px; flex-wrap: wrap; margin-bottom: 14px; }
.oa-back { display: inline-flex; align-items: center; gap: 4px; background: #ffffff; border: none; border-radius: 8px; padding: 7px 11px; cursor: pointer; font-size: 13px; color: #445; }
.oa-title-block { flex: 1; min-width: 240px; }
.oa-title { font-size: 18px; margin: 0 0 4px; }
.oa-sub { display: flex; gap: 14px; align-items: center; flex-wrap: wrap; font-size: 12.5px; color: #667; }
.oa-link { background: none; border: none; color: #2f6fed; cursor: pointer; display: inline-flex; align-items: center; gap: 3px; font-size: 12.5px; padding: 0; }
.oa-progress { min-width: 200px; }
.oa-progress-bar { height: 8px; background: #ffffff; border-radius: 6px; overflow: hidden; }
.oa-progress-fill { height: 100%; background: #2faf6a; transition: width .3s; }
.oa-progress-text { font-size: 12px; color: #667; display: block; margin-top: 4px; }
.oa-error { background: #ffffff; color: #c0392b; padding: 10px 14px; border-radius: 8px; margin-bottom: 14px; font-size: 13px; }
.oa-body { display: grid; grid-template-columns: 1fr 380px; gap: 20px; align-items: start; }
.oa-group { background: #fff; border: 1px solid #e5e7eb; border-radius: 12px; padding: 14px 16px; margin-bottom: 16px; }
.oa-ai { background: linear-gradient(135deg, #eef4ff, #f7faff); border: 1px solid #d6e4ff; border-radius: 12px; padding: 12px 14px; margin-bottom: 16px; }
.oa-ai-title { font-weight: 600; font-size: 14px; color: #1f3a8a; margin-bottom: 8px; }
.oa-ai-sub { font-weight: 400; font-size: 11.5px; color: #6b7fa3; margin-left: 6px; }
.oa-ai-item { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 7px 0; border-top: 1px dashed #dbe6ff; }
.oa-ai-item:first-of-type { border-top: none; }
.oa-ai-info { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.oa-ai-key { font-size: 12.5px; font-weight: 600; color: #2f4a8a; background: #e0ebff; border-radius: 5px; padding: 2px 7px; }
.oa-ai-val { font-size: 13px; color: #1f2937; }
.oa-ai-attr { font-size: 11.5px; color: #6b7fa3; }
.oa-ai-action { display: flex; align-items: center; gap: 8px; flex-shrink: 0; }
.oa-ai-hint { font-size: 11.5px; color: #9aa3b2; }
.oa-ai-adopt { background: #2f6fed; color: #fff; border: none; border-radius: 7px; padding: 5px 12px; font-size: 12.5px; cursor: pointer; }
.oa-ai-adopt:hover { background: #2560d8; }
.oa-ai-done { background: #e8f5ee; color: #2faf6a; border: 1px solid #bfe6cf; border-radius: 7px; padding: 5px 12px; font-size: 12.5px; cursor: default; }
.oa-group-title { font-weight: 600; font-size: 14px; margin-bottom: 10px; color: #9ca3af; border-left: 3px solid #2f6fed; padding-left: 8px; }
.oa-field { padding: 9px 0; border-bottom: 1px dashed #e5e7eb; }
.oa-field:last-child { border-bottom: none; }
.oa-required-miss .oa-label { color: #c0392b; }
.oa-label { display: block; font-size: 13px; margin-bottom: 6px; font-weight: 500; }
.oa-req { color: #e23b3b; margin-right: 4px; }
.oa-type { font-size: 11px; color: #98a; background: #ffffff; border-radius: 4px; padding: 1px 6px; margin-left: 6px; }
.oa-input { width: 100%; box-sizing: border-box; padding: 7px 10px; border: 1px solid #e5e7eb; border-radius: 7px; font-size: 13px; }
.oa-input:focus { outline: none; border-color: #2f6fed; }
.oa-dict { position: relative; }
.oa-dict-row, .oa-text-row { display: flex; gap: 6px; align-items: center; margin-bottom: 6px; }
.oa-opt-x { background: #ffffff; border: none; border-radius: 6px; padding: 5px 9px; font-size: 12px; cursor: pointer; color: #778; }
.oa-add { background: none; border: 1px dashed #e5e7eb; border-radius: 7px; padding: 5px 10px; cursor: pointer; color: #556; font-size: 12.5px; display: inline-flex; align-items: center; gap: 4px; }
.oa-dropdown { position: absolute; z-index: 30; top: 38px; left: 0; right: 0; max-height: 220px; overflow: auto; background: #fff; border: 1px solid #e5e7eb; border-radius: 8px; box-shadow: 0 6px 20px rgba(0,0,0,.12); }
.oa-search { width: 100%; box-sizing: border-box; padding: 7px 10px; border: none; border-bottom: 1px solid #e5e7eb; font-size: 13px; }
.oa-opt { padding: 7px 10px; font-size: 13px; cursor: pointer; }
.oa-opt:hover { background: #ffffff; }
.oa-opt-empty { padding: 8px 10px; font-size: 12.5px; color: #99a; }
.oa-hint { font-size: 12px; color: #99a; margin-top: 4px; }
.oa-complex-hint { font-size: 12.5px; color: #778; margin-bottom: 6px; }
.oa-complex { width: 100%; box-sizing: border-box; min-height: 120px; font-family: ui-monospace, Menlo, monospace; font-size: 12px; border: 1px solid #e5e7eb; border-radius: 8px; padding: 10px; }
.oa-complex-err { color: #c0392b; font-size: 12px; margin-top: 4px; }
.oa-preview { position: sticky; top: 12px; background: #f4f6f8; border-radius: 12px; padding: 14px; }
.oa-preview-head { display: flex; justify-content: space-between; align-items: center; color: #374151; font-size: 12.5px; margin-bottom: 8px; }
.oa-preview-head .oa-link { color: #0284c7; }
.oa-json { margin: 0; font-family: ui-monospace, Menlo, monospace; font-size: 11.5px; line-height: 1.5; color: #374151; white-space: pre-wrap; word-break: break-all; max-height: 70vh; overflow: auto; }
.oa-loading { text-align: center; padding: 60px; color: #778; }
.oa-footer { position: fixed; bottom: 0; left: 0; right: 0; background: #fff; border-top: 1px solid #e5e7eb; padding: 12px 20px; display: flex; align-items: center; justify-content: flex-end; gap: 14px; }
.oa-save-msg { font-size: 13px; }
.oa-save-msg.ok { color: #2faf6a; }
.oa-save-msg.err { color: #c0392b; }
.oa-save { background: #2f6fed; color: #fff; border: none; border-radius: 8px; padding: 9px 18px; cursor: pointer; font-size: 14px; display: inline-flex; align-items: center; gap: 5px; }
.oa-save:disabled { opacity: .6; }
.oa-modal-overlay { position: fixed; inset: 0; background: rgba(0,0,0,.35); display: flex; align-items: center; justify-content: center; z-index: 50; }
.oa-modal { background: #fff; border-radius: 12px; padding: 20px 22px; width: 360px; }
.oa-modal h3 { margin: 0 0 6px; font-size: 16px; }
.oa-modal-tip { font-size: 12.5px; color: #778; margin: 0 0 12px; }
.oa-modal label { display: block; font-size: 12.5px; color: #556; margin: 10px 0 4px; }
.oa-modal-actions { display: flex; justify-content: flex-end; gap: 10px; margin-top: 16px; }
.oa-cancel { background: #ffffff; border: none; border-radius: 8px; padding: 8px 14px; cursor: pointer; }
.oa-confirm { background: #2f6fed; color: #fff; border: none; border-radius: 8px; padding: 8px 14px; cursor: pointer; }
.oa-confirm:disabled { opacity: .6; }
</style>
