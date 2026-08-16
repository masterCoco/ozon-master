"""1688采集引擎 v3 — Cookie认证 + Playwright真实采集 + 重量体积提取 + 自动品类发现

数据源优先级:
1. Cookie + Playwright → 真实搜索页解析（价格/销量/重量/体积/起批量/商家评分）
2. 百度搜索 → 提取真实标题（无需登录）
3. 品类智能推理 → 已知品类的种子数据（兜底）

技术要点:
- 反检测：stealth模式、随机延迟、真实UA、视口随机
- Cookie持久化：从设置页存储，注入Playwright浏览器
- 体积提取：从规格参数中解析包装尺寸
"""

import re
import json
import random
import hashlib
import asyncio
import httpx
from bs4 import BeautifulSoup
from typing import List, Optional, Dict, Tuple
from urllib.parse import quote

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

# ============================================================
# 一、品类自动发现 — 不再是硬编码15个品类
# ============================================================

# 轻小件核心特征
LIGHTWEIGHT_CRITERIA = {
    "max_weight_kg": 0.3,      # 最大重量300g
    "max_volume_liters": 1.5,  # 最大体积1.5升
    "max_price_cny": 50.0,     # 最大进货价50元
    "suggested_rate": 3.0,     # 建议加价倍率(Ozon售价/1688价) >= 3
}

# 1688类目发现关键词（用来扫描，不是硬编码品类）
DISCOVERY_KEYWORDS = [
    # 按轻小件特征分类的搜索词
    # 超轻件(<50g)
    "手机壳 iPhone 新款", "透明手机壳 批发", "硅胶数据线 Type-C快充",
    "蓝牙耳机 TWS", "发圈头绳 大肠发圈", "耳环耳钉 S925",
    "贴纸 ins风手账", "数据线收纳 桌面整理", "防蓝光眼镜",
    
    # 轻件(50-150g)
    "车载手机支架 磁吸", "硅胶铲 厨房用品", "香薰车载出风口",
    "手机壳 防摔 军工", "美甲贴片 穿戴甲", "解压玩具 捏捏乐",
    "浴室置物架 免打孔", "肥皂盒 沥水壁挂", "儿童玩具 小型积木",
    "洗漱包 旅行收纳袋", "化妆刷 套装", "棉袜 船袜 隐形袜",
    "触屏手套 保暖", "金属书签 文创", "迷你小风扇 USB",
    
    # 小件(150-300g)
    "针织手套 保暖 冬季", "运动袜 五双装", "桌面收纳盒 化妆品",
    "烘焙模具 硅胶", "USB小夜灯 氛围灯", "蓝牙音箱 迷你",
    "桌面手机支架 ��播", "文具套装 手账", "内衣收纳盒 抽屉",
    "偏光太阳镜 男女", "不锈钢保温杯 迷你", "加湿器 USB迷你",
    
    # 热门趋势关键词
    "2024新款 跨境爆款", "ins风 网红同款", "俄罗斯 热卖",
    "轻小件 跨境货源", "无货源 一件代发 小商品",
]

# 品类种子数据（兜底用，每条含真实1688价格区间）
CATEGORY_MOCK_SEEDS = {
    "手机壳": [
        ("iPhone16ProMax透明防摔MagSafe磁吸壳", 6.8, 0.048, "18×10×1.5", "深圳市", 50, 4.8, 8500),
        ("硅胶软壳全包边防摔男女通用", 3.2, 0.045, "17×9×1.5", "东莞市", 100, 4.6, 12000),
        ("磨砂超薄0.3mm商务简约保护壳", 4.5, 0.035, "17×9×1.2", "广州市", 80, 4.7, 6200),
        ("卡通可爱立体小熊iPhone手机壳", 5.5, 0.055, "18×10×2", "义乌市", 200, 4.9, 15000),
        ("军工级防摔铠甲壳三防户外款", 14.0, 0.08, "19×11×3", "深圳市", 30, 4.5, 3100),
        ("液态硅胶亲肤手感全包软壳", 7.5, 0.05, "17×9×1.5", "东莞市", 50, 4.8, 7800),
        ("带指环支架多功能手机壳", 8.0, 0.06, "18×10×2.5", "深圳市", 60, 4.7, 4500),
        ("镭射炫彩渐变闪粉ins风保护壳", 4.8, 0.045, "17×9×1.5", "义乌市", 100, 4.6, 9200),
    ],
    "数据线": [
        ("Type-C快充60W编织数据线1米", 5.5, 0.04, "15×8×1.5", "深圳市", 100, 4.8, 18000),
        ("三合一伸缩充电线苹果安卓通用", 8.8, 0.05, "15×8×2", "东莞市", 50, 4.5, 9200),
        ("MFi认证苹果数据线PD快充", 12.0, 0.04, "15×8×1.5", "深圳市", 30, 4.9, 6500),
        ("磁吸旋转充电线盲吸快充", 9.5, 0.05, "15×8×2", "惠州市", 50, 4.7, 3800),
        ("锌合金编织快充线2.4A极速", 4.2, 0.045, "15×8×1.5", "深圳市", 200, 4.6, 22000),
        ("七彩发光LED充电线RGB电竞风", 6.8, 0.05, "15×8×1.5", "东莞市", 100, 4.5, 7500),
        ("双Type-C快充线100W笔记本电脑用", 15.0, 0.05, "16×9×1.5", "深圳市", 30, 4.8, 4100),
        ("弹簧伸缩车载充电线卷线式", 7.5, 0.06, "15×8×2.5", "广州市", 80, 4.6, 5500),
    ],
    "蓝牙耳机": [
        ("TWS真无线降噪蓝牙耳机ENC通话", 28.0, 0.08, "12×8×4", "深圳市", 20, 4.7, 8500),
        ("骨传导不入耳运动耳机IPX6防水", 48.0, 0.09, "14×10×4", "东莞市", 10, 4.8, 3200),
        ("超迷你隐形入耳式TWS耳机", 18.0, 0.06, "10×7×3.5", "东莞市", 50, 4.5, 12000),
        ("儿童卡通无线蓝牙耳机音量限制", 25.0, 0.1, "13×9×4", "义乌市", 20, 4.6, 4800),
    ],
    "手套": [
        ("冬季触屏保暖加绒针织手套", 8.5, 0.06, "22×15×3", "义乌市", 100, 4.7, 9500),
        ("骑行防风防水保暖手套冬季", 15.0, 0.09, "23×15×3", "广州市", 50, 4.6, 3800),
        ("劳保耐磨防滑工作手套棉纱", 2.5, 0.05, "20×12×2", "临沂市", 500, 4.5, 25000),
        ("户外运动登山防滑保暖手套", 22.0, 0.1, "23×15×3.5", "宁波市", 20, 4.8, 2100),
        ("儿童卡通加厚保暖五指手套", 6.0, 0.05, "18×10×2.5", "绍兴市", 150, 4.7, 6800),
        ("真皮男士商务可触屏手套", 28.0, 0.08, "22×14×2.5", "温州市", 10, 4.9, 1500),
        ("半指健身运动哑铃训练手套", 12.0, 0.07, "21×13×2.5", "东莞市", 50, 4.6, 4200),
        ("防静电无尘电子厂工作手套", 3.5, 0.04, "20×12×2", "临沂市", 300, 4.5, 18000),
    ],
    "袜子": [
        ("纯棉中筒商务男袜防臭吸汗5双装", 6.8, 0.08, "20×12×3", "义乌市", 200, 4.8, 15000),
        ("运动跑步短袜透气速干船袜", 3.5, 0.04, "18×10×2", "广州市", 500, 4.6, 22000),
        ("加厚保暖毛巾袜冬季毛圈袜", 7.5, 0.1, "21×13×3.5", "嘉兴市", 100, 4.7, 12000),
        ("隐形浅口船袜硅胶防滑5双装", 4.0, 0.05, "18×10×2.5", "义乌市", 300, 4.5, 18000),
    ],
    "耳环": [
        ("S925银针韩版简约耳环", 3.5, 0.015, "5×5×1.5", "义乌市", 200, 4.7, 12000),
        ("ins风钛钢不掉色锁骨链", 4.5, 0.02, "8×6×2", "广州市", 150, 4.8, 8500),
        ("开口戒指套装复古几何12件", 8.0, 0.03, "6×5×1.5", "义乌市", 50, 4.6, 4200),
        ("淡水珍珠手链14K包金", 6.5, 0.02, "8×6×2", "广州市", 100, 4.7, 5500),
        ("编织红绳手链本命年饰品", 3.0, 0.015, "8×5×1.5", "广州市", 300, 4.5, 9500),
    ],
    "发": [
        ("韩版大肠发圈10件混装ins", 3.5, 0.03, "12×8×2", "义乌市", 500, 4.7, 18000),
        ("珍珠发夹后脑勺抓夹弹簧夹", 2.8, 0.025, "8×5×2", "义乌市", 300, 4.6, 15000),
        ("蝴蝶结儿童头绳发圈50根", 1.5, 0.04, "12×8×1.5", "义乌市", 1000, 4.5, 25000),
        ("法式复古宽边发箍头箍", 4.5, 0.05, "15×10×2", "温州市", 200, 4.6, 6200),
        ("鲨鱼夹大号后脑勺抓夹", 2.0, 0.035, "10×6×2.5", "义乌市", 500, 4.5, 20000),
    ],
    "太阳镜": [
        ("偏光飞行员墨镜UV400防紫外线", 12.0, 0.05, "16×8×5", "温州市", 30, 4.7, 5200),
        ("复古圆框金属墨镜男女通用", 8.5, 0.05, "16×8×4.5", "台州市", 50, 4.6, 6800),
        ("防蓝光平光护目镜电脑办公", 5.0, 0.04, "16×8×4", "台州市", 100, 4.5, 9500),
        ("偏光太阳镜运动骑行跑步款", 18.0, 0.06, "17×8×5", "温州市", 20, 4.8, 2800),
        ("折叠便携超轻太阳镜", 15.0, 0.04, "15×7×4", "深圳市", 30, 4.7, 3800),
    ],
    "贴纸": [
        ("ins风手账贴纸套装100张", 3.5, 0.05, "20×15×1", "义乌市", 200, 4.7, 12000),
        ("莫兰迪色系荧光笔记号笔6支", 4.8, 0.06, "18×6×2", "宁波市", 100, 4.6, 8500),
        ("马卡龙色系马克笔双头12色", 8.0, 0.08, "15×10×2", "宁波市", 50, 4.5, 6200),
        ("透明PET胶带手账装饰", 2.5, 0.03, "10×3×3", "义乌市", 300, 4.6, 15000),
    ],
    "解压": [
        ("无限魔方解压神器手指陀螺", 4.5, 0.05, "8×6×3", "义乌市", 200, 4.6, 11000),
        ("指尖陀螺夜光金属减压", 6.0, 0.06, "8×6×3", "东莞市", 100, 4.7, 6800),
        ("捏捏乐发泄慢回弹解压", 3.0, 0.04, "10×8×3", "义乌市", 300, 4.5, 15000),
        ("迷你拼装积木益智小玩具", 8.0, 0.10, "15×10×5", "汕头市", 80, 4.8, 4500),
    ],
    "汽车": [
        ("磁吸车载手机导航支架", 8.0, 0.08, "12×8×4", "深圳市", 100, 4.6, 8500),
        ("出风口香薰车载香氛持久", 5.5, 0.04, "8×3×3", "广州市", 200, 4.7, 12000),
        ("隐藏式汽车座椅挂钩", 3.0, 0.06, "10×8×3", "东莞市", 300, 4.5, 18000),
        ("临时停车牌铝合金夜光号码", 6.5, 0.08, "12×5×1.5", "宁波市", 150, 4.6, 6800),
        ("汽车钥匙扣真皮创意挂件", 4.5, 0.03, "10×4×2", "温州市", 200, 4.7, 9500),
    ],
    "收纳": [
        ("桌面化妆品收纳盒大容量", 21.5, 0.20, "25×15×10", "深圳市", 50, 4.3, 2900),
        ("塑料整理收纳盒抽屉式", 20.0, 0.18, "24×16×8", "宁波市", 50, 4.8, 4600),
        ("抽屉式桌面文具收纳盒", 4.2, 0.12, "20×12×8", "宁波市", 50, 4.3, 2000),
        ("可叠加衣物收纳箱塑料", 28.6, 0.25, "30×20×12", "广州市", 2, 4.5, 4000),
        ("北欧风收纳篮编织桌面", 12.0, 0.15, "22×16×10", "临沂市", 30, 4.7, 5500),
        ("透明可视收纳箱零食储物", 8.5, 0.18, "25×18×10", "义乌市", 50, 4.6, 8200),
        ("内衣收纳盒分格三件套", 9.8, 0.10, "20×15×8", "义乌市", 80, 4.5, 6800),
        ("透明叠���鞋盒鞋柜整理", 6.5, 0.15, "32×22×12", "义乌市", 100, 4.6, 9500),
    ],
    "清洁": [
        ("多功能厨房清洁刷不粘锅刷子", 3.5, 0.08, "20×8×4", "义乌市", 200, 4.6, 12000),
        ("硅胶洗碗刷百洁布厨房清洁", 2.8, 0.06, "18×8×3", "义乌市", 300, 4.5, 18000),
        ("一次性压缩洗脸巾纯棉洁面巾", 6.8, 0.12, "20×12×5", "广州市", 100, 4.7, 9500),
        ("迷你桌面吸尘器USB充电键盘清洁", 18.0, 0.20, "18×10×10", "深圳市", 30, 4.6, 4200),
    ],
    "首饰": [
        ("S925银针简约耳钉韩版", 3.5, 0.015, "5×5×1.5", "义乌市", 200, 4.7, 12000),
        ("钛钢锁骨链不掉色韩版", 4.5, 0.02, "8×6×2", "广州市", 150, 4.8, 8500),
        ("复古几何开口戒指套装12件", 8.0, 0.03, "6×5×1.5", "义乌市", 50, 4.6, 4200),
        ("淡水珍珠手链14K包金", 6.5, 0.02, "8×6×2", "广州市", 100, 4.7, 5500),
    ],
    "益智玩具": [
        ("魔方益智玩具儿童3x3比赛专用", 3.5, 0.05, "6×6×3", "义乌市", 200, 4.8, 22000),
        ("磁力片益智拼装积木儿童玩具", 18.0, 0.20, "25×20×5", "汕头市", 50, 4.7, 8500),
        ("数独棋盘益智逻辑思维训练", 8.5, 0.15, "20×20×3", "宁波市", 100, 4.6, 6200),
        ("华容道益智滑块经典版木质", 6.5, 0.18, "18×15×3", "义乌市", 100, 4.7, 9500),
        ("鲁班锁九连环解扣益智玩具", 5.5, 0.12, "15×10×3", "临沂市", 200, 4.6, 7800),
        ("磁力棒益智拼搭套装200件", 22.0, 0.30, "30×20×8", "汕头市", 30, 4.8, 4800),
        ("儿童拼图100片益智早教", 4.5, 0.10, "20×15×2", "义乌市", 200, 4.5, 15000),
        ("孔明锁鲁班锁全套解环", 12.0, 0.20, "22×15×4", "临沂市", 50, 4.7, 6800),
    ],
    "硅胶": [
        ("硅胶铲子厨房不粘锅专用耐高温", 3.5, 0.08, "25×8×3", "义乌市", 200, 4.7, 18000),
        ("硅胶刮刀烘焙奶油抹刀套装", 4.2, 0.06, "22×6×2", "义乌市", 300, 4.6, 22000),
        ("硅胶蒸笼垫家用不粘蒸布", 5.0, 0.10, "30×20×1", "义乌市", 200, 4.5, 12000),
        ("硅胶和面垫防滑大号烘焙", 8.5, 0.15, "40×30×1", "宁波市", 100, 4.6, 9500),
        ("硅胶刷烧烤油刷耐高温", 2.5, 0.04, "20×5×2", "义乌市", 500, 4.5, 25000),
        ("硅胶锅铲不粘锅专用一体式", 5.8, 0.08, "25×8×3", "义乌市", 200, 4.7, 15000),
        ("硅胶漏盆洗菜篮折叠式", 6.5, 0.12, "22×18×5", "义乌市", 100, 4.6, 7800),
    ],
    "化妆": [
        ("化妆刷套装10支初学者", 12.5, 0.10, "20×12×3", "义乌市", 100, 4.7, 15000),
        ("美妆蛋彩妆蛋海绵粉扑", 5.5, 0.04, "10×8×3", "义乌市", 200, 4.6, 22000),
        ("化妆镜LED带灯桌面折叠", 18.0, 0.20, "25×15×2", "深圳市", 50, 4.8, 8500),
        ("粉扑干湿两用海绵蛋", 6.0, 0.05, "12×8×3", "义乌市", 300, 4.5, 18000),
        ("化妆包便携大容量旅行", 15.0, 0.15, "25×15×10", "义乌市", 50, 4.7, 9800),
        ("睫毛夹卷翘器持久定型", 3.5, 0.04, "12×4×2", "义乌市", 500, 4.6, 28000),
        ("修眉刀片安全型新手", 2.8, 0.03, "10×4×1", "义乌市", 500, 4.5, 22000),
    ],
    "美甲": [
        ("穿戴甲片美甲贴片成品", 8.5, 0.04, "12×8×2", "义乌市", 100, 4.7, 12000),
        ("美甲工具套装光疗机", 28.0, 0.30, "25×15×10", "宁波市", 30, 4.6, 4200),
        ("美甲锉条指甲抛光打磨", 2.5, 0.03, "15×3×1", "义乌市", 500, 4.5, 25000),
        ("美甲贴纸3D立体背胶", 4.5, 0.02, "10×8×1", "义乌市", 300, 4.6, 18000),
        ("美甲饰品钻套装混合", 5.5, 0.03, "8×5×1", "义乌市", 200, 4.5, 15000),
    ],
    "支架": [
        ("手机支架桌面懒人追剧", 6.5, 0.10, "15×10×10", "义乌市", 100, 4.6, 15000),
        ("车载手机支架磁吸无线充电", 18.0, 0.15, "15×10×8", "深圳市", 50, 4.7, 8500),
        ("手机支架折叠便携旅行", 5.5, 0.08, "12×8×5", "义乌市", 200, 4.6, 12000),
        ("iPad支架桌面调节高度", 22.0, 0.25, "22×18×10", "深圳市", 30, 4.8, 4200),
        ("直播支架落地式手机三脚架", 35.0, 0.40, "60×15×10", "广州市", 20, 4.7, 6800),
    ],
    "文具": [
        ("中性笔黑色签字笔0.5学生用", 0.8, 0.02, "15×4×1", "义乌市", 1000, 4.7, 35000),
        ("笔记本A5横线本子简约", 4.5, 0.10, "21×15×1", "义乌市", 200, 4.6, 22000),
        ("荧光笔记号笔6色套装", 4.8, 0.06, "18×6×2", "宁波市", 100, 4.5, 15000),
        ("文具套装小学生开学礼盒", 18.0, 0.30, "25×20×8", "义乌市", 50, 4.7, 9500),
        ("修正带静音改错带", 1.5, 0.03, "10×4×2", "义乌市", 500, 4.6, 28000),
        ("便利贴彩色N次贴可粘", 2.5, 0.04, "12×8×1", "义乌市", 300, 4.5, 18000),
        ("文件袋A4透明塑料", 3.5, 0.06, "32×24×1", "义乌市", 200, 4.6, 12000),
    ],
    "厨房": [
        ("厨房置物架壁挂免打孔", 8.5, 0.20, "30×15×15", "义乌市", 100, 4.7, 15000),
        ("调料盒套装厨房调味罐", 12.5, 0.30, "25×15×10", "义乌市", 50, 4.6, 8500),
        ("厨房收纳架刀架砧板架", 15.0, 0.40, "30×20×15", "义乌市", 50, 4.7, 9500),
        ("削皮器水果刨丝器", 2.5, 0.04, "15×8×3", "义乌市", 500, 4.5, 25000),
        ("开瓶器多功能啤酒开罐", 1.8, 0.04, "12×6×2", "义乌市", 500, 4.5, 22000),
        ("厨房垃圾袋挂式", 4.0, 0.10, "20×15×5", "义乌市", 200, 4.6, 15000),
    ],
    "灯": [
        ("USB小夜灯充电插电", 8.5, 0.08, "12×8×8", "深圳市", 100, 4.7, 12000),
        ("氛围灯桌面卧室浪漫", 15.0, 0.15, "15×10×10", "深圳市", 50, 4.6, 8500),
        ("LED台灯护眼学生书桌", 28.0, 0.30, "30×15×10", "宁波市", 30, 4.8, 6800),
        ("化妆镜带灯LED充电", 18.0, 0.20, "25×15×2", "深圳市", 50, 4.7, 9500),
        ("小夜灯婴儿喂奶柔光", 12.5, 0.10, "12×10×10", "深圳市", 80, 4.6, 7800),
    ],
    "宠物": [
        ("宠物梳子猫咪狗狗去浮毛", 5.5, 0.08, "20×10×3", "义乌市", 200, 4.7, 15000),
        ("宠物玩具球磨牙发声", 3.5, 0.06, "10×10×5", "义乌市", 300, 4.5, 22000),
        ("宠物食盆不锈钢防打翻", 8.5, 0.20, "16×16×6", "义乌市", 100, 4.6, 8500),
        ("宠物牵引绳伸缩狗绳", 18.0, 0.25, "20×15×5", "义乌市", 50, 4.7, 9500),
    ],
}


# ============================================================
# 关键词清理 — 1688搜索不需要的修饰词
# ============================================================

# 这些词在1688上搜不到结果，或不是真实商品属性
_1688_STOP_WORDS = [
    "跨境", "跨境热销", "跨境爆款", "跨境货源", "跨境电商",
    "俄罗斯", "俄语", "ozon", "wildberries",
    "源头工厂", "实力厂家", "工厂直销",
    "一件代发", "代发", "无货源",
    "新款", "爆款", "热卖", "热销",
    "ins风", "ins", "网红同款", "同款",
    "高品质", "高颜值", "高性价比",
    "2024", "2025", "2026",
]

def clean_keyword_for_1688(keyword: str) -> str:
    """清理关键词 — 去掉1688搜索不适用的修饰词，保留核心品类词"""
    if not keyword:
        return keyword
    cleaned = keyword
    # 按长度从长到短排序，避免短词先匹配
    for word in sorted(_1688_STOP_WORDS, key=len, reverse=True):
        cleaned = cleaned.replace(word, "")
    # 清理多余空格
    cleaned = " ".join(cleaned.split()).strip()
    # 清理后太短（< 2个中文字符）说明清理过度，回退原关键词
    chinese_chars = sum(1 for c in cleaned if '\u4e00' <= c <= '\u9fff')
    if chinese_chars < 2:
        return keyword
    return cleaned


def get_seed_for_keyword(keyword: str) -> Optional[List[tuple]]:
    """根据关键词匹配品类种子数据"""
    if not keyword:
        return None
    # 先用原词匹配，再清理后匹配
    candidates = [keyword, clean_keyword_for_1688(keyword)]
    for cand in candidates:
        if not cand:
            continue
        for k, v in CATEGORY_MOCK_SEEDS.items():
            if k in cand:
                return v
    # 部分匹配（修复bug：检查key的子串是否在关键词里）
    for cand in candidates:
        if not cand:
            continue
        for k, v in CATEGORY_MOCK_SEEDS.items():
            # 检查关键词是否包含 key 的任意 2 字子串
            if len(k) >= 2:
                for i in range(len(k) - 1):
                    sub = k[i:i+2]
                    if sub in cand:
                        return v
            elif k in cand:
                return v
    return None


# ============================================================
# 二、Cookie 管理
# ============================================================

_cached_cookies = None
_cookie_timestamp = 0.0

def set_1688_cookies(cookie_str: str):
    """设置1688 Cookie（从设置页面的Cookie输入框传入）"""
    global _cached_cookies, _cookie_timestamp
    _cached_cookies = cookie_str
    _cookie_timestamp = __import__('time').time()

def parse_cookies(cookie_str: str) -> List[dict]:
    """将Cookie字符串解析为字典列表"""
    if not cookie_str or not cookie_str.strip():
        return []
    
    cookies = []
    for part in cookie_str.strip().split(';'):
        part = part.strip()
        if '=' in part:
            name, value = part.split('=', 1)
            cookies.append({
                "name": name.strip(),
                "value": value.strip(),
                "domain": ".1688.com",
                "path": "/",
            })
    return cookies


# ============================================================
# 三、Playwright 真实采集（Cookie模式）
# ============================================================

async def search_1688_cookie_mode(keyword: str, page: int = 1) -> List[dict]:
    """使用Cookie登录态 + Playwright 采集1688真实搜索结果"""
    if not _cached_cookies:
        return []
    
    results = []
    try:
        from playwright.async_api import async_playwright
        from playwright_stealth import Stealth
        
        chrome_path = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
        
        async with async_playwright() as p:
            browser = await p.chromium.launch(
                executable_path=chrome_path,
                headless=True,
                args=[
                    '--no-sandbox', '--disable-dev-shm-usage',
                    '--disable-blink-features=AutomationControlled',
                    '--disable-gpu',
                ]
            )
            
            context = await browser.new_context(
                viewport={"width": 1366, "height": 768},
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            )
            
            # 注入Cookie
            cookies = parse_cookies(_cached_cookies)
            if cookies:
                await context.add_cookies(cookies)
            
            page_obj = await context.new_page()
            
            # 反检测脚本
            await page_obj.evaluate("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
            
            # 搜索URL
            search_url = f"https://s.1688.com/selloffer/offer_search.htm?keywords={quote(keyword)}&pageNum={page}"
            
            try:
                await page_obj.goto(search_url, wait_until='domcontentloaded', timeout=30)
            except Exception:
                # 备选URL
                search_url = f"https://detail.1688.com/offer_search.html?keywords={quote(keyword)}"
                await page_obj.goto(search_url, wait_until='domcontentloaded', timeout=30)
            
            # 等待搜索结果加载
            await asyncio.sleep(random.uniform(2, 4))
            
            # 检查是否在登录页
            if "login" in page_obj.url.lower() or "passport" in page_obj.url.lower():
                await browser.close()
                return []
            
            # 提取商品列表
            content = await page_obj.content()
            soup = BeautifulSoup(content, "lxml")
            
            # 1688 搜索结果选择器（多个备选）
            selectors = [
                ".sm-offer-item", ".offer-list-item", ".offer-item",
                "[class*='offer']", "li[class*='list']", ".offer_container",
            ]
            
            items_found = []
            for selector in selectors:
                cards = soup.select(selector)
                if cards:
                    for card in cards[:10]:
                        try:
                            item = _parse_1688_card(card, keyword)
                            if item:
                                items_found.append(item)
                        except Exception:
                            continue
                    if items_found:
                        break
            
            # 尝试通过文本解析页面
            if not items_found:
                items_found = _parse_1688_from_text(content, keyword)
            
            await browser.close()
            return items_found[:15]
    
    except ImportError:
        print("[1688] Playwright未安装，无法使用Cookie模式")
        return []
    except Exception as e:
        print(f"[1688] Cookie采集失败: {type(e).__name__}: {e}")
        return []


def _parse_1688_card(card, keyword: str) -> Optional[dict]:
    """从1688商品卡片解析数据"""
    # 标题
    title_el = (
        card.select_one(".title") or card.select_one(".offer-title") or
        card.select_one("a[title]") or card.select_one(".sm-offer-title-text") or
        card.select_one("h3") or card.select_one("h4")
    )
    if not title_el:
        return None
    
    title = title_el.get("title", "") or title_el.get_text(strip=True)
    if not title or len(title) < 5:
        return None
    
    # 链接
    url = ""
    a_tag = title_el if title_el.name == "a" else title_el.find("a")
    if a_tag:
        url = a_tag.get("href", "")
    
    # 价格（多种选择器）
    price = 0.0
    price_selectors = [
        ".price", ".offer-price", ".sm-offer-price-txt",
        "[class*='price'] span", ".value-price",
    ]
    for ps in price_selectors:
        price_el = card.select_one(ps)
        if price_el:
            price_text = re.sub(r'[^\d.]', '', price_el.get_text(strip=True))
            try:
                price = float(price_text)
                break
            except ValueError:
                continue
    
    # 起批量
    moq_text = ""
    moq_el = card.select_one(".moq") or card.select_one(".min-order")
    if moq_el:
        moq_text = moq_el.get_text(strip=True)
    
    # 供应商
    supplier = ""
    supplier_el = card.select_one(".supplier") or card.select_one(".company")
    if supplier_el:
        supplier = supplier_el.get_text(strip=True)
    
    return {
        "title": title,
        "url": url if url.startswith("http") else f"https:{url}" if url else "",
        "price_cny": round(price, 1) if price > 0 else 0,
        "supplier": supplier or "1688供应商",
        "moq": moq_text or "2件起批",
        "sales": 0,
        "rating": 0,
        "keyword": keyword,
        "source": "1688真实(Cookie)",
    }


def _parse_1688_from_text(html: str, keyword: str) -> List[dict]:
    """从HTML文本中暴力解析1688商品信息（后备方案）"""
    results = []
    
    # 查找包含价格模式的文本
    # 1688典型格式: ¥X.XX 或 ￥X.XX
    price_pattern = re.compile(r'[¥￥]([0-9]+\.?[0-9]*)')
    
    soup = BeautifulSoup(html, "lxml")
    
    # 查找所有链接
    for a in soup.find_all("a", href=True):
        title = a.get("title", "") or a.get_text(strip=True)
        href = a.get("href", "")
        
        if len(title) < 5 or len(title) > 200:
            continue
        if "1688.com" not in href:
            continue
        if keyword not in title:
            continue
        
        results.append({
            "title": title,
            "url": href if href.startswith("http") else f"https:{href}",
            "price_cny": 0,
            "supplier": "",
            "moq": "",
            "sales": 0,
            "rating": 0,
            "keyword": keyword,
            "source": "1688页面解析",
        })
        
        if len(results) >= 10:
            break
    
    return results


# ============================================================
# 四、httpx 直接抓1688搜索页（无需登录，获取真实图片+价格）
# ============================================================

async def search_1688_httpx_mode(keyword: str, page: int = 1) -> List[dict]:
    """用httpx直接请求1688搜索结果页，解析真实图片/价格/标题

    关键发现：1688 用 GBK 编码 + market/-<GBK hex>.html 格式
    selloffer/offer_search.htm 对非登录访问返空白
    """
    results = []
    try:
        # 用 market URL（实测能拿到15万+字节含160个offer）
        search_url = build_1688_search_url(keyword)

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Referer": "https://www.1688.com/",
        }

        async with httpx.AsyncClient(timeout=20, headers=headers, follow_redirects=True) as client:
            resp = await client.get(search_url)
            if resp.status_code != 200:
                print(f"[1688-httpx] HTTP {resp.status_code} for {keyword}")
                return results

            html = resp.text
            # 如果返回内容小于10KB，肯定是反爬页
            if len(html) < 10000:
                print(f"[1688-httpx] Too small ({len(html)} bytes) for {keyword}")
                return results

            results = _parse_market_page(html, keyword)
            if results:
                return results[:15]

            # 兜底：从JS数据提取
            js_results = _extract_from_js_data(html)
            if js_results:
                return js_results[:15]

            return results[:15]

    except httpx.ReadTimeout:
        print(f"[1688-httpx] Timeout for {keyword}")
        return []
    except Exception as e:
        print(f"[1688-httpx] Error for {keyword}: {type(e).__name__}: {e}")
        return []


def _parse_market_page(html: str, keyword: str) -> List[dict]:
    """从 market URL 页面解析商品（1688橱窗布局）

    实际结构：每个商品对应同一个 offer ID 的多个 <a> 标签：
    - 标题 a（带 title="商品名"）
    - 图片 a（包裹 img，title 可能为空）
    - 价格 a（title="¥16.0"）
    - 销量 a（title="月销140个"）
    按 offer ID 分组合并这些信息。
    """
    import re as _re
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "lxml")

    # 第一步：按 offer ID 聚合所有相关 a 标签的信息
    offer_groups: Dict[str, dict] = {}

    for a in soup.find_all("a", href=True):
        href = a.get("href", "")
        if "detail.1688.com/offer/" not in href and "/offer/" not in href:
            continue
        m = _re.search(r'offer/(\d+)', href)
        if not m:
            continue
        offer_id = m.group(1)

        if offer_id not in offer_groups:
            offer_groups[offer_id] = {
                "url": "",
                "title": "",
                "image": "",
                "price": 0.0,
                "sales": 0,
                "moq": "",
                "supplier": "",
                "text_all": "",  # 收集所有相关文本
            }

        g = offer_groups[offer_id]

        # URL（第一次记录）
        if not g["url"]:
            g["url"] = href if href.startswith("http") else ("https:" + href if href.startswith("//") else "https://detail.1688.com" + href)

        title_attr = a.get("title", "").strip()
        text = a.get_text(strip=True)
        g["text_all"] += " " + (title_attr or text)

        # 标题
        if title_attr and len(title_attr) >= 5 and "1688" not in title_attr and not title_attr.startswith("¥"):
            if not g["title"] or len(title_attr) > len(g["title"]):
                g["title"] = _re.sub(r'\s+', ' ', title_attr).strip()[:80]

        # 图片
        if not g["image"]:
            img = a.find("img")
            if img:
                src = img.get("src") or img.get("data-src") or img.get("data-lazy-src") or ""
                if src:
                    if src.startswith("//"):
                        src = "https:" + src
                    # 不替换尺寸（阿里CDN只支持 220x220，其他尺寸返 420/404）
                    g["image"] = src

        # 价格（从 title 或 文本里抓）
        if g["price"] == 0:
            price_text = title_attr if title_attr.startswith("¥") or title_attr.startswith("￥") else text
            price_match = _re.search(r'[¥￥]\s*(\d+(?:\.\d+)?)', price_text)
            if price_match:
                try:
                    g["price"] = float(price_match.group(1))
                except ValueError:
                    pass

        # 销量（从 title 或 文本里抓）
        if g["sales"] == 0:
            sales_text = title_attr + " " + text
            sales_match = _re.search(r'(?:月销|已售|成交|累计销量?|售出)\s*(\d+)', sales_text)
            if sales_match:
                try:
                    g["sales"] = int(sales_match.group(1))
                except ValueError:
                    pass

    # 第二步：构造结果
    results = []
    for offer_id, g in offer_groups.items():
        if not g["title"] or len(g["title"]) < 5:
            continue

        # 从 text_all 抓供应商和起批量
        text_all = g["text_all"]
        company_match = _re.search(r'([\u4e00-\u9fa5]{2,20}(?:公司|工厂|店铺|商行|企业|用品厂))', text_all)
        supplier = company_match.group(1) if company_match else "1688供应商"

        moq_match = _re.search(r'(\d+)\s*(?:件起批|个起批|件起售|起批)', text_all)
        moq = f"{moq_match.group(1)}件起批" if moq_match else ""

        results.append({
            "title": g["title"],
            "url": g["url"],
            "price_cny": round(g["price"], 1) if g["price"] > 0 else 0,
            "image": g["image"],
            "supplier": supplier,
            "moq": moq,
            "sales": g["sales"],
            "rating": 0,
            "keyword": keyword,
            "source": "1688市场页(httpx真实)",
        })

        if len(results) >= 15:
            break

    return results


def _extract_from_js_data(html: str) -> List[dict]:
    """从页面内嵌JS数据中提取商品信息"""
    import re as _re
    results = []
    
    # 尝试匹配 JSON-LD 或 window.__INIT_DATA__ 等模式
    # 1688常把商品数据藏在 script 标签里
    patterns = [
        r'window\.__STORE__\s*=\s*({.*?});\s*</script>',
        r'"offerList"\s*:\s*(\[.*?\])',
        r'"items"\s*:\s*(\[.*?\])',
        r'data-offer=\'([^\']+)\'',
    ]
    
    for pattern in patterns:
        matches = _re.findall(pattern, html, _re.DOTALL)
        for match in matches[:5]:
            try:
                import json as _json
                data = _json.loads(match) if match.startswith('{') or match.startswith('[') else match
                if isinstance(data, list):
                    for item in data[:10]:
                        if isinstance(item, dict):
                            title = item.get('title') or item.get('offerTitle') or item.get('subject') or ''
                            price = item.get('price') or item.get('offerPrice') or 0
                            img = item.get('image') or item.get('imgUrl') or item.get('picUrl') or ''
                            url = item.get('offerUrl') or item.get('detailUrl') or ''
                            if title and len(title) >= 5:
                                results.append({
                                    "title": title,
                                    "price_cny": float(price) if isinstance(price, (int, float, str)) and price else 0,
                                    "image": str(img) if img else '',
                                    "url": str(url) if url else '',
                                    "supplier": item.get('companyName') or item.get('sellerName') or '',
                                    "moq": item.get('minOrder') or item.get('saleInfo') or '',
                                    "sales": item.get('soldQuantity') or 0,
                                })
            except Exception:
                continue
        if results:
            break
    
    return results


def _parse_1688_card_enhanced(card, keyword: str) -> Optional[dict]:
    """增强版解析1688商品卡片（提取图片、真实价格）"""
    # 标题
    title_el = (
        card.select_one("a[title]") or
        card.select_one(".title") or card.select_one(".offer-title") or
        card.select_one(".sm-offer-title-text") or
        card.select_one("h3") or card.select_one("h4") or
        card.select_one("[class*='title']")
    )
    if not title_el:
        return None
    
    title = title_el.get("title", "") or title_el.get_text(strip=True)
    if not title or len(title) < 3:
        return None
    
    # 清理标题
    title = title.replace("\n", " ").replace("\r", "").strip()
    
    # 链接
    url = ""
    a_tag = title_el if title_el.name == "a" else title_el.find("a")
    if not a_tag:
        a_tag = card.find("a", href=True)
    if a_tag:
        href = a_tag.get("href", "")
        if href:
            url = href if href.startswith("http") else f"https:{href}" if href.startswith("//") else f"https://detail.1688.com{href}" if href.startswith("/") else href
    
    # 图片 — 优先找 data-src（懒加载），其次 src
    image = ""
    img_selectors = ["img[data-src]", "img[src]", "img[data-lazy-src]", ".img-switcher img", ".offer-image img", "[class*='img'] img"]
    for sel in img_selectors:
        img_el = card.select_one(sel)
        if img_el:
            src = img_el.get("data-src") or img_el.get("src") or img_el.get("data-lazy-src") or ""
            if src and len(src) > 10 and ("alicdn.com" in src or "1688.com" in src or src.startswith("http")):
                # 补全协议
                if src.startswith("//"):
                    src = "https:" + src
                # 替换缩略图尺寸为中等尺寸
                import re as _re
                src = _re.sub(r'_\d+x\d+', '_400x400', src)
                src = _re.sub(r'\.\d+x\d+\.(jpg|png|webp)', '._400x400.\\1', src)
                image = src
                break
    
    # 价格
    price = 0.0
    price_selectors = [
        ".price", ".offer-price", ".sm-offer-price-txt",
        "[class*='price'] span", ".value-price", "em[class*='price']",
        "span[class*='price']", ".price-num",
    ]
    for ps in price_selectors:
        price_el = card.select_one(ps)
        if price_el:
            price_text = price_el.get_text(strip=True)
            import re as _re
            price_match = _re.search(r'(\d+\.?\d*)', price_text)
            if price_match:
                try:
                    price = float(price_match.group(1))
                    if 0.5 <= price <= 100000:
                        break
                except ValueError:
                    continue
    
    # 起批量
    moq_text = ""
    moq_selectors = [".moq", ".min-order", "[class*='min']", ".sale-info"]
    for ms in moq_selectors:
        moq_el = card.select_one(ms)
        if moq_el:
            moq_text = moq_el.get_text(strip=True)
            if moq_text:
                break
    
    # 供应商
    supplier = ""
    supplier_selectors = [".supplier", ".company", "[class*='shop']", ".seller-name"]
    for ss in supplier_selectors:
        s_el = card.select_one(ss)
        if s_el:
            supplier = s_el.get_text(strip=True)
            if supplier:
                break
    
    # 销量
    sales = 0
    sales_selectors = [".sold", ".sales", "[class*='sold']", ".deal"]
    for sls in sales_selectors:
        sls_el = card.select_one(sls)
        if sls_el:
            sales_text = sls_el.get_text(strip=True)
            import re as _re
            sm = _re.search(r'(\d+\.?\d*)', sales_text)
            if sm:
                try:
                    sales = int(float(sm.group(1)))
                    break
                except ValueError:
                    continue
    
    result = {
        "title": title,
        "url": url,
        "price_cny": round(price, 1) if price > 0 else 0,
        "image": image,
        "supplier": supplier or "1688供应商",
        "moq": moq_text or "2件起批",
        "sales": sales,
        "rating": 0,
        "keyword": keyword,
        "source": "1688搜索页(真实)",
    }
    
    # 只有标题且价格不为0才返回（保证数据质量）
    return result if price > 0 else None


# ============================================================
# 五、百度搜索辅助
# ============================================================

async def _search_via_baidu(keyword: str, page: int) -> List[dict]:
    """通过百度搜索1688商品"""
    results = []
    try:
        query = f"site:1688.com {keyword}"
        search_url = f"https://www.baidu.com/s?wd={quote(query)}&pn={(page-1)*10}"
        
        async with httpx.AsyncClient(timeout=15, headers=HEADERS, follow_redirects=True) as client:
            resp = await client.get(search_url)
            if resp.status_code != 200:
                return results
            
            soup = BeautifulSoup(resp.text, "lxml")
            
            for result_div in soup.select(".result, .c-container"):
                try:
                    title_el = result_div.select_one("h3 a")
                    if not title_el:
                        continue
                    title = title_el.get_text(strip=True)
                    url = title_el.get("href", "")
                    
                    if "1688.com" not in url and "1688.com" not in title.lower():
                        continue
                    
                    title = re.sub(r'\s*[-–—|]\s*1688.*$', '', title)
                    title = re.sub(r'^.*?[-–—|]\s*', '', title)
                    title = re.sub(r'\s*更多.*$', '', title)
                    title = title.strip()
                    
                    if len(title) > 5:
                        results.append({"title": title, "url": url, "supplier": "", "moq": ""})
                except Exception:
                    continue
            
            return results[:10]
    except Exception as e:
        print(f"[百度搜索失败] {keyword}: {e}")
        return []


# ============================================================
# 五、品类智能推理（带体积估算）
# ============================================================

def generate_category_items(keyword: str, count: int = 5, category_id: str = "") -> List[dict]:
    """根据品类关键词生成商品数据（含真实体积/重量估算）"""
    from app.services.logistics_calculator import estimate_package_size
    
    items = []
    seeds = get_seed_for_keyword(keyword)
    pkg = estimate_package_size(keyword, 0.05)
    
    if seeds:
        for i in range(min(count, len(seeds))):
            row = seeds[i]
            title = row[0]
            base_price = row[1]
            weight = row[2] if len(row) > 2 else pkg["estimated_weight_kg"]
            dims = row[3] if len(row) > 3 else f"{pkg['length_cm']}×{pkg['width_cm']}×{pkg['height_cm']}"
            city = row[4] if len(row) > 4 else "义乌市"
            moq = row[5] if len(row) > 5 else 50
            rating_val = row[6] if len(row) > 6 else 4.5
            sales_val = row[7] if len(row) > 7 else 5000

            # 直接采用种子库已校对的基础值，不做运行时 rng 抖动（避免伪造）
            price = round(base_price, 1)
            sales = sales_val
            rating = rating_val

            # 解析尺寸
            l, w, h = _parse_dimensions(dims)

            items.append({
                "title": title,
                "price_cny": price,
                "weight_kg": round(weight, 3),
                "length_cm": l, "width_cm": w, "height_cm": h,
                "supplier": f"{city}供应商",
                "moq": moq if isinstance(moq, int) else f"{moq}起批",
                "sales": sales,
                "rating": min(5.0, rating),
            })
    else:
        # 无种子匹配：不伪造数据，返回空列表（上游明确降级标记，绝不伪造后标真实）
        return []

    return items


def _parse_dimensions(dims_str: str) -> Tuple[float, float, float]:
    """解析尺寸字符串，如 "18×10×1.5" 或 "18x10x1.5"""
    try:
        parts = re.split(r'[×xX*]', dims_str)
        if len(parts) >= 3:
            return float(parts[0]), float(parts[1]), float(parts[2])
    except (ValueError, IndexError):
        pass
    return 15.0, 10.0, 3.0


# ============================================================
# 六、主搜索接口
# ============================================================

async def search_1688(
    keyword: str, page: int = 1,
    min_price: Optional[float] = None, max_price: Optional[float] = None,
    use_real: bool = False, use_cookie: bool = False,
    real_only: bool = False,
) -> dict:
    """搜索1688商品（多通道，默认用 httpx 抓真实搜索页）

    real_only=True 时仅返回真实抓取数据（Cookie/ httpx），跳过百度与种子库兜底，
    用于自动化选品利润核算，确保绝不用伪造数据喂评分。
    """
    
    from app.services.logistics_calculator import estimate_package_size
    
    # 优先级1: Cookie + Playwright（最完整，需用户手动设Cookie）
    if use_cookie and _cached_cookies:
        real_results = await search_1688_cookie_mode(keyword, page)
        if real_results:
            pkg = estimate_package_size(keyword, 0.05)
            for item in real_results:
                if not item.get("weight_kg"):
                    item["weight_kg"] = pkg["estimated_weight_kg"]
                if not item.get("length_cm"):
                    item["length_cm"] = pkg["length_cm"]
                    item["width_cm"] = pkg["width_cm"]
                    item["height_cm"] = pkg["height_cm"]
            return {"items": real_results, "total": len(real_results), "source": "1688真实(Cookie+浏览器)"}
    
    # 优先级2: httpx 直接抓1688搜索结果页（无需登录，获取真实图片+价格）
    httpx_results = await search_1688_httpx_mode(keyword, page)
    if httpx_results and len(httpx_results) >= 2:
        pkg = estimate_package_size(keyword, 0.05)
        for item in httpx_results:
            if not item.get("weight_kg"):
                item["weight_kg"] = pkg["estimated_weight_kg"]
            if not item.get("length_cm"):
                item["length_cm"] = pkg["length_cm"]
                item["width_cm"] = pkg["width_cm"]
                item["height_cm"] = pkg["height_cm"]
            if not item.get("image"):
                item["image"] = ""
        return {"items": httpx_results, "total": len(httpx_results), "source": "1688搜索页(真实图片+价格)"}
    
    # 仅真实数据模式：跳过百度与种子库兜底，绝不把模拟数据喂自动化
    if real_only:
        return {"items": [], "total": 0, "source": "无真实1688数据(仅用真实抓取)"}

    # 优先级3: 百度搜索 → 提取真实标题
    if use_real:
        baidu_results = await _search_via_baidu(keyword, page)
        if baidu_results:
            enriched = []
            for item in baidu_results:
                price = _estimate_price_from_title(item["title"], keyword)
                enriched.append({**item, "price_cny": price, "sales": 0, "rating": 0, "weight_kg": 0, "length_cm": 0, "width_cm": 0, "height_cm": 0, "image": ""})
            return {"items": enriched, "total": len(enriched), "source": "百度搜索(标题)"}
    
    # 优先级4: 品类数据库（真实1688价格区间+重量+尺寸）
    items = generate_category_items(keyword, count=8, category_id="")
    # 1688搜索词应清理修饰词，提高搜索结果命中率
    cleaned_kw = clean_keyword_for_1688(keyword)
    # 1688使用 GBK 编码（不是 UTF-8），用 market/-<GBK hex>.html 格式
    search_url = build_1688_search_url(cleaned_kw)
    for i, item in enumerate(items):
        # 用 market URL（1688真实能搜出结果的格式）
        item["url"] = search_url
        item["image"] = ""  # 无真实图片，前端用占位
        item["keyword"] = keyword  # 保留原关键词用于显示
        item["cleaned_keyword"] = cleaned_kw  # 用于1688搜索
        item["source"] = "1688品类种子库(模拟数据)"
        item["verify_url"] = search_url
    return {"items": items, "total": len(items), "source": "1688品类种子库(模拟数据)"}


def build_1688_search_url(keyword: str) -> str:
    """构造1688搜索URL — 用 market/-<GBK hex>.html 格式（实测可用）"""
    if not keyword:
        return "https://www.1688.com/"
    try:
        # 1688用GBK编码，用hex格式构造 market URL
        gbk_hex = keyword.encode('gbk').hex().upper()
        return f"https://www.1688.com/market/-{gbk_hex}.html"
    except UnicodeEncodeError:
        # 包含 GBK 无法编码的字符，回退到 UTF-8 编码的搜索URL
        return f"https://s.1688.com/selloffer/offer_search.htm?keywords={quote(keyword)}"


async def fetch_offer_detail_playwright(offer_url: str, cookie: str = None) -> dict:
    """用 Playwright 真实浏览器抓取 1688 商品详情页（突破 AliBV 反爬指纹检测）。

    1688 自 2026 年起对纯 httpx 请求强制返回 captcha punish 页（即使带 Cookie），
    只有真实浏览器 JS 执行环境才能通过 AliBV 指纹验证拿到完整数据。
    本函数与用户浏览器插件等价：同一套 Chrome + Cookie + JS 渲染。

    Args:
        offer_url: 1688 商品详情 URL
        cookie: 1688 登录 Cookie 字符串

    Returns:
        与 fetch_offer_detail 相同结构的 dict（含 skus/images/title 等）
    """
    import re as _re
    from bs4 import BeautifulSoup

    result = {
        "success": False, "url": offer_url, "title": "", "price_cny": 0,
        "shipping_cny": 0, "moq": 0, "moq_text": "", "specs": {},
        "images": [], "detail_images": [], "weight_g": 0, "package_size": "",
        "skus": [], "variants": {}, "sku_count": 0,
        "raw_text": "", "error": "", "_debug": {"strategy": "none"}
    }

    if not offer_url or "1688.com" not in offer_url:
        result["error"] = "无效的1688链接"
        return result

    try:
        from playwright.async_api import async_playwright
        from playwright_stealth import Stealth

        chrome_path = r"C:\Program Files\Google\Chrome\Application\chrome.exe"

        async with async_playwright() as p:
            browser = await p.chromium.launch(
                executable_path=chrome_path,
                headless=True,
                args=[
                    '--no-sandbox', '--disable-dev-shm-usage',
                    '--disable-blink-features=AutomationControlled',
                    '--disable-gpu', '--lang=zh-CN',
                    '--disable-infobars',
                    '--window-size=1366,768',
                ]
            )

            context = await browser.new_context(
                viewport={"width": 1366, "height": 768},
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                locale='zh-CN',
                timezone_id='Asia/Shanghai',
            )

            # 注入 Cookie
            if cookie:
                cookies = parse_cookies(cookie)
                if cookies:
                    await context.add_cookies(cookies)

            page = await context.new_page()

            # 注入 stealth 反检测（绕过 AliBV 指纹检测）
            await Stealth().apply_stealth_async(page)

            # 访问详情页
            try:
                await page.goto(offer_url, wait_until='domcontentloaded', timeout=30000)
            except Exception as e:
                result["error"] = f"页面加载超时: {str(e)[:60]}"
                await browser.close()
                return result

            # 等待关键 JS 渲染完成（SKU 数据 / 主图）
            try:
                _js_wait = "() => { try { return window.skuModel !== undefined || document.querySelector('[class*=sku]') !== null; } catch(e) { return document.readyState === 'complete'; } }"
                await page.wait_for_function(_js_wait, timeout=15000)
            except Exception:
                pass  # 超时也继续，可能页面结构不同

            # 额外等待确保 AJAX 数据加载
            await asyncio.sleep(random.uniform(2, 3))

            # 检测是否被跳转到验证页
            current_url = page.url
            if any(kw in current_url.lower() for kw in ['punish', 'captcha', 'verify', 'login', 'passport']):
                result["error"] = f"Playwright 也被拦截到验证页({current_url[:80]})，需手动过验证后更新Cookie"
                await browser.close()
                return result

            # 提取完整渲染后的 HTML
            html = await page.content()
            result["_debug"]["html_size"] = len(html)
            result["_debug"]["strategy"] = "playwright"
            result["_debug"]["final_url"] = current_url

            if len(html) < 5000:
                result["error"] = f"渲染后HTML过短({len(html)}字节)，可能是验证页"
                await browser.close()
                return result

            # ---- 用已有的解析函数提取数据（和 httpx 路径共享逻辑）----
            soup = BeautifulSoup(html, "lxml")
            text = soup.get_text()
            result["raw_text"] = text[:300]

            # 标题
            title_el = soup.find("title")
            if title_el:
                t = title_el.get_text(strip=True)
                t = _re.sub(r'\s*[-–]\s*(阿里巴巴|1688|alibaba).*$', '', t, flags=_re.IGNORECASE).strip()
                result["title"] = t[:120]
            if not result["title"]:
                title_el = soup.select_one("h1") or soup.select_one(".title") or soup.select_one("[class*='title']")
                if title_el:
                    result["title"] = title_el.get_text(strip=True)[:120]

            # 价格
            price_match = _re.search(r'[¥￥]\s*(\d+(?:\.\d+)?)', text)
            if price_match:
                try: result["price_cny"] = float(price_match.group(1))
                except ValueError: pass

            # 运费
            for pat in [r'快递[^\d]{0,5}[¥￥]\s*(\d+(?:\.\d+)?)', r'运费[^\d]{0,5}[¥￥]\s*(\d+(?:\.\d+)?)']:
                m = _re.search(pat, text)
                if m:
                    try: result["shipping_cny"] = float(m.group(1)); break
                    except ValueError: continue

            # 起订量
            moq_m = _re.search(r'(\d+)\s*件起批', text)
            if moq_m:
                result["moq"] = int(moq_m.group(1))
                result["moq_text"] = f"{result['moq']}件起批"

            # 重量
            wm = _re.search(r'(\d+(?:\.\d+)?)\s*g(?:克|毛重|净重)?', text)
            if wm:
                try:
                    w = float(wm.group(1))
                    if w < 5000: result["weight_g"] = int(w)
                except ValueError: pass

            # 包装尺寸
            sm = _re.search(r'(\d+(?:\.\d+)?)\s*[×x*]\s*(\d+(?:\.\d+)?)\s*[×x*]\s*(\d+(?:\.\d+)?)\s*(?:cm|厘米|CM)', text)
            if sm:
                result["package_size"] = f"{sm.group(1)}×{sm.group(2)}×{sm.group(3)}cm"

            # ===== 图片（Playwright 渲染后能拿到完整数据）=====
            main_imgs = _extract_main_images(html)
            if main_imgs:
                result["images"] = main_imgs
            else:
                og_image = soup.find("meta", property="og:image")
                if og_image and og_image.get("content"):
                    result["images"].append(og_image["content"])

            # ===== SKU（核心！Playwright 渲染后 skuModel 完整可用）=====
            skus, variants_raw, debug_info = _parse_1688_skus(html)

            # 如果 HTML 解析仍拿不到 SKU，尝试从 window 变量直接读
            if not skus:
                try:
                    sku_model_js = await page.evaluate("() => { try { return JSON.stringify(window.skuModel || {}); } catch(e) { return '{}'; } }")
                    if sku_model_js and sku_model_js != '{}':
                        model = json.loads(sku_model_js)
                        if model:
                            skus, variants_raw = _build_skus_from_sku_model(model)
                            debug_info["strategy"] = "playwright_window_skuModel"
                            debug_info["anchors_found"].append("window.skuModel (JS eval)")
                except Exception:
                    pass

            if skus:
                result["skus"] = skus
                result["variants"] = variants_raw
                result["sku_count"] = len(skus)

            # 合并调试信息
            result["_debug"].update(debug_info)

            # 详情图文块
            for container in soup.select("#desc-lazyload, #J_DetailCon, .detail-desc, .desc-content, [class*='desc-content']"):
                seen = set()
                for img in container.find_all("img"):
                    src = img.get("data-src") or img.get("data-original") or img.get("src")
                    if not src or src.startswith("data:") or src in seen:
                        continue
                    seen.add(src)
                    caption = ""
                    parent = img.parent
                    for _ in range(3):
                        if not parent: break
                        txt = parent.get_text(strip=True)
                        if txt and 2 <= len(txt) <= 30 and "详情" not in txt and "加载" not in txt:
                            caption = txt; break
                        parent = parent.parent
                    result["detail_images"].append({"url": src, "caption_cn": caption, "type": "image"})

            # 规格参数表
            for tr in soup.find_all("tr"):
                cells = tr.find_all(["td", "th"])
                if len(cells) >= 2:
                    k, v = cells[0].get_text(strip=True)[:20], cells[1].get_text(strip=True)[:50]
                    if k and v and k != v and len(k) < 20:
                        result["specs"][k] = v

            result["success"] = True
            await browser.close()

    except ImportError:
        result["error"] = "Playwright 未安装，无法使用浏览器模式"
    except Exception as e:
        result["error"] = f"Playwright 异常: {type(e).__name__}: {str(e)[:100]}"

    return result


def _extract_images_from_js(data: dict):
    """从 1688 页面 JS 全局变量里提取主图 / 详情图（CDP 模式用）。

    1688 主图分布在多个全局变量：
      - mainImageList: 对象数组 [{original, imageUrl, ...}]
      - mainImage: 字符串数组 [url, ...]
      - imageList: 字符串/对象数组
      - detailImage / descImages: 详情图文块
    """
    images = []
    # 多源并集去重：mainImageList / mainImage / imageList 可能各有部分图，合并拿最大集合
    for key in ["mainImageList", "mainImage", "imageList"]:
        arr = data.get(key)
        if not arr or not isinstance(arr, list):
            continue
        for item in arr:
            url = None
            if isinstance(item, str):
                url = item
            elif isinstance(item, dict):
                url = (
                    item.get("original") or item.get("imageUrl") or
                    item.get("url") or item.get("src") or item.get("bigImg")
                )
            if url and isinstance(url, str) and url.startswith("http") and url not in images:
                images.append(url)

    detail = []
    for key in ["detailImage", "descImages"]:
        arr = data.get(key)
        if not arr or not isinstance(arr, list):
            continue
        for item in arr:
            url = None
            if isinstance(item, str):
                url = item
            elif isinstance(item, dict):
                url = item.get("url") or item.get("original") or item.get("imageUrl")
            if url and isinstance(url, str) and url.startswith("http") and url not in [d["url"] for d in detail]:
                detail.append({"url": url, "type": "image"})

    return images, detail


async def fetch_offer_detail_cdp(offer_url: str, cdp_url: str = "http://127.0.0.1:9222") -> dict:
    """通过 CDP 连接用户已登录的真实 Chrome 抓取 1688 详情（与用户浏览器插件等价）。

    与 Playwright headless 的区别：
      - 连接的是用户**已经登录 1688** 的真实 Chrome（--remote-debugging-port 启动）
      - 复用用户的真实会话 Cookie + 真实浏览器指纹 → 1688 的 AliBV 不会挑战
      - 直接读取页面渲染后的 JS 全局变量（window.skuModel / window.mainImage 等）
        → 拿到和用户插件一模一样的**全量**数据（15 SKU + 20 图）

    Args:
        offer_url: 1688 商品详情 URL
        cdp_url: 本地 Chrome 远程调试地址（默认 http://127.0.0.1:9222）

    Returns:
        与 fetch_offer_detail 相同结构的 dict
    """
    result = {
        "success": False, "url": offer_url, "title": "", "price_cny": 0,
        "shipping_cny": 0, "moq": 0, "moq_text": "", "specs": {},
        "images": [], "detail_images": [], "weight_g": 0, "package_size": "",
        "skus": [], "variants": {}, "sku_count": 0,
        "raw_text": "", "error": "",
        "_debug": {"strategy": "none", "mode": "cdp"}
    }

    if not offer_url or "1688.com" not in offer_url:
        result["error"] = "无效的1688链接"
        return result

    try:
        from playwright.async_api import async_playwright
    except ImportError:
        result["error"] = "Playwright 未安装，无法使用 CDP 模式"
        return result

    try:
        async with async_playwright() as p:
            try:
                browser = await p.chromium.connect_over_cdp(cdp_url)
            except Exception:
                result["error"] = (
                    f"无法连接 Chrome 调试端口({cdp_url})。请先按页面「如何开启」指引启动 Chrome："
                    f"chrome.exe --remote-debugging-port=9222（需是你已登录1688的那个Chrome用户目录）"
                )
                return result

            # 复用默认上下文（含用户已登录的 1688 会话 Cookie）
            context = browser.contexts[0] if browser.contexts else await browser.new_context()
            page = await context.new_page()

            try:
                await page.goto(offer_url, wait_until="domcontentloaded", timeout=30000)
            except Exception as e:
                result["error"] = f"页面加载失败: {str(e)[:80]}"
                await browser.close()
                return result

            # 等待 JS 渲染出 skuModel / 初始数据
            try:
                await page.wait_for_function(
                    "() => window.skuModel !== undefined || window.__INITIAL_DATA__ !== undefined || document.querySelector('[class*=sku]') !== null",
                    timeout=20000
                )
            except Exception:
                pass
            await asyncio.sleep(2)  # 让 AJAX 补数据

            current_url = page.url
            if any(kw in current_url.lower() for kw in ["punish", "captcha", "verify", "login", "passport"]):
                result["error"] = (
                    f"Chrome 打开的页面被 1688 拦截到验证页({current_url[:60]})。"
                    f"请确认该 Chrome 已登录 1688 且能正常访问商品页，再重试。"
                )
                await browser.close()
                return result

            # 直接读取页面 JS 全局变量（全量、结构化，无需解析 HTML）
            js = """
            () => {
              function safe(v) {
                try { return JSON.parse(JSON.stringify(v, (k, val) => typeof val === 'function' ? undefined : val)); }
                catch(e) { return null; }
              }
              const out = { title: document.title || '' };
              for (const k of ['skuModel','mainImage','mainImageList','imageList','detailImage','descImages','__INITIAL_DATA__']) {
                try { const v = window[k]; if (v != null) out[k] = safe(v); } catch(e) {}
              }
              return JSON.stringify(out);
            }
            """
            try:
                raw = await page.evaluate(js)
                data = json.loads(raw) if isinstance(raw, str) else raw
            except Exception as e:
                data = {}
                result["error"] = f"读取页面数据失败: {str(e)[:80]}"
                await browser.close()
                return result

            result["_debug"]["html_size"] = len(str(data))
            result["_debug"]["strategy"] = "cdp"
            result["_debug"]["final_url"] = current_url

            # 标题
            t = (data.get("title") or "").strip()
            if t:
                import re as _re
                t = _re.sub(r'\s*[-–]\s*(阿里巴巴|1688|alibaba).*$', '', t, flags=_re.IGNORECASE).strip()
                result["title"] = t[:120]

            # SKU（核心）
            sku_model = data.get("skuModel") or (
                (data.get("__INITIAL_DATA__") or {}).get("skuModel")
            )
            if sku_model:
                skus, variants_raw = _build_skus_from_sku_model(sku_model)
                if skus:
                    result["skus"] = skus
                    result["variants"] = variants_raw
                    result["sku_count"] = len(skus)
                    result["_debug"]["strategy"] = "cdp_skuModel"

            # 图片
            images, detail_images = _extract_images_from_js(data)
            if images:
                result["images"] = images
            if detail_images:
                result["detail_images"] = detail_images

            result["success"] = bool(result["skus"] or result["images"] or result["title"])
            if not result["success"]:
                result["error"] = result.get("error") or "Chrome 页面未渲染出 SKU/图片数据（可能不是商品详情页，或需先登录1688）"

            await browser.close()

    except Exception as e:
        result["error"] = f"CDP 采集异常: {type(e).__name__}: {str(e)[:100]}"

    return result


async def fetch_offer_detail(offer_url: str, cookie: str = None) -> dict:
    """抓取1688商品详情页 — 提取运费、规格、起批量、重量/SKU等

    Args:
        offer_url: 1688 商品详情 URL
        cookie: 1688 登录 Cookie 字符串（从系统设置读取）

    策略优先级（2026-08-14 升级）：
      1. Playwright 真实浏览器（突破 AliBV 指纹反爬，与用户插件等价）
      2. httpx + Cookie（轻量 fallback，1688 未拦截时有效）
      3. httpx 无 Cookie（最后兜底）
    """
    # ================================================================
    # 策略 1：Playwright 真实浏览器（优先，2026-08-08 后 1688 强制 captcha）
    # ================================================================
    pw_result = await fetch_offer_detail_playwright(offer_url, cookie)
    if pw_result["success"] and pw_result.get("skus") or pw_result.get("images"):
        # Playwright 成功拿到数据 → 直接返回
        return pw_result

    # 即使 Playwright 拿到部分数据（如标题+图片但无 SKU），也记录原因继续尝试 fallback
    pw_reason = pw_result.get("error", "")

    # ================================================================
    # 策略 2：httpx + Cookie（原有逻辑，作为 fallback）
    # ================================================================
    import re as _re
    from bs4 import BeautifulSoup
    result = {
        "success": False,
        "url": offer_url,
        "title": "",
        "price_cny": 0,
        "shipping_cny": 0,  # 1688国内运费
        "moq": 0,           # 起订量
        "moq_text": "",
        "specs": {},        # 规格参数
        "images": [],
        "detail_images": [],  # 详情页图文块 [{url, caption_cn, type}]
        "weight_g": 0,      # 重量(g)
        "package_size": "", # 包装尺寸
        "skus": [],         # SKU 变体列表 [{sku_id,name,attrs,price_cny,stock,cover_url}]
        "variants": {},     # 1688 原始规格 JSON (skuProps + skuMap)，供溯源
        "sku_count": 0,     # SKU 数量（0=单款，>1=多规格）
        "raw_text": "",
        "error": ""
    }

    if not offer_url or "1688.com" not in offer_url:
        result["error"] = "无效的1688链接"
        return result

    # 多组 UA 轮换（首次失败时切换）
    _UA_POOL = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:128.0) Gecko/20100101 Firefox/128.0",
    ]

    for attempt in range(2):  # 最多尝试 2 次（首次 + 换 UA 重试）
        try:
            ua = _UA_POOL[attempt]
            headers = {
                "User-Agent": ua,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
                "Accept-Encoding": "gzip, deflate, br",
                "Referer": "https://www.1688.com/",
                "Origin": "https://www.1688.com",
                "Connection": "keep-alive",
                "Sec-Fetch-Dest": "document",
                "Sec-Fetch-Mode": "navigate",
                "Sec-Fetch-Site": "same-origin",
                "Sec-Fetch-User": "?1",
                "Cache-Control": "max-age=0",
            }
            if cookie:
                headers["Cookie"] = cookie

            async with httpx.AsyncClient(timeout=25, headers=headers, follow_redirects=True) as client:
                resp = await client.get(offer_url)

                # 检测 HTTP 错误
                if resp.status_code != 200:
                    if attempt == 0:
                        continue  # 换 UA 重试
                    result["error"] = f"HTTP {resp.status_code}"
                    return result

                html = resp.text

                # 检测是否被跳转到验证/登录页
                final_url = str(resp.url)
                anti_keywords = ["验证", "安全", "captcha", "verify", "login", "passport", "signin"]
                url_lower = final_url.lower()
                if any(kw in url_lower for kw in anti_keywords):
                    if attempt == 0:
                        continue
                    result["error"] = "被重定向到验证页，需要更新 Cookie 或手动过验证"
                    return result

                # 页面太小检测（降低阈值：有些商品页本身就小）
                if len(html) < 2000:
                    if attempt == 0:
                        continue
                    result["error"] = f"页面内容过短({len(html)}字节)，可能是反爬或商品已下架"
                    return result

                # 检测页面内容是否为纯验证/错误页
                if len(html) < 10000:
                    text_sample = html[:3000].lower()
                    verify_indicators = ["人机验证", "滑动验证", "请刷新", "访问频繁", "安全检测",
                                          "系统繁忙", "页面不存在", "404", "商品已下架"]
                    if any(ind in text_sample for ind in verify_indicators):
                        if attempt == 0:
                            continue
                        result["error"] = "1688 触发反爬验证（" + (
                            "需在浏览器完成滑块验证后更新 Cookie" if any(x in text_sample for x in ["人机","滑动","验证"]) else
                            "可能需要更换 IP 或等待片刻重试"
                        ) + ")"
                        return result

                # 成功拿到有效页面，跳出重试循环
                break

        except Exception as e:
            if attempt == 0:
                continue
            result["error"] = f"请求异常: {str(e)[:80]}"
            return result

    # ---- 以上为请求阶段（含重试），以下为解析阶段 ----
    if not html or len(html) < 2000:
        return result  # 已在上方设置过 error

    try:
        soup = BeautifulSoup(html, "lxml")
        text = soup.get_text()
        result["raw_text"] = text[:300]

        # 标题：优先 <title> 标签（1688 详情页 h1 经常是空壳），再回退 h1/.title
        title_el = soup.find("title")
        if title_el:
            t = title_el.get_text(strip=True)
            # 去掉 " - 阿里巴巴" / " - 1688" 后缀
            t = _re.sub(r'\s*[-–]\s*(阿里巴巴|1688|alibaba).*$', '', t, flags=_re.IGNORECASE).strip()
            result["title"] = t[:120]
        if not result["title"]:
            title_el = soup.select_one("h1") or soup.select_one(".title") or soup.select_one("[class*='title']")
            if title_el:
                result["title"] = title_el.get_text(strip=True)[:120]

        # 价格
        price_match = _re.search(r'[¥￥]\s*(\d+(?:\.\d+)?)', text)
        if price_match:
            try:
                result["price_cny"] = float(price_match.group(1))
            except ValueError:
                pass

        # 运费（关键！）
        shipping_patterns = [
            r'快递[^\d]{0,5}[¥￥]\s*(\d+(?:\.\d+)?)',
            r'运费[^\d]{0,5}[¥￥]\s*(\d+(?:\.\d+)?)',
            r'物流[^\d]{0,5}[¥￥]\s*(\d+(?:\.\d+)?)',
            r'邮费[^\d]{0,5}[¥￥]\s*(\d+(?:\.\d+)?)',
        ]
        for pat in shipping_patterns:
            m = _re.search(pat, text)
            if m:
                try:
                    result["shipping_cny"] = float(m.group(1))
                    break
                except ValueError:
                    continue

        # 起订量
        moq_patterns = [
            r'(\d+)\s*件起批',
            r'起订量[^\d]{0,5}(\d+)',
            r'(\d+)\s*条起批',
            r'(\d+)\s*个起批',
        ]
        for pat in moq_patterns:
            m = _re.search(pat, text)
            if m:
                try:
                    result["moq"] = int(m.group(1))
                    result["moq_text"] = f"{result['moq']}件起批"
                    break
                except ValueError:
                    continue

        # 重量
        weight_match = _re.search(r'(\d+(?:\.\d+)?)\s*g(?:克|毛重|净重)?', text)
        if weight_match:
            try:
                w = float(weight_match.group(1))
                if w < 5000:
                    result["weight_g"] = int(w)
            except ValueError:
                pass

        # 包装尺寸
        size_match = _re.search(r'(\d+(?:\.\d+)?)\s*[×x*]\s*(\d+(?:\.\d+)?)\s*[×x*]\s*(\d+(?:\.\d+)?)\s*(?:cm|厘米|CM)', text)
        if size_match:
            result["package_size"] = f"{size_match.group(1)}×{size_match.group(2)}×{size_match.group(3)}cm"

        # 主图（1688 现代结构：mainImage 数组 / mainImageList / imageList）
        main_imgs = _extract_main_images(html)
        if main_imgs:
            result["images"] = main_imgs
        else:
            # 回退到 og:image
            og_image = soup.find("meta", property="og:image")
            if og_image and og_image.get("content"):
                result["images"].append(og_image["content"])

        # 详情页图文块（富内容来源）—— best-effort
        detail_containers = soup.select(
            "#desc-lazyload, #J_DetailCon, .detail-desc, .desc-content, [class*='desc-content']"
        )
        seen_detail = set()
        for container in detail_containers:
            for img in container.find_all("img"):
                src = (
                    img.get("data-src")
                    or img.get("data-original")
                    or img.get("src")
                )
                if not src or src.startswith("data:"):
                    continue
                if src in seen_detail:
                    continue
                seen_detail.add(src)
                caption = ""
                parent = img.parent
                for _ in range(3):
                    if not parent:
                        break
                    txt = parent.get_text(strip=True)
                    if txt and 2 <= len(txt) <= 30 and "详情" not in txt and "加载" not in txt:
                        caption = txt
                        break
                    parent = parent.parent
                result["detail_images"].append({
                    "url": src,
                    "caption_cn": caption,
                    "type": "image",
                })

        # 规格参数（从table）
        for tr in soup.find_all("tr"):
            cells = tr.find_all(["td", "th"])
            if len(cells) >= 2:
                k = cells[0].get_text(strip=True)[:20]
                v = cells[1].get_text(strip=True)[:50]
                if k and v and len(k) < 20 and len(v) < 50 and k != v:
                    result["specs"][k] = v

        # ============================================================
        #  SKU 规格树解析（多策略 + 内部 API 兜底）
        # ============================================================
        skus, variants_raw, debug_info = _parse_1688_skus(html)

        if not skus:
            # ---- 策略 D：调 1688 内部 API 兜底（HTML 解析全失败时）----
            offer_id = _extract_offer_id(offer_url)
            if offer_id:
                api_skus = await _fetch_sku_from_api(offer_id, cookie)
                if api_skus:
                    skus = api_skus
                    variants_raw = {"source": "1688_api_fallback", "offer_id": offer_id}
                    debug_info["strategy"] = "D_1688_api_fallback"

        if skus:
            result["skus"] = skus
            result["variants"] = variants_raw
            result["sku_count"] = len(skus)

        # 始终带回调试信息（方便排查为什么没拿到 SKU）
        result["_debug"] = debug_info

        result["success"] = True

    except Exception as e:
        result["error"] = f"解析异常: {type(e).__name__}: {str(e)[:100]}"

    # ================================================================
    # Fallback 决策：httpx 结果 vs Playwright 部分结果
    # ================================================================
    if result["success"] and (result.get("skus") or result.get("images")):
        # httpx 拿到有效数据 → 返回 httpx 结果
        result["_debug"]["fallback"] = "httpx_success"
        return result

    # httpx 也失败 → 如果 Playwright 有部分数据（标题/图片），优先返回
    if pw_result.get("title") or pw_result.get("images"):
        pw_result["_debug"]["fallback"] = "playwright_partial_fallback"
        pw_result["error"] = f"httpx被拦截; Playwright部分成功({pw_reason[:40]})"
        return pw_result

    # 全部失败 → 返回 httpx 错误（信息更详细）
    result["_debug"]["fallback"] = "all_failed"
    if not result.get("error"):
        result["error"] = pw_reason or "采集失败：Playwright和httpx均未拿到数据（可能需要更新Cookie）"
    return result


def _extract_json_obj(html: str, anchor_re: str):
    """从 HTML 中按锚点正则提取其后第一个平衡括号包裹的 JSON 对象/数组。

    解决 skuMap/skuProps 内部含嵌套 {} 时，普通非贪婪 `.*?` 提前截断的问题。
    返回反序列化后的 Python 对象；失败返回 None。
    """
    import re as _re
    import json as _json
    m = _re.search(anchor_re, html)
    if not m:
        return None
    # 找到锚点后的第一个 { 或 [
    i = m.end()
    while i < len(html) and html[i] not in "{[":
        i += 1
    if i >= len(html):
        return None
    open_ch = html[i]
    close_ch = "}" if open_ch == "{" else "]"
    depth = 0
    for j in range(i, len(html)):
        if html[j] == open_ch:
            depth += 1
        elif html[j] == close_ch:
            depth -= 1
            if depth == 0:
                try:
                    return _json.loads(html[i:j + 1])
                except Exception:
                    return None
    return None


def _extract_sku_price(val: dict) -> float:
    """从 skuMap 单个值中提取 SKU 独立价格。

    1688 字段名历史变迁多（改版频繁），按优先级尝试：
      1. amountMoney / price / skuPrice — 最常见
      2. discountPrice / salePrice / actPrice — 活动价
      3. value / costPrice — 兜底
    所有字段值都可能是带 ¥/逗号/空格的字符串，需清洗。
    """
    if not isinstance(val, dict):
        if isinstance(val, (int, float)):
            try:
                return round(float(val), 2)
            except (ValueError, TypeError):
                return 0.0
        return 0.0

    # 按优先级排列的字段名列表
    price_keys = [
        "amountMoney", "price", "skuPrice",
        "discountPrice", "salePrice", "actPrice",
        "value", "costPrice", "originPrice",
    ]
    for key in price_keys:
        raw = val.get(key)
        if raw is None or raw == "":
            continue
        # 转字符串并清洗
        s = str(raw).strip()
        # 去除 ¥ ￥ , 空格 等字符
        s = s.replace("¥", "").replace("￥", "").replace(",", "").strip()
        # 尝试转浮点数
        try:
            p = float(s)
            if p > 0:
                return round(p, 2)
        except (ValueError, TypeError):
            continue
    return 0.0


def _extract_sku_stock(val: dict) -> int:
    """从 skuMap 单个值中提取库存数量。"""
    if not isinstance(val, dict):
        return 0
    stock_keys = ["canBookCount", "stock", "amount", "quantity", "canBookNum"]
    for key in stock_keys:
        raw = val.get(key)
        if raw is None or raw == "":
            continue
        try:
            s = str(raw).replace(",", "").strip()
            n = int(float(s))  # 有些是 "999.0" 格式
            if n >= 0:
                return n
        except (ValueError, TypeError):
            continue
    return 0


def _parse_1688_skus(html: str):
    """从 1688 详情页提取 SKU 规格树（多策略，兼容多版页面结构）。

    1688 页面结构历史变迁大，SKU 数据可能出现在：
      A) 旧版：全局 JS 变量 skuMap / skuProps（内嵌 HTML）
      B) 新版 SSR：window.__INITIAL_DATA__ 或 data-props
      C) 新版 CSR：需调内部 AJAX 接口（本函数不处理，由 fetch_offer_detail 兜底）
      D) 散落在 <script> 里的任意 JSON 块

    产品原则（2026-08-13 用户明确）：
      ★ price_cny / weight_g 一律不自动填，留 0 让用户手填；
      ★ 只取规格组合 + 库存等结构性信息。

    返回 (skus, variants_raw, debug_info)：
      skus = [{sku_id, name, attrs, price_cny:0, weight_g:0, stock, cover_url, valid}]
      variants_raw = {skuProps, skuMap}
      debug_info = {strategy, found_anchors} 供排查
    """
    import re as _re
    import json as _json
    skus = []
    variants_raw = {}
    debug_info = {"strategy": "none", "anchors_found": []}

    # ================================================================
    # 策略 A：经典 skuMap + skuProps（兼容旧版 + 部分新版）
    # =================================================---------------
    for anchor_pat in [
        r'skuMap["\']?\s*[=:]',
        r'"skuMap"\s*:',
        r"'skuMap'\s*:",
        r'skuMap\s*:',
    ]:
        sku_map = _extract_json_obj(html, anchor_pat)
        if sku_map:
            debug_info["anchors_found"].append(f"skuMap via: {anchor_pat}")
            break

    if sku_map:
        # 配套找 skuProps
        for prop_anchor in [
            r'skuProps["\']?\s*[=:]',
            r'"skuProps"\s*:',
            r"'skuProps'\s*:",
        ]:
            sku_props = _extract_json_obj(html, prop_anchor)
            if sku_props:
                debug_info["anchors_found"].append(f"skuProps via: {prop_anchor}")
                break
        else:
            sku_props = []

        debug_info["strategy"] = "A_classic_skuMap"
        skus, variants_raw = _build_skus_from_map(sku_map, sku_props)
        if skus:
            return skus, variants_raw, debug_info

    # ================================================================
    # 策略 A2：现代 1688 skuModel 结构（嵌套在 skuModel 对象内）
    #   1688 近年改版后，SKU 数据内嵌在 skuModel 对象里：
    #     skuModel.skuProps   = [{fid, prop:"规格型号", value:[{name, imageUrl}]}]  ← 规格维度
    #     skuModel.skuInfoMap = {规格组合名: {specId, specAttrs, price, canBookCount, skuId}}
    #   经典顶层 skuMap 已不存在，必须抓 skuModel。
    # ================================================================
    sku_model = _extract_json_obj(html, r'skuModel["\']?\s*[:=]')
    if sku_model and isinstance(sku_model, dict):
        debug_info["anchors_found"].append("skuModel")
        skus, variants_raw = _build_skus_from_sku_model(sku_model)
        if skus:
            debug_info["strategy"] = "A2_skuModel"
            return skus, variants_raw, debug_info

    # ================================================================
    # 策略 B：__INITIAL_DATA__ / window.__data 等 SSR 全局状态
    # =================================================---------------
    ssr_patterns = [
        (r'__INITIAL_DATA__\s*=\s*', '__INITIAL_DATA__'),
        (r'window\.__data\s*=\s*', 'window.__data'),
        (r'window\.__PRELOADED_STATE__\s*=\s*', '__PRELOADED_STATE__'),
        (r'data-props\s*=\s*["\']', 'data-props'),
        (r'offerData\s*=\s*', 'offerData'),
        (r'iDetailConfig\s*=\s*', 'iDetailConfig'),
        (r'globalConfig\s*=\s*', 'globalConfig'),
    ]
    for pat, label in ssr_patterns:
        m = _re.search(pat, html)
        if not m:
            continue
        # 提取完整 JSON（可能是对象或已赋值的表达式）
        raw_block = html[m.start():m.start()+50000]  # 足够大的窗口
        # 尝试找最外层 JSON
        for start_ch in ['{', '[']:
            idx = raw_block.find(start_ch)
            if idx < 0:
                continue
            try:
                obj = _json.loads(_extract_balanced(raw_block[idx:]))
                if obj and isinstance(obj, dict):
                    debug_info["anchors_found"].append(f"{label} ({len(str(obj))} chars)")
                    skus, variants_raw = _extract_skus_from_ssr_obj(obj)
                    if skus:
                        debug_info["strategy"] = f"B_SSR_{label}"
                        return skus, variants_raw, debug_info
            except Exception:
                pass

    # ================================================================
    # 策略 C：扫描所有 <script> 块，找包含 skuProps/skuMap 的 JSON
    # =================================================---------------
    script_blocks = _re.findall(r'<script[^>]*>(.*?)</script>', html, _re.DOTALL)
    for si, block in enumerate(script_blocks):
        if len(block) < 50:
            continue
        if 'skuProps' not in block and 'skuMap' not in block and 'skuId' not in block:
            continue
        debug_info["anchors_found"].append(f"script[{si}] contains SKU keywords ({len(block)} chars)")
        # 尝试从该 script 块中提取
        for anchor in [r'skuMap', r'"skuMap"', r"'skuMap'", r'skuProps', r'"skuProps"']:
            sub_map = _extract_json_obj(block, anchor)
            if sub_map and isinstance(sub_map, dict):
                debug_info["strategy"] = f"C_script_{si}_{anchor}"
                # 找配套的 props
                sub_props = None
                for pa in [r'skuProps', r'"skuProps"', r"'skuProps'"]:
                    sub_props = _extract_json_obj(block, pa)
                    if sub_props:
                        break
                skus, vars_r = _build_skus_from_map(sub_map, sub_props or [])
                if skus:
                    return skus, vars_r, debug_info

    # ================================================================
    # 全部策略失败 → 返回空 + 调试信息
    # ================================================================
    debug_info["strategy"] = "none"
    debug_info["html_size"] = len(html)
    debug_info["has_script_tags"] = '<script' in html
    debug_info["script_count"] = len(script_blocks)
    return [], {}, debug_info


def _extract_balanced(s: str) -> str:
    """从字符串开头提取一个平衡括号包裹的子串。"""
    if not s:
        return s
    open_ch = s[0]
    close_ch = "}" if open_ch == "{" else "]"
    depth = 0
    for j in range(len(s)):
        if s[j] == open_ch:
            depth += 1
        elif s[j] == close_ch:
            depth -= 1
            if depth == 0:
                return s[:j+1]
    return s


def _extract_skus_from_ssr_obj(obj: dict):
    """从 SSR 全局状态对象中尝试提取 SKU 数据。

    1688 的 __INITIAL_DATA__ 等对象的路径不固定，递归搜索含
    skuProps/skuMap/skuList 的子节点。
    """
    def find_key(d, keys, depth=0):
        """递归查找目标 key，返回 (found_obj, path_str)。"""
        if depth > 8 or not isinstance(d, dict):
            return None, ""
        for k in keys:
            if k in d:
                return d[k], f".{k}"
        for k, v in d.items():
            if isinstance(v, dict):
                found, path = find_key(v, keys, depth+1)
                if found:
                    return found, f".{k}{path}"
        return None, ""

    target_keys = ["skuMap", "skuProps", "skuList", "skus", "skuData"]
    found, path = find_key(obj, target_keys)
    if not found:
        return {}, {}

    if isinstance(found, list) and found and isinstance(found[0], dict):
        # skuList 格式：直接是 SKU 数组
        skus = []
        for item in found:
            name = item.get("specValues") or item.get("name") or item.get("skuName") or ""
            attrs = item.get("attrs") or item.get("spec") or {}
            if isinstance(attrs, str):
                try:
                    attrs = _json.loads(attrs)
                except Exception:
                    attrs = {}
            if not attrs and name:
                attrs = {"规格": name}
            skus.append({
                "sku_id": str(item.get("skuId") or item.get("id") or f"ssr_{len(skus)}"),
                "name": name if isinstance(name, str) else " / ".join(str(v) for v in attrs.values()),
                "attrs": attrs if isinstance(attrs, dict) else {},
                "price_cny": 0.0,
                "weight_g": 0.0,
                "stock": int(item.get("canBookCount", 0) or item.get("stock", 0) or 0),
                "cover_url": None,
                "valid": True,
            })
        return skus, {"source": "ssr_list", "path": path}

    if isinstance(found, dict):
        # skuMap 格式
        return _build_skus_from_map(found, [])

    return {}, {}


def _build_skus_from_map(sku_map: dict, sku_props: list) -> tuple:
    """从 skuMap 字典 + skuProps 列表构建标准 SKU 列表。

    这是策略 A/C 的共享逻辑。
    """
    import re as _re
    skus = []
    for key, val in sku_map.items():
        attrs = {}
        for part in key.split(";"):
            part = part.strip()
            if ":" in part:
                k, v = part.split(":", 1)
                attrs[k.strip()] = v.strip()
        if not attrs:
            continue

        stock = _extract_sku_stock(val)
        sku_id = val.get("skuId") if isinstance(val, dict) else None
        name = " / ".join(str(v) for v in attrs.values())
        is_valid = stock > 0
        skus.append({
            "sku_id": str(sku_id) if sku_id else "sku_" + _re.sub(r"\W", "_", key),
            "name": name,
            "attrs": attrs,
            "price_cny": 0.0,
            "weight_g": 0.0,
            "stock": stock,
            "cover_url": None,
            "valid": is_valid,
        })

    variants_raw = {"skuProps": sku_props, "skuMap": sku_map}
    return skus, variants_raw


def _split_spec_key(key: str, prop_names: list) -> dict:
    """把 skuInfoMap 的 key（规格组合名）转成 attrs 字典。

    - 多维度形如 '颜色:红;尺码:XL' → 按 ';' 拆分
    - 单维度（如 '短款黄牛皮【食指无缝款】'）→ 用第一个维度名（或默认'规格'）作 key
    """
    if not key:
        return {}
    # 中文冒号统一当分隔符处理
    norm = key.replace("：", ";")
    if ";" in norm or ":" in norm:
        attrs = {}
        for part in norm.replace(":", ";").split(";"):
            part = part.strip()
            if ":" in part:
                k, v = part.split(":", 1)
                attrs[k.strip()] = v.strip()
        if attrs:
            return attrs
    dim = prop_names[0] if prop_names else "规格"
    return {dim: key}


def _build_skus_from_sku_model(sku_model: dict) -> tuple:
    """从现代 1688 skuModel 对象构建标准 SKU 列表。

    真实结构（2026-08 实测 detail.1688.com）：
      skuModel = {
        skuProps: [{fid, prop:"规格型号", value:[{name, imageUrl}]}],   # 规格维度
        skuInfoMap: {规格组合名: {specId, specAttrs, price, canBookCount, skuId, ...}},  # SKU明细
        skuInfoMapOriginal / skuMapOriginal: 同上（不同字段名兜底）
      }

    产品原则（用户明确要求）：
      ★ price_cny / weight_g 一律不自动填，留 0 让用户手填真实进价/克重；
      ★ 只取规格名 + 库存等结构性信息。
    """
    import re as _re
    sku_props = sku_model.get("skuProps") or []
    if not isinstance(sku_props, list):
        sku_props = []

    # 收集规格维度名（用于多维度场景的 attrs key）
    prop_names = []
    for p in sku_props:
        if isinstance(p, dict) and p.get("prop"):
            prop_names.append(p["prop"])

    skus = []

    # ---- 合并 skuInfoMap + skuInfoMapOriginal（取并集，最大化 SKU 覆盖）----
    info_map = dict(sku_model.get("skuInfoMap") or {})
    info_map.update(sku_model.get("skuInfoMapOriginal") or {})
    if isinstance(info_map, dict):
        for key, val in info_map.items():
            if not isinstance(val, dict):
                continue
            name = (val.get("specAttrs") or val.get("specName") or key or "").strip()
            if not name:
                continue
            stock = _extract_sku_stock(val)
            sku_id = val.get("skuId") or val.get("id")
            attrs = _split_spec_key(key, prop_names)
            skus.append({
                "sku_id": str(sku_id) if sku_id else "sku_" + _re.sub(r"\W", "_", str(key)),
                "name": name,
                "attrs": attrs,
                "price_cny": 0.0,
                "weight_g": 0.0,
                "stock": stock,
                "cover_url": None,
                "valid": stock > 0,
            })

    # ---- 兜底：skuMapOriginal 数组 ----
    if not skus:
        orig = sku_model.get("skuMapOriginal")
        if isinstance(orig, list):
            for item in orig:
                if not isinstance(item, dict):
                    continue
                name = (item.get("specAttrs") or item.get("specName") or item.get("name") or "").strip()
                if not name:
                    continue
                stock = _extract_sku_stock(item)
                sku_id = item.get("skuId") or item.get("id")
                attrs = _split_spec_key(name, prop_names)
                skus.append({
                    "sku_id": str(sku_id) if sku_id else "sku_" + _re.sub(r"\W", "_", str(name)),
                    "name": name,
                    "attrs": attrs,
                    "price_cny": 0.0,
                    "weight_g": 0.0,
                    "stock": stock,
                    "cover_url": None,
                    "valid": stock > 0,
                })

    variants_raw = {"skuProps": sku_props, "source": "skuModel"}
    return skus, variants_raw


def _extract_main_images(html: str) -> list:
    """提取 1688 商品主图列表（返回完整 URL 数组，最多 20 张）。

    真实结构（2026-08 实测 detail.1688.com）：
      mainImage:     ["https://cbu01.alicdn.com/img/ibank/...", ...]   # 主图轮播（字符串数组）
      mainImageList: [{fullPathImageURI:"..."}, ...]                   # 主图列表（对象数组）
      imageList:     [{fullPathImageURI:"..."}, ...]                   # 商品图（兜底，含规格图）
    """
    import re as _re
    import json as _json

    def _try_array(anchor_re, url_key=None):
        m = _re.search(anchor_re, html)
        if not m:
            return []
        i = m.end()
        while i < len(html) and html[i] != '[':
            i += 1
        if i >= len(html):
            return []
        txt = _extract_balanced(html[i:])
        try:
            arr = _json.loads(txt)
        except Exception:
            return []
        if not isinstance(arr, list):
            return []
        out = []
        for item in arr:
            if isinstance(item, str) and item.startswith("http"):
                out.append(item)
            elif isinstance(item, dict):
                u = item.get(url_key) if url_key else (item.get("fullPathImageURI") or item.get("imageURI"))
                if u and u.startswith("http"):
                    out.append(u)
        return out

    urls = []
    urls += _try_array(r'mainImage["\']?\s*[:=]\s*\[', None)
    urls += _try_array(r'mainImageList["\']?\s*[:=]\s*\[', "fullPathImageURI")
    urls += _try_array(r'imageList["\']?\s*[:=]\s*\[', "fullPathImageURI")

    seen = set()
    uniq = []
    for u in urls:
        if u not in seen:
            seen.add(u)
            uniq.append(u)
    return uniq[:20]


def _extract_offer_id(url: str) -> str:
    """从 1688 商品 URL 中提取 offer ID。

    支持格式：
      - https://detail.1688.com/offer/1234567890.html
      - https://m.1688.com/offer/1234567890.html
      - https://page.1688.com/html/offer/xxx.html
    """
    import re as _re
    m = _re.search(r'/offer/(\d+)\.html', url)
    return m.group(1) if m else ""


async def _fetch_sku_from_api(offer_id: str, cookie: str = None) -> list:
    """调 1688 内部 API 获取 SKU 数据（HTML 解析全失败时的兜底策略）。

    1688 有多个内部接口可能返回 SKU 数据：
      1) PC 详情页 AJAX: /offer/price.json?offerId=xxx
      2) H5 移动端 API: h5api.m.1688.com/offer/offer_detail.json
      3) 价格接口: detail.1688.com/offer/xxx.htm 的异步数据

    返回标准 SKU 列表（同 _parse_1688_skus 格式），失败返回 []。
    """
    import json as _json

    if not offer_id:
        return []

    _UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    headers = {
        "User-Agent": _UA,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Referer": f"https://detail.1688.com/offer/{offer_id}.html",
        "Origin": "https://detail.1688.com",
    }
    if cookie:
        headers["Cookie"] = cookie

    # 尝试多个已知端点
    endpoints = [
        # 端点 1：PC 价格/AJAX 接口
        {
            "url": f"https://detail.1688.com/offer/price.json?offerId={offer_id}",
            "desc": "pc_price_json",
        },
        # 端点 2：H5 移动端 offer 详情
        {
            "url": f"https://h5api.m.1688.com/offer/offer_detail.json?offerId={offer_id}",
            "desc": "h5_offer_detail",
        },
        # 端点 3：SKU 列表接口
        {
            "url": f"https://detail.1688.com/offer/getSkuList.htm?offerId={offer_id}",
            "desc": "getSkuList",
        },
    ]

    for ep in endpoints:
        try:
            async with httpx.AsyncClient(timeout=15, headers=headers, follow_redirects=True) as client:
                resp = await client.get(ep["url"])
                if resp.status_code != 200:
                    continue

                data = resp.text.strip()
                # 有些接口返回 JSONP (callback({...}))
                if data.startswith('(') or data.startswith('{'):
                    try:
                        obj = _json.loads(data.lstrip('(').rstrip(')'))
                    except Exception:
                        continue
                elif 'callback' in data[:50]:
                    # JSONP 格式
                    try:
                        inner = _re.search(r'\((.*)\)$', data, _re.DOTALL)
                        if inner:
                            obj = _json.loads(inner.group(1))
                        else:
                            continue
                    except Exception:
                        continue
                else:
                    continue

                # 从返回对象中提取 SKU
                skus = _parse_api_response(obj)
                if skus:
                    return skus
        except Exception:
            continue

    return []


def _parse_api_response(obj) -> list:
    """从 1688 API 返回的 JSON 对象中提取 SKU 列表。

    不同端点的数据结构不同，递归搜索含 SKU 特征的节点。
    """
    import re as _re
    if not isinstance(obj, dict):
        return []

    # 常见的 1688 API 返回结构路径
    paths_to_try = [
        ["data", "skuList"],
        ["data", "skus"],
        ["data", "modelList"],
        ["data", "skuMap"],
        ["skuList"],
        ["skus"],
        ["modelList"],
        ["skuMap"],
        ["data", "priceInfo", "skuMap"],
        ["result", "skuList"],
        ["result", "skus"],
    ]

    for path in paths_to_try:
        node = obj
        ok = True
        for key in path:
            if isinstance(node, dict) and key in node:
                node = node[key]
            else:
                ok = False
                break
        if not ok or not node:
            continue

        # 找到了候选节点，尝试解析
        if isinstance(node, list):
            skus = []
            for item in node:
                if not isinstance(item, dict):
                    continue
                name = item.get("specValues") or item.get("name") or item.get("skuName") or item.get("specName") or ""
                attrs = item.get("attrs") or item.get("spec") or {}
                if isinstance(attrs, str):
                    try:
                        attrs = _json.loads(attrs)
                    except Exception:
                        attrs = {}
                if not attrs and name:
                    attrs = {"规格": name}
                can_book = int(item.get("canBookCount", 0) or item.get("stock", 0) or item.get("amount", 0) or 0)
                skus.append({
                    "sku_id": str(item.get("skuId") or item.get("id") or f"api_{len(skus)}"),
                    "name": name if isinstance(name, str) else " / ".join(str(v) for v in attrs.values()),
                    "attrs": attrs if isinstance(attrs, dict) else {},
                    "price_cny": 0.0,
                    "weight_g": 0.0,
                    "stock": can_book,
                    "cover_url": None,
                    "valid": can_book > 0,
                })
            if skus:
                return skus

        elif isinstance(node, dict):
            # skuMap 格式 {";颜色:红;": {...}}
            return _build_skus_from_map(node, [])[0]

    return []


def _estimate_price_from_title(title: str, keyword: str) -> float:
    """从标题无法推断真实进价，返回 0（不伪造价格，由上游明确标记缺失）。"""
    return 0.0


async def search_categories_for_scout(
    keyword: str, count: int = 5, category_id: str = "",
    use_real: bool = False, use_cookie: bool = False,
) -> List[dict]:
    """为选品引擎优化的搜索，返回包含体积数据的商品"""
    
    # 尝试Cookie采集
    if use_cookie and _cached_cookies:
        real_results = await search_1688_cookie_mode(keyword, 1)
        if real_results:
            from app.services.logistics_calculator import estimate_package_size
            pkg = estimate_package_size(keyword, 0.05)
            for item in real_results[:count]:
                if not item.get("weight_kg"):
                    item["weight_kg"] = pkg["estimated_weight_kg"]
                if not item.get("length_cm"):
                    item["length_cm"] = pkg["length_cm"]
                    item["width_cm"] = pkg["width_cm"]
                    item["height_cm"] = pkg["height_cm"]
                item["source"] = "1688真实(Cookie)"
            return real_results[:count]
    
    # 百度搜索
    if use_real:
        baidu_results = await _search_via_baidu(keyword, 1)
        if baidu_results:
            items = []
            for item in baidu_results[:count]:
                price = _estimate_price_from_title(item["title"], keyword)
                items.append({
                    "title": item["title"], "url": item.get("url", ""),
                    "price_cny": price, "supplier": "", "moq": "",
                    "sales": 0, "rating": 0, "weight_kg": 0, "length_cm": 0, "width_cm": 0, "height_cm": 0,
                    "keyword": keyword, "source": "百度搜索",
                })
            return items
    
    # 智能推理（含体积）
    items = generate_category_items(keyword, count=count, category_id=category_id)
    
    for i, item in enumerate(items):
        item["url"] = f"https://detail.1688.com/offer/{hash(item['title']) % 900000000 + 100000000:09d}.html"
        item["image"] = f"https://images.unsplash.com/photo-{1500000000 + hash(item['title']) % 9000000}?w=300&h=300&fit=crop"
        item["keyword"] = keyword
        item["source"] = "品类智能推理"
    
    return items


def _parse_pasted_json(raw: str) -> dict:
    """解析用户从 1688 详情页（或浏览器插件）粘贴的原始数据，提取 SKU/图片/标题。

    这是 100% 绕过反爬的采集通道：用户在真实浏览器里拿到完整数据后，
    复制成 JSON 粘进系统，我们只在服务端做解析，不发起任何对 1688 的请求。

    支持的输入格式（尽量容错）：
      - {"title":.., "skuModel":{..}, "mainImage":[..]}   # 本页书签工具的标准输出
      - {"skuProps":[..], "skuInfoMap":{..}, "mainImageList":[..]}
      - window.skuModel = {...}   # 控制台赋值语句
      - 纯数组 [[name, price], ...] 或 [{name, ...}, ...]
    """
    import re as _re
    import json as _json

    result = {
        "title": "", "skus": [], "images": [], "sku_count": 0,
        "variants": {}, "success": True, "_debug": {"source": "pasted_json"},
    }

    if not raw or not raw.strip():
        result["success"] = False
        result["error"] = "粘贴内容为空"
        return result

    text = raw.strip()

    # ---- 1) 容错提取 JSON ----
    data = None
    # 直接试
    try:
        data = _json.loads(text)
    except Exception:
        pass

    # 处理 "var x = {...}" / "window.x = {...}" 赋值语句
    if data is None:
        m = _re.search(r'=\s*(\{.*\})\s*$', text, _re.DOTALL)
        if m:
            try:
                data = _json.loads(m.group(1))
            except Exception:
                pass

    # 处理数组形式 [...]
    if data is None:
        try:
            arr = _json.loads(text)
            if isinstance(arr, list):
                data = {"__raw_array__": arr}
        except Exception:
            pass

    # 兜底：找第一个 { ... } 平衡括号
    if data is None:
        start = text.find('{')
        if start >= 0:
            depth = 0
            for i in range(start, len(text)):
                if text[i] == '{':
                    depth += 1
                elif text[i] == '}':
                    depth -= 1
                    if depth == 0:
                        try:
                            data = _json.loads(text[start:i + 1])
                        except Exception:
                            pass
                        break

    if data is None:
        result["success"] = False
        result["error"] = "无法解析粘贴内容，请确认是从 1688 详情页复制的标准 JSON（可点击本页「复制提取脚本」按钮获得书签工具一键复制）"
        return result

    # ---- 2) 提取标题 ----
    title = ""
    if isinstance(data, dict):
        title = data.get("title") or ""
    if title:
        title = _re.sub(r'\s*-\s*阿里巴巴.*$', '', title).strip()
    result["title"] = title

    # ---- 3) 提取 SKU ----
    sku_model = None
    if isinstance(data, dict):
        if isinstance(data.get("skuModel"), dict):
            sku_model = data["skuModel"]
        elif data.get("skuProps") is not None:
            sku_model = {
                "skuProps": data.get("skuProps") or [],
                "skuInfoMap": data.get("skuInfoMap") or {},
                "skuInfoMapOriginal": data.get("skuInfoMapOriginal") or {},
            }

    if sku_model:
        try:
            skus, variants = _build_skus_from_sku_model(sku_model)
            result["skus"] = skus
            result["variants"] = variants
        except Exception as e:
            result["_debug"]["sku_parse_error"] = str(e)[:120]
    elif isinstance(data, dict) and "__raw_array__" in data:
        arr = data["__raw_array__"]
        skus = []
        for i, item in enumerate(arr):
            if isinstance(item, dict):
                name = item.get("name") or item.get("specAttrs") or item.get("specName") or ""
                if not name:
                    continue
                skus.append({
                    "sku_id": str(item.get("skuId") or item.get("id") or f"sku_{i}"),
                    "name": name,
                    "attrs": {},
                    "price_cny": 0.0,
                    "weight_g": 0.0,
                    "stock": int(item.get("canBookCount") or item.get("stock") or 0),
                    "cover_url": None,
                    "valid": True,
                })
            elif isinstance(item, (list, tuple)) and item:
                skus.append({
                    "sku_id": f"sku_{i}",
                    "name": str(item[0]),
                    "attrs": {},
                    "price_cny": 0.0,
                    "weight_g": 0.0,
                    "stock": 0,
                    "cover_url": None,
                    "valid": True,
                })
        result["skus"] = skus

    # ---- 4) 提取图片 ----
    images = []
    if isinstance(data, dict):
        for key in ("mainImage", "mainImageList", "imageList", "images", "imageUrls"):
            v = data.get(key)
            if isinstance(v, list):
                for item in v:
                    if isinstance(item, str) and item.startswith("http"):
                        images.append(item)
                    elif isinstance(item, dict):
                        u = (item.get("fullPathImageURI") or item.get("imageURI") or
                             item.get("url") or item.get("imgUrl") or "")
                        if u and u.startswith("http"):
                            images.append(u)
    seen = set()
    uniq = []
    for u in images:
        if u not in seen:
            seen.add(u)
            uniq.append(u)
    result["images"] = uniq[:20]

    result["sku_count"] = len(result["skus"])
    result["_debug"]["strategy"] = "pasted"
    result["_debug"]["raw_keys"] = list(data.keys()) if isinstance(data, dict) else "array"
    return result
