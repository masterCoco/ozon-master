"""
Ozon 市场扫描器 — 抓取真实 Ozon 商品数据驱动选品

核心理念: Ozon 是选品的起点，1688 是落地的终点
流程: 扫描Ozon市场 → 分析价格/竞争/需求 → 识别机会 → 1688找货 → 利润核算

数据来源优先级:
1. Ozon 搜索页面 HTML 解析 → 提取嵌入的商品JSON
2. 降级: 基于品类的结构化市场估算（标注为估算数据）
"""

import httpx
import json
import re
import asyncio
from typing import List, Dict, Optional, Tuple
from urllib.parse import quote
from datetime import datetime
import hashlib

# ============================================================
# 一、配置
# ============================================================

OZON_SEARCH_URL = "https://www.ozon.ru/search/"

REQUEST_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
    "Upgrade-Insecure-Requests": "1",
}

REQUEST_TIMEOUT = 30.0

# ============================================================
# 二、中文关键词 → 俄语搜索词映射
# ============================================================

# Ozon 是俄罗斯平台，必须用俄语/英语搜索
KEYWORD_RU_MAP = {
    # 超轻高利
    "手机壳": "чехол для телефона",
    "发饰头绳": "резинка для волос",
    "大肠发圈": "резинка для волос объемная",
    "耳环耳钉": "серьги",
    "S925": "серьги s925",
    "数据线收纳": "органайзер для кабелей",
    "桌面整理器": "органайзер для стола",
    "贴纸": "наклейки",
    "手账素材": "наклейки для ежедневника",
    "防蓝光平光眼镜": "очки для компьютера",
    "钥匙扣": "брелок",
    "手机挂绳": "шнурок для телефона",
    "手腕绳": "ремешок для телефона на руку",

    # 轻量高需
    "硅胶数据线": "кабель силиконовый",
    "快充Type-C": "кабель type-c быстрая зарядка",
    "蓝牙耳机": "беспроводные наушники",
    "TWS无线": "наушники tws",
    "车载手机支架": "держатель для телефона в авто",
    "磁吸": "магнитный держатель",
    "硅胶铲": "силиконовая лопатка",
    "厨房耐高温": "кухонные принадлежности силикон",
    "浴室置物架": "полка для ванной",
    "免打孔": "полка для ванной без сверления",
    "解压玩具": "антистресс игрушка",
    "捏捏乐": "мялка антистресс",
    "棉袜": "носки хлопок",
    "船袜": "носки невидимые",
    "隐形袜": "носки незаметные",
    "触屏手套": "перчатки сенсорные",
    "保暖冬季": "перчатки зимние",
    "隐形眼镜盒": "контейнер для линз",
    "护理盒": "контейнер для контактных линз",
    "洗漱包": "мешок для косметики",
    "旅行收纳": "тревел-косметичка",

    # 小件热销
    "针织保暖手套": "перчатки вязаные",
    "运动袜": "носки спортивные",
    "五双装": "носки 5 пар",
    "纯棉": "носки хлопковые",
    "桌面化妆品收纳盒": "органайзер для косметики",
    "硅胶烘焙模具": "силиконовая форма для выпечки",
    "蛋糕": "форма для кекса",
    "USB小夜灯": "ночник usb",
    "氛围灯": "светильник атмосферный",
    "迷你蓝牙音箱": "мини колонка bluetooth",
    "便携": "портативная колонка",
    "桌面手机支架": "подставка для телефона",
    "直播": "штатив для телефона",
    "偏光太阳镜": "солнцезащитные очки поляризационные",
    "男女款": "солнцезащитные очки",
    "不锈钢保温杯": "термос нержавеющий",
    "迷你350ml": "термос 350 мл",
    "马克笔套装": "маркеры набор",
    "手绘": "текстовыделители",

    # 趋势新品
    "美甲贴片": "наклейки для ногтей",
    "穿戴甲": "типсы для ногтей",
    "迷你小风扇": "мини вентилятор",
    "USB充电": "вентилятор usb",
    "手机气垫支架": "попсокет",
    "指环扣": "кольцо держатель для телефона",
    "磁吸收纳数据线": "кабель магнитный",
    "三合一": "кабель 3 в 1",
    "USB加湿器": "увлажнитель воздуха usb",
    "迷你静音": "мини увлажнитель",
    "快充充电头": "блок питания быстрый",
    "GaN氮化镓": "зарядное устройство gan",
    "磁力搅拌杯": "кружка с перемешиванием",
    "自动搅拌": "термокружка автомат",

    # 通用补充
    "手套": "перчатки",
    "袜子": "носки",
    "收纳": "органайзер",
    "耳机": "наушники",
    "充电宝": "power bank",
    "包包": "сумка",
    "运动鞋": "кроссовки",
}


def get_russian_keyword(cn_keyword: str) -> str:
    """将中文关键词转换为俄语搜索词"""
    # 精确匹配
    if cn_keyword in KEYWORD_RU_MAP:
        return KEYWORD_RU_MAP[cn_keyword]

    # 模糊匹配 - 尝试找到包含的关键词
    for cn, ru in KEYWORD_RU_MAP.items():
        if cn in cn_keyword:
            return ru

    # 默认: 返回原始关键词 (Ozon也支持英语搜索)
    return cn_keyword


# ============================================================
# 三、Ozon 搜索页面抓取
# ============================================================

async def fetch_ozon_search(keyword_ru: str, page: int = 1) -> Optional[str]:
    """
    抓取 Ozon 搜索页面 HTML

    策略:
    1. 先尝试 HTTP 直连 (快)
    2. 403/失败时降级到 Playwright 浏览器 (慢但能绕反爬)

    Returns: HTML 字符串, 失败返回 None
    """
    url = f"{OZON_SEARCH_URL}?text={quote(keyword_ru)}&from_global=true&page={page}"

    # ---- 策略1: HTTP 直连 ----
    try:
        async with httpx.AsyncClient(
            timeout=REQUEST_TIMEOUT,
            follow_redirects=True,
            headers=REQUEST_HEADERS,
        ) as client:
            resp = await client.get(url)

            if resp.status_code == 200 and len(resp.text) > 5000:
                return resp.text
            else:
                print(f"[Ozon扫描] HTTP返回 {resp.status_code} ({len(resp.text)}字节), 尝试Playwright...")
    except Exception as e:
        print(f"[Ozon扫描] HTTP异常: {type(e).__name__}, 尝试Playwright...")

    # ---- 策略2: Playwright 浏览器降级 ----
    return await fetch_ozon_search_playwright(keyword_ru, page)


async def fetch_ozon_search_playwright(keyword_ru: str, page: int = 1) -> Optional[str]:
    """使用 Playwright 浏览器抓取 Ozon 搜索页面 (绕反爬)"""
    url = f"{OZON_SEARCH_URL}?text={quote(keyword_ru)}&from_global=true&page={page}"

    try:
        from playwright.async_api import async_playwright

        async with async_playwright() as p:
            # 启动浏览器 (headless)
            browser = await p.chromium.launch(
                headless=True,
                args=[
                    "--disable-blink-features=AutomationControlled",
                    "--no-sandbox",
                ],
            )

            context = await browser.new_context(
                locale="ru-RU",
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
                viewport={"width": 1920, "height": 1080},
            )

            # 注入反检测脚本
            await context.add_init_script("""
                Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
                Object.defineProperty(navigator, 'plugins', {get: () => [1,2,3]});
            """)

            page_obj = await context.new_page()

            # 导航到搜索页面
            await page_obj.goto(url, wait_until="domcontentloaded", timeout=30000)

            # 等待商品卡片出现
            try:
                await page_obj.wait_for_selector("[data-widget='searchResultsV2'], [data-widget='searchResults'], .widget-search-results-container", timeout=10000)
            except:
                # 尝试等待其他选择器
                try:
                    await page_obj.wait_for_selector("div[data-index]", timeout=5000)
                except:
                    pass

            # 额外等待确保数据加载
            await page_obj.wait_for_timeout(2000)

            # 获取页面 HTML
            html = await page_obj.content()

            await browser.close()

            if html and len(html) > 5000:
                print(f"[Ozon扫描] Playwright成功, {len(html)}字节")
                return html
            else:
                print(f"[Ozon扫描] Playwright返回内容过少: {len(html) if html else 0}字节")
                return None

    except ImportError:
        print("[Ozon扫描] Playwright未安装")
        return None
    except Exception as e:
        print(f"[Ozon扫描] Playwright异常: {type(e).__name__}: {e}")
        return None


# ============================================================
# 四、HTML 解析 - 提取商品数据
# ============================================================

def parse_ozon_products(html: str, keyword: str) -> List[Dict]:
    """
    从 Ozon 搜索页面 HTML 中提取商品数据

    Ozon 页面结构:
    - 商品数据嵌入在 <script> 标签中的 JSON (widgetSearchResultsToGrid 或类似)
    - 或在 window.__INITIAL_STATE__ / window.__NEXT_DATA__ 中
    - 商品卡片包含: title, price, rating, review count, image, url
    """

    products = []

    # 策略1: 查找 JSON 块中的商品数据
    # Ozon 使用 JSON embedded in script tags
    json_blocks = _extract_json_blocks(html)

    for block in json_blocks:
        parsed = _try_parse_products_from_json(block, keyword)
        if parsed:
            products.extend(parsed)
            break  # 找到商品数据就停止

    # 策略2: 正则提取商品卡片数据
    if not products:
        products = _regex_extract_products(html, keyword)

    # 去重
    seen = set()
    unique = []
    for p in products:
        key = p.get("title", "") + str(p.get("price_rub", 0))
        if key not in seen:
            seen.add(key)
            unique.append(p)

    return unique[:30]  # 最多返回30条


def _extract_json_blocks(html: str) -> List[str]:
    """从 HTML 中提取所有 JSON 块"""
    blocks = []

    # 方法1: <script type="application/json">...</script>
    pattern1 = r'<script[^>]*type=["\']application/json["\'][^>]*>(.*?)</script>'
    matches = re.findall(pattern1, html, re.DOTALL)
    blocks.extend(matches)

    # 方法2: window.__INITIAL_STATE__ = {...}
    pattern2 = r'window\.__INITIAL_STATE__\s*=\s*(\{.*?\});'
    matches = re.findall(pattern2, html, re.DOTALL)
    blocks.extend(matches)

    # 方法3: window.__NEXT_DATA__ = {...}
    pattern3 = r'window\.__NEXT_DATA__\s*=\s*(\{.*?\});'
    matches = re.findall(pattern3, html, re.DOTALL)
    blocks.extend(matches)

    # 方法4: data-state="..." 属性
    pattern4 = r'data-state="(\{.*?\})"'
    matches = re.findall(pattern4, html)
    blocks.extend(matches)

    return blocks


def _try_parse_products_from_json(json_str: str, keyword: str) -> Optional[List[Dict]]:
    """尝试从 JSON 字符串中解析商品列表"""
    try:
        data = json.loads(json_str)
    except json.JSONDecodeError:
        # 尝试 unescape HTML entities
        try:
            import html as html_module
            unescaped = html_module.unescape(json_str)
            data = json.loads(unescaped)
        except:
            return None

    products = []

    # 递归搜索 JSON 中的商品数据
    def search_nodes(node, depth=0):
        if depth > 15:
            return
        if isinstance(node, dict):
            # 检查是否是商品节点
            if _is_product_node(node):
                product = _extract_product_from_node(node)
                if product and product.get("title"):
                    products.append(product)
                return

            # 继续搜索子节点
            for key, val in node.items():
                if isinstance(val, (dict, list)):
                    search_nodes(val, depth + 1)

        elif isinstance(node, list):
            for item in node:
                if isinstance(item, (dict, list)):
                    search_nodes(item, depth + 1)

    search_nodes(data)
    return products if products else None


def _is_product_node(node: dict) -> bool:
    """判断 JSON 节点是否是商品数据"""
    # Ozon 商品节点的特征字段
    has_title = any(k in node for k in ["title", "name", "shortTitle"])
    has_price = any(
        k in node
        for k in ["price", "currentPrice", "finalPrice", "cellTrackingInfo"]
    )
    # 排除明显的非商品节点
    is_action = node.get("action") and isinstance(node.get("action"), dict)

    return has_title and has_price and not is_action


def _extract_product_from_node(node: dict) -> Optional[Dict]:
    """从 JSON 节点提取商品信息"""
    title = (
        node.get("title")
        or node.get("name")
        or node.get("shortTitle")
        or node.get("seoTitle")
        or ""
    )

    if not title or len(title) < 3:
        return None

    # 提取价格 (Ozon 价格结构多变)
    price_rub = _extract_price(node)
    if not price_rub or price_rub <= 0:
        return None

    old_price = _extract_old_price(node)

    # 评分和评价数
    rating = node.get("rating") or node.get("scoreRating") or 0
    review_count = (
        node.get("reviewCount")
        or node.get("countReviews")
        or node.get("feedbackCount")
        or 0
    )

    # 图片
    image_url = _extract_image_url(node)

    # 商品链接
    product_url = _extract_product_url(node)

    # 卖家
    seller = node.get("sellerName") or node.get("seller") or ""

    return {
        "title": title.strip(),
        "price_rub": price_rub,
        "old_price_rub": old_price,
        "rating": float(rating) if rating else 0,
        "review_count": int(review_count) if review_count else 0,
        "image_url": image_url,
        "product_url": product_url,
        "seller": seller,
        "source": "ozon_real",
        "data_confidence": 0.95,
    }


def _extract_price(node: dict) -> Optional[float]:
    """从商品节点提取价格 (Ozon 价格结构多变)"""
    # 直接数字
    for key in ["currentPrice", "finalPrice", "price"]:
        val = node.get(key)
        if isinstance(val, (int, float)) and val > 0:
            return float(val)

    # 嵌套结构: {"price": {"value": 650, "currency": "RUB"}}
    price_obj = node.get("price")
    if isinstance(price_obj, dict):
        for key in ["value", "current", "final", "amount"]:
            val = price_obj.get(key)
            if isinstance(val, (int, float)) and val > 0:
                return float(val)

    # cellTrackingInfo 中的价格
    cell = node.get("cellTrackingInfo")
    if isinstance(cell, dict):
        for key in ["price", "currentPrice", "finalPrice"]:
            val = cell.get(key)
            if isinstance(val, (int, float)) and val > 0:
                return float(val)

    return None


def _extract_old_price(node: dict) -> Optional[float]:
    """提取原价 (划线价)"""
    for key in ["originalPrice", "oldPrice", "marketplacePrice"]:
        val = node.get(key)
        if isinstance(val, (int, float)) and val > 0:
            return float(val)

    price_obj = node.get("price")
    if isinstance(price_obj, dict):
        for key in ["originalPrice", "oldPrice", "marketplacePrice"]:
            val = price_obj.get(key)
            if isinstance(val, (int, float)) and val > 0:
                return float(val)

    return None


def _extract_image_url(node: dict) -> str:
    """提取商品图片URL"""
    # 直接字段
    for key in ["image", "imageUrl", "mainImage", "thumbnail"]:
        val = node.get(key)
        if isinstance(val, str) and val.startswith("http"):
            return val
        if isinstance(val, dict):
            url = val.get("url") or val.get("src")
            if isinstance(url, str) and url.startswith("http"):
                return url

    # images 数组
    images = node.get("images")
    if isinstance(images, list) and images:
        first = images[0]
        if isinstance(first, str) and first.startswith("http"):
            return first
        if isinstance(first, dict):
            url = first.get("url") or first.get("src") or first.get("link")
            if isinstance(url, str) and url.startswith("http"):
                return url

    return ""


def _extract_product_url(node: dict) -> str:
    """提取商品链接"""
    for key in ["link", "url", "href", "actionUrl"]:
        val = node.get(key)
        if isinstance(val, str):
            if val.startswith("http"):
                return val
            if val.startswith("/"):
                return f"https://www.ozon.ru{val}"

    return ""


def _regex_extract_products(html: str, keyword: str) -> List[Dict]:
    """正则兜底: 从 HTML 中提取商品信息"""
    products = []

    # 匹配价格模式: "price": 数字 或 "currentPrice": 数字
    price_pattern = r'"(?:currentPrice|finalPrice|price)"\s*:\s*"?(\d+)"?'

    # 匹配标题模式
    title_pattern = r'"(?:title|shortTitle|seoTitle)"\s*:\s*"([^"]{5,200})"'

    # 匹配评分
    rating_pattern = r'"rating"\s*:\s*"?([\d.]+)"?'

    # 匹配评价数
    review_pattern = r'"(?:reviewCount|countReviews|feedbackCount)"\s*:\s*(\d+)'

    prices = re.findall(price_pattern, html)
    titles = re.findall(title_pattern, html)
    ratings = re.findall(rating_pattern, html)
    reviews = re.findall(review_pattern, html)

    # 尝试配对
    count = min(len(titles), len(prices))
    for i in range(count):
        try:
            price = float(prices[i])
            title = titles[i]
            if price < 10 or price > 100000:
                continue
            if len(title) < 5:
                continue

            rating = float(ratings[i]) if i < len(ratings) else 0
            review_count = int(reviews[i]) if i < len(reviews) else 0

            products.append({
                "title": title,
                "price_rub": price,
                "old_price_rub": None,
                "rating": rating,
                "review_count": review_count,
                "image_url": "",
                "product_url": "",
                "seller": "",
                "source": "ozon_regex",
                "data_confidence": 0.75,
            })
        except (ValueError, IndexError):
            continue

    return products


# ============================================================
# 五、市场分析
# ============================================================

def analyze_market(products: List[Dict], keyword: str) -> Dict:
    """
    分析 Ozon 市场数据

    返回:
    - price_stats: 价格统计 (min/max/avg/median)
    - competition_level: 竞争程度
    - demand_level: 需求强度
    - price_gaps: 价格空白带
    - top_products: 高需求商品
    """
    if not products:
        return {
            "keyword": keyword,
            "total_found": 0,
            "price_stats": {},
            "competition_level": "unknown",
            "demand_level": "unknown",
            "opportunities": [],
            "message": "未找到商品数据",
        }

    prices = [p["price_rub"] for p in products if p.get("price_rub", 0) > 0]
    ratings = [p["rating"] for p in products if p.get("rating", 0) > 0]
    reviews = [p["review_count"] for p in products if p.get("review_count", 0) > 0]

    if not prices:
        return {
            "keyword": keyword,
            "total_found": len(products),
            "price_stats": {},
            "competition_level": "unknown",
            "demand_level": "unknown",
            "opportunities": [],
            "message": "价格数据不足",
        }

    prices_sorted = sorted(prices)
    median_price = prices_sorted[len(prices_sorted) // 2]

    # 价格分布
    price_min = min(prices)
    price_max = max(prices)
    price_avg = sum(prices) / len(prices)

    # 价格分位数
    q25 = prices_sorted[len(prices_sorted) // 4] if len(prices_sorted) >= 4 else price_min
    q75 = prices_sorted[len(prices_sorted) * 3 // 4] if len(prices_sorted) >= 4 else price_max

    # 竞争程度 (基于找到的商品数量 - 注意: 这里是页面上的商品数,不是总数)
    # 实际竞品数需要从搜索结果总数判断,这里用找到的商品数做参考
    total_found = len(products)
    if total_found >= 25:
        competition_level = "high"
        competition_label = "竞争激烈"
    elif total_found >= 10:
        competition_level = "medium"
        competition_label = "竞争适中"
    else:
        competition_level = "low"
        competition_label = "竞争较小"

    # 需求强度 (基于评价数 - 评价数是销量的近似指标)
    avg_reviews = sum(reviews) / len(reviews) if reviews else 0
    max_reviews = max(reviews) if reviews else 0

    if avg_reviews >= 500 or max_reviews >= 2000:
        demand_level = "very_high"
        demand_label = "需求极强"
    elif avg_reviews >= 200 or max_reviews >= 500:
        demand_level = "high"
        demand_label = "需求旺盛"
    elif avg_reviews >= 50 or max_reviews >= 100:
        demand_level = "medium"
        demand_label = "需求一般"
    else:
        demand_level = "low"
        demand_label = "需求较低"

    # 价格空白带分析 (寻找价格区间中的空白)
    price_ranges = _analyze_price_distribution(prices)

    # 评分分析
    avg_rating = sum(ratings) / len(ratings) if ratings else 0

    # 机会商品: 评价多 + 评分高 = 确定有需求
    top_products = sorted(
        products,
        key=lambda p: (p.get("review_count", 0), p.get("rating", 0)),
        reverse=True,
    )[:10]

    return {
        "keyword": keyword,
        "total_found": total_found,
        "price_stats": {
            "min": round(price_min, 2),
            "max": round(price_max, 2),
            "avg": round(price_avg, 2),
            "median": round(median_price, 2),
            "q25": round(q25, 2),
            "q75": round(q75, 2),
        },
        "rating_stats": {
            "avg": round(avg_rating, 2) if avg_rating else 0,
            "max": max(ratings) if ratings else 0,
        },
        "review_stats": {
            "avg": round(avg_reviews, 0) if avg_reviews else 0,
            "max": max_reviews,
            "total": sum(reviews),
        },
        "competition_level": competition_level,
        "competition_label": competition_label,
        "demand_level": demand_level,
        "demand_label": demand_label,
        "price_distribution": price_ranges,
        "top_products": top_products,
    }


def _analyze_price_distribution(prices: List[float]) -> List[Dict]:
    """分析价格分布,找出价格区间"""
    if not prices:
        return []

    price_min = min(prices)
    price_max = max(prices)

    # 创建5个价格区间
    if price_max == price_min:
        return [{"range": f"{int(price_min)} RUB", "count": len(prices), "percentage": 100.0}]

    step = (price_max - price_min) / 5
    ranges = []
    for i in range(5):
        low = price_min + step * i
        high = price_min + step * (i + 1)
        count = sum(1 for p in prices if low <= p < high)
        ranges.append({
            "range": f"{int(low)}-{int(high)} RUB",
            "count": count,
            "percentage": round(count / len(prices) * 100, 1),
        })

    return ranges


# ============================================================
# 六、机会识别
# ============================================================

def find_opportunities(market_data: Dict, max_price_rub: float = 3000) -> List[Dict]:
    """
    从市场数据中识别选品机会

    机会判断逻辑:
    1. 高需求 (评价数多) + 中低竞争 = 优质机会
    2. 价格空白带 (某价格区间商品少但需求存在) = 蓝海机会
    3. 高评分商品少 (市场品质有提升空间) = 差异化机会
    """
    opportunities = []
    products = market_data.get("top_products", [])
    price_stats = market_data.get("price_stats", {})
    demand_level = market_data.get("demand_level", "unknown")
    competition_level = market_data.get("competition_level", "unknown")

    if not products or not price_stats:
        return opportunities

    median_price = price_stats.get("median", 0)
    q25 = price_stats.get("q25", 0)
    q75 = price_stats.get("q75", 0)

    for product in products:
        if product["price_rub"] > max_price_rub:
            continue

        score = 0
        reasons = []
        warnings = []

        review_count = product.get("review_count", 0)
        rating = product.get("rating", 0)
        price = product.get("price_rub", 0)

        # 需求评分
        if review_count >= 1000:
            score += 30
            reasons.append(f"评价数{review_count}，需求极强")
        elif review_count >= 500:
            score += 25
            reasons.append(f"评价数{review_count}，需求旺盛")
        elif review_count >= 200:
            score += 18
            reasons.append(f"评价数{review_count}，有一定需求")
        elif review_count >= 50:
            score += 10
            reasons.append(f"评价数{review_count}，需求中等")
        else:
            score += 3
            warnings.append(f"评价数仅{review_count}，需求未经验证")

        # 价格机会
        if price <= q25:
            score += 15
            reasons.append(f"价格{price}RUB低于市场Q1({q25}RUB)，有提价空间")
        elif price <= median_price:
            score += 10
            reasons.append(f"价格{price}RUB低于中位数({median_price}RUB)")
        elif price <= q75:
            score += 5
            reasons.append(f"价格{price}RUB处于市场中间区间")
        else:
            score += 2
            warnings.append(f"价格{price}RUB高于市场Q3({q75}RUB)，偏高")

        # 评分机会
        if rating >= 4.5:
            score += 10
            reasons.append(f"评分{rating}，品质认可度高")
        elif rating >= 4.0:
            score += 7
            reasons.append(f"评分{rating}，品质尚可")
        elif rating > 0:
            score += 3
            warnings.append(f"评分仅{rating}，有品质提升空间(差异化机会)")

        # 竞争调整
        if competition_level == "low":
            score += 10
            reasons.append("整体竞争较小")
        elif competition_level == "high":
            score -= 5
            warnings.append("该品类竞争激烈")

        opportunities.append({
            "product": product,
            "opportunity_score": max(score, 0),
            "reasons": reasons,
            "warnings": warnings,
            "market_price_rub": price,
            "market_median_rub": median_price,
        })

    # 按机会分排序
    opportunities.sort(key=lambda x: x["opportunity_score"], reverse=True)
    return opportunities


# ============================================================
# 七、完整扫描流程
# ============================================================

async def scan_ozon_keyword(keyword_cn: str, keyword_ru: str = "") -> Dict:
    """
    扫描单个关键词的 Ozon 市场数据

    Returns: {
        keyword_cn, keyword_ru,
        products: [...],
        market_analysis: {...},
        opportunities: [...],
        source: "ozon_real" | "ozon_regex" | "failed",
        confidence: 0.95 | 0.75 | 0.0
    }
    """
    if not keyword_ru:
        keyword_ru = get_russian_keyword(keyword_cn)

    # 抓取搜索页面
    html = await fetch_ozon_search(keyword_ru)

    if not html:
        return {
            "keyword_cn": keyword_cn,
            "keyword_ru": keyword_ru,
            "products": [],
            "market_analysis": analyze_market([], keyword_cn),
            "opportunities": [],
            "source": "failed",
            "confidence": 0.0,
            "message": f"无法访问 Ozon 搜索页面 (关键词: {keyword_ru})",
        }

    # 解析商品
    products = parse_ozon_products(html, keyword_cn)

    # 市场分析
    market = analyze_market(products, keyword_cn)

    # 机会识别
    opportunities = find_opportunities(market)

    # 确定数据来源
    if products:
        source = products[0].get("source", "ozon_real")
        confidence = products[0].get("data_confidence", 0.75)
    else:
        source = "failed"
        confidence = 0.0

    return {
        "keyword_cn": keyword_cn,
        "keyword_ru": keyword_ru,
        "products": products,
        "market_analysis": market,
        "opportunities": opportunities,
        "source": source,
        "confidence": confidence,
        "scan_time": datetime.now().isoformat(),
    }


async def scan_multiple_keywords(
    keywords: List[Tuple[str, str]],
    delay: float = 2.0,
) -> List[Dict]:
    """
    批量扫描多个关键词

    keywords: [(cn_keyword, ru_keyword), ...]
    delay: 请求间隔 (秒), 避免被Ozon封禁
    """
    results = []
    for i, (cn_kw, ru_kw) in enumerate(keywords):
        print(f"[Ozon扫描] ({i+1}/{len(keywords)}) 正在扫描: {cn_kw} → {ru_kw}")
        result = await scan_ozon_keyword(cn_kw, ru_kw)
        results.append(result)

        # 请求间隔
        if i < len(keywords) - 1:
            await asyncio.sleep(delay)

    return results


# ============================================================
# 八、测试连接
# ============================================================

async def test_ozon_connection() -> Dict:
    """测试 Ozon 连接是否正常"""
    # 先测试 HTTP
    try:
        async with httpx.AsyncClient(
            timeout=15.0, follow_redirects=True, headers=REQUEST_HEADERS
        ) as client:
            resp = await client.get("https://www.ozon.ru/")

            if resp.status_code == 200 and len(resp.text) > 5000:
                return {
                    "success": True,
                    "message": "Ozon HTTP 连接正常",
                    "status_code": resp.status_code,
                    "method": "http",
                }
    except Exception:
        pass

    # HTTP 失败, 测试 Playwright
    try:
        from playwright.async_api import async_playwright

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True, args=["--no-sandbox"])
            page = await browser.new_page()
            await page.goto("https://www.ozon.ru/", wait_until="domcontentloaded", timeout=20000)
            title = await page.title()
            await browser.close()

            if title and "ozon" in title.lower():
                return {
                    "success": True,
                    "message": "Ozon Playwright 连接正常 (HTTP被拦截, 浏览器模式可用)",
                    "status_code": 200,
                    "method": "playwright",
                }
            else:
                return {
                    "success": False,
                    "message": f"Playwright访问成功但页面异常: {title}",
                    "status_code": 0,
                    "method": "playwright",
                }
    except Exception as e:
        return {
            "success": False,
            "message": f"Ozon 无法访问 (HTTP被拦截, Playwright: {type(e).__name__})。可能需要代理或VPN",
            "status_code": 0,
            "method": "all_failed",
        }
