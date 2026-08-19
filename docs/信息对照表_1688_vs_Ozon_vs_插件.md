# 1688 采集 vs Ozon 上架 — 信息对照表

> 产出自：产品经理 许清楚
> 场景：大B哥在 1688 采集指甲钳套装6件套（3 个颜色 SKU），截图显示 SKU=0、重量缺失、包装尺寸缺失
> 数据链路：extractors.js（插件提取）→ extension_importer.py（标准化入库）→ ai_completer.py（AI 补全）→ ozon_lister.py（构建 payload）→ ozon_api.py（发送 Ozon）

---

## 一、Ozon v3/product/import 字段总览

### 1.1 Ozon API 硬性必填字段（缺一个直接 400 报错）

| # | Ozon 字段 | 类型 | 说明 | 大B哥场景 |
|---|----------|------|------|-----------|
| 1 | `offer_id` | string(50) | 商家自定义 SKU，全店唯一 | 需要 AI 生成 |
| 2 | `name` | string(500) | 商品名称（俄语） | 需要 AI 翻译 |
| 3 | `price` | string | 售价（卢布） | 需要 AI 反向定价 |
| 4 | `vat` | string | 增值税率："0"/"0.1"/"0.2" | 需要预判+人工确认 |
| 5 | `currency_code` | string | 货币代码，固定 "RUB" | 系统默认 |
| 6 | `images` | array[string] | 商品图片 URL，最多 10 张 | 1688 可采 |
| 7 | `description_category_id` | int | Ozon 描述类目 ID | 需要 AI 匹配 |
| 8 | `type_id` | int | Ozon 商品类型 ID | 需要 AI 匹配 |

### 1.2 Ozon 物流必填字段（技术上可选，但无值无法上架/发货）

| # | Ozon 字段 | 类型 | 说明 | 大B哥场景 |
|---|----------|------|------|-----------|
| 9 | `weight` | int | 商品重量（克） | 1688 有但插件没采到 |
| 10 | `weight_unit` | string | 重量单位："g"/"kg" | 系统默认 "g" |
| 11 | `height` | int | 包装高度（mm） | 1688 有但插件没采到 |
| 12 | `depth` | int | 包装深度/长度（mm） | 1688 有但插件没采到 |
| 13 | `width` | int | 包装宽度（mm） | 1688 有但插件没采到 |
| 14 | `dimension_unit` | string | 尺寸单位："mm"/"cm" | 系统默认 "mm" |

### 1.3 Ozon 商品属性字段（按类目不同，部分必填）

| # | Ozon 字段 | 类型 | 说明 | 大B哥场景 |
|---|----------|------|------|-----------|
| 15 | `attributes` | array | 类目属性列表 [{id, complex_id, values}] | 需要 AI 从规格表映射 |
| 16 | `barcode` | string | EAN-13 条码，大部分类目必填 | 1688 没有，需采购 |
| 17 | `description` | string(5000) | 商品描述（俄语） | 需要 AI 翻译 |
| 18 | `complex_attributes` | array | SKU 变体（颜色/尺码等） | 1688 有3个颜色但插件没采到 |
| 19 | `old_price` | string | 划线价（原价） | 需要 AI 计算 |

### 1.4 Ozon 不需要但可辅助的字段

| # | 字段 | 说明 |
|---|------|------|
| - | `keywords` | Ozon 已废弃搜索标签字段（2024年起不再支持），但仍影响 AI 标题生成质量 |

---

## 二、完整三列对照表（按 Ozon 必填优先级排序）

### A 组：Ozon 硬性必填 — 缺一个上架直接失败

| Ozon 字段 | 必填 | Ozon 说明 | 1688 页面有没有 | 在 1688 哪个位置 | 插件采了没 | 存入 Product 没 | AI 补全了没 | 缺口处理方式 |
|-----------|------|-----------|----------------|-----------------|-----------|----------------|-------------|-------------|
| **offer_id** | 必填 | 商家自定义 SKU，全店唯一，最长 50 字符 | 没有 | 1688 无此概念（1688 用 offerId 但那是 1688 的商品 ID，不是卖家 SKU） | 没采（extractors.js 不采） | 没存（importer 里 offer_id=""） | AI 生成 `OZN-{id:06d}` | **AI 生成**（已实现，ai_completer Step 5） |
| **name** | 必填 | 商品名称，俄语，最长 500 字符 | 有（中文） | 商品标题栏，`h1.title-text` 或 `window.runParams.data.offer.title` | 采了（title 字段） | 存了（title_cn） | AI 翻译为 title_ru | **AI 生成**（已实现，ai_completer Step 1+2） |
| **price** | 必填 | 售价，卢布，数字字符串 | 有（人民币） | 价格栏，阶梯价格区域 | 采了（price_cny） | 存了（price_cny） | AI 反向定价为 price_rub | **AI 生成**（已实现，ai_completer Step 1） |
| **vat** | 必填 | 增值税率："0"/"0.1"/"0.2" | 没有 | 1688 无 VAT 概念 | 没采（_guessVat 按类目猜） | 存了（vat，默认 "0"） | AI 预判 | **预判+人工确认**（用户审核时改，默认 "0" 可过审） |
| **currency_code** | 必填 | 货币代码，固定 "RUB" | 不适用 | - | 不需要采 | 系统默认 "RUB" | 不需要 | **不需要**（硬编码 "RUB"） |
| **images** | 必填 | 商品图片 URL 数组，最多 10 张 | 有 | 主图轮播区 + 详情图区域 | 采了（_pickImages + _extractImagesFromDOM） | 存了（images JSON） | 不需要 | **已闭环**（但需验证 URL 是否为 HTTPS，Ozon 要求 HTTPS） |
| **description_category_id** | 必填 | Ozon 描述类目 ID | 没有 | 1688 有自己的类目体系 | 采了 1688 类目名（category） | 存了（category 字符串） | AI 匹配 → ozon_category_id | **AI 生成**（已实现，ai_completer Step 3） |
| **type_id** | 必填 | Ozon 商品类型 ID | 没有 | 同上 | 同上 | 存了（ozon_type_id） | AI 匹配 → ozon_type_id | **AI 生成**（已实现，ai_completer Step 3） |

### B 组：Ozon 物流必填 — 无值商品无法入仓/发货

| Ozon 字段 | 必填 | Ozon 说明 | 1688 页面有没有 | 在 1688 哪个位置 | 插件采了没 | 存入 Product 没 | AI 补全了没 | 缺口处理方式 |
|-----------|------|-----------|----------------|-----------------|-----------|----------------|-------------|-------------|
| **weight** | 实际必填 | 商品重量，单位克 | 有时有 | 规格参数表「毛重/净重/重量」行；部分卖家不填 | 采了但经常采不到（_parseWeight + _extractWeightFromDOM） | 存了（weight_kg） | 没补全 | **修插件**（DOM 选择器可能过时）+ **AI 兜底**（从规格表/详情图推断） |
| **weight_unit** | 实际必填 | "g" 或 "kg" | 不适用 | - | 不需要采 | 系统默认 "g" | 不需要 | **不需要**（硬编码 "g"） |
| **height** | 实际必填 | 包装高度，单位 mm | 有时有 | 规格参数表「包装尺寸」行；或详情图标注 | 采了但经常采不到（_extractPackageSizeFromDOM） | 存了（package_size 字符串，lister 解析为 h/d/w） | 没补全 | **修插件** + **手动填**（大B哥量包后输入） |
| **depth** | 实际必填 | 包装深度/长度，单位 mm | 同上 | 同上 | 同上 | 同上 | 没补全 | 同上 |
| **width** | 实际必填 | 包装宽度，单位 mm | 同上 | 同上 | 同上 | 同上 | 没补全 | 同上 |
| **dimension_unit** | 实际必填 | "mm" 或 "cm" | 不适用 | - | 不需要采 | 系统默认 "mm" | 不需要 | **不需要**（硬编码 "mm"） |

### C 组：Ozon 商品属性 — 按类目不同部分必填

| Ozon 字段 | 必填 | Ozon 说明 | 1688 页面有没有 | 在 1688 哪个位置 | 插件采了没 | 存入 Product 没 | AI 补全了没 | 缺口处理方式 |
|-----------|------|-----------|----------------|-----------------|-----------|----------------|-------------|-------------|
| **attributes** | 类目相关 | 类目属性数组 [{id, complex_id, values:[{value}]}]，部分类目有必填属性 | 有（中文规格表） | 规格参数表区域（品牌/材质/产地/颜色等） | 采了（_pickSpecs / _extractSpecsFromDOM） | 存了（specs JSON） | AI 映射（ai_completer Step 4） | **AI 生成**（已实现，但映射覆盖率取决于中俄对照表完整度） |
| **barcode** | 大部分类目必填 | EAN-13 条码 | 几乎没有 | 1688 极少数卖家在规格表填了条码 | 采了但通常空（_pick barcode 路径） | 存了（barcode，通常空） | 没补全 | **手动采购**（需购买 EAN-13 条码池）或 **AI 生成临时码**（Ozon 支持自动分配） |
| **description** | 可选但强烈建议 | 商品描述，俄语，最长 5000 字符 | 有（中文） | 详情描述区域（HTML 富文本） | 采了（description_cn） | 存了（description_cn） | AI 翻译为 description_ru | **AI 生成**（已实现，ai_completer Step 1） |
| **complex_attributes** | 有变体时必填 | SKU 变体数组，每个变体含颜色/尺码等属性值 | 有 | SKU 选择区（颜色按钮/尺码按钮） | 采了但大B哥场景采到 0 个（_pickVariants + _extractVariantsFromDOM 失败） | 存了（variants JSON） | AI 映射（ai_completer Step 6，但依赖 variants 非空） | **修插件**（最紧急 — DOM 选择器过时导致采不到 SKU） |
| **old_price** | 可选 | 划线价，需大于 price | 没有 | 1688 无划线价概念 | 不采 | 没存（AI 计算） | AI 计算（默认 price_rub * 1.2） | **AI 生成**（已实现，ozon_lister._build_ozon_payload） |

---

## 三、大B哥场景专项诊断

### 3.1 为什么 SKU = 0（应该 3 个）

**数据流追踪**：
```
1688 页面 SKU 按钮 → extractors.js._pickVariants() → variants 数组 → extension_importer → Product.variants → ai_completer._step_map_variants() → complex_attributes
```

**失败点定位**：

`_pickVariants()` 有两条路径，两条都可能失败：

| 路径 | 方法 | 为什么会失败 |
|------|------|-------------|
| 路径1：JS 数据对象 | 尝试 `offer.skuList`/`offer.skus`/`offer.skuInfo.skuList` 等 10+ 个路径 | 1688 近期改版后，SKU 数据的 JS 变量路径可能变了，或者数据在异步加载后才注入（插件执行时 window 变量还没准备好） |
| 路径2：DOM 提取 | 查 `.sku-attr-list`/`.sku-prop`/`[class*='sku-attr']` 等选择器 | 1688 改版后 CSS 类名可能变了（如改成 `.sku-option`/`.prop-item` 等新类名） |
| 路径3：兜底 | 从 `.color-list`/`.sku-color` 提颜色 | 同上，类名可能过时 |

**根因判断**：1688 页面改版导致 **DOM 选择器过时** + **JS 数据路径不匹配**。插件代码里写的选择器是历史版本，和当前 1688 页面结构对不上。

**修复方向**（给架构师）：
1. 用大B哥的实际 1688 链接，在浏览器 DevTools 里 dump 当前页面的 `window.runParams` 完整结构，找到 SKU 数据的真实路径
2. 用 DevTools Elements 面板检查颜色按钮的真实 DOM 结构和 class 名
3. 更新 `_pickVariants()` 的路径候选列表和 `_extractVariantsFromDOM()` 的选择器
4. 增加 **延迟重试机制**：首次提取如果 variants 为空，等 2 秒后再试一次（应对异步加载）

### 3.2 为什么重量缺失

**数据流追踪**：
```
1688 规格表/详情 → extractors.js._parseWeight() + _extractWeightFromDOM() → weight_g → extension_importer → weight_kg → ozon_lister → weight(g)
```

**失败点定位**：

| 路径 | 方法 | 为什么会失败 |
|------|------|-------------|
| JS 数据对象 | `_pick(offer, ["weight", "weightInfo.weight", "logistics.weight", ...])` | 1688 可能不把重量放在 offer 对象里，或者字段名不同 |
| DOM 规格表 | 查 `.attrs table tr` 里匹配「毛重/净重/重量」的行 | 卖家可能没在规格表里填重量；或选择器 `.attrs table tr` 过时 |
| 全文正则 | 在 `document.body.innerText` 里匹配 `毛重：xxx kg` | 卖家没在任何地方写重量 |

**根因判断**：两种可能 ——
1. **卖家没填**：1688 很多小商品卖家不填重量字段（指甲钳这种小件尤其常见）
2. **选择器过时**：和 SKU 同理，规格表的 DOM 结构可能变了

**修复方向**：
1. 先确认是大B哥那个具体商品页面有没有重量信息（如果卖家没填，插件再怎么修也采不到）
2. 如果页面有但采不到 → 修选择器
3. 如果页面真没有 → **AI 兜底**：根据商品类目+标题+规格推断合理重量范围，生成建议值让用户确认
4. **增加手动输入入口**：采集后页面允许大B哥直接输入重量

### 3.3 为什么包装尺寸缺失

**数据流追踪**：
```
1688 规格表/详情 → extractors.js._pick() + _extractPackageSizeFromDOM() → package_size → extension_importer → package_size → ozon_lister._parse_package_size() → height/depth/width
```

**失败点定位**：与重量完全同理。

**根因判断**：同重量 — 卖家没填 或 选择器过时。指甲钳套装这种小件，卖家经常不写包装尺寸。

**修复方向**：同重量 + **增加手动输入入口**。大B哥量完包裹直接输入长x宽x高。

---

## 四、1688 有但插件没存入数据库的字段（数据浪费）

以下字段 extractors.js 采了，但 extension_importer.py 的 `_normalize_product()` 没有存入 Product 表，等于白采了：

| 字段 | extractors.js 采了 | extension_importer 存了没 | 影响 | 建议 |
|------|-------------------|------------------------|------|------|
| **supplier**（供应商名称） | 采了（_pickSupplier） | 没存 | 无法追溯货源、无法做供应商评估 | **修 importer** — 存入新字段或复用 Supplier 表 |
| **moq**（起批量） | 采了 | 没存 | 无法计算采购成本门槛 | **修 importer** — 存入 Product.moq |
| **price_ladder**（阶梯价格） | 采了 | 只用于兜底 price_cny，没单独存 | 无法做批量采购成本分析 | **修 importer** — 存入 Product.price_ladder JSON |
| **brand**（品牌） | 采了 | 合并进 specs["品牌"] | 可用但不够独立，影响 AI 属性映射精确度 | 可接受（specs 里有就行） |

---

## 五、Ozon 需要但 1688 根本没有的字段（必须 AI 生成或人工处理）

| Ozon 字段 | 1688 为什么没有 | 当前处理方式 | 是否已闭环 |
|-----------|----------------|-------------|-----------|
| **offer_id** | 1688 无卖家 SKU 概念 | AI 生成 `OZN-{id:06d}` | 已闭环 |
| **name（俄语）** | 1688 是中文 | AI 翻译 | 已闭环 |
| **description（俄语）** | 1688 是中文 | AI 翻译 | 已闭环 |
| **price（卢布）** | 1688 是人民币 | AI 反向定价 | 已闭环 |
| **old_price（划线价）** | 1688 无此概念 | AI 计算（price * 1.2） | 已闭环 |
| **vat** | 1688 无 VAT 概念 | 按类目预判 + 人工确认 | 基本闭环（默认 "0"） |
| **type_id / description_category_id** | 1688 类目体系完全不同 | AI 匹配 | 已闭环 |
| **attributes** | 1688 规格表是中文键值对，Ozon 要属性 ID | AI 映射（中俄对照表） | 基本闭环（映射覆盖率待提升） |
| **barcode** | 1688 极少有条码 | 需采购 EAN-13 或用 Ozon 自动分配 | **未闭环** — 需要条码池方案 |
| **complex_attributes** | 1688 有变体但格式不同 | 依赖 variants 非空才能映射 | **未闭环** — 插件采不到 variants 就断了 |
| **weight** | 1688 卖家经常不填 | 插件采集（经常失败） | **未闭环** — 需修插件 + AI 兜底 + 手动输入 |
| **height/depth/width** | 1688 卖家经常不填 | 插件采集（经常失败） | **未闭环** — 同上 |

---

## 六、缺口优先级排序（RICE）

| 优先级 | 缺口 | Reach | Impact | Confidence | Effort | RICE Score | 处理方式 |
|--------|------|-------|--------|------------|--------|------------|---------|
| **P0** | SKU 变体采集失败 | 8 | 3 | 80% | 3 | **6.4** | 修 extractors.js — 更新 DOM 选择器 + JS 数据路径 + 延迟重试 |
| **P0** | 重量采集失败 | 8 | 3 | 80% | 2 | **9.6** | 修 extractors.js 选择器 + 增加手动输入入口 |
| **P0** | 包装尺寸采集失败 | 8 | 3 | 80% | 2 | **9.6** | 同上 |
| **P1** | 条码缺失 | 10 | 2 | 100% | 5 | **4.0** | 采购 EAN-13 条码池 或 接入 Ozon 条码自动分配 |
| **P1** | 供应商/起批量/阶梯价未入库 | 6 | 1 | 100% | 1 | **6.0** | 修 extension_importer.py — 补存 3 个字段 |
| **P2** | 重量/尺寸 AI 兜底推断 | 8 | 2 | 50% | 4 | **2.0** | AI 根据类目+标题推断合理范围，生成建议值 |
| **P2** | 属性映射覆盖率提升 | 6 | 1 | 80% | 3 | **1.6** | 扩充中俄属性对照表 |

---

## 七、数据流全景图

```
┌─────────────────────────────────────────────────────────────────────┐
│                        1688 商品详情页                               │
│  标题 | 阶梯价 | 主图 | 详情图 | SKU变体 | 规格表 | 供应商 | 起批量    │
└──────────────────────────────┬──────────────────────────────────────┘
                               │ extractors.js 提取
                               ▼
┌─────────────────────────────────────────────────────────────────────┐
│                    插件提取的 JSON（16 个字段）                       │
│  title | price_cny | price_ladder | images | specs | variants       │
│  weight_g | package_size | supplier | moq | barcode | brand          │
│  category | description_cn | vat | source_url                        │
│                                                                     │
│  已知问题：                                                           │
│  [!] variants 经常 = []（DOM 选择器过时）                              │
│  [!] weight_g 经常 = 0（卖家没填 或 选择器过时）                       │
│  [!] package_size 经常 = ""（卖家没填 或 选择器过时）                   │
│  [!] barcode 经常 = ""（1688 没有）                                   │
└──────────────────────────────┬──────────────────────────────────────┘
                               │ extension_importer.py 标准化
                               ▼
┌─────────────────────────────────────────────────────────────────────┐
│                    Product 表（存了 14 个字段）                       │
│  title_cn | description_cn | price_cny | specs | variants            │
│  images | category | weight_kg | package_size | barcode              │
│  vat | offer_id | needs_eac | currency_code                          │
│                                                                     │
│  丢弃的字段（白采了）：                                                │
│  [x] supplier — 没存                                                 │
│  [x] moq — 没存                                                      │
│  [x] price_ladder — 只用于兜底 price，没单独存                        │
└──────────────────────────────┬──────────────────────────────────────┘
                               │ ai_completer.py 6 步补全
                               ▼
┌─────────────────────────────────────────────────────────────────────┐
│                    AI 补全后新增的字段                                 │
│  Step1: title_ru | description_ru | price_rub                        │
│  Step2: keywords（标题候选+20标签）                                   │
│  Step3: ozon_type_id | ozon_category_id                              │
│  Step4: ozon_attributes（mapped + unmapped_required）                │
│  Step5: offer_id（OZN-{id:06d}）                                     │
│  Step6: complex_attributes + variant_pricing                         │
│                                                                     │
│  依赖关系：                                                           │
│  Step6 依赖 variants 非空 ← 如果插件没采到 SKU，这步直接跳过            │
│  Step4 依赖 specs 非空 ← 如果插件没采到规格表，映射覆盖率为 0          │
└──────────────────────────────┬──────────────────────────────────────┘
                               │ ozon_lister.py 构建 payload
                               ▼
┌─────────────────────────────────────────────────────────────────────┐
│                    Ozon v3/product/import payload                     │
│  offer_id | name | price | old_price | vat | currency_code           │
│  type_id | description_category_id | images                          │
│  weight | weight_unit | height | depth | width | dimension_unit      │
│  barcode | description | attributes | complex_attributes             │
│                                                                     │
│  如果 weight_kg=0 → weight=300（默认0.3kg，_build_ozon_payload 兜底） │
│  如果 package_size="" → height/depth/width 不传（Ozon 可能拒）        │
│  如果 variants=[] → complex_attributes 不传（单 SKU 上架）            │
│  如果 barcode="" → 传空字符串（Ozon 大部分类目会拒）                   │
└──────────────────────────────┬──────────────────────────────────────┘
                               │ ozon_api.py import_product
                               ▼
                    Ozon API /v3/product/import
```

---

## 八、总结：3 个必修缺口 + 2 个待补缺口

### 必修（P0 — 直接影响大B哥的核心使用流程）

| # | 缺口 | 根因 | 修复方 | 工作量 |
|---|------|------|--------|--------|
| 1 | **SKU 变体采不到** | extractors.js 的 DOM 选择器/JS 路径过时 | 架构师改 extractors.js | 1-2 天 |
| 2 | **重量采不到** | 同上 + 卖家可能没填 | 架构师改 extractors.js + 增加手动输入 | 0.5 天 |
| 3 | **包装尺寸采不到** | 同上 | 同上 | 0.5 天 |

### 待补（P1 — 影响上架成功率但不阻断采集流程）

| # | 缺口 | 根因 | 修复方 | 工作量 |
|---|------|------|--------|--------|
| 4 | **条码缺失** | 1688 没有，需外部采购 | 产品+运营定条码池方案 | 待评估 |
| 5 | **供应商/起批量/阶梯价未入库** | extension_importer 丢弃了 | 架构师改 importer | 0.5 天 |
