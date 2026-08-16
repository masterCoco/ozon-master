"""
店铺数据分析服务 — 基于 Ozon Seller API 真实数据
不爬取、不用代理、100% 官方合法数据

数据来源:
1. /v2/analytic/nm-report — 28天商品表现（销量/收入/曝光/转化）
2. /v1/analytics/data — 搜索曝光/点击/转化数据
3. /v1/analytics/turnover/stocks — 周转率/日均销量
4. /v2/finance/realization — 实际销售财务数据
5. /v2/product/list + /v2/product/info/list — 商品基础信息
"""
from datetime import datetime, timedelta
from typing import Optional, Dict, List
from collections import defaultdict

from app.services.ozon_api import OzonAPI


class OzonStoreAnalytics:
    """店铺数据分析器 — 零爬取风险"""

    def __init__(self, client_id: str, api_key: str):
        self.api = OzonAPI(client_id, api_key)
        self._products_cache = None
        self._products_info_cache = None

    async def test_connection(self) -> Dict:
        """测试 API 连接"""
        return await self.api.test_connection()

    async def get_all_products(self, force_refresh: bool = False) -> List[Dict]:
        """获取所有商品基础信息（含缓存）"""
        if self._products_cache and not force_refresh:
            return self._products_cache

        all_products = await self.api.get_all_products()

        # 批量获取详细信息（SKU的话需要先转）
        skus = []
        for p in all_products:
            sku = p.get("sku")
            if sku:
                skus.append(sku)

        if skus:
            # 分批获取 (每批100个)
            self._products_info_cache = []
            for i in range(0, len(skus), 100):
                batch = skus[i:i + 100]
                info = await self.api.get_product_info_by_skus(batch)
                if info.get("success"):
                    self._products_info_cache.extend(
                        info.get("data", {}).get("result", {}).get("items", [])
                    )

        self._products_cache = all_products
        return all_products

    async def get_store_overview(self) -> Dict:
        """
        店铺总览 — 核心KPI面板

        返回:
          total_products, active_products
          total_revenue_28d, total_orders_28d
          avg_conversion_rate, products_with_sales
        """
        products = await self.get_all_products()
        total = len(products)

        # 获取近28天分析数据
        date_to = datetime.now().strftime("%Y-%m-%d")
        date_from = (datetime.now() - timedelta(days=28)).strftime("%Y-%m-%d")

        # 尝试获取 nm-report
        nm_resp = await self.api.get_nm_report(
            date_from=date_from,
            date_to=date_to,
            dimension="sku",
            metrics=["revenue", "ordered_units", "delivered_units",
                     "hits_view_search", "conversion_rate"],
            limit=1000,
        )

        revenue_28d = 0
        orders_28d = 0
        views_28d = 0
        products_with_sales = 0
        conversion_rates = []

        if nm_resp.get("success"):
            result = nm_resp.get("data", {}).get("result", {})
            analytics = result.get("analytics", [])
            for item in analytics:
                revenue_28d += float(item.get("revenue", 0))
                orders_28d += int(item.get("ordered_units", 0))
                views_28d += int(item.get("hits_view_search", 0))
                if float(item.get("ordered_units", 0)) > 0:
                    products_with_sales += 1
                conv = item.get("conversion_rate")
                if conv and float(conv) > 0:
                    conversion_rates.append(float(conv))

        avg_conv = (sum(conversion_rates) / len(conversion_rates) * 100
                    if conversion_rates else 0)

        return {
            "total_products": total,
            "active_products": products_with_sales,
            "revenue_28d_rub": round(revenue_28d, 2),
            "revenue_28d_cny": round(revenue_28d / 12, 2),  # 大约汇率
            "orders_28d": orders_28d,
            "views_28d": views_28d,
            "avg_conversion_rate": round(avg_conv, 2),
            "avg_daily_orders": round(orders_28d / 28, 1) if orders_28d > 0 else 0,
            "avg_daily_revenue": round(revenue_28d / 28, 2) if revenue_28d > 0 else 0,
        }

    async def get_top_products(
        self,
        days: int = 28,
        sort_by: str = "ordered_units",
        limit: int = 50,
    ) -> Dict:
        """
        热销商品排行 — 类似卖家后台"热销榜"

        sort_by: ordered_units(销量), revenue(收入), conversion_rate(转化率)
        """
        date_to = datetime.now().strftime("%Y-%m-%d")
        date_from = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")

        # 获取 nm-report
        nm_resp = await self.api.get_nm_report(
            date_from=date_from, date_to=date_to,
            dimension="sku",
            metrics=["revenue", "ordered_units", "delivered_units",
                     "hits_view_search", "hits_view_pdp", "conversion_rate"],
            limit=limit,
        )

        items = []
        if nm_resp.get("success"):
            result = nm_resp.get("data", {}).get("result", {})
            analytics = result.get("analytics", [])

            # 收集 SKU 获取商品名称
            skus = [item.get("sku") for item in analytics if item.get("sku")]

            # 批量获取商品信息
            product_info = {}
            for i in range(0, len(skus), 100):
                batch = skus[i:i + 100]
                info_resp = await self.api.get_product_info_by_skus(batch)
                if info_resp.get("success"):
                    for p in info_resp.get("data", {}).get("result", {}).get("items", []):
                        product_info[str(p.get("sku"))] = p

            for item in analytics:
                sku = item.get("sku")
                info = product_info.get(str(sku), {})

                revenue = float(item.get("revenue", 0))
                orders = int(item.get("ordered_units", 0))
                daily_avg = round(orders / days, 1) if days > 0 else 0

                items.append({
                    "sku": sku,
                    "name": info.get("name", "") or item.get("name", ""),
                    "offer_id": info.get("offer_id", ""),
                    "revenue_rub": round(revenue, 2),
                    "orders": orders,
                    "daily_avg_orders": daily_avg,
                    "views_search": int(item.get("hits_view_search", 0)),
                    "views_pdp": int(item.get("hits_view_pdp", 0)),
                    "conversion_rate": (
                        round(float(item.get("conversion_rate", 0)) * 100, 2)
                        if item.get("conversion_rate") else 0
                    ),
                    "price_rub": info.get("price", ""),
                    "stock": info.get("stocks", {}).get("present", 0) if info.get("stocks") else 0,
                })

        # 排序
        if sort_by == "revenue":
            items.sort(key=lambda x: x["revenue_rub"], reverse=True)
        elif sort_by == "conversion_rate":
            items.sort(key=lambda x: x["conversion_rate"], reverse=True)
        else:
            items.sort(key=lambda x: x["orders"], reverse=True)

        return {
            "period_days": days,
            "date_from": date_from,
            "date_to": date_to,
            "sort_by": sort_by,
            "total_items": len(items),
            "items": items,
        }

    async def get_hot_ranking_28d(
        self,
        category_filter: str = None,
        min_orders: int = 0,
        max_price: float = None,
        limit: int = 50,
    ) -> Dict:
        """
        28天热销排行 — 对标Ozon卖家后台「Товары на Ozon」

        专门为轻小件选品设计：
        - 自动筛选有28天连续销量的商品
        - 可按品类/价格过滤
        - 标记轻小件潜力（价格低+销量高+转化高）
        """
        top_resp = await self.get_top_products(days=28, sort_by="ordered_units", limit=limit * 2)

        items = top_resp.get("items", [])
        filtered = []

        for item in items:
            # 最低订单过滤
            if item["orders"] < min_orders:
                continue

            # 价格过滤
            price = item.get("price_rub", "")
            price_num = 0
            try:
                price_num = float(price) if price else 0
            except (ValueError, TypeError):
                pass

            if max_price and price_num > max_price:
                continue

            # 分类标记
            if price_num > 0 and item["orders"] > 0:
                # 轻小件特征：低单价 + 高销量 + 高转化
                is_lightweight = price_num < 1000 and item["orders"] >= 5
                is_hot = item["orders"] >= 20 or item["conversion_rate"] > 10

                item["price_num"] = price_num
                item["is_lightweight"] = is_lightweight
                item["is_hot"] = is_hot
                item["daily_avg"] = round(item["orders"] / 28, 1)
                item["score"] = round(
                    (item["orders"] * 0.4 +
                     item["conversion_rate"] * 0.3 +
                     (1000 - min(price_num, 1000)) / 10 * 0.3),
                    1
                )
                filtered.append(item)

        # 按综合分排序
        filtered.sort(key=lambda x: x["score"], reverse=True)

        return {
            "period": "28天",
            "date_from": top_resp.get("date_from", ""),
            "date_to": top_resp.get("date_to", ""),
            "total_filtered": len(filtered),
            "filter_params": {
                "min_orders": min_orders,
                "max_price_rub": max_price,
            },
            "items": filtered[:limit],
        }

    async def get_search_queries_analysis(self, days: int = 28) -> Dict:
        """
        搜索词分析 — 买家搜什么词找到你的商品

        用处：知道什么词流量大，反向去1688找更多这类货
        """
        date_from = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
        date_to = datetime.now().strftime("%Y-%m-%d")

        # 先获取所有商品SKU
        products = await self.get_all_products()
        skus = [p.get("sku") for p in products if p.get("sku")][:1000]

        if not skus:
            return {"period_days": days, "queries": [], "total": 0}

        # 获取搜索词数据
        resp = await self.api.get_product_queries(
            skus=skus, date_from=date_from, date_to=date_to, limit=500
        )

        queries = []
        if resp.get("success"):
            data = resp.get("data", {})
            items = data.get("items", [])

            for item in items:
                q = item.get("search_query", "")
                if q:
                    queries.append({
                        "search_query": q,
                        "views": item.get("hits_view_search", 0),
                        "avg_position": item.get("avg_search_position", 0),
                        "revenue": item.get("revenue", 0),
                        "orders": item.get("ordered_units", 0),
                    })

        queries.sort(key=lambda x: x.get("orders", 0), reverse=True)

        return {
            "period_days": days,
            "date_from": date_from,
            "date_to": date_to,
            "total": len(queries),
            "queries": queries[:50],
            "top_queries": [q["search_query"] for q in queries[:10]],
        }

    async def get_category_performance(self) -> Dict:
        """品类表现分析"""
        products = await self.get_all_products()
        date_from = (datetime.now() - timedelta(days=28)).strftime("%Y-%m-%d")
        date_to = datetime.now().strftime("%Y-%m-%d")

        # 按品类分组
        categories = defaultdict(lambda: {"count": 0, "revenue": 0, "orders": 0, "skus": []})

        for p in products:
            cat_id = p.get("category_id", 0)
            if cat_id:
                categories[cat_id]["count"] += 1
                categories[cat_id]["skus"].append(p.get("sku"))

        # 获取每个品类的销售数据
        for cat_id, cat_data in categories.items():
            if cat_data["skus"]:
                nm_resp = await self.api.get_nm_report(
                    date_from=date_from, date_to=date_to,
                    dimension="sku",
                    metrics=["revenue", "ordered_units"],
                    limit=1000,
                )
                if nm_resp.get("success"):
                    for item in nm_resp.get("data", {}).get("result", {}).get("analytics", []):
                        if item.get("sku") in cat_data["skus"]:
                            cat_data["revenue"] += float(item.get("revenue", 0))
                            cat_data["orders"] += int(item.get("ordered_units", 0))

        result = []
        for cat_id, data in sorted(
            categories.items(),
            key=lambda x: x[1]["revenue"],
            reverse=True,
        ):
            result.append({
                "category_id": cat_id,
                "product_count": data["count"],
                "revenue_rub": round(data["revenue"], 2),
                "orders_28d": data["orders"],
                "avg_product_revenue": round(data["revenue"] / max(data["count"], 1), 2),
            })

        return {"categories": result[:20]}

    async def get_expansion_opportunities(
        self,
        lightweight_only: bool = True,
        max_price_rub: float = 1000,
    ) -> Dict:
        """
        扩品建议 — 基于店铺真实数据的轻小件选品方向

        分析逻辑:
        1. 从店铺数据中识别表现好的品类/搜索词
        2. 筛选轻小件特征（低单价+高销量+高转化）
        3. 标记适合去1688找货的品类方向
        4. 输出推荐关键词供1688搜索
        """
        # 并行获取各类数据
        top = await self.get_hot_ranking_28d(
            max_price=max_price_rub,
            min_orders=1,
            limit=100,
        )
        queries_data = await self.get_search_queries_analysis(days=28)

        opportunities = []
        hot_items = top.get("items", [])

        # 从热销商品中提取机会
        for item in hot_items[:30]:
            if lightweight_only and not item.get("is_lightweight"):
                continue

            opp = {
                "source": "热销商品",
                "sku": item["sku"],
                "name": item.get("name", "")[:80],
                "price_rub": item.get("price_num", 0),
                "orders_28d": item["orders"],
                "daily_avg": item.get("daily_avg", 0),
                "conversion_rate": item.get("conversion_rate", 0),
                "reason": "",
                "suggestion": "",
            }

            # 生成建议
            reasons = []
            if item.get("is_lightweight"):
                reasons.append("轻小件特征：适合空运经济头程")
                opp["suggestion"] = f"轻小件爆款，去1688搜索「{item['name'][:20]}」找同款或相似款"
            if item.get("is_hot"):
                reasons.append("热销品：28天销量≥20或转化率>10%")
            if item["conversion_rate"] > 15:
                reasons.append("超高转化率：需求强烈")

            opp["reason"] = "；".join(reasons) if reasons else "表现良好"
            opportunities.append(opp)

        # 从搜索词中提取机会
        for query in queries_data.get("queries", [])[:15]:
            if query.get("orders", 0) >= 3:
                opportunities.append({
                    "source": "搜索词",
                    "search_query": query["search_query"],
                    "orders_28d": query.get("orders", 0),
                    "avg_position": query.get("avg_position", 0),
                    "reason": f"高流量搜索词（28天{query.get('orders', 0)}单），去1688找更多这类商品",
                    "suggestion": f"去1688搜索俄语关键词对应中文品名，补充商品线",
                })

        return {
            "total_opportunities": len(opportunities),
            "lightweight_only": lightweight_only,
            "top_keywords_for_1688": queries_data.get("top_queries", [])[:10],
            "opportunities": opportunities,
        }
