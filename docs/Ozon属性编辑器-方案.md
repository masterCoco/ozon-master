# Ozon 属性可视化与编辑 — 产品设计方案（v1）

> 触发：用户原话「把上架到 Ozon 上的属性我都能看到，可以做的和 Ozon 一样，产品先设计一下，出方案」
> 状态：✅ 已确认 + 已开发完成（Spec 锁定于 2026-08-06）
> 日期：2026-08-06

## 0. 已确认决策（用户拍板，2026-08-06）

| # | 决策点 | 用户选择 |
|---|--------|----------|
| 1 | 入口位置 | 商品详情页做一个独立页面（路由 `/ozon-attributes/:id`，从商品库点击进入） |
| 2 | Ozon 预览形态 | 实时 JSON（所见即所传，右侧常驻面板） |
| 3 | 类目属性缓存 | 缓存到 DB（`category_attribute_cache` 表，key=(category_id,type_id)） |
| 4 | 类目来源 | 先用 AI 已匹配的类目；支持手动改类目，改完自动重拉该类目属性 |

> 全部按推荐项落地，无偏离。

---

## 1. 需求理解

用户目标拆成三层：

1. **看见** —— 在系统里能一眼看到「每一个将推送给 Ozon 的字段 + 当前值」。
2. **编辑** —— 像 Ozon 卖家后台那样填这些属性（类目必填项、字典下拉、变体组合等），而不是只靠 AI 盲填。
3. **预览** —— 实时看到最终提交给 Ozon 的 payload，「所见即所传」，确保和 Ozon 实际收到的完全一致。

核心理念：**Ozon 后台能填的，这里都能填；Ozon 后台怎么分组、用什么控件，这里就怎么来。**

---

## 2. 现状盘点（已经能传什么）

当前 `ozon_lister._build_ozon_payload()` 实际构建并提交给 `/v3/product/import` 的内容：

| 区块 | 字段 | 当前来源 | 前端可编辑？ |
|------|------|----------|--------------|
| 顶层 | offer_id | product.offer_id | ✅ 已有 |
| 顶层 | name (title_ru) | product.title_ru | ✅ 已有 |
| 顶层 | price / old_price | product.price_rub | ✅ 已有 |
| 顶层 | vat | product.vat | ✅ 已有 |
| 顶层 | type_id / description_category_id | product.ozon_type_id / ozon_category_id | ⚠️ 靠 AI 补全 |
| 顶层 | images（≤10，摊平） | product.images | ✅ 已有 |
| 顶层 | weight / height / depth / width / weight_unit / dimension_unit | product.weight_kg / package_size | ✅ 已有 |
| 顶层 | barcode | product.barcode | ✅ 已有 |
| 顶层 | description | product.description_ru | ✅ 已有 |
| 属性数组 | attributes[] | product.ozon_attributes.mapped（AI 映射的少量属性） | ❌ **无集中 UI** |
| 变体 | complex_attributes[] | product.ozon_attributes.complex_attributes | ❌ **无 UI** |

**缺口（这就是用户"看不到、做不了和 Ozon 一样"的根源）：**

- G1：类目全部 characteristic（往往几十个，含必填）从未拉取/展示，用户不知道「Ozon 还要求填什么」。
- G2：字典类属性（品牌、颜色、材质…）没有 Ozon 官方下拉选项，用户不知道该填哪个值、更不知道要填 `value_id`。
- G3：没有「最终 payload 预览」，上架前无法确认"传出去的就是我看的那份"。
- G4：属性编辑入口分散、且无校验，直接复现了之前 P0「类目匹配失败被静默吞掉」。

---

## 3. Ozon 属性体系（背景知识，设计依据）

- **上架主 API**：`POST /v3/product/import`，item 含「顶层字段 + attributes[] + complex_attributes[]」。
- **类目属性 schema**：`POST /v1/description-category/attribute`，入参 `description_category_id` + `type_id`（均须 >0），返回该类目全部属性数组，每项结构（节选）：
  - `id`：属性 ID
  - `name`：属性名（俄文，如「Торговая марка」= 品牌）
  - `description`：说明
  - `type`：**0 = 字符串 / 1 = 字典下拉 / 2 = 数字**
  - `group_id`：分组 ID（Ozon 后台按组分块展示）
  - `is_required`：是否必填
  - `is_collection`：是否可多选
  - `dictionary_id`：仅 type=1 有，用于拉取可选项
  - `value_restrictions`：长度/数值范围约束
- **字典值拉取**：`POST /v1/description-category/attribute/values`（传 `attribute_id` / `dictionary_id`）→ 返回 Ozon 官方可选项列表。
- **提交格式**：`attributes: [{ "id": N, "complex_id": 0, "values": [{ "value": "..." }] 或 { "value_id": M } }]`。字典类**必须**用 `value_id` 精确匹配（这也是之前容易上架失败的点）。
- **现成能力**：`ozon_api.py:54 get_category_attributes()` 已能拉 schema，可直接复用；只需补一个拉字典值的方法。

---

## 4. 目标方案

### 4.1 数据层

- **新增类目属性缓存**（`category_attributes` 表或 JSON 缓存，key = `(description_category_id, type_id)`）：
  - 首次拉取该类目 schema + 字典选项后落库缓存。Ozon 类目属性基本稳定，缓存可大幅省 API 额度、避免进页面频繁调用与限流。
  - 记录 `schema_version` / 拉取时间，支持手动刷新。
- **`product.ozon_attributes` 结构沿用并扩展**：
  - 保留 `mapped`（已填属性：[{attr_id, value, value_id?}]）+ `complex_attributes`（变体）。
  - 新增编辑来源标记（AI 填 / 人工填），人工填的优先级高于 AI。

### 4.2 后端 API（新增）

- **`GET /api/products/{id}/ozon-attributes`**
  - 返回：该类目全部属性 schema（带分组）、每个属性的当前已填值、字典类的 `options`（来自缓存或实时拉取）、以及 `completeness: { required_total, required_filled }`。
  - 若类目未匹配（type_id 缺失）：返回明确错误，引导先跑 AI 补全 / 手动选类目（**不再静默吞掉**，对应 P0）。
- **`PUT /api/products/{id}/ozon-attributes`**
  - body：`{ attributes: [{id, value, value_id?}], complex_attributes: [...] }`
  - 保存回 `product.ozon_attributes`；返回必填校验结果（缺哪些、哪些非法）。
- **`POST /api/products/{id}/ozon-attributes/preview`**（可选但推荐）
  - 用「用户编辑后的 attributes + 现有顶层字段」复用 `_build_ozon_payload` 逻辑，返回最终将提交的完整 payload，供前端「Ozon 预览」渲染。

### 4.3 前端（商品详情页新增「Ozon 属性」Tab）

- **顶部**：完整度进度条「必填 X / Y 已填」+ 「Ozon 预览」开关。
- **主体**：按 `group_id` 分组的属性卡片（与 Ozon 后台分组一致）：
  - 必填项红色星标 + 未填红色阻断提示（解决 G4 / P0）。
  - `type=0` 字符串 → 文本框（带 maxLength 提示）。
  - `type=1` 字典 → **带搜索的下拉**（选项来自 Ozon 官方字典，选中自动带出 `value_id`）。
  - `type=2` 数字 → 数字框（带单位 / 范围提示）。
  - `is_collection=true` → 可添加多个值。
- **变体区**：`complex_attributes`（SKU 维度的属性组合，如颜色×尺寸），表格化编辑。
- **「Ozon 预览」面板**（右侧或底部，实时）：
  - 渲染最终 payload JSON，字段名与 Ozon API 一一对应，直接对标「和 Ozon 一样」。
- **与现有流程衔接**：AI 补全写入的 `mapped` 值自动带入此面板可编辑；点「保存」写回；「上架」时直接读这里的值，AI 映射不再是唯一来源。

### 4.4 交互流程

```
进商品详情 → 点「Ozon 属性」Tab
  → 系统拉取该类目 schema（命中缓存直接出，否则调 API 并缓存）
  → 用户看到全部必填/选填项：已填的预填，未填的红色标出
  → 字典项用 Ozon 官方下拉选（自动带 value_id）
  → 顶部进度条实时更新，右侧实时预览 payload
  → 点「保存」→ 所见即所传 → 后续「上架」读此完整属性集
```

---

## 5. 字段完整映射表（本方案落地后将推送给 Ozon 的全部字段）

| 字段 | 位置 | 来源 | 本方案处理 |
|------|------|------|------------|
| offer_id | 顶层 | product.offer_id | 保留，已有编辑 |
| name / title_ru | 顶层 | product.title_ru | 保留，已有编辑 |
| price / old_price | 顶层 | product.price_rub | 保留，已有编辑 |
| vat | 顶层 | product.vat | 保留，已有编辑 |
| type_id / description_category_id | 顶层 | product.ozon_type_id / ozon_category_id | 保留 + 可手动改类目（改后触发 schema 重拉） |
| images（≤10） | 顶层 | product.images 摊平 | 保留，已有 |
| weight / height / depth / width / 单位 | 顶层 | product.weight_kg / package_size | 保留，已有 |
| barcode | 顶层 | product.barcode | 保留，已有 |
| description | 顶层 | product.description_ru | 保留，已有 |
| attributes[] | 属性数组 | product.ozon_attributes.mapped | ✅ **新增集中编辑 + 字典下拉 + 必填校验** |
| complex_attributes[] | 变体 | product.ozon_attributes.complex_attributes | ✅ **新增变体编辑** |

---

## 6. 范围（MVP 先做什么 / 暂不做）

**做：**
- 类目属性 schema 拉取 + 缓存
- 属性集中编辑 UI（分组、必填校验、字典下拉、数字/字符串控件）
- 变体（complex_attributes）编辑
- 实时 payload 预览
- 与「保存 / 上架」打通

**暂不做（防范围蔓延）：**
- 多语言（先 RU，俄罗斯站）
- 属性值智能推荐（先人工填，后续可接 AI）
- 历史版本 diff
- 类目未匹配时的"类目搜索器"（MVP 用 AI 已匹配类目；用户手动改类目才触发重拉）

---

## 7. 实施步骤（确认后开发用）

1. 后端：类目属性缓存表 + schema 拉取/缓存服务（复用 `get_category_attributes` + 新增字典值拉取方法）。
2. 后端：`GET/PUT /ozon-attributes` + `preview` 端点。
3. 前端：商品详情页加「Ozon 属性」Tab + 分组属性组件 + 字典下拉组件。
4. 前端：payload 预览组件。
5. 联调：用现有商品（如已真实上架的 #6）跑通「拉 schema → 编辑 → 预览 → 上架 payload 一致」。
6. 测试：必填校验、字典 `value_id` 映射、复杂变体、类目未匹配引导。

---

## 8. 待你确认的点

1. **入口放哪**：商品详情页新增「Ozon 属性」Tab（推荐，上下文最连贯）？还是独立页面？
2. **Ozon 预览形态**：实时 JSON（开发透明、排查方便）还是可视化卡片（更像 Ozon 后台）？建议 JSON 为主 + 可折叠。
3. **类目属性缓存**：缓存到 DB（推荐，省 API 额度、快）还是每次实时拉？
4. **类目来源**：先用 AI 已匹配的类目；是否要支持手动改类目并触发 schema 重拉（建议支持）？

> 以上确认后，进入 Phase 1.5 Spec 锁定 → 开发。当前不动代码。

---

## 9. 实现记录（2026-08-06 已落地，供维护参考）

### 9.1 新增文件 / 改动
- **后端新增** `app/services/category_attr_service.py`：schema 缓存读取/拉取、字典值懒加载、当前值合并（manual 覆盖 mapped）。
- **后端新增模型** `CategoryAttributeCache`（key=categories, schema_json, fetched_at），`Base.metadata.create_all` 启动时自动建表。
- **后端 ozon_api.py** 新增 `get_category_attribute_values()`；`ozon_lister._build_attributes()` 合并 `manual` 覆盖 `mapped`；新增 `apply_ozon_attribute_draft()` 供预览。
- **后端 products.py** 新增 5 个端点：
  - `GET /api/products/{id}/ozon-attributes`（schema+分组+当前值+完整度）
  - `PUT /api/products/{id}/ozon-attributes`（保存 manual + 必填校验）
  - `POST /api/products/{id}/change-ozon-category`（改类目→重拉缓存）
  - `GET /api/products/{id}/ozon-attributes/values?attribute_id=`（懒加载字典选项）
  - `POST /api/products/{id}/ozon-attributes/preview`（复用 _build_ozon_payload 返最终 payload）
- **前端新增** `views/OzonAttributes.vue` + `main.js` 路由 + `Products.vue` 入口按钮（lucide `SlidersHorizontal`，非 emoji）。

### 9.2 Ozon 真实 API 踩坑（重要，避免再踩）
1. **属性 type 不是 0/1/2 整数**，而是字符串：`"String" / "Decimal" / "Integer" / "URL" / "Boolean" / "Dictionary"` 等。
2. **字典类属性靠 `dictionary_id > 0` 标识**（不是 type==Dictionary）；其可选项内联 `dictionary` 通常为 `null`，必须调 `/v1/description-category/attribute/values` 懒加载。
3. **values 端点返回 `result` 是列表 `[{id,value}]`**（不是 `{attributes,last_id}` 字典）；请求**必须带 `limit` 参数**，否则报 "limit must be greater than 0"。
4. **legacy schema（AI 补全写入的 `ozon_attributes.attributes`）类型字段可能失真**，优先用新缓存表（带 group_id）或实时拉取。

### 9.3 验证结果（商品 #1，类目 72163739/888258667）
- GET：36 属性，分组正确，类型识别 13 字典 / 6 数字 / 17 文本。
- 懒加载字典值：Размер 312 项、Цвет товара 57 项（均带回 value_id）。
- PUT 保存 manual → GET 回填 → 完整度联动；预览 payload 含 attributes。
- 改类目重拉成功（Ozon API Key 已配置且可用）。

### 9.4 已知范围边界（MVP 未做）
- 变体（complex_attributes）以 JSON 编辑器呈现，未做表格化 UI。
- 多语言、AI 属性智能推荐、历史 diff 未做（与 §6 一致）。
- 实时预览为前端按 form 组装（与服务器 _build_ozon_payload 同源逻辑），精确核对可点「预览」走服务器端点。
