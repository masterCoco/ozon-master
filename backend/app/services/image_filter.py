"""商品图片有效性校验 — 采集入库 与 上架提交 共用

解决两类线上问题：
1. 1688 采集会把页面上的图标/追踪像素（如 15x8 的 .svg）当成商品图抓进来，
   排在 index 0 就成了 Ozon 主图 —— Ozon 不接受 SVG，主图直接废掉。
2. 上架截断到 10 张时若按数组顺序盲截，追加在末尾的 AI 生成图会被全部丢弃。
"""
import re

# Ozon 商品图不接受的格式
INVALID_IMAGE_EXT = (".svg", ".svgz", ".bmp", ".tif", ".tiff", ".ico", ".apng")

# 小于该边长判定为图标/追踪像素，非商品图
MIN_IMAGE_SIDE = 200

# 阿里图床文件名里的尺寸标记：..._!!xxx-55-tps-15-8.svg / ..._120x120.jpg
_TPS_SIZE = re.compile(r"tps-(\d+)-(\d+)")
_WXH_SIZE = re.compile(r"[_-](\d{2,4})x(\d{2,4})\.(?:jpg|jpeg|png|webp)", re.I)

# 常见的非商品图路径特征
_JUNK_HINTS = ("/tps/", "placeholder", "loading.gif", "blank.gif", "1x1.")


def is_valid_product_image(url) -> bool:
    """判断一个 URL 是否是可用于上架的商品主体图"""
    if not url or not isinstance(url, str):
        return False
    url = url.strip()
    if not url.startswith("http"):
        return False

    path = url.split("?")[0].split("#")[0].lower()

    if path.endswith(INVALID_IMAGE_EXT):
        return False

    for hint in _JUNK_HINTS:
        if hint in path:
            return False

    # 文件名里带尺寸的，用尺寸剔除小图标
    for pattern in (_TPS_SIZE, _WXH_SIZE):
        m = pattern.search(path)
        if m:
            w, h = int(m.group(1)), int(m.group(2))
            if w < MIN_IMAGE_SIDE or h < MIN_IMAGE_SIDE:
                return False
            break

    return True


def filter_product_images(images) -> list:
    """过滤 + 去重，输入可为字符串数组或对象数组，返回同类型的干净列表"""
    if not isinstance(images, list):
        return []
    seen = set()
    out = []
    for img in images:
        url = img if isinstance(img, str) else (img.get("url") if isinstance(img, dict) else None)
        if not is_valid_product_image(url):
            continue
        if url in seen:
            continue
        seen.add(url)
        out.append(img)
    return out
