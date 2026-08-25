# Ozon 主流程连贯性改进实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将“1688 选品/采集 → 商品入库 → AI 优化 → 图片准备 → 上架审核 → Ozon 提交”收敛成一条有明确状态、下一步动作和失败恢复路径的主流程。

**Architecture:** 保留现有 FastAPI、Vue 3 和 Chrome 扩展架构，不再增加第三套业务管道。后端新增统一的工作流状态评估与阻塞原因服务，所有导入、AI 工作台、自动流水线和上架入口都通过它读取/推进状态；前端商品库作为主流程导航中心，AI 工作台和上架页作为专用工作区。旧字段 `status`/`ai_status` 继续兼容存储，但状态判断和按钮展示统一调用同一份工作流快照。

**Tech Stack:** FastAPI, SQLAlchemy, Pydantic 2, SQLite, Vue 3, Vue Router, Axios, Chrome Extension Manifest V3, Node test scripts.

**Spec:** `docs/主流程梳理确认-2026-08-05.md`, `docs/操作文档.md`, `docs/小白指南-AI生图与图改图.md`, 以及当前 `feature/ai-workbench-opus` 分支中的实际代码行为。

## Global Constraints

- 不删除现有 `/api/products/{id}/auto-pipeline`、`/api/products/batch-auto-pipeline`、`/api/ai-workbench/*`、`/api/listing*` 公共接口；先兼容，再迁移调用方。
- 商品导入必须保持“先入库、后 AI”的非阻塞语义；导入失败不能伪装成“已优化”。
- `ready` 只能表示通过统一就绪检查，不能绕过上架审核；真实 Ozon 提交仍以 `ozon_lister._validate_before_listing()` 为最终门禁。
- 图片生成成功但 OSS 未配置时，必须在工作流快照中显示“仅临时 URL、不可长期上架”的阻塞/警告。
- 所有长任务返回步骤结果、失败原因和可重试动作；不得只返回笼统的“失败”。
- 保持现有单商品和批量操作兼容；每个任务完成后运行针对性测试并提交独立 commit。

---

## 现状与断点

### 当前实际链路

```text
1688 搜索/插件采集
  ├─ Sourcing.vue quickSave → POST /api/products（当前直接写 status='optimized'）
  └─ 扩展导入 → POST /api/products/import-from-extension（draft + ai_status=pending）
          ↓
商品库 Products.vue
  ├─ “流水线” → /api/products/{id}/auto-pipeline
  ├─ “优化” → /ai-workbench?pid={id}
  ├─ “上架” → /listing?product_id={id}
  └─ “批量AI优化” → /api/ai/batch-optimize（当前后端不存在）
          ↓
两套并行 AI 流程
  ├─ ai_completer：翻译/标题标签/类目/属性/SKU/图片/ready 检查
  └─ AIWorkbench：图片分析/关键词/卖点/场景/文案/标签/生图，结果主要停留在页面，点击保存才回写
          ↓
Listing.vue
  └─ 当前列表、勾选、审核按钮主要只接受 status='optimized'
          ↓
Ozon lister
  └─ 读取 ai_status + 图片/属性/价格等字段，异步提交并轮询 Ozon 任务
```

### 已确认的关键问题

1. `frontend/src/views/Sourcing.vue:735` 以 `status: 'optimized'` 创建商品，但该商品尚未完成 AI 补全，导致商品库把“已入库”误认为“已优化”。
2. `backend/app/services/ai_completer.py:660-731` 会把完整检查通过的商品标成 `ready`，但 `frontend/src/views/Listing.vue:95`、`toggleAll()` 和统计逻辑基本只识别 `optimized`/`listed`，`ready` 商品可能无法在上架页继续。
3. `frontend/src/views/Products.vue:612` 调用 `/api/ai/batch-optimize`，当前后端只提供 `/api/products/batch-ai-complete` 和 `/api/products/batch-auto-pipeline`。
4. 商品库同时暴露“流水线 / 优化 / 上架 / 批量 AI / 批量上架”，但没有根据真实阻塞原因改变按钮，用户需要猜下一步。
5. 自动流水线的 ready 检查和 `backend/app/services/ozon_lister.py:667` 的上架校验不是同一套规则：前者检查条码、重量等字段，后者允许默认值/兜底值，造成“系统说未就绪但上架页又能继续”的分裂体验。
6. AI 工作台的图片、文案、标签等结果只有显式点击保存才进入商品表；刷新、离开页面或直接去上架时，页面草稿与商品真实数据可能不一致。
7. `docs/操作文档.md` 仍混用旧的 Opus/生图描述，和当前 visionary、AI 工作台、图改图入口不完全一致。

### 目标状态模型

不再让页面直接猜 `status` 字段，而由统一快照计算以下业务阶段：

```text
imported       已入库，等待 AI
optimizing     AI/流水线执行中
optimized      文案、类目、属性等 AI 基础资料完成
image_ready    图片已满足上架要求（原图或 AI 图均可，OSS 状态明确）
review         可进入上架审核，仍需人工确认
listing_pending 已提交 Ozon，等待异步结果
listed         Ozon 已确认成功
failed         最近一次动作失败，可按 action 重试
```

每个快照必须返回：`stage`、`label`、`next_action`、`blockers[]`、`warnings[]`、`can_open_listing`、`can_submit_listing`、`last_operation`。

---

## 文件职责地图

- `backend/app/services/workflow_state.py`（新建）：唯一的工作流快照、阻塞检查和状态转换辅助函数。
- `backend/app/services/ai_completer.py`：自动 AI 管道编排；不再自行定义与上架不同的 ready 规则。
- `backend/app/services/ozon_lister.py`：复用统一阻塞检查，保留真实 Ozon payload 和轮询逻辑。
- `backend/app/routers/products.py`：新增工作流快照查询，兼容旧操作端点并统一返回 `workflow`。
- `backend/app/routers/ai_workbench.py`：保存 AI 工作台检查点和产出，返回最新 `workflow`。
- `backend/app/routers/listing.py`：上架前返回结构化 blockers，支持 `optimized`/`ready` 两种可审核状态。
- `backend/app/models.py` / `backend/app/schemas.py`：保存 AI 工作台检查点及响应字段；不破坏旧数据库数据。
- `frontend/src/views/Sourcing.vue`：导入后进入 `draft/imported`，显示明确的“去 AI 优化/去商品库”动作。
- `frontend/src/views/Products.vue`：主流程导航、按钮权限、批量操作和阻塞提示的唯一入口。
- `frontend/src/views/AIWorkbench.vue`：加载/保存检查点，展示下一步，生成后直接回到上架审核并刷新商品。
- `frontend/src/views/Listing.vue`：统一显示 `ready`、图片/属性阻塞项，审核完成后回写快照。
- `frontend/src/components/PipelineStepper.vue` / `frontend/src/App.vue`：统一四阶段文案，消除“4 级/5 级/7 步”混用。
- `extension/popup/popup.js` / `extension/sidepanel/sidepanel.js`：导入后使用真实 product_id 提供“继续 AI 补全/打开商品库”深链。
- `docs/操作文档.md`、`docs/小白指南-AI生图与图改图.md`：以最终实际流程更新操作说明和故障恢复路径。

---

## Task 1: 建立工作流状态与阻塞原因契约

**Files:**
- Create: `backend/app/services/workflow_state.py`
- Modify: `backend/app/models.py`（如需保存 AI 检查点，仅新增 JSON 字段；本任务不新增状态枚举列）
- Test: `backend/tests/test_workflow_state.py`

**Interfaces:**
- Consumes: `Product` 的现有 `status`、`ai_status`、`images`、`ozon_attributes`、价格、类目、标题、描述、重量和上架记录字段。
- Produces: `WorkflowSnapshot`、`evaluate_product(product)`、`listing_blockers(product)`、`next_action(snapshot)`。

- [ ] **Step 1: 写失败测试，覆盖状态真相而非页面猜测。**

```python
def test_imported_product_is_not_optimized_when_status_is_stale():
    product = Product(status="optimized", ai_status="pending", title_cn="杯子")
    snap = evaluate_product(product)
    assert snap.stage == "imported"
    assert snap.next_action["key"] == "ai_workbench"

def test_ready_product_can_open_listing():
    product = Product(status="ready", ai_status="done", title_ru="Кружка", price_rub=100,
                      images=[{"url": "https://oss.example/a.jpg", "source": "ai"}],
                      ozon_type_id=1, ozon_attributes={"manual": [{"id": 1, "values": [{"value": "Белый"}]}]})
    snap = evaluate_product(product)
    assert snap.stage in {"image_ready", "review"}
    assert snap.can_open_listing is True

def test_missing_oss_is_warning_not_silent_success():
    product = Product(status="optimized", ai_status="done", title_ru="Кружка", price_rub=100,
                      images=[{"url": "https://visionary.example/temp.jpg", "source": "ai", "temp": True}],
                      ozon_type_id=1, ozon_attributes={"manual": [{"id": 1, "values": [{"value": "Белый"}]}]})
    snap = evaluate_product(product)
    assert any("OSS" in item for item in snap.warnings)
```

- [ ] **Step 2: 运行测试确认失败。**

Run: `C:\Users\Lenovo\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest backend/tests/test_workflow_state.py -q`

Expected: FAIL because `workflow_state.py` and `evaluate_product()` do not exist.

- [ ] **Step 3: 实现最小状态快照接口。**

```python
from dataclasses import dataclass, field

@dataclass
class WorkflowSnapshot:
    stage: str
    label: str
    next_action: dict
    blockers: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    can_open_listing: bool = False
    can_submit_listing: bool = False
    last_operation: dict | None = None

    def to_dict(self) -> dict:
        return {
            "stage": self.stage,
            "label": self.label,
            "next_action": self.next_action,
            "blockers": list(self.blockers),
            "warnings": list(self.warnings),
            "can_open_listing": self.can_open_listing,
            "can_submit_listing": self.can_submit_listing,
            "last_operation": self.last_operation,
        }

def evaluate_product(product) -> WorkflowSnapshot:
    # 先判断 listed / running / failed，再判断 AI、图片和上架阻塞项。
    # status='optimized' 但 ai_status='pending/running/failed' 不得被当成 optimized。
    blockers = listing_blockers(product)
    if product.status == "listed":
        return WorkflowSnapshot("listed", "已上架", {"key": "none", "label": "已完成"}, can_open_listing=True)
    if product.ai_status == "pending":
        return WorkflowSnapshot("imported", "已入库待AI", {"key": "ai_workbench", "label": "去AI优化"})
    if product.ai_status == "running":
        return WorkflowSnapshot("optimizing", "AI处理中", {"key": "wait", "label": "等待处理"})
    if product.ai_status == "failed":
        return WorkflowSnapshot("failed", "AI失败", {"key": "retry_ai", "label": "重试AI优化"}, blockers=["AI补全失败"])
    if blockers:
        return WorkflowSnapshot("optimized", "待补字段", {"key": "listing_review", "label": "进入上架审核"}, blockers=blockers, can_open_listing=True)
    return WorkflowSnapshot("review", "待审核上架", {"key": "listing_review", "label": "进入上架审核"}, can_open_listing=True, can_submit_listing=True)

def listing_blockers(product) -> list[str]:
    blockers = []
    if not (product.title_ru or product.title_cn): blockers.append("缺少商品标题")
    if not product.price_rub: blockers.append("缺少售价")
    if not product.images: blockers.append("缺少商品图片")
    if not product.ozon_type_id and not product.ozon_category_id: blockers.append("缺少Ozon类目")
    if not product.ozon_attributes: blockers.append("缺少Ozon属性")
    return blockers

def next_action(snapshot: WorkflowSnapshot) -> dict:
    return snapshot.next_action
```

实现时必须把 `ozon_lister._validate_before_listing()` 使用的标题、价格、图片、属性门槛与快照共用，避免两套规则继续漂移；条码/重量/尺寸若由 payload 兜底，则作为 warning，不再在 ready 检查里伪装成硬阻塞。

- [ ] **Step 4: 运行测试确认通过。**

Run: `C:\Users\Lenovo\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest backend/tests/test_workflow_state.py -q`

Expected: PASS for imported、optimized、ready、listed、failed、临时图片 URL 六类状态。

- [ ] **Step 5: 提交。**

```bash
git add backend/app/services/workflow_state.py backend/tests/test_workflow_state.py
git commit -m "feat: add canonical product workflow snapshot"
```

## Task 2: 统一导入、AI 补全和自动流水线的状态转换

**Files:**
- Modify: `frontend/src/views/Sourcing.vue:720-805`
- Modify: `backend/app/services/extension_importer.py`
- Modify: `backend/app/services/ai_completer.py:660-780`
- Modify: `backend/app/routers/products.py:121-265`
- Test: `backend/tests/test_product_workflow_transitions.py`

**Interfaces:**
- Consumes: Task 1 的 `evaluate_product()` 和状态转换辅助函数。
- Produces: 导入、AI 补全、图片迁移、自动流水线都返回 `workflow` 快照和结构化 `next_action`。

- [ ] **Step 1: 写失败测试，锁定导入不会伪造“已优化”。**

```python
def test_extension_import_returns_imported_workflow(db, client):
    response = client.post("/api/products/import-from-extension", json={"products": [{"title": "保温杯", "source_url": "https://detail.1688.com/offer/1", "images": []}]})
    body = response.json()
    product = db.query(Product).get(body["product_ids"][0])
    assert product.status == "draft"
    assert product.ai_status == "pending"
    assert body["workflow"]["stage"] == "imported"
```

- [ ] **Step 2: 运行测试确认失败。**

Run: `pytest backend/tests/test_product_workflow_transitions.py::test_extension_import_returns_imported_workflow -q`

Expected: FAIL because import response currently has no workflow snapshot and Sourcing can still write `status='optimized'`.

- [ ] **Step 3: 修正所有导入入口。**

将 `Sourcing.vue` 的创建 payload 改为：

```js
const saveData = { status: 'draft' }
```

导入成功后使用返回的 `product_id` 显示两个明确动作：`去 AI 工作台` 和 `留在商品库`，不再自动把商品标成已优化。扩展导入继续保持 `trigger_ai=false` 兼容参数，但返回 `ai_pending=true` 和每个 product_id 对应的 workflow。

- [ ] **Step 4: 让 `complete_product_ai()` 和 `auto_pipeline()` 只通过状态辅助函数落状态。**

自动流水线必须按以下顺序返回每步结果：

```python
{
    "success": bool,
    "product_id": product_id,
    "steps": [{"name": "translate_and_price", "success": True, "detail": "completed"}],
    "workflow": evaluate_product(product).to_dict(),
    "next_action": {"key": "listing_review", "path": f"/listing?product_id={product_id}"},
}
```

图片不足、OSS 缺失、AI 部分失败都必须保留可重试动作；`ready` 不得作为“自动上架”信号。

- [ ] **Step 5: 运行后端转换测试。**

Run: `pytest backend/tests/test_product_workflow_transitions.py -q`

Expected: PASS for extension import、manual AI complete、auto pipeline success、partial failure、retry.

- [ ] **Step 6: 提交。**

```bash
git add frontend/src/views/Sourcing.vue backend/app/services/extension_importer.py backend/app/services/ai_completer.py backend/app/routers/products.py backend/tests/test_product_workflow_transitions.py
git commit -m "fix: unify import and pipeline workflow transitions"
```

## Task 3: 收敛商品库入口和批量动作

**Files:**
- Modify: `frontend/src/views/Products.vue:1-110, 560-710`
- Modify: `backend/app/routers/products.py:41-63, 220-265`
- Test: `frontend/tests/products_workflow_contract.test.mjs`

**Interfaces:**
- Consumes: Task 1 的 `workflow` 快照，Task 2 的 `auto-pipeline` 返回结构。
- Produces: 每张商品卡片只有一个“下一步”主按钮；批量动作只调用存在且有权限的 API。

- [ ] **Step 1: 写失败测试，禁止调用不存在的批量 API。**

```js
import assert from 'node:assert/strict'
import fs from 'node:fs'

const source = fs.readFileSync(new URL('../src/views/Products.vue', import.meta.url), 'utf8')
assert.match(source, /\/api\/products\/batch-ai-complete/)
assert.doesNotMatch(source, /\/api\/ai\/batch-optimize/)
```

- [ ] **Step 2: 运行测试确认失败。**

Run: `node frontend/tests/products_workflow_contract.test.mjs`

Expected: FAIL because `Products.vue` currently posts to `/api/ai/batch-optimize`.

- [ ] **Step 3: 改造商品卡片动作。**

商品卡片从 `workflow.next_action` 渲染按钮：

```vue
<button
  v-if="!p.workflow?.completed"
  @click="runNextAction(p)"
  :disabled="pipelineLoading === p.id"
>
  {{ p.workflow?.next_action?.label || '查看阻塞原因' }}
</button>
```

保留“流水线”作为高级动作，但不再同时显示三个语义重叠的“优化/生图/上架”主入口；图片画廊继续只做图片管理，生图统一跳 AI 工作台或上架审核中的“AI 补图”。

- [ ] **Step 4: 修正批量选择条件。**

`batchOptimize()` 改用 `/api/products/batch-ai-complete`，`batchList()` 只提交 `workflow.can_submit_listing === true` 的商品；如果选择中存在阻塞商品，先按 product_id 返回阻塞清单，不发起部分不可控的批量请求。

- [ ] **Step 5: 运行前端构建和请求路径测试。**

Run: `node frontend/tests/products_workflow_contract.test.mjs`；`npm run build`。

Run: `npm run build`；Expected: PASS。另运行 `node extension/tests/extraction_engine.test.js` 确认本任务未影响插件共享数据结构。

- [ ] **Step 6: 提交。**

```bash
git add frontend/src/views/Products.vue backend/app/routers/products.py frontend/tests/products_workflow_contract.test.mjs
git commit -m "fix: make product library the workflow navigator"
```

## Task 4: 让 AI 工作台成为可恢复的工作区

**Files:**
- Modify: `backend/app/models.py`
- Modify: `backend/app/schemas.py`
- Modify: `backend/app/routers/ai_workbench.py:280-430`
- Modify: `frontend/src/views/AIWorkbench.vue:630-1315`
- Test: `backend/tests/test_ai_workbench_checkpoint.py`

**Interfaces:**
- Consumes: Task 1 的 workflow 快照和 Task 2 的状态转换。
- Produces: `GET /api/ai-workbench/state/{product_id}`、`PUT /api/ai-workbench/state/{product_id}`，以及保存后携带 `workflow` 的 AI 结果响应。

- [ ] **Step 1: 写失败测试，验证刷新后可以恢复已完成步骤。**

```python
def test_workbench_checkpoint_round_trip(client):
    payload = {
        "completed_steps": ["upload-analyze", "keywords"],
        "selected_keywords": [{"word": "перчатки", "heat": "high"}],
        "img_prompt": "clean white product shot",
    }
    saved = client.put("/api/ai-workbench/state/1", json=payload)
    loaded = client.get("/api/ai-workbench/state/1")
    assert saved.json()["success"] is True
    assert loaded.json()["completed_steps"] == payload["completed_steps"]
```

- [ ] **Step 2: 运行测试确认失败。**

Run: `pytest backend/tests/test_ai_workbench_checkpoint.py -q`

Expected: FAIL because Product has no persisted workbench checkpoint and the endpoints do not exist.

- [ ] **Step 3: 增加最小持久化字段。**

在 `Product` 增加 `ai_workbench_state = Column(JSON, default=dict, comment="AI工作台可恢复检查点")`，启动迁移兼容 SQLite；状态结构固定为：

```json
{
  "completed_steps": [],
  "selected_keywords": [],
  "image_analysis": null,
  "scenes": null,
  "copywriting": null,
  "tags": [],
  "img_prompt": "",
  "updated_at": "ISO-8601"
}
```

- [ ] **Step 4: 接入前端自动检查点。**

在 `AIWorkbench.vue` 的 `fetchKeywords/fetchAnalysis/fetchScenes/fetchCopywriting/fetchTags/generateImages` 成功后调用统一的 `saveWorkbenchState()`；顶部“保存并打开上架页”先保存商品字段，再请求 workflow 快照：有 blockers 时跳 Listing 并定位到对应 Tab，无 blockers 时打开审核弹窗。

- [ ] **Step 5: 运行 checkpoint 和前端构建测试。**

Run: `pytest backend/tests/test_ai_workbench_checkpoint.py -q`；`npm run build`。

Expected: backend checkpoint tests PASS and frontend build PASS。

- [ ] **Step 6: 提交。**

```bash
git add backend/app/models.py backend/app/schemas.py backend/app/routers/ai_workbench.py frontend/src/views/AIWorkbench.vue backend/tests/test_ai_workbench_checkpoint.py
git commit -m "feat: persist AI workbench checkpoints"
```

## Task 5: 统一上架页的可进入条件和图片补图闭环

**Files:**
- Modify: `frontend/src/views/Listing.vue:89-105, 1390-1680, 1860-2050`
- Modify: `backend/app/services/ozon_lister.py:650-720`
- Modify: `backend/app/routers/listing.py`
- Test: `backend/tests/test_listing_workflow_gate.py`

**Interfaces:**
- Consumes: Task 1 的 `listing_blockers()`，Task 4 的工作台保存结果。
- Produces: `optimized`、`ready` 均可进入审核；每个不可提交商品显示明确 blockers；补图后自动刷新 workflow 和当前商品。

- [ ] **Step 1: 写失败测试，锁定 ready 商品可审核但不可绕过门禁。**

```python
def test_ready_product_is_listable_in_review(client):
    product = Product(status="ready", ai_status="done", title_ru="Кружка", price_rub=100,
                      images=[{"url": "https://oss.example/a.jpg", "source": "ai"}],
                      ozon_type_id=1, ozon_attributes={"manual": [{"id": 1, "values": [{"value": "Белый"}]}]})
    response = client.get("/api/products/1/workflow")
    assert response.json()["can_open_listing"] is True

def test_listing_error_returns_structured_blockers(client):
    response = client.post("/api/listing", json={"product_id": 2})
    body = response.json()
    assert body["success"] is False
    assert body["blockers"]
```

- [ ] **Step 2: 运行测试确认失败。**

Run: `pytest backend/tests/test_listing_workflow_gate.py -q`

Expected: FAIL because Listing UI/API only treats `optimized` as reviewable and listing errors are plain strings.

- [ ] **Step 3: 统一后端门禁。**

让 `ozon_lister._validate_before_listing()` 直接调用 `listing_blockers(product)`，返回：

```python
{
  "success": False,
  "error": "上架前校验未通过",
  "blockers": ["缺少 Ozon 属性: Цвет"],
  "next_action": {"key": "ozon_attributes", "path": "/ozon-attributes/1"}
}
```

若实际 Ozon 任务返回 `pending`，产品进入 `listing_pending` 语义，前端显示“已提交，等待 Ozon 处理”，不能立刻显示“已上架”。

- [ ] **Step 4: 修正 Listing.vue。**

将 `p.status === 'optimized'` 的按钮条件替换为 `p.workflow.can_open_listing`；`ready` 纳入全选、统计和状态样式；从 `?product_id=` 进入时先拉 workflow，再自动打开审核并滚动到第一个 blocker 对应 Tab。AI 补图完成后调用同一套 `reload + evaluate`，不要求用户关闭弹窗再重进。

- [ ] **Step 5: 运行测试和构建。**

Run: `pytest backend/tests/test_listing_workflow_gate.py -q`；`npm run build`。

Expected: PASS；ready 商品可审核，缺失属性/图片/价格时有可执行引导。

- [ ] **Step 6: 提交。**

```bash
git add frontend/src/views/Listing.vue backend/app/services/ozon_lister.py backend/app/routers/listing.py backend/tests/test_listing_workflow_gate.py
git commit -m "fix: unify listing gate and ready workflow"
```

## Task 6: 打通采集后的继续动作和扩展深链

**Files:**
- Modify: `extension/popup/popup.js:680-820`
- Modify: `extension/sidepanel/sidepanel.js:580-680`
- Modify: `frontend/src/views/Sourcing.vue:780-805`
- Modify: `backend/app/routers/products.py:121-170`
- Test: `extension/tests/workflow_navigation.test.js`

**Interfaces:**
- Consumes: Task 2 的 `product_ids` + workflow 返回结构。
- Produces: 采集成功后可以一键“继续 AI 优化”、 “打开商品库定位商品”、 “稍后处理”，批量导入显示每个商品的结果。

- [ ] **Step 1: 写失败测试，验证导入结果包含继续动作。**

```js
assert('import result exposes product id and next action', result.product_ids.length === 1)
assert('next action points to AI workbench', result.next_action.path.includes('/ai-workbench?pid='))
```

- [ ] **Step 2: 运行测试确认失败。**

Run: `node extension/tests/workflow_navigation.test.js`

Expected: FAIL because popup/sidepanel currently open the frontend root or only显示“AI 补全完成”，不带具体商品深链。

- [ ] **Step 3: 添加深链与上下文。**

单个商品链接使用 `http://localhost:5173/#/ai-workbench?pid={id}`；商品库链接使用 `/#/products?highlight={id}`。批量导入完成后显示成功/失败/待 AI 数量，并提供批量 AI 补全入口。

- [ ] **Step 4: 运行扩展语法和流程测试。**

Run: `node --check extension/popup/popup.js`；`node --check extension/sidepanel/sidepanel.js`；`node extension/tests/workflow_navigation.test.js`。

Expected: PASS。

- [ ] **Step 5: 提交。**

```bash
git add extension/popup/popup.js extension/sidepanel/sidepanel.js frontend/src/views/Sourcing.vue backend/app/routers/products.py extension/tests/workflow_navigation.test.js
git commit -m "feat: add post-import workflow deep links"
```

## Task 7: 统一流程文案、手册和验收场景

**Files:**
- Modify: `frontend/src/App.vue`
- Modify: `frontend/src/components/PipelineStepper.vue`
- Modify: `docs/操作文档.md`
- Modify: `docs/小白指南-AI生图与图改图.md`
- Create: `docs/流程验收清单-2026-08-23.md`

**Interfaces:**
- Consumes: Tasks 1-6 的最终 stage、next_action、blockers 文案。
- Produces: 页面、按钮、手册使用同一套 4 阶段主流程和故障处理术语。

- [ ] **Step 1: 写验收清单。**

```markdown
- [ ] 插件导入商品显示“待 AI”，不会显示“已优化”
- [ ] Sourcing 入库后能直接进入 AI 工作台并带 pid
- [ ] AI 工作台刷新后恢复已完成步骤
- [ ] 自动流水线完成后 ready 商品能在上架页显示
- [ ] 缺图片时可在上架审核弹窗直接补图并刷新
- [ ] 缺属性时跳转 Ozon 属性页并保留 product_id
- [ ] Ozon pending 不显示为已上架
- [ ] 批量 AI 优化不再请求不存在的 /api/ai/batch-optimize
```

- [ ] **Step 2: 统一导航文案。**

`App.vue` 和 `PipelineStepper.vue` 固定为：`选品采集 → 商品库 → AI 优化与生图 → Ozon 上架`。七步只作为 AI 工作台内部步骤，不再与主流程级数混写。

- [ ] **Step 3: 更新操作文档。**

删除旧的“千问生图/Opus 直接文生图/旧 ImageLab”描述，补充：状态标签含义、下一步按钮、ready 与 review 的区别、OSS 临时 URL 风险、AI/上架失败后的重试路径。

- [ ] **Step 4: 运行全套验证。**

Run: `npm run build`；`python -m compileall -q backend/app`；`node extension/tests/extraction_engine.test.js`；`node --check extension/popup/popup.js`；`node --check extension/sidepanel/sidepanel.js`；`pytest backend/tests -q`（环境安装 pytest 后执行）。

- [ ] **Step 5: 提交。**

```bash
git add frontend/src/App.vue frontend/src/components/PipelineStepper.vue docs/操作文档.md docs/小白指南-AI生图与图改图.md docs/流程验收清单-2026-08-23.md
git commit -m "docs: align workflow language and acceptance checklist"
```

---

## 实施顺序与验收门槛

建议按 `Task 1 → Task 2 → Task 3 → Task 4 → Task 5 → Task 6 → Task 7` 执行：先统一后端状态，再收敛商品库入口，随后接入工作台恢复和上架门禁，最后补扩展深链与文档。每个任务独立提交，任何阶段都应保持前端可构建、后端可启动。

发布前必须完成以下端到端场景：

1. **插件单品**：采集 → 入库 draft → 触发 AI → 商品库显示下一步 → 自动流水线 → ready → 上架审核 → 模拟/真实 Ozon pending/success。
2. **Sourcing 单品**：利润计算入库 → 不伪造 optimized → AI 工作台带 pid → 保存文案/标签 → 图片生成 → 上架审核。
3. **图片缺失**：从商品库进入审核 → media Tab AI 补图 → 当前弹窗刷新图片与 QC → 继续提交。
4. **属性缺失**：审核页显示 blocker → 跳 Ozon 属性页 → 返回后保留商品上下文 → 再次审核。
5. **批量商品**：批量 AI/流水线/上架只处理允许的商品，并逐个显示失败原因和重试动作。

计划完成后，用户不需要记住“先点哪个隐藏按钮”或“哪个状态才算真的优化完成”；商品库会始终给出唯一的下一步，AI 工作台和上架页会共享同一份商品事实。
