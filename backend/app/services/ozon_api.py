"""Ozon Seller API 对接引擎"""
import httpx
import json
import base64
from typing import Optional, List, Dict

OZON_API_BASE = "https://api-seller.ozon.ru"


class OzonAPI:
    """Ozon Seller API 客户端"""

    def __init__(self, client_id: str, api_key: str):
        self.client_id = client_id
        self.api_key = api_key
        self.headers = {
            "Client-Id": client_id,
            "Api-Key": api_key,
            "Content-Type": "application/json"
        }

    async def _request(self, method: str, path: str, data: dict = None, params: dict = None) -> dict:
        """通用请求
        - data: POST/PUT 时的 JSON body
        - params: GET 时的 URL query string 参数
        """
        import json as _json
        url = f"{OZON_API_BASE}{path}"
        async with httpx.AsyncClient(timeout=60) as client:
            resp = await client.request(
                method, url,
                headers=self.headers,
                json=data if data else None,
                params=params if params else None,
            )
            # 安全解析 JSON，防止非JSON响应崩溃
            resp_data = {}
            try:
                resp_data = resp.json() if resp.text else {}
            except _json.JSONDecodeError:
                resp_data = {"_raw": resp.text[:500]}

            return {
                "success": resp.status_code == 200,
                "status_code": resp.status_code,
                "data": resp_data,
                "error": resp.text[:500] if resp.status_code != 200 else None,
            }

    async def get_category_tree(self) -> dict:
        """获取类目树（Ozon官方端点: GET /v2/category/tree）"""
        return await self._request("GET", "/v2/category/tree")

    async def get_category_attributes(self, description_category_id: int, type_id: int = 0) -> dict:
        """获取类目的属性列表

        Ozon v1/description-category/attribute 端点要求：
        - description_category_id: 类目分类 ID（必须 > 0）
        - type_id: 商品类型 ID（必须 > 0，从 product/import 的 type_id 来）
        - language: 语言（default/RU）
        """
        if not type_id or type_id <= 0:
            return {
                "success": False,
                "error": f"type_id 必须 > 0（当前 {type_id}），请先在 AI 补全里匹配类目",
            }
        return await self._request("POST", "/v1/description-category/attribute", {
            "description_category_id": description_category_id,
            "type_id": type_id,
            "language": "RU"
        })

    async def get_category_attribute_values(self, attribute_id: int, description_category_id: int, type_id: int) -> dict:
        """获取类目属性（字典类 type=1）的可选项列表

        Ozon v1/description-category/attribute/values 端点（分页，按 last_id 翻页）：
        - attribute_id: 属性 ID
        - description_category_id: 类目分类 ID
        - type_id: 商品类型 ID
        返回该字典属性下所有官方可选项 {id, value}，用于前端下拉精确匹配 value_id。
        """
        if not type_id or type_id <= 0:
            return {"success": False, "error": "type_id 必须 > 0"}
        results = []
        last_id = ""
        for _ in range(20):  # 最多翻 20 页，防死循环
            body = {
                "attribute_id": attribute_id,
                "description_category_id": description_category_id,
                "type_id": type_id,
                "last_id": last_id,
                "limit": 5000,
            }
            resp = await self._request("POST", "/v1/description-category/attribute/values", body)
            if not resp.get("success"):
                return resp
            data = resp.get("data", {})
            result = data.get("result", {})
            # Ozon 真实返回：result 可能是 [{id,value}] 列表，也可能是 {attributes:[...], last_id} 字典
            if isinstance(result, dict):
                items = result.get("attributes", [])
                last_id = result.get("last_id", "")
            else:
                items = result if isinstance(result, list) else []
                last_id = data.get("last_id", "")
            for item in items:
                results.append({"id": item.get("id"), "value": item.get("value", "")})
            if not last_id:
                break
        return {"success": True, "data": {"result": {"attributes": results}}}

    async def import_product(self, product_data: dict) -> dict:
        """导入商品到 Ozon v3/product/import

        PM三轮评审 B9+B10+B12 修复：直接透传 _build_ozon_payload 构建好的完整 payload
        不再逐字段 cherry-pick，避免字段名不匹配 / 字段丢弃 / 硬编码覆盖

        product_data 由 ozon_lister._build_ozon_payload() 构建，包含：
        - offer_id, name, price, old_price, vat, currency_code
        - type_id, description_category_id
        - images, weight, weight_unit, height/depth/width, dimension_unit
        - barcode, description, attributes, complex_attributes
        """
        item = {
            "offer_id": str(product_data.get("offer_id", "")),
            "name": str(product_data.get("name", ""))[:500],
            "price": str(product_data.get("price", 0)),
            "vat": str(product_data.get("vat", "0")),
            "type_id": int(product_data.get("type_id", 0) or 0),
            "description_category_id": int(product_data.get("description_category_id", 0) or 0),
            "currency_code": str(product_data.get("currency_code", "RUB")),
            "images": product_data.get("images", [])[:10],
        }

        # 可选字段直接透传
        optional_fields = [
            "old_price", "weight", "weight_unit",
            "height", "depth", "width", "dimension_unit",
            "barcode", "description", "attributes",
            "content",  # 富内容(Rich Content) JSON 数组，随商品导入一起提交
        ]
        for f in optional_fields:
            val = product_data.get(f)
            if val is not None and val != "":
                # 数值字段转 int
                if f in ("weight", "height", "depth", "width"):
                    try:
                        item[f] = int(float(val))
                    except (ValueError, TypeError):
                        pass
                elif f == "old_price":
                    item[f] = str(val)
                else:
                    item[f] = val

        # B10 修复：complex_attributes 透传
        if product_data.get("complex_attributes"):
            item["complex_attributes"] = product_data["complex_attributes"]

        payload = {"items": [item]}
        return await self._request("POST", "/v3/product/import", payload)

    async def get_import_info(self, task_id) -> dict:
        """查询商品导入任务状态（Ozon 官方: POST /v1/product/import/info）

        /v3/product/import 是异步接口，返回 task_id 仅表示「任务入队」，不代表上架成功。
        必须再用本方法轮询确认最终状态后，才能判定 success/failed：
          result.items[].status = imported(成功) / failed(失败) / importing(处理中)
        task_id 需传字符串（Ozon 要求）。
        """
        return await self._request("POST", "/v1/product/import/info", {
            "task_id": str(task_id)
        })

    async def get_product_info(self, offer_id: str) -> dict:
        """查询商品状态"""
        return await self._request("POST", "/v2/product/info", {
            "offer_id": [offer_id]
        })

    async def get_picture_upload_link(self, file_name: str, content_type: str = "image/jpeg") -> dict:
        """获取图片上传直链（旧端点，当前 seller API 已 404，保留兼容）"""
        return await self._request("POST", "/v1/upload/link-for-picture", {
            "file_name": file_name,
            "content_type": content_type,
        })

    async def import_picture(self, product_id: int, url: str) -> str:
        """导入一张图片到 Ozon，返回 picture_id（用于富内容 media_file_id 引用）

        Ozon 官方: POST /v1/product/pictures/import
        body: { product_id, images: [url] }  (images 为图片公网 URL 字符串数组)
        返回: result.pictures[].picture_id
        """
        resp = await self._request("POST", "/v1/product/pictures/import", {
            "product_id": int(product_id),
            "images": [url],
        })
        if not resp.get("success"):
            raise Exception(f"图片导入失败: {resp.get('error')}")
        pics = (resp.get("data") or {}).get("result", {}).get("pictures") or []
        if not pics:
            raise Exception(f"图片导入未返回 picture_id: {resp.get('data')}")
        return pics[0].get("picture_id")

    async def update_product_content(self, product_id: int, content: list, path: str = "/v2/product/content/update") -> dict:
        """提交富内容(Rich Content)

        Ozon 官方文档端点: POST /v2/product/content/update
        body: { product_id, content: [ {widgetName, type, blocks:[...]} ] }
        返回 200 = 进入审核队列(5-7工作日)，400 = JSON 格式错误。

        注意: 该端点路径在不同 Ozon seller API 版本间有变动，path 可配置。
        """
        return await self._request("POST", path, {
            "product_id": int(product_id),
            "content": content,
        })

    async def get_product_list(self, limit: int = 100, last_id: str = "") -> dict:
        """获取商品列表"""
        body = {"limit": limit}
        if last_id:
            body["last_id"] = last_id
        return await self._request("POST", "/v2/product/list", body)

    async def get_nm_report(
        self,
        date_from: str,
        date_to: str,
        dimension: str = "sku",
        metrics: list = None,
        limit: int = 1000,
        offset: int = 0,
    ) -> dict:
        """
        NM报告 — 商品销售/表现数据（类似卖家后台热销榜）

        可用 dimension: sku, spu, day
        可用 metrics: revenue, ordered_units, delivered_units, returns,
                      cancellations, hits_view_search, hits_view_pdp,
                      conversion_rate, position_category

        频率: 60次/分钟，单次最多1万条
        """
        if metrics is None:
            metrics = [
                "revenue", "ordered_units", "delivered_units",
                "hits_view_search", "hits_view_pdp", "conversion_rate",
            ]

        body = {
            "date_from": date_from,
            "date_to": date_to,
            "dimension": [dimension],
            "metrics": metrics,
            "sort": [{"key": "ordered_units", "order": "DESC"}],
            "limit": limit,
            "offset": offset,
        }
        return await self._request("POST", "/v2/analytic/nm-report", body)

    async def get_turnover(
        self,
        limit: int = 1000,
        offset: int = 0,
        sku: list = None,
    ) -> dict:
        """
        商品周转率 — 当前库存能支撑多少天

        返回: turnover_days（周转天数）, daily_sales（日均销量）
        频率: 1次/分钟/Client-Id
        """
        body = {"limit": limit, "offset": offset}
        if sku:
            body["sku"] = sku
        return await self._request("POST", "/v1/analytics/turnover/stocks", body)

    async def get_finance_realization(
        self,
        date_from: str,
        date_to: str,
        limit: int = 1000,
        offset: int = 0,
    ) -> dict:
        """
        销售实现报告 — 实际销售的财务数据

        返回: 每个SKU的实际销售额、数量、佣金、物流费等
        """
        body = {
            "date": {
                "from": date_from,
                "to": date_to,
            },
            "limit": limit,
            "offset": offset,
        }
        return await self._request("POST", "/v2/finance/realization", body)

    async def get_stock_on_warehouses(
        self,
        limit: int = 1000,
        offset: int = 0,
    ) -> dict:
        """库存报告 — FBO仓库库存和动销"""
        body = {
            "limit": limit,
            "offset": offset,
            "warehouse_type": "ALL",
        }
        return await self._request("POST", "/v2/analytics/stock_on_warehouses", body)

    async def get_all_products(self) -> list:
        """获取全部商品列表（自动翻页）"""
        all_items = []
        last_id = ""
        while True:
            resp = await self.get_product_list(limit=1000, last_id=last_id)
            if not resp.get("success"):
                break
            result = resp.get("data", {}).get("result", {})
            items = result.get("items", [])
            if not items:
                break
            all_items.extend(items)
            last_id = result.get("last_id", "")
            if not last_id or len(items) < 1000:
                break
        return all_items

    async def get_product_info_by_skus(self, skus: list) -> dict:
        """批量查询商品详情（按 Ozon SKU）"""
        return await self._request("POST", "/v2/product/info/list", {
            "sku": skus[:100],
        })

    async def get_product_ratings(self, skus: list) -> dict:
        """获取商品评分/评价数据"""
        return await self._request("POST", "/v1/product/info/rating", {
            "skus": skus[:100],
        })

    async def get_analytics_data(
        self,
        date_from: str,
        date_to: str,
        metrics: list = None,
        dimensions: list = None,
        filters: list = None,
        limit: int = 1000,
        offset: int = 0,
    ) -> dict:
        """
        获取分析数据 — 核心分析端点

        可用 metrics:
          - hits_view_search: 搜索结果曝光次数
          - hits_view_pdp: 商品详情页浏览次数
          - session_view: 会话浏览数
          - revenue: 收入（卢布）
          - ordered_units: 下单件数
          - delivered_units: 配送件数
          - returns: 退货件数
          - cancellation: 取消件数
          - conversion_rate: 转化率
          - position_category: 类目中排名
          - posted_orders: 预付订单数
          - posted_np: 预付净利润

        可用 dimensions:
          - sku, day, week, month, category, brand, model

        示例:
          metrics=["revenue", "ordered_units", "hits_view_search", "conversion_rate"]
          dimensions=["sku", "day"]
        """
        if metrics is None:
            metrics = [
                "revenue", "ordered_units", "delivered_units",
                "hits_view_search", "hits_view_pdp", "conversion_rate",
            ]
        if dimensions is None:
            dimensions = ["sku"]

        body = {
            "date_from": date_from,
            "date_to": date_to,
            "metrics": metrics,
            "dimension": dimensions,
            "filters": filters or [],
            "sort": [{"key": metrics[0], "order": "DESC"}],
            "limit": limit,
            "offset": offset,
        }
        return await self._request("POST", "/v1/analytics/data", body)

    async def get_top_products(
        self,
        category_id: int = None,
        limit: int = 100,
        period: str = "month",
        sort_by: str = "revenue",
    ) -> dict:
        """
        获取 Ozon 平台热销排行榜 — 真正的全平台大盘数据！

        这是 Ozon 官方提供的市场级端点，返回全平台热销商品排行，
        不限于卖家自己的店铺。店小秘/马帮/领星等ERP均已接入。

        参数:
          - category_id: Ozon类目ID，不传则全站排行
          - limit: 返回数量 (最大100)
          - period: 时间范围 "day" / "week" / "month"
          - sort_by: 排序方式 "revenue"(销售额) / "orders"(订单量) / "growth"(增长率)

        返回字段(约12项):
          - sku: 商品SKU
          - name: 商品名称
          - category_title: 所属类目
          - price: 当前价格(卢布)
          - orders_count: 销量
          - revenue: 销售额(卢布)
          - growth_rate: 增长率(%)
          - category_score: 类目权重分
          - rating: 评分
          - reviews_count: 评价数
          - conversion_rate: 转化率
          - seller_count: 同类卖家数(竞争度)
        """
        params = {
            "limit": min(limit, 100),
            "sort_by": sort_by,
            "period": period,
        }
        if category_id:
            params["category_id"] = category_id

        result = await self._request("GET", "/v1/analytics/top-products", params=params)
        return result

    async def get_search_queries_top(
        self,
        category_id: int = None,
        limit: int = 50,
    ) -> dict:
        """
        获取 Ozon 平台热门搜索词排行 — 大盘搜索趋势

        注意：此端点可能仅对 Premium 订阅开放。
        如果返回 403，说明需要升级订阅。

        返回热门搜索词及其搜索量趋势。
        """
        params = {"limit": min(limit, 100)}
        if category_id:
            params["category_id"] = category_id
        return await self._request("POST", "/v1/search-queries/top", params)

    async def get_product_queries(
        self,
        skus: list,
        date_from: str,
        date_to: str = None,
        limit: int = 1000,
    ) -> dict:
        """
        获取商品搜索查询数据 — 买家搜了什么词找到你的商品

        返回每个搜索词的:
          - 搜索次数, 浏览量, 平均排名
          - 转化率, GMV

        注意: 完整数据需要 Premium/Premium Plus 订阅
        """
        body = {
            "date_from": date_from,
            "skus": skus[:1000],
            "page_size": limit,
        }
        if date_to:
            body["date_to"] = date_to
        return await self._request("POST", "/v1/analytics/product-queries", body)

    async def test_connection(self) -> dict:
        """测试 API 连接是否正常"""
        try:
            resp = await self._request("POST", "/v2/product/list", {"limit": 1})
            if resp.get("success"):
                item_count = len(resp.get("data", {}).get("result", {}).get("items", []))
                return {
                    "success": True,
                    "message": f"Ozon API 连接正常，共查询到商品",
                    "product_count": item_count,
                }
            else:
                error = resp.get("error", "")
                if "401" in str(resp.get("status_code", 0)):
                    return {"success": False, "message": "API Key 或 Client-Id 无效 (401)"}
                elif "403" in str(resp.get("status_code", 0)):
                    return {"success": False, "message": "API 权限不足 (403)，请检查账户权限"}
                return {"success": False, "message": f"API 返回错误: {error[:200]}"}
        except httpx.TimeoutException:
            return {"success": False, "message": "连接 Ozon API 超时"}
        except Exception as e:
            return {"success": False, "message": f"连接异常: {type(e).__name__}: {e}"}


async def create_ozon_product(settings: dict, product_info: dict) -> dict:
    """
    根据设置和商品信息创建Ozon商品
    
    product_info 必需字段：
    - offer_id: SKU
    - title_ru: 俄语标题
    - description_ru: 俄语描述
    - price_rub: 卢布价格
    - images: 图片列表
    - category_id: Ozon类目ID
    
    可选：
    - weight_kg: 重量(kg)
    - package_size: 包装尺寸
    """
    client_id = settings.get("ozon_client_id", "")
    api_key = settings.get("ozon_api_key", "")

    if not client_id or not api_key:
        return {"success": False, "error": "请先配置Ozon API Key和Client ID"}

    api = OzonAPI(client_id, api_key)

    # 准备商品数据
    weight = (float(product_info.get("weight_kg", 0.3)) * 1000) if product_info.get("weight_kg") else 300

    data = {
        "offer_id": product_info.get("offer_id", ""),
        "name": product_info.get("title_ru", ""),
        "description": product_info.get("description_ru", "")[:1000],
        "price": product_info.get("price_rub", 0),
        "old_price": round(product_info.get("price_rub", 0) * 1.2),
        "vat": "0",
        "category_id": product_info.get("category_id", 0),
        "images": product_info.get("images", []),
        "weight": int(weight),
        "barcode": product_info.get("barcode", ""),
    }

    # 尺寸
    if product_info.get("package_size"):
        parts = product_info["package_size"].replace("x", "X").split("X")
        if len(parts) >= 3:
            try:
                data["height"] = int(float(parts[0]) * 10)
                data["depth"] = int(float(parts[1]) * 10)
                data["width"] = int(float(parts[2]) * 10)
            except ValueError:
                pass

    # 调用API
    result = await api.import_product(data)
    return result


async def search_ozon_category(keyword: str, client_id: str, api_key: str) -> list:
    """根据关键词搜索Ozon类目"""
    api = OzonAPI(client_id, api_key)
    tree = await api.get_category_tree()

    if not tree.get("success"):
        return []

    results = []
    keyword_lower = keyword.lower()

    def search_tree(nodes, depth=0):
        for node in nodes:
            title = node.get("title", "").lower()
            cat_id = node.get("category_id", 0)
            if keyword_lower in title and cat_id > 0:
                results.append({
                    "id": cat_id,
                    "title": node.get("title", ""),
                    "depth": depth,
                })
            if "children" in node:
                search_tree(node["children"], depth + 1)

    search_tree(tree.get("data", {}).get("result", []))
    return results
