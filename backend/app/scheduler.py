"""自动化选品调度引擎 — APScheduler × FastAPI

采用 AsyncIOScheduler（内存 jobstore），DB 表 sourcing_tasks 为调度真相源。
每次应用启动从 DB 重注册所有 enabled 任务；单进程单 worker 下不会重复调度。
"""
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
import asyncio

from app.database import SessionLocal
from app.models import SourcingTask

# 模块级单例
scheduler = AsyncIOScheduler(timezone="Asia/Shanghai")

# 全局并发闸：限制同时进行的 Playwright 扫描数（呼应 MEMORY 保留的 Semaphore 并发）
SCAN_SEMAPHORE = asyncio.Semaphore(2)


def _build_trigger(schedule_type, cfg):
    """根据任务配置构造 APScheduler 触发器；manual / 不支持 返回 None（不注册定时触发）。

    接受两套语义：
    - 后端内建：cron / interval（与 schedule_config 直接对接 APScheduler）
    - 前端友好：daily（每天）/ hourly（每小时）/ custom（custom 时从 cfg.cron 取表达式）
    """
    cfg = cfg or {}
    if schedule_type == "daily":
        return IntervalTrigger(hours=24)
    if schedule_type == "hourly":
        return IntervalTrigger(hours=1)
    if schedule_type == "custom":
        cron_expr = cfg.get("cron") or cfg.get("expression")
        if not cron_expr:
            return None
        return CronTrigger.from_crontab(cron_expr)
    if schedule_type == "cron":
        return CronTrigger(**cfg)
    if schedule_type == "interval":
        return IntervalTrigger(**cfg)
    return None


async def _job_wrapper(task_id: int):
    """调度作业包装：受并发闸约束，避免同时开太多 Playwright 扫描。"""
    async with SCAN_SEMAPHORE:
        from app.services.auto_sourcing import run_sourcing_task
        await run_sourcing_task(task_id)


def _register_one(db, task: SourcingTask):
    """注册单个任务的定时作业，并回写 next_run_at。manual / 未启用 不注册。"""
    if not task.enabled or task.schedule_type == "manual":
        return
    trigger = _build_trigger(task.schedule_type, task.schedule_config)
    if not trigger:
        return
    job = scheduler.add_job(
        _job_wrapper, trigger,
        id=f"src_{task.id}", args=[task.id],
        replace_existing=True,      # 重复注册不叠加
        misfire_grace_time=3600,    # 错过窗口内补跑
        coalesce=True,              # 多次错过只跑一次
    )
    try:
        task.next_run_at = job.next_run_time.replace(tzinfo=None) if job.next_run_time else None
    except Exception:
        task.next_run_at = None


def register_all_tasks(db):
    """从 DB 重注册所有启用任务（启动钩子调用）。"""
    tasks = db.query(SourcingTask).filter(SourcingTask.enabled == True).all()  # noqa: E712
    for t in tasks:
        _register_one(db, t)
    db.commit()


def register_task(db, task_id: int):
    """注册/更新单个任务（创建/更新端点调用）。"""
    task = db.query(SourcingTask).filter(SourcingTask.id == task_id).first()
    if not task:
        return
    # 先移除旧作业（若存在），避免残留
    remove_task_job(task_id)
    _register_one(db, task)
    db.commit()


def remove_task_job(task_id: int):
    """移除任务的调度作业（删除/停用端点调用）。"""
    job_id = f"src_{task_id}"
    if scheduler.get_job(job_id):
        try:
            scheduler.remove_job(job_id)
        except Exception:
            pass


def init_scheduler():
    """启动调度器（同进程内幂等）。"""
    if not scheduler.running:
        scheduler.start()


def shutdown_scheduler():
    """关闭调度器。"""
    if scheduler.running:
        scheduler.shutdown(wait=False)
