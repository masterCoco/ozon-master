"""后台异步采集任务管理器"""
import asyncio
import uuid
import time
from typing import Dict, Optional
from app.services.scraper_1688 import search_1688

# 内存任务存储
_scrape_tasks: Dict[str, dict] = {}


async def start_scrape_task(keyword: str, page: int = 1,
                             min_price: float = None, max_price: float = None) -> str:
    """启动后台采集任务，返回task_id"""
    task_id = str(uuid.uuid4())[:8]

    _scrape_tasks[task_id] = {
        "task_id": task_id,
        "keyword": keyword,
        "status": "running",
        "started_at": time.time(),
        "results": [],
        "error": None,
    }

    # 在后台运行采集
    asyncio.create_task(_run_scrape(task_id, keyword, page, min_price, max_price))

    return task_id


def get_task_status(task_id: str) -> Optional[dict]:
    """查询采集任务状态"""
    task = _scrape_tasks.get(task_id)
    if not task:
        return None
    return {
        "task_id": task["task_id"],
        "keyword": task["keyword"],
        "status": task["status"],
        "total": len(task["results"]),
        "items": task["results"],
        "duration": round(time.time() - task["started_at"], 1),
        "error": task["error"],
    }


def list_tasks() -> list:
    """列出所有采集任务"""
    return [
        {
            "task_id": t["task_id"],
            "keyword": t["keyword"],
            "status": t["status"],
            "total": len(t["results"]),
            "duration": round(time.time() - t["started_at"], 1),
        }
        for t in sorted(_scrape_tasks.values(), key=lambda x: -x["started_at"])
    ]


async def _run_scrape(task_id: str, keyword: str, page: int,
                       min_price: float, max_price: float):
    """执行后台采集"""
    try:
        result = await search_1688(keyword, page, min_price, max_price, use_real=True)
        _scrape_tasks[task_id] = {
            **_scrape_tasks[task_id],
            "status": "completed",
            "results": result["items"],
        }
    except Exception as e:
        _scrape_tasks[task_id] = {
            **_scrape_tasks[task_id],
            "status": "failed",
            "error": str(e),
        }
