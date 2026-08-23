"""Ozon全能运营大师 - 主应用"""
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from app.database import engine, Base, SessionLocal
from app.scheduler import init_scheduler, register_all_tasks, shutdown_scheduler
from app.routers import products, sourcing, listing, settings, lightweight, analytics, export, store_analytics, market_analytics, images, rich_content, sourcing_automation, ai_workbench

# 创建数据库表
Base.metadata.create_all(bind=engine)

# 兼容迁移：为已存在的表补加新列（SQLite 不支持 ADD COLUMN IF NOT EXISTS）
from sqlalchemy import inspect, text
def _ensure_schema():
    inspector = inspect(engine)
    existing_cols = {c["name"] for c in inspector.get_columns("products")}
    needed = {
        "skus": "JSON",  # 2026-08-06 新增：SKU维度字段
        "detail_images": "JSON",  # 2026-08-11 新增：1688详情页图文块
        "ai_workbench_state": "JSON",  # 2026-08-23 新增：AI工作台可恢复检查点
        "rich_content": "JSON",  # 2026-08-11 新增：已构建富内容JSON
        "rich_content_status": "VARCHAR(30)",  # 2026-08-11 新增：富内容发布状态
    }
    for col, col_type in needed.items():
        if col not in existing_cols:
            with engine.connect() as conn:
                conn.execute(text(f"ALTER TABLE products ADD COLUMN {col} {col_type}"))
                conn.commit()
            print(f"[migration] added column products.{col}")

_ensure_schema()

@asynccontextmanager
async def lifespan(app: FastAPI):
    # 启动：初始化调度器 + 从 DB 重注册所有启用任务（DB 为调度真相源）
    init_scheduler()
    db = SessionLocal()
    try:
        register_all_tasks(db)
    finally:
        db.close()
    yield
    # 关闭：停止调度器
    shutdown_scheduler()


app = FastAPI(
    title="Ozon全能运营大师",
    description="一站式Ozon跨境电商运营工具：1688选品 → AI优化 → 批量上架 → 数据分析",
    version="1.0.0",
    lifespan=lifespan,
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# API路由
app.include_router(products.router)
app.include_router(sourcing.router)
app.include_router(listing.router)
app.include_router(settings.router)
app.include_router(lightweight.router)
app.include_router(analytics.router)
app.include_router(export.router)
app.include_router(store_analytics.router)
app.include_router(market_analytics.router)
app.include_router(images.router)
app.include_router(rich_content.router)
app.include_router(sourcing_automation.router)
app.include_router(ai_workbench.router)


@app.get("/api/health")
def health_check():
    return {"status": "ok", "app": "Ozon全能运营大师", "version": "1.0.0"}


# 静态文件服务（前端构建产物）
frontend_dist = os.path.join(os.path.dirname(os.path.dirname(__file__)), "frontend", "dist")
if os.path.exists(frontend_dist):
    app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="frontend")
