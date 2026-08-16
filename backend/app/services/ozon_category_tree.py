"""Ozon 类目树管理 — 全量下载、本地缓存、搜索匹配

解决的核心问题：
- type_id / description_category_id 必须配对正确，否则上架报 levels_category_not_found
- 硬编码 ID 容易过期/错误
- 需要支持 AI 匹配 + 人工选择双模式

数据来源：
- 主源：Ozon API /v1/description-category/tree（返回完整类目树，含 type_id + description_category_id）
- 缓存：backend/data/ozon_category_tree.json（离线可用）
- 兜底：ozon_category_mapper.py 内置对照表

使用方式：
    from app.services.ozon_category_tree import OzonCategoryTree
    tree = OzonCategoryTree()
    results = tree.search("焊接手套")   # → [{type_id, desc_cat_id, path_ru, path_cn, ...}]
    full = tree.get_tree()               # → 完整树（前端渲染用）
"""

import json
import os
import time
import logging
import asyncio
from typing import List, Dict, Optional, Tuple
from pathlib import Path

logger = logging.getLogger(__name__)

# 缓存文件路径（与 DB 同级）
CACHE_DIR = Path(__file__).resolve().parent.parent.parent / "data"
CACHE_FILE = CACHE_DIR / "ozon_category_tree.json"

# 缓存有效期（秒）= 7 天
CACHE_TTL = 7 * 24 * 3600


class OzonCategoryTree:
    """Ozon 类目树 — 下载、缓存、搜索"""

    def __init__(self, cache_file: Path = CACHE_FILE):
        self.cache_file = cache_file
        self._tree = None          # 完整原始树
        self._flat_list = None     # 扁平化列表（用于搜索）
        self._loaded_at = 0        # 加载时间戳
        self._source = None        # 数据来源: api / cache / fallback

    # ================================================================
    # 公开接口
    # ================================================================

    def get_tree(self) -> dict:
        """获取完整类目树（前端渲染用）

        返回：
        {
            "source": "api" | "cache" | "fallback",
            "loaded_at": 1700000000,
            "total": 12345,
            "result": [...]   # 原始树节点数组
        }
        """
        if self._is_expired():
            self._load()
        return {
            "source": self._source or "unknown",
            "loaded_at": self._loaded_at,
            "total": len(self._flat_list) if self._flat_list else 0,
            "result": self._tree or [],
        }

    def search(self, keyword: str, limit: int = 10) -> List[dict]:
        """按关键词搜索类目（中文/俄语都支持）

        返回按相关度排序的列表，每项包含：
        {
            "type_id": int,
            "description_category_id": int,
            "path_ru": str,       # 俄语路径 "Стройка и ремонт > ... > Перчатки"
            "path_cn": str,       # 中文路径（如有翻译）
            "type_name": str,     # 叶子节点类型名
            "score": float,       # 匹配得分 0~1
        }
        """
        self._ensure_loaded()
        if not self._flat_list:
            return []

        kw = keyword.lower().strip()
        if not kw:
            return []

        scored = []
        for item in self._flat_list:
            s = self._score(item, kw)
            if s > 0:
                scored.append({**item, "score": s})

        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:limit]

    def find_by_type_id(self, type_id: int) -> Optional[dict]:
        """根据 type_id 查找类目信息"""
        self._ensure_loaded()
        if not self._flat_list:
            return None
        for item in self._flat_list:
            if item.get("type_id") == type_id:
                return item
        return None

    def refresh(self, client_id: str = "", api_key: str = "") -> dict:
        """强制从 API 刷新类目树

        如果提供了凭证则调真实 API，否则仅重载缓存。
        返回格式同 get_tree()。
        """
        if client_id and api_key:
            return self._fetch_from_api(client_id, api_key)
        else:
            self._load_from_cache()
            return self.get_tree()

    # ================================================================
    # 内部方法：加载策略
    # ================================================================

    def _ensure_loaded(self):
        """确保数据已加载"""
        if self._tree is None or self._is_expired():
            self._load()

    def _is_expired(self) -> bool:
        """检查缓存是否过期"""
        if self._loaded_at == 0:
            return True
        return (time.time() - self._loaded_at) > CACHE_TTL

    def _load(self):
        """加载策略：API > 本地缓存 > 内置兜底"""
        # 尝试从缓存加载
        if self._load_from_cache():
            return

        # 尝试从内置兜底加载
        self._load_fallback()
        logger.warning(
            "Ozon 类目树: 无本地缓存且无有效凭证，使用内置兜底表（%d 条）",
            len(self._flat_list or []),
        )

    def _load_from_cache(self) -> bool:
        """从本地 JSON 文件加载"""
        if not self.cache_file.exists():
            return False

        try:
            with open(self.cache_file, "r", encoding="utf-8") as f:
                data = json.load(f)

            tree = data.get("result", data.get("tree", []))
            if not tree:
                return False

            self._tree = tree
            self._flat_list = self._flatten(tree)
            self._loaded_at = data.get("loaded_at", time.time())
            self._source = data.get("source", "cache")
            logger.info(
                "Ozon 类目树: 从缓存加载 %d 条（source=%s）",
                len(self._flat_list), self._source,
            )
            return True
        except Exception as e:
            logger.error("Ozon 类目树: 缓存文件读取失败: %s", e)
            return False

    def _fetch_from_api(self, client_id: str, api_key: str) -> dict:
        """从 Ozon API 拉取完整类目树并缓存"""
        from .ozon_api import OzonAPI

        api = OzonAPI(client_id, api_key)

        # 调用 /v1/description-category/tree 获取带 type_id 的完整树
        result = asyncio.get_event_loop().run_until_complete(
            api._request("POST", "/v1/description-category/tree", data={"language": "DEFAULT"})
        )

        if not result.get("success"):
            logger.error("Ozon 类目树: API 调用失败 %s", result.get("error"))
            # 降级到缓存
            self._load_from_cache()
            return self.get_tree()

        tree = result.get("data", {}).get("result", [])
        if not tree:
            logger.error("Ozon 类目树: API 返回空树")
            self._load_from_cache()
            return self.get_tree()

        # 保存到缓存
        self._save_to_cache(tree, source="api")

        self._tree = tree
        self._flat_list = self._flatten(tree)
        self._loaded_at = time.time()
        self._source = "api"

        logger.info("Ozon 类目树: 从 API 拉取 %d 条", len(self._flat_list))
        return self.get_tree()

    def _save_to_cache(self, tree: list, source: str = "api"):
        """保存到本地 JSON 文件"""
        try:
            self.cache_file.parent.mkdir(parents=True, exist_ok=True)
            data = {
                "source": source,
                "loaded_at": int(time.time()),
                "total": len(self._flatten(tree)),
                "result": tree,
            }
            with open(self.cache_file, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            logger.info("Ozon 类目树: 已缓存到 %s (%d bytes)", self.cache_file, self.cache_file.stat().st_size)
        except Exception as e:
            logger.error("Ozon 类目树: 缓存写入失败: %s", e)

    def _load_fallback(self):
        """从内置 ozon_category_mapper 加载兜底数据"""
        try:
            from .ozon_category_mapper import OZON_CATEGORY_MAP

            flat = []
            for cat in OZON_CATEGORY_MAP:
                flat.append({
                    "type_id": cat.category_id,
                    "description_category_id": cat.description_category_id,
                    "path_ru": cat.name_ru,
                    "path_cn": cat.name_cn,
                    "type_name": cat.name_ru,
                    "keywords_cn": cat.keywords_cn,
                    "keywords_ru": cat.keywords_ru,
                })

            self._tree = flat  # 兜底模式没有树结构，直接用扁平列表
            self._flat_list = flat
            self._loaded_at = time.time()
            self._source = "fallback"
        except Exception as e:
            logger.error("Ozon 类目树: 兜底加载失败: %s", e)
            self._tree = []
            self._flat_list = []

    # ================================================================
    # 内部方法：树处理
    # ================================================================

    def _flatten(self, nodes: list, path_ru: list = None, path_cn: list = None,
                 desc_cat_id: int = 0) -> List[dict]:
        """将树形结构扁平化为叶子节点列表

        Ozon 的 /v1/description-category/tree 结构：
        [
          {
            "description_category_id": 12345,
            "category_name": "一级类目",
            "children": [
              {
                "description_category_id": 23456,
                "category_name": "二级类目",
                "children": [
                  {
                    "type_id": 888258667,
                    "type_name": "防护手套",
                    "disabled": false,
                    "children": []   # 叶子节点
                  }
                ]
              }
            ]
          }
        ]
        """
        if path_ru is None:
            path_ru = []
        if path_cn is None:
            path_cn = []

        result = []
        for node in nodes:
            dcid = node.get("description_category_id", 0) or desc_cat_id
            name_ru = node.get("category_name") or node.get("type_name", "")
            name_cn = self._translate(name_ru)

            current_path_ru = path_ru + [name_ru]
            current_path_cn = path_cn + [name_cn]

            # 叶子节点（有 type_id）
            type_id = node.get("type_id", 0)
            if type_id:
                result.append({
                    "type_id": type_id,
                    "description_category_id": dcid,
                    "path_ru": " > ".join(current_path_ru),
                    "path_cn": " > ".join(current_path_cn),
                    "type_name": name_ru,
                    "disabled": node.get("disabled", False),
                })

            # 递归子节点
            children = node.get("children", [])
            if children:
                result.extend(self._flatten(children, current_path_ru, current_path_cn, dcid))

        return result

    def _score(self, item: dict, keyword: str) -> float:
        """计算关键词匹配得分"""
        kw = keyword.lower()
        fields = [
            item.get("path_ru", "").lower(),
            item.get("path_cn", "").lower(),
            item.get("type_name", "").lower(),
        ]
        # 也搜索 keywords
        for k in item.get("keywords_cn", []) or []:
            fields.append(k.lower())
        for k in item.get("keywords_ru", []) or []:
            fields.append(k.lower())

        best = 0.0
        for field in fields:
            if not field:
                continue
            # 完全匹配
            if kw == field:
                return 1.0
            # 包含匹配
            if kw in field:
                score = len(kw) / len(field) * 0.9
                # 词首匹配加分
                if field.startswith(kw):
                    score += 0.09
                best = max(best, score)
            # 分词部分匹配
            for word in kw.split():
                if word and word in field and len(word) >= 2:
                    best = max(best, 0.3 * len(word) / len(field))
        return best

    @staticmethod
    def _translate(ru_name: str) -> str:
        """俄语类目名 → 中文（常用类目覆盖）"""
        translations = {
            # 一级类目
            "Одежда и аксессуары": "服装与配饰",
            "Обувь": "鞋靴",
            "Электроника": "电子数码",
            "Дом и сад": "家居园艺",
            "Красота и здоровье": "美容与健康",
            "Спорт и отдых": "运动户外",
            "Детские товары": "母婴儿童",
            "Инструменты и оборудование": "工具与设备",
            "Продукты питания": "食品饮料",
            "Книги": "图书",
            "Автотовары": "汽车用品",
            "Ювелирные изделия": "珠宝首饰",
            "Мебель": "家具",
            "Стройка и ремонт": "建筑装修",
            "Бытовая техника": "家用电器",
            "Хобби и творчество": "爱好与创意",
            "Зоотовары": "宠物用品",
            "Канцелярские товары": "办公用品",
            # 手套相关
            "Перчатки": "手套",
            "Перчатки защитные": "防护手套",
            "Перчатки сварочные": "焊接手套",
            "Рабочие перчатки": "劳保手套",
            "Перчатки кожаные": "皮手套",
            "Средства индивидуальной защиты": "个人防护用品(SIZ)",
            "Спецодежда и СИЗ": "劳保用品与个人防护装备",
            # 工具
            "Ручной инструмент": "手动工具",
            "Электроинструмент": "电动工具",
        }
        return translations.get(ru_name, ru_name)


# ================================================================
# 模块级单例（全局复用）
# ================================================================

_global_tree: Optional[OzonCategoryTree] = None


def get_category_tree() -> OzonCategoryTree:
    """获取全局类目树单例"""
    global _global_tree
    if _global_tree is None:
        _global_tree = OzonCategoryTree()
    return _global_tree


def search_categories(keyword: str, limit: int = 10) -> List[dict]:
    """便捷搜索函数"""
    return get_category_tree().search(keyword, limit)
