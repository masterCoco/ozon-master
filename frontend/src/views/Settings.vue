<template>
  <div class="settings-page">
    <div class="settings-card">
      <h3 class="card-title">系统配置</h3>

      <!-- 汇率与定价 -->
      <div class="section">
        <h4>汇率与定价</h4>
        <div class="form-row">
          <div class="form-group">
            <label>人民币兑卢布汇率</label>
            <input v-model.number="form.exchange_rate" type="number" step="0.1" class="form-input" />
            <span class="form-hint">当前: 1 CNY = {{ form.exchange_rate }} RUB</span>
          </div>
          <div class="form-group">
            <label>默认目标利润率 (%)</label>
            <input v-model.number="form.default_margin" type="number" class="form-input" />
          </div>
          <div class="form-group">
            <label>包装材料成本 (₽)</label>
            <input v-model.number="form.packaging_cost_rub" type="number" class="form-input" />
          </div>
        </div>
      </div>

      <!-- 利润计算公式（严格对齐用户截图表格） -->
      <div class="section">
        <h4>利润计算公式</h4>

        <!-- 公式展示卡片 — 美化版，清晰区分人民币/卢布 -->
        <div class="formula-card">
          <!-- 成本公式 -->
          <div class="formula-block">
            <div class="formula-row">
              <span class="f-label">⑥ 成本</span>
              <span class="f-eq">=</span>
              <span class="f-var">①进货价</span>
              <span class="f-op">+</span>
              <span class="f-var">③每件佣金</span>
              <span class="f-sub">(15&times;汇率)</span>
              <span class="f-op">+</span>
              <span class="f-var">④起运价</span>
              <span class="f-sub">(固定)</span>
              <span class="f-op">+</span>
              <span class="f-var">⑤运费</span>
              <span class="f-sub">(起运+克重&times;费率)</span>
            </div>
          </div>

          <!-- 售价公式 — 两行分人民币/卢布，视觉突出 -->
          <div class="formula-price-section">
            <div class="formula-price-row formula-cny">
              <div class="price-tag price-tag-cny">人民币售价</div>
              <div class="price-formula">
                <span class="f-label">⑫ P(元)</span>
                <span class="f-eq">=</span>
                <span class="f-var">⑥成本</span>
                <span class="f-op">&divide;</span>
                <span class="f-deno">(1 &minus; ⑦佣金% &minus; ⑧退货% &minus; ⑨优惠券% &minus; ⑩推广% &minus; ⑪利润率%)</span>
              </div>
            </div>
            <div class="formula-price-row formula-rub">
              <div class="price-tag price-tag-rub">卢布售价</div>
              <div class="price-formula">
                <span class="f-label">⑬ P(卢布)</span>
                <span class="f-eq">=</span>
                <span class="f-var">P(元)</span>
                <span class="f-op">&divide;</span>
                <span class="f-var">0.09</span>
              </div>
            </div>
          </div>
        </div>

        <!-- 参数配置 — 按截图列顺序排列 -->
        <!-- 第一行：①②③ -->
        <div class="form-row">
          <div class="form-group">
            <label>① 进货价（元）</label>
            <input v-model.number="form.purchase_price_example" type="number" step="0.01" class="form-input" placeholder="例: 7.35" />
            <span class="form-hint">示例进货价，仅用于公式预览</span>
          </div>
          <div class="form-group">
            <label>② 重量（g）</label>
            <input v-model.number="form.weight_g_example" type="number" step="1" class="form-input" placeholder="例: 87" />
            <span class="form-hint">商品重量(克)</span>
          </div>
          <div class="form-group">
            <label>③ 每件佣金基数</label>
            <input v-model.number="form.per_item_commission_base" type="number" step="0.5" class="form-input" />
            <span class="form-hint">每件佣金基数（默认15，&times;汇率=每件佣金元）</span>
          </div>
          <div class="form-group">
            <label>③ 佣金汇率系数</label>
            <input v-model.number="form.commission_exchange_rate" type="number" step="0.0001" class="form-input" />
            <span class="form-hint">佣金换算汇率（默认 0.0935）</span>
          </div>
        </div>

        <!-- 第二行：④⑤ -->
        <div class="form-row" style="margin-top: 14px">
          <div class="form-group">
            <label>④ 运费起运价（元）</label>
            <input v-model.number="form.base_freight" type="number" step="0.1" class="form-input" />
            <span class="form-hint">固定起步价（如 3.37）</span>
          </div>
          <div class="form-group">
            <label>⑤ 重量费率 (元/克)</label>
            <input v-model.number="form.weight_freight_rate" type="number" step="0.001" class="form-input" />
            <span class="form-hint">每克附加运费（默认 0.028 元/克）</span>
          </div>
        </div>

        <!-- 第三行：⑦⑧⑨⑩ -->
        <div class="form-row" style="margin-top: 14px">
          <div class="form-group">
            <label>⑦ 平台佣金 (%)</label>
            <input v-model.number="form.commission_pct" type="number" step="0.5" class="form-input" />
            <span class="form-hint">Ozon平台佣金（确定，如 12%）</span>
          </div>
          <div class="form-group">
            <label>⑧ 退货损耗 (%)</label>
            <input v-model.number="form.return_loss_pct" type="number" step="0.5" class="form-input" />
            <span class="form-hint">退货/退款损失（退货数据，如 4%）</span>
          </div>
          <div class="form-group">
            <label>⑨ 优惠券 (%)</label>
            <input v-model.number="form.coupon_pct" type="number" step="0.5" class="form-input" />
            <span class="form-hint">平台优惠券抵扣（保发佣，如 0%）</span>
          </div>
          <div class="form-group">
            <label>⑩ 推广费 (%)</label>
            <input v-model.number="form.ad_budget_pct" type="number" step="0.5" class="form-input" />
            <span class="form-hint">广告推广预算（保知和，如 5%）</span>
          </div>
        </div>

        <!-- 第四行：⑪⑬ -->
        <div class="form-row" style="margin-top: 14px">
          <div class="form-group">
            <label>⑪ 目标利润率 (%)</label>
            <input v-model.number="form.target_margin_pct" type="number" step="1" class="form-input" />
            <span class="form-hint">期望利润率（自定支，如 8/20/30/50）</span>
          </div>
          <div class="form-group">
            <label>⑬ P(元)&rarr;P(卢布) 除数</label>
            <input v-model.number="form.rub_conversion_divisor" type="number" step="0.01" class="form-input" />
            <span class="form-hint">售价元转卢布的除数（默认 0.09，即 &divide;0.09）</span>
          </div>
        </div>

        <!-- 实时预览表格 -->
        <div class="preview-section" v-if="form.purchase_price_example != null && form.weight_g_example != null">
          <h5 class="preview-title">公式预览（按当前参数）</h5>
          <table class="preview-table">
            <thead>
              <tr>
                <th>①进货价</th><th>②重量(g)</th><th>③每件佣金</th><th>④起运价</th><th>⑤运费</th>
                <th>⑥成本</th><th class="th-cny">⑫ 人民币(元)</th><th class="th-rub">⑬ 卢布(₽)</th><th>利润(元)</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="mr in [8, 20, 30, 50]" :key="mr">
                <td>{{ form.purchase_price_example?.toFixed(2) }}</td>
                <td>{{ form.weight_g_example }}</td>
                <td>{{ (form.per_item_commission_base * (form.commission_exchange_rate || 0.0935)).toFixed(4) }}</td>
                <td>{{ form.base_freight?.toFixed(2) }}</td>
                <td>{{ ((form.base_freight || 0) + (form.weight_g_example || 0) * (form.weight_freight_rate || 0.028)).toFixed(3) }}</td>
                <td class="cost-cell">{{ previewCost }}</td>
                <td class="price-cell">{{ previewPrice(mr) }}</td>
                <td class="rub-cell">{{ previewRub(mr) }}</td>
                <td class="profit-cell">{{ previewProfit(mr) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <!-- 物流渠道（精简） -->
      <div class="section">
        <h4>物流渠道</h4>
        <div class="form-row">
          <div class="form-group">
            <label>头程方式（中国&rarr;俄罗斯）</label>
            <select v-model="form.first_mile_method" class="form-input">
              <option value="air_economy">空运经济（8-15天）</option>
              <option value="air_express">空运快线（5-10天）</option>
              <option value="railway">铁路货运（20-35天）</option>
            </select>
          </div>
          <div class="form-group">
            <label>尾程区域（Ozon派送）</label>
            <select v-model="form.logistics_zone" class="form-input">
              <option value="zone_1">莫斯科地区</option>
              <option value="zone_2">中部地区</option>
              <option value="zone_3">远东地区</option>
            </select>
          </div>
        </div>
      </div>

      <!-- 1688 Cookie -->
      <div class="section">
        <h4>1688 Cookie配置</h4>
        <p class="section-desc">
          登录 <a href="https: //www.1688.com" target="_blank">1688.com</a> 后，按 F12 → Application → Cookies → 复制所有Cookie值（粘贴整段即可），系统将使用你的登录态进行真实采集。
        </p>
        <div class="form-group full-width">
          <label>1688 Cookie 字符串</label>
          <textarea v-model="form.cookie_1688" class="form-textarea" rows="3" placeholder="cna=xxx; _csrf_token=xxx; ...  (从1688登录后的页面复制完整Cookie)"></textarea>
          <span class="form-hint">Cookie会用于Playwright自动化浏览器采集1688真实商品数据</span>
        </div>
      </div>

      <!-- AI API -->
      <div class="section">
        <h4>AI优化配置</h4>
        <p class="section-desc">配置AI翻译优化服务API。支持DeepSeek、通义千问等兼容OpenAI接口的服务。</p>
        <div class="form-row">
          <div class="form-group">
            <label>API Key</label>
            <input v-model="form.ai_api_key" type="password" placeholder="sk-..." class="form-input" />
            <span class="form-hint">
              <a href="https: //platform.deepseek.com" target="_blank">获取DeepSeek API Key</a>
              | 不填则使用本地模板优化
            </span>
          </div>
          <div class="form-group">
            <label>模型</label>
            <select v-model="form.ai_model" class="form-input">
              <option value="deepseek-chat">DeepSeek Chat</option>
              <option value="deepseek-reasoner">DeepSeek Reasoner</option>
              <option value="gpt-4o-mini">GPT-4o Mini</option>
              <option value="qwen-turbo">通义千问 Turbo</option>
            </select>
          </div>
        </div>
      </div>

      <!-- Ozon API -->
      <div class="section">
        <h4>Ozon API配置</h4>
        <p class="section-desc">在Ozon卖家后台 → 设置 → API密钥 中获取。</p>
        <div class="form-row">
          <div class="form-group">
            <label>Client ID</label>
            <input v-model="form.ozon_client_id" type="text" class="form-input" />
          </div>
          <div class="form-group">
            <label>API Key</label>
            <input v-model="form.ozon_api_key" type="password" class="form-input" />
          </div>
        </div>
      </div>

      <!-- AI生图与OSS配置 -->
      <div class="section">
        <h4>AI生图与OSS配置</h4>
        <p class="section-desc">
          配置 AI 商品图生成（apimart）与图片存储（阿里 OSS）。生图流程：千问优化文案 → apimart 按 SKU 生图 → 上传 OSS → 回填商品图。
        </p>
        <div class="form-row">
          <div class="form-group">
            <label>apimart API Key</label>
            <input v-model="form.apimart_api_key" type="password" placeholder="sk-..." class="form-input" />
            <span class="form-hint">
              <a href="https: //api.apimart.ai" target="_blank">获取 apimart API Key</a>
              | 不填则跳过 AI 生图
            </span>
          </div>
          <div class="form-group">
            <label>apimart 代理地址（可选）</label>
            <input v-model="form.apimart_proxy" type="text" placeholder="http: //127.0.0.1:7890" class="form-input" />
            <span class="form-hint">国内直连 api.apimart.ai 常被 DNS 污染超时，填本地代理（如 Clash/V2Ray 端口）可解决</span>
          </div>
        </div>
        <div class="form-row" style="margin-top: 12px">
          <div class="form-group">
            <label>OSS AccessKeyId</label>
            <input v-model="form.oss_access_key_id" type="text" class="form-input" />
          </div>
          <div class="form-group">
            <label>OSS AccessKeySecret</label>
            <input v-model="form.oss_access_key_secret" type="password" class="form-input" />
          </div>
        </div>
        <div class="form-row" style="margin-top: 12px">
          <div class="form-group">
            <label>OSS Bucket 名称</label>
            <input v-model="form.oss_bucket_name" type="text" placeholder="aabbcc-112233" class="form-input" />
          </div>
          <div class="form-group">
            <label>OSS Endpoint</label>
            <input v-model="form.oss_endpoint" type="text" placeholder="oss-cn-beijing.aliyuncs.com" class="form-input" />
          </div>
        </div>
        <div class="form-row" style="margin-top: 14px">
          <button @click="testOss" :disabled="testingOss" class="btn-test">
            {{ testingOss ? '测试中...' : '测试 OSS 连接' }}
          </button>
          <button @click="testApimart" :disabled="testingApimart" class="btn-test">
            {{ testingApimart ? '测试中...' : '测试 apimart 余额' }}
          </button>
          <span v-if="testMsg" class="test-msg" :class="testOk ? 'ok' : 'err'">{{ testMsg }}</span>
        </div>
      </div>

      <div class="form-actions">
        <button @click="saveSettings" :disabled="saving" class="btn-save">
          {{ saving ? '保存中...' : '保存设置' }}
        </button>
        <span v-if="saved" class="success-msg">设置已保存{{ form.cookie_1688 ? '（Cookie已注入采集引擎）' : '' }}</span>
      </div>
    </div>

    <div class="settings-card tips-card">
      <h3 class="card-title">使用提示</h3>
      <div class="tips">
        <div class="tip-item">
          <span class="tip-num">1</span>
          <div>
            <strong>配置1688 Cookie解锁真实采集</strong>
            <p>登录1688 → 复制Cookie → 粘贴到设置页 → 保存。智能选品将使用你的登录态采集真实价格/销量/体积数据。</p>
          </div>
        </div>
        <div class="tip-item">
          <span class="tip-num">2</span>
          <div>
            <strong>智能选品v3：数据驱动而非品类固定</strong>
            <p>去「轻小件选品」试试新版本：不再是15个死品类，而是40+关键词自动发现，重量+体积双维计算物流成本。</p>
          </div>
        </div>
        <div class="tip-item">
          <span class="tip-num">3</span>
          <div>
            <strong>配置AI API后解锁高级优化</strong>
            <p>真实俄语标题/描述生成，SEO关键词优化，智能定价建议</p>
          </div>
        </div>
        <div class="tip-item">
          <span class="tip-num">4</span>
          <div>
            <strong>配置Ozon API后解锁一键上架</strong>
            <p>在Ozon卖家后台获取API密钥，即可自动推品到店铺</p>
          </div>
        </div>
        <div class="tip-item">
          <span class="tip-num">5</span>
          <div>
            <strong>配置 apimart + OSS 解锁 AI 生图</strong>
            <p>填入 apimart Key（国内需配代理）与阿里 OSS 密钥，即可在「商品」页按 SKU 自动生图并上传回填</p>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import axios from 'axios'
import { toast } from '../utils/toast'

export default {
  name: 'Settings',
  data() {
    return {
      form:  {
        exchange_rate: 12,
        default_margin: 30,
        default_logistics: 500,
        packaging_cost_rub: 15,
        first_mile_method: 'air_economy',
        logistics_zone: 'zone_1',
        ad_budget_pct: 5,
        return_loss_pct: 3,
        cookie_1688: '',
        ozon_api_key: '',
        ozon_client_id: '',
        ai_api_key: '',
        ai_model: 'deepseek-chat',
        apimart_api_key: '',
        apimart_proxy: '',
        oss_access_key_id: '',
        oss_access_key_secret: '',
        oss_bucket_name: 'aabbcc-112233',
        oss_endpoint: 'oss-cn-beijing.aliyuncs.com',
        // 利润计算（严格对齐截图序号）
        per_item_commission_base: 15,       // ③ 每件佣金基数
        commission_exchange_rate: 0.0935,    // ③ 佣金汇率系数
        base_freight: 3.37,                  // ④ 运费起运价
        weight_freight_rate: 0.028,          // ⑤ 重量费率(元/克)
        commission_pct: 12.0,                // ⑦ 平台佣金%
        return_loss_pct: 4.0,                // ⑧ 退货损耗%
        coupon_pct: 0.0,                     // ⑨ 优惠券%
        ad_budget_pct: 5.0,                  // ⑩ 推广费%
        target_margin_pct: 25.0,             // ⑪ 目标利润率%
        rub_conversion_divisor: 0.09,        // ⑬ 元转卢布除数
        // 预览用示例
        purchase_price_example: 7.35,
        weight_g_example: 87,
      },
      saving: false,
      saved: false,
      testingOss: false,
      testingApimart: false,
      testMsg: '',
      testOk: false
    }
  },
  computed: {
    // 利润公式预览（computed 保证响应式追踪稳定）
    p3() {
      const f = this.form || {}
      return (f.per_item_commission_base || 0) * (f.commission_exchange_rate || 0.0935)
    },
    p5() {
      const f = this.form || {}
      return (f.base_freight || 0) + (f.weight_g_example || 0) * (f.weight_freight_rate || 0.028)
    },
    previewCost() {
      const f = this.form || {}
      const p1 = f.purchase_price_example || 0
      return (p1 + this.p3 + (f.base_freight || 0) + this.p5).toFixed(4)
    }
  },
  async mounted() {
    try {
      const res = await axios.get('/api/settings')
      if (res.data && typeof res.data === 'object') {
        // 示例字段用前端默认值，不被后端 null/0 覆盖
        const { purchase_price_example: _p, weight_g_example: _w, ...rest } = res.data
        Object.assign(this.form, rest)
      }
    } catch (e) {
      console.warn('加载设置失败，使用默认值', e)
    }
  },
  methods:  {
    async saveSettings() {
      this.saving = true
      this.saved = false
      try {
        await axios.put('/api/settings', this.form)
        this.saved = true
        setTimeout(() => this.saved = false, 3000)
      } catch (e) {
        toast.error('保存失败：' + (e.response?.data?.detail || e.message))
      }
      this.saving = false
    },
    async testOss() {
      this.testingOss = true
      this.testMsg = ''
      try {
        const res = await axios.get('/api/images/test-oss', { timeout: 20000 })
        if (res.data.success) {
          this.testOk = true
          this.testMsg = `OSS 连接正常（bucket: ${res.data.bucket}）`
        } else {
          this.testOk = false
          this.testMsg = res.data.message
        }
      } catch (e) {
        this.testOk = false
        this.testMsg = '请求失败：' + (e.response?.data?.detail || e.message)
      }
      this.testingOss = false
    },
    // （p3/p5/previewCost 已移至 computed）
    previewPrice(marginPct) {
      const cost = parseFloat(this.previewCost)
      const total = marginPct + (this.form.commission_pct || 0) + (this.form.return_loss_pct || 0) + (this.form.coupon_pct || 0) + (this.form.ad_budget_pct || 0)
      const den = Math.max(0.01, 1 - total / 100)
      return (cost / den).toFixed(2)
    },
    previewRub(marginPct) {
      const div = this.form.rub_conversion_divisor || 0.09
      return Math.round(parseFloat(this.previewPrice(marginPct)) / div)
    },
    previewProfit(marginPct) {
      const sp = parseFloat(this.previewPrice(marginPct))
      const cost = parseFloat(this.previewCost)
      const fees = sp * ((this.form.commission_pct || 0) + (this.form.return_loss_pct || 0) + (this.form.coupon_pct || 0) + (this.form.ad_budget_pct || 0)) / 100
      return (sp - cost - fees).toFixed(2)
    },
    async testApimart() {
      this.testingApimart = true
      this.testMsg = ''
      try {
        const res = await axios.get('/api/images/test-apimart', { timeout: 25000 })
        if (res.data.success) {
          this.testOk = true
          this.testMsg = `apimart 连接正常（余额: ${JSON.stringify(res.data.balance)}）`
        } else {
          this.testOk = false
          this.testMsg = res.data.message
        }
      } catch (e) {
        this.testOk = false
        this.testMsg = '请求失败：' + (e.response?.data?.detail || e.message)
      }
      this.testingApimart = false
    }
  }
}
</script>

<style scoped>
.settings-page { max-width: 900px; }
.settings-card {
  background: #ffffff;
  border: 1px solid #e5e7eb;
  border-radius: 12px;
  padding: 24px;
  margin-bottom: 20px;
}
.card-title {
  font-size: 18px; font-weight: 600; color: #1f2937;
  margin-bottom: 24px; padding-bottom: 16px;
  border-bottom: 1px solid #e5e7eb;
}
.section { margin-bottom: 28px; }
.section h4 { font-size: 15px; font-weight: 600; color: #374151; margin-bottom: 8px; }
.section-desc { font-size: 13px; color: #374151; margin-bottom: 14px; }
.section-desc a { color: #0284c7; text-decoration: none; }
.form-row { display: flex; gap: 20px; }
.form-group { flex: 1; }
.form-group label { display: block; font-size: 13px; color: #374151; margin-bottom: 6px; font-weight: 500; }
.form-input {
  width: 100%; padding: 10px 14px;
  background: #f4f6f8; border: 1px solid #e5e7eb; border-radius: 8px;
  color: #1f2937; font-size: 14px; outline: none;
}
.form-input:focus { border-color: #3b82f6; }
.form-textarea {
  width: 100%; padding: 10px 14px;
  background: #f4f6f8; border: 1px solid #e5e7eb; border-radius: 8px;
  color: #1f2937; font-size: 13px; font-family: 'Courier New', monospace;
  outline: none; resize: vertical;
}
.form-textarea:focus { border-color: #3b82f6; }
.full-width { width: 100%; margin-bottom: 0; }
.form-hint { display: block; font-size: 12px; color: #9ca3af; margin-top: 4px; }

/* 公式卡片 — 美化版 */
.formula-card {
  background: linear-gradient(135deg, #f8fafc 0%, #f1f5f9 100%);
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 20px 24px;
  margin-bottom: 18px;
}
.formula-block { margin-bottom: 14px; }
.formula-row {
  display: flex; align-items: center; gap: 6px; flex-wrap: wrap;
  font-size: 13px; line-height: 2.2;
}
.f-label { font-weight: 700; color: #1e293b; min-width: 52px; }
.f-eq { color: #64748b; font-weight: 600; margin: 0 2px; }
.f-var { color: #3b82f6; font-weight: 600; }
.f-op { color: #94a3b8; margin: 0 2px; }
.f-sub { color: #94a3b8; font-size: 11.5px; }
.f-deno { color: #475569; }

/* 售价公式区 — 人民币/卢布分行突出 */
.formula-price-section {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-top: 4px;
  padding-top: 14px;
  border-top: 1px dashed #cbd5e1;
}
.formula-price-row {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 10px 14px;
  border-radius: 10px;
  transition: background 0.15s;
}
.formula-cny {
  background: rgba(59, 130, 246, 0.06);
  border-left: 3px solid #3b82f6;
}
.formula-rub {
  background: rgba(5, 150, 105, 0.06);
  border-left: 3px solid #059669;
}
.price-tag {
  font-size: 11.5px;
  font-weight: 700;
  letter-spacing: 0.5px;
  white-space: nowrap;
  padding: 4px 10px;
  border-radius: 6px;
  min-width: 72px;
  text-align: center;
}
.price-tag-cny {
  background: #3b82f6;
  color: #fff;
}
.price-tag-rub {
  background: #059669;
  color: #fff;
}
.price-formula {
  display: flex;
  align-items: center;
  gap: 5px;
  flex-wrap: wrap;
  font-size: 13px;
}
.form-hint a { color: #0284c7; text-decoration: none; }
.form-hint a:hover { text-decoration: underline; }
.form-actions { display: flex; align-items: center; gap: 16px; padding-top: 8px; }
.btn-save {
  padding: 12px 32px; background: #3b82f6;
  border: none; border-radius: 10px; color: #ffffff;
  font-size: 15px; font-weight: 600; cursor: pointer;
}
.btn-save:hover { background: #2563eb; }
.btn-save:disabled { opacity: 0.5; cursor:not-allowed; }
.success-msg { color: #81c784; font-size: 14px; }
.btn-test {
  padding: 9px 18px; background: #f4f6f8; border: 1px solid #e5e7eb;
  border-radius: 8px; color: #374151; font-size: 13px; font-weight: 500; cursor: pointer;
}
.btn-test:hover:not(:disabled) { border-color: #4fc3f7; color: #0284c7; }
.btn-test:disabled { opacity: 0.5; cursor:not-allowed; }
.test-msg { font-size: 13px; margin-left: 4px; }
.test-msg.ok { color: #81c784; }
.test-msg.err { color: #e57373; }
.tips-card { background: rgba(59, 130, 246, 0.05); border-color: rgba(59, 130, 246, 0.2); }
.tips { display: flex; flex-direction: column; gap: 18px; }
.tip-item { display: flex; gap: 14px; }
.tip-num {
  width: 28px; height: 28px; background: rgba(59, 130, 246, 0.2);
  border-radius: 50%; display: flex; align-items: center; justify-content: center;
  font-size: 13px; font-weight: 700; color: #0284c7; flex-shrink: 0; margin-top: 2px;
}
.tip-item strong { font-size: 14px; color: #374151; }
.tip-item p { font-size: 12px; color: #374151; margin-top: 4px; }

/* 公式预览区 */
.preview-section { margin-top: 18px; }
.preview-title { font-size: 13px; font-weight: 600; color: #374151; margin-bottom: 10px; }
.preview-table {
  width: 100%; border-collapse: collapse; font-size: 12px;
  background: #ffffff; border: 1px solid #e5e7eb; border-radius: 8px; overflow: hidden;
}
.preview-table th {
  background: #f9fafb; padding: 8px 6px; border-bottom: 1px solid #e5e7eb;
  color: #374151; font-weight: 600; text-align: center; font-size: 11.5px;
}
.th-cny { color: #3b82f6 !important; }
.th-rub { color: #059669 !important; }
.preview-table td {
  padding: 7px 6px; border-bottom: 1px solid #f3f4f6; text-align: center;
  color: #1f2937; font-variant-numeric: tabular-nums;
}
.preview-table tbody tr:last-child td { border-bottom: none; }
.preview-table tbody tr:hover { background: #fafbfc; }
.cost-cell { font-weight: 700; color: #1f2937; }
.price-cell { font-weight: 600; color: #3b82f6; }
.rub-cell { font-weight: 600; color: #059669; }
.profit-cell { font-weight: 600; color: #d97706; }
</style>
