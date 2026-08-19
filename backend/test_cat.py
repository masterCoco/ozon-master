"""测试类目匹配重写 — 两个商品"""
import sqlite3, sys
sys.path.insert(0, ".")

from app.database import SessionLocal
from app.models import Product
from app.services.ai_completer import _step_match_category
import asyncio

db = SessionLocal()

# 商品 1：猪二层皮手套（电焊手套）
p1 = db.query(Product).filter(Product.id == 1).first()
if p1:
    p1.ozon_type_id = None
    p1.ozon_category_id = None
    db.commit()
    print(f"商品1: {p1.title_cn[:40]}...")
    result = asyncio.run(_step_match_category(p1, db))
    print(f"  结果: {result}")
    print(f"  ozon_type_id: {p1.ozon_type_id}")
    print(f"  ozon_category_id: {p1.ozon_category_id}")

# 商品 2：牛皮电焊手套
p2 = db.query(Product).filter(Product.id == 2).first()
if p2:
    p2.ozon_type_id = None
    p2.ozon_category_id = None
    db.commit()
    print(f"\n商品2: {p2.title_cn[:40]}...")
    result = asyncio.run(_step_match_category(p2, db))
    print(f"  结果: {result}")
    print(f"  ozon_type_id: {p2.ozon_type_id}")
    print(f"  ozon_category_id: {p2.ozon_category_id}")

# 测试指甲钳（模拟）
print("\n模拟: 指甲钳套装")
p3 = Product(title_cn="指甲刀套装不锈钢剪甲脚趾修套装 6件套美容套 指甲钳套装", category="指甲钳")
result = asyncio.run(_step_match_category(p3, db))
print(f"  结果: {result}")

db.close()
