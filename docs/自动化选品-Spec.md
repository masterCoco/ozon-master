# Spec - 自动化选品 v1（档位 1）

> 生成日期：2026-08-11
> 基于：PRD-档位1 + 技术架构-增量 + 前端设计-增量（三文档均用户确认通过）
> 状态：已确认

---

## 1. 产品定义
- **一句话**：在现有 ozon-master（Ozon 俄罗斯跨境电商运营工具）上增量实现「定时扫描 Ozon 市场 + 可配置评分卡 + 候选库落库 + 前端候选看板」，把"每天手动搜词看市场"变成"打开即有候选清单"。上架仍由人工在商品库点（不做自动上架）。
- **目标用户**：大B哥（实干派，决策效率优先，纯中文文字 UI 偏好）。
- **核心问题**：选品靠人工每天搜词，效率低、易漏蓝海品。

## 2. MVP 范围（锁定——档位 1）

| 优先级 | 功能 | 验收标准摘要 |
|--------|------|--------------|
| P0 | F1 选品任务配置(CRUD) | 可建/改/删/启停任务：关键词数组、频率(cron/interval/manual)、评分阈值、数据源开关 |
| P0 | F2 定时调度(APScheduler) | 按 cron/interval 自动跑；uvicorn reload 单 worker 下不重复实例 |
| P0 | F3 Ozon 扫描(反爬+重试) | 复用 scan_ozon_keyword，加随机延时 + SCAN_SEMAPHORE(2) 限并发 |
| P0 | F5 可配置评分卡 | settings 键 sourcing_scorecard，五维权重/阈值可改，支持任务级覆盖 |
| P0 | F6 候选落库去重 | sourcing_tasks + candidate_products 两表；唯一键 (keyword_cn, ozon_product_id) upsert |
| P0 | F7 数据源真伪标记（前置必修） | 修 scraper_1688 伪造数据；data_confidence 仅来自真实扫描(0.95/0.75)；种子库禁入自动评分 |
| P0 | F8 运行监控告警 | 任务 status/last_error；cookie 失效显示降级文字徽标 |
| P0 | F9 前端候选看板 | Sourcing.vue 加 tab + AutomationSourcing.vue 子组件；纯文字 UI |
| P0 | F10 一键建商品（人工确认入口） | convert 写入 products(status=draft)，类目缺失返回 422 阻断 |
| P1 | F4 1688 比价（降级） | cookie 有效才比价做利润；失效则 degraded(ozon_only)，权重重分配 |

## 3. 明确不做（Out-of-Scope）
- 一键全自动上架（PM 评估合规/质量风险高）
- Yandex Wordstat、用户种子贡献接口（伪需求）
- 换 PG-Redis、Docker 化、重做 UI、统一 /api/v1 版本化重构

## 4. 技术架构（锁定）
- 后端：FastAPI 0.140.0 / SQLAlchemy 2.0.51 / SQLite / uvicorn 0.51.0（reload 单 worker）/ httpx / Playwright 1.61.0
- 调度：**APScheduler 3.10.4**（AsyncIOScheduler + 内存 jobstore），DB 表为调度真相源；禁止 `--workers N`
- 前端：Vue3 3.5.13 + Vite6，纯文字 UI（无图标库 / 无 emoji）
- 新增依赖：apscheduler==3.10.4（同步 requirements.txt）

## 5. API 端点清单（锁定前缀 `/api/auto-sourcing`）
| Method | Path | 功能 |
|--------|------|------|
| POST | `/tasks` | 创建任务 |
| GET | `/tasks` | 任务列表（query: enabled?） |
| GET | `/tasks/{id}` | 任务详情 |
| PATCH | `/tasks/{id}` | 更新（启停/改词/改计划/改评分卡） |
| DELETE | `/tasks/{id}` | 删除（同时移除调度作业） |
| POST | `/tasks/{id}/run` | 手动立即触发 |
| GET | `/candidates` | 候选看板列表（query: task_id?,status?,min_score?,keyword?,page?,limit?,sort=score） |
| GET | `/candidates/{id}` | 候选详情（含 score_breakdown/profit_data） |
| POST | `/candidates/{id}/convert` | 一键建商品（类目缺失 422 阻断） |
| POST | `/candidates/{id}/reject` | 标记不采用 |
| GET | `/scorecard` | 获取评分卡 |
| PUT | `/scorecard` | 更新评分卡（写 settings） |
| GET | `/health` | 数据源健康检查（ozon/alibaba/degraded） |

## 6. 数据库表（锁定）
新增 `sourcing_tasks` 与 `candidate_products`（见技术架构文档 §2，含全部字段/索引/唯一键）。`Base.metadata.create_all` 启动即建，无需 ALTER。去重唯一键 `(keyword_cn, ozon_product_id)`，upsert 重扫只刷新不新增。

## 7. 评分卡（锁定）
settings 键 `sourcing_scorecard` JSON：五维权重(competition 0.20 / price_gap 0.25 / demand 0.25 / rating 0.15 / profit_margin 0.15)、阈值(max_price_rub 3000 / min_review_count 50 / min_rating 4.0 / min_profit_margin_pct 20 / max_competition_level high)、candidate_threshold 70 / pass_score 60。算法见架构 §3.2；profit_margin 缺失时取中性 50 并权重重分配。

## 8. 前端（锁定）
- `Sourcing.vue` 顶部加 `manual/auto` 分段 tab（默认 manual，零改动现有 1688 行为）；`auto` 区拆子组件 `components/AutomationSourcing.vue` 挂同路由 `/sourcing`。
- 候选看板三区：Zone A 任务配置（卡片行 + 新建弹窗复用 Products.vue modal）、Zone B 候选表格（按分降序，复用 .data-table/.badge-*/.btn-action）、Zone C 任务状态 + 降级告警条（复用 .real-task-hint 黄）。
- 纯文字 UI 硬约束：中文文字按钮、文字状态徽标、沿用现有颜色/类名（见设计文档 §4）、不引入图标库/emoji/新 CSS 变量/紫粉渐变。
- 建商品复用 Sourcing.quickSave 字段 → POST /api/products → router.push('/products',{query:{highlight:id}})。

## 9. 验收标准（EARS，摘要）
- While 用户配置任务并保存，系统必须创建 sourcing_tasks 记录并注册调度作业（若 enabled）。
- When 调度触发或用户点"立即扫描"，系统必须对每个关键词调 scan_ozon_keyword 并 upsert 候选。
- If Ozon 不可达，系统必须将任务置 failed 且不更新候选库。
- If 1688 cookie 失效，系统必须将任务置 degraded 且候选利润维度为 NULL。
- When 用户点"建商品"，系统必须写入 products(status=draft) 并关联；If 类目未匹配，必须返回 422 阻断。
- While 候选看板加载，系统必须按 score 降序展示且分数≥candidate_threshold 高亮。

## 10. 边界与约束
- F7 前置必修：修 scraper_1688 伪造（供应商"XX"/价格 rng.uniform/source 误标），否则自动化推进垃圾。
- 降级分离：Ozon 失败=failed（阻断）；仅缺 1688=degraded（半自动，不阻断）。
- convert 类目缺失=422 红色阻断（呼应历史 P0-4 类目匹配静默吞）。
- 禁止 uvicorn `--workers`（多 worker 重复调度）。
- 同步 DB × 异步调度：MVP 可接受短同步 Session。

## 11. 端到端验证步骤
```bash
# 1. 启动后端（reload 单 worker）
python run.py
# 2. 健康检查
curl http://127.0.0.1:8000/api/auto-sourcing/health
#   断言：返回 ozon/alibaba/degraded 状态
# 3. 创建任务
curl -X POST http://127.0.0.1:8000/api/auto-sourcing/tasks -d '{"name":"测试","keywords":["蓝牙耳机"],"schedule_type":"manual","schedule_config":{}}'
#   断言：返回 task_id
# 4. 手动触发扫描
curl -X POST http://127.0.0.1:8000/api/auto-sourcing/tasks/{id}/run
#   断言：status running → 完成后 candidates 有数据
# 5. 看候选
curl "http://127.0.0.1:8000/api/auto-sourcing/candidates?task_id={id}&sort=score"
#   断言：按分降序，含 score_breakdown
# 6. 一键建商品（类目缺失应 422）
curl -X POST http://127.0.0.1:8000/api/auto-sourcing/candidates/{cid}/convert
#   断言：成功返回 product_id；类目缺失返回 422
```

## 12. 变更记录
| 日期 | 变更 | 原因 | 影响 |
|------|------|------|------|
| 2026-08-11 | API 前缀统一为 /api/auto-sourcing（前端文档原写 /api/sourcing/tasks，以架构为准） | 与现有 /api/sourcing(1688) 区分，后端实现强相关 | 前端调用同步 |
