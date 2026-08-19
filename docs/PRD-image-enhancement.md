# PRD: 图片展示与 AI Listing 图生成增强

> 版本: v1.1 | 作者: 许清楚(PM) | 日期: 2026-08-04（2026-08-19 修订）
> 需求来源: 大B哥
>
> ⚠️ **实现状态（2026-08-19）**：本文档写于 apimart 图生图时代。当前系统已**彻底去 apimart**，
> 生图统一走 **Opus (koozhan.com) `gpt-image-2` 纯文生图**（仅支持文生图，不支持参考图/图生图）。
> 文中涉及 nano-banana-ext / 参考图 / apimart 的描述为**历史设计**，以 `backend/app/routers/images.py`
> 与 `backend/app/services/opus_client.py` 的现状为准。参考图能力待 Opus 支持图生图后可再评估恢复。

---

## 一、问题陈述

### 现状痛点

大B哥从 1688 采集了一个指甲钳套装，系统存了 15 张图片 URL 到 `Product.images` 字段。但他遇到三个问题：

1. **看不到** — 采集到的图片在 popup 和商品列表里完全没有展示。Products.vue 的表格只有标题/价格/状态，没有缩略图。popup.html 只显示字段摘要，不显示图片。用户根本不知道采到了什么图。
2. **用不了** — `image_generator.py` 的 `generate_with_reference()` 方法支持 nano-banana-ext 图生图，但 `generate_listing_pack()` 只在第一张主图用了参考图，其余 4 张全是纯文生图。而且 ImageLab.vue 的参考图输入框是一个手动粘贴 URL 的文本框，用户没法从采集到的图片里选。
3. **调不了** — `build_listing_prompts()` 返回 5 个写死的 prompt 模板，没有风格预设、没有自定义入口。用户想要白底电商图/场景图/ins风格/极简风格，但目前只能用默认的"Professional e-commerce product hero shot"一套模板。

### 真实需求（剥离方案描述后）

大B哥的深层需求是：**用 1688 采集到的商品原图作为视觉参考，借助 AI 生成一组风格统一、符合 Ozon 平台要求的 listing 图片，且风格可控。**

他不是要一个"图片编辑器"，而是要一条从"采集原图 → 选参考图 → 选风格 → 生成 → OSS"的流水线。

---

## 二、竞品分析

### 直接竞品（跨境电商 ERP + AI 图片）

| 竞品 | 核心图片功能 | 优势 | 劣势(来自差评/分析) | 定价 |
|------|-------------|------|---------------------|------|
| 店小秘 | AI商品套图(一键生成白底主图+多角度+细节+尺寸+场景+竞品对比)；图片裂变(多背景/角度变体)；AI换背景；AI换色(SKU变体)；多语言标注 | 套图概念完整，一键出全套；适配多市场视觉偏好；180万卖家验证 | AI生成质量不稳定，复杂品类(服装)易出现瑕疵；高级功能需VIP；生成速度慢(单张30s+) | 基础免费，VIP 99-999元/月 |
| 妙手ERP | AI制作商品图(换场景/换模特)；智能消除水印/文字/logo；AI模特换脸换衣；批量处理 | 批量操作能力强；水印消除是刚需；110万卖家 | AI换模特效果偶尔不自然；图片翻译精度有限；依赖第三方AI模型，稳定性一般 | 基础免费，VIP 4.5元/店铺/月起 |
| CaptainAI | 视觉工厂(智能海报+视频生成)；场景化生成(输入关键词→自动设计俄罗斯本土场景)；竞品对比图自动生成(抓取竞品差评→打标签)；多风格适配(简约/复古/潮流)；A/B测试；版权溯源 | 俄罗斯本土化场景最深入；竞品差评驱动的视觉策略独特；原创版权保护 | 营销味偏重，实际功能与宣传可能有差距；价格不透明；新平台稳定性待验证 | 未公开，疑似SaaS订阅制 |

### 间接替代方案

| 方案 | 功能 | 适用场景 |
|------|------|----------|
| Photoshop / Canva 手动做图 | 完全自主控制 | 有设计能力的卖家，但效率极低 |
| Midjourney / Stable Diffusion | 文生图质量高，但无电商场景适配 | 需要自己写 prompt + 后期处理 |
| 1688 自带的主图下载 | 直接用原图 | 但原图有中文水印/中文标注，Ozon 上会违规 |

### 竞品关键洞察

1. **店小秘的"套图"概念值得借鉴** — 不是生成单张图，而是一键出全套（主图+细节+场景+卖点+包装），降低用户决策成本
2. **妙手的"水印消除"是刚需** — 1688 图片普遍带中文水印/中文文字标注，直接用会被 Ozon 判违规
3. **CaptainAI 的"俄罗斯本土场景"差异化最强** — 把商品P到莫斯科红场/贝加尔湖/俄式厨房，比通用场景更打动俄罗斯买家
4. **竞品都没做到的** — 用采集到的原图作为 AI 参考图进行风格迁移。店小秘和妙手都是"抠图换背景"模式，不是"参考图+prompt融合"模式。这是我们的技术差异点

---

## 三、我们的差异化定位

### 核心差异化：参考图驱动的风格迁移生成

| 维度 | 店小秘/妙手 | 我们(nano-banana-ext) |
|------|------------|----------------------|
| 生成模式 | 抠图 → 换背景（保留原图商品，替换环境） | 参考图 + prompt 融合生成（AI 理解商品特征后重新创作） |
| 输入 | 1张原图 | 1-2张参考图 + 商品信息 |
| 输出 | 变体图（同商品不同背景） | 全新创作图（可换角度/场景/风格） |
| 风格控制 | 预设模板，有限调节 | prompt 灵活可调 + 风格预设 + 参考强度可调 |
| 优势 | 商品还原度高 | 创意自由度高，可生成原图没有的角度/场景 |
| 劣势 | 只能换背景，不能创造新视角 | 商品细节还原度依赖 AI 理解力，可能失真 |

### 定位策略

不做"抠图换背景"（店小秘已做透），做"**参考图驱动的 AI listing 图创作**"：
- 用户从采集到的 15 张原图中选 1-2 张作为视觉参考
- AI 理解参考图的商品特征（形状/颜色/材质）
- 结合风格预设 + 商品信息，生成 5 张风格统一的 Ozon listing 图
- 风格可选：纯白底电商图 / 温馨家居场景 / 户外场景 / ins风格 / 极简 / 俄罗斯本土场景

---

## 四、目标用户

### 主要用户画像

**大B哥型卖家**
- 年龄: 28-40岁
- 职业: 跨境电商卖家（Ozon 平台）
- 场景: 从 1688 采集商品 → 需要快速生成合规 listing 图上架 Ozon
- 技术水平: 会用 ERP 工具，但不擅长 PS/设计，不懂 prompt 工程
- 核心诉求: "我选几张图，你帮我生成一套能用的 listing 图，别让我写英文 prompt"
- 痛点: 1688 原图有中文水印不能用；自己拍照成本高；找设计师太慢太贵

### 次要用户画像

**进阶卖家**
- 有一定 prompt 经验，想自定义风格
- 需求: "给我一个自定义 prompt 输入框，我自己写风格描述"
- 场景: 对特定品类有审美偏好，预设风格不够用

---

## 五、核心功能（RICE 排序）

| 功能 | Reach | Impact | Confidence | Effort | Score | MVP? |
|------|-------|--------|------------|--------|-------|------|
| F1: 采集图片展示（商品列表缩略图 + 详情页图库） | 10 | 3 | 100% | 2 | 15.0 | 是 |
| F2: 参考图选择交互（图库中点选 1-2 张设为参考） | 8 | 3 | 80% | 3 | 6.4 | 是 |
| F3: 风格预设系统（6 种预设 + 自定义） | 8 | 2 | 80% | 3 | 4.3 | 是 |
| F4: nano-banana-ext 参考图生成（5张listing，全部用参考图） | 8 | 3 | 80% | 4 | 4.8 | 是 |
| F5: 生成结果展示 + OSS 上传 + 一键回填 | 8 | 2 | 100% | 2 | 8.0 | 是 |
| F6: 参考强度(strength)滑块调节 | 5 | 1 | 80% | 1 | 4.0 | 否 |
| F7: 单张重新生成（不满意某张就重试） | 6 | 2 | 80% | 2 | 4.8 | 否 |
| F8: 水印/中文文字消除（预处理步骤） | 7 | 2 | 50% | 5 | 1.4 | 否 |
| F9: 俄罗斯本土场景预设扩展包 | 4 | 2 | 50% | 2 | 2.0 | 否 |
| F10: A/B 多版本生成 + 对比 | 3 | 1 | 50% | 4 | 0.38 | 否 |

> RICE Score = (Reach x Impact x Confidence) / Effort
> MVP = Score 排名前 5 的功能

---

## 六、MVP 范围

MVP 包含 F1-F5，覆盖完整用户流程：**看图 → 选图 → 选风格 → 生成 → 上传OSS**

### F1: 采集图片展示

#### F1-A: 商品列表缩略图（Products.vue）

**当前问题**: Products.vue 表格的"商品信息"列只有标题文字，没有图片。

**方案**: 在"商品信息"列左侧加一个 48x48 缩略图，取 `p.images[0]`。

**验收标准**:
- Given 商品有 images 字段且非空, When 用户打开商品列表, Then 每行左侧显示 48x48 圆角缩略图
- Given 商品 images 为空或 null, When 用户打开商品列表, Then 显示占位图（灰色方块 + 图片图标）
- Given 1688 图片有防盗链, When 图片加载失败, Then 显示占位图，不显示裂图
- Given 缩略图, When 用户鼠标悬停, Then 显示更大预览（200x200）+ 图片总数标注"15张"

**技术要点**:
- `<img>` 标签加 `referrerpolicy="no-referrer"` 绕过 1688 防盗链
- `@error` 事件回退到占位图
- 缩略图用 CSS `object-fit: cover` + `border-radius: 8px`

#### F1-B: Popup 图片预览（popup.html）

**当前问题**: popup.html 采集后只显示字段摘要，不显示图片。

**方案**: 在"采集信息"区块下方新增"采集图片"区块，显示前 6 张缩略图（3x2 网格），底部"共 N 张"标注。

**验收标准**:
- Given 采集成功且 images 非空, When popup 显示详情视图, Then "采集信息"下方显示 3x2 图片网格
- Given 图片数量 > 6, When 网格底部显示, Then 标注"共 15 张，已显示前 6 张"
- Given 图片数量 = 0, When 采集完成, Then 显示"未采集到图片"提示
- Given 用户点击某张缩略图, When 图片打开, Then 在新标签页打开原图

#### F1-C: 商品详情图库（新增 ProductDetail 弹窗/抽屉）

**当前问题**: 没有商品详情页，用户看不到完整图片列表。

**方案**: Products.vue 点击商品标题 → 弹出侧边抽屉(Drawer)，展示完整信息 + 图片图库。

**图库布局**:
```
┌─────────────────────────────────────┐
│  商品详情                              │
├─────────────────────────────────────┤
│  [基本信息] 标题/价格/状态/类目...       │
├─────────────────────────────────────┤
│  采集图片 (15张)          [全选]       │
│  ┌──┐┌──┐┌──┐┌──┐┌──┐               │
│  │  ││  ││  ││  ││  │  ← 可点选      │
│  └──┘└──┘└──┘└──┘└──┘               │
│  ┌──┐┌──┐┌──┐┌──┐┌──┐               │
│  │  ││  ││  ││  ││  │               │
│  └──┘└──┘└──┘└──┘└──┘               │
│  ┌──┐┌──┐┌──┐┌──┐┌──┐               │
│  │  ││  ││  ││  ││  │               │
│  └──┘└──┘└──┘└──┘└──┘               │
│                                      │
│  已选 2 张作为参考图                   │
│  [生成 Listing 图]                    │
├─────────────────────────────────────┤
│  生成图片 (0张)                       │
│  (空状态: 暂无生成图片)                │
└─────────────────────────────────────┘
```

**验收标准**:
- Given 用户点击商品标题, When 抽屉打开, Then 显示完整商品信息 + 采集图片图库
- Given 图库中图片, When 用户点击图片, Then 图片高亮选中(蓝色边框)，可多选(最多2张)
- Given 已选 2 张, When 用户点击第 3 张, Then 提示"最多选择 2 张参考图"，不选中
- Given 用户再次点击已选图片, When 取消选中, Then 边框恢复
- Given 选中至少 1 张参考图, When 底部按钮状态, Then "生成 Listing 图"按钮可用

---

### F2: 参考图选择交互

**当前问题**: ImageLab.vue 的参考图输入是一个手动粘贴 URL 的文本框。

**方案**: F1-C 图库中的点选交互即为参考图选择入口。选中后点击"生成 Listing 图"进入生成配置面板。

**交互流程**:
```
图库点选参考图(1-2张)
       ↓
点击"生成 Listing 图"
       ↓
弹出生成配置面板(风格选择 + 参数调节)
       ↓
确认生成 → 调后端 API → 展示进度
       ↓
生成结果展示在"生成图片"区域
       ↓
用户满意 → 上传 OSS → 回填到商品
```

**验收标准**:
- Given 用户在图库选中 1-2 张参考图, When 点击"生成 Listing 图", Then 弹出生成配置面板
- Given 用户未选任何参考图, When 点击"生成 Listing 图", Then 提示"请先选择至少 1 张参考图"
- Given 生成配置面板, When 用户确认, Then 发送请求包含: product_id, reference_urls[], style_preset, custom_prompt

---

### F3: 风格预设系统

**当前问题**: `build_listing_prompts()` 返回 5 个写死的 prompt，无风格选择。

**方案**: 设计 6 种预设风格 + 1 种自定义，每种风格是一段可复用的 prompt 片段，拼接到基础 prompt 中。

#### 预设风格定义

| 风格ID | 风格名 | prompt 片段(英文) | 适用品类 | 参考强度建议 |
|--------|--------|-------------------|----------|-------------|
| `white_bg` | 纯白底电商图 | `Pure white background (#FFFFFF), soft studio lighting from top, centered composition, high clarity, sharp focus, 4K, photo-realistic, commercial product photography, no text, no watermark` | 全品类(主图必备) | 0.4 |
| `scene_warm` | 温馨家居场景 | `Warm natural lighting, cozy home environment, modern interior background, lifestyle photography, shallow depth of field, 4K, photo-realistic` | 家居/厨具/日用品 | 0.5 |
| `scene_outdoor` | 户外自然场景 | `Outdoor natural lighting, lifestyle scene in nature, environmental context, golden hour, 4K photography, cinematic` | 户外/运动/工具 | 0.5 |
| `ins_style` | Instagram 风格 | `Instagram-style aesthetic, warm tones, flat lay composition, trendy, social media photography, aesthetic color grading, 4K` | 美妆/饰品/时尚 | 0.6 |
| `minimal` | 极简高级感 | `Minimalist composition, clean neutral background (light gray), negative space, soft shadows, premium feel, high-end product photography, 4K` | 3C/高端/数码 | 0.4 |
| `russian_local` | 俄罗斯本土场景 | `Russian local scene, winter atmosphere, Moscow or Saint Petersburg context, culturally relevant setting, snow or cozy interior, 4K photography` | 俄罗斯市场特化 | 0.5 |
| `custom` | 自定义 | (用户输入) | 高级用户 | 0.5 |

#### Listing 5 张图的默认风格分配

| 序号 | 角色 | 默认风格 | 可否更改 |
|------|------|----------|----------|
| 1 | 主图(Hero) | `white_bg` | 可改为其他 |
| 2 | 场景图(Lifestyle) | `scene_warm` | 可改为其他 |
| 3 | 卖点图(Feature) | `infographic`(内置) | 否(信息图固定风格) |
| 4 | 细节图(Detail) | `minimal` | 可改为其他 |
| 5 | 包装图(Package) | `white_bg` | 可改为其他 |

> 注意: 卖点图(Feature)是信息图风格，不适合用参考图风格迁移，固定用文生图。

#### 生成配置面板 UI

```
┌──────────────────────────────────────┐
│  生成 Listing 图                       │
├──────────────────────────────────────┤
│  参考图 (已选 2 张)                     │
│  [缩略图1] [缩略图2]   [重新选择]        │
├──────────────────────────────────────┤
│  风格预设                              │
│  ┌─────┐┌─────┐┌─────┐               │
│  │白底  ││家居  ││户外  │  ← 单选      │
│  │ ✓   ││     ││     │               │
│  └─────┘└─────┘└─────┘               │
│  ┌─────┐┌─────┐┌─────┐               │
│  │ins  ││极简  ││俄式  │              │
│  │     ││     ││     │               │
│  └─────┘└─────┘└─────┘               │
│  ┌─────┐                              │
│  │自定义│  prompt: [____________]      │
│  └─────┘                              │
├──────────────────────────────────────┤
│  高级选项(默认折叠)                     │
│  参考强度: [====●======] 0.5           │
│  尺寸: [1024x1024 ▾]                   │
├──────────────────────────────────────┤
│           [取消]  [开始生成(约2分钟)]    │
└──────────────────────────────────────┘
```

**验收标准**:
- Given 生成配置面板, When 用户打开, Then 默认选中"纯白底电商图"风格
- Given 用户选中"自定义", When 自定义输入框出现, Then 用户可输入自定义 prompt 片段
- Given 用户选中某个预设风格, When 鼠标悬停, Then 显示该风格的简要说明和适用品类
- Given 风格已选, When 用户点击"开始生成", Then 发送请求到后端

---

### F4: nano-banana-ext 参考图生成

**当前问题**: `generate_listing_pack()` 只在第一张图用参考图，其余 4 张纯文生图。

**方案**: 修改 `generate_listing_pack()` 方法，支持为所有图片使用参考图 + 风格预设。

#### 后端 API 变更

**新增 API: `POST /api/images/generate-listing-v2`**

请求体:
```json
{
  "product_id": 123,
  "reference_urls": ["https://cbu01.alicdn.com/xxx.jpg", "https://cbu01.alicdn.com/yyy.jpg"],
  "style_preset": "white_bg",
  "custom_prompt": "",
  "strength": 0.5,
  "size": "1024x1024"
}
```

响应体:
```json
{
  "success": true,
  "images": [
    {
      "role": "hero",
      "url": "https://...",
      "prompt": "Professional e-commerce product hero shot of...",
      "model": "nano-banana-ext",
      "used_reference": true
    },
    ...
  ]
}
```

#### 后端逻辑变更

**`build_listing_prompts()` 改造为 `build_listing_prompts_v2()`**:

```python
def build_listing_prompts_v2(
    title_cn: str,
    title_ru: str,
    description_ru: str,
    category_hint: str = "",
    style_preset: str = "white_bg",
    custom_prompt: str = "",
) -> List[Dict]:
    """构造 5 张 listing 图片的 prompt（支持风格预设）"""

    # 风格片段
    style_fragments = {
        "white_bg": "Pure white background (#FFFFFF), soft studio lighting, centered composition, high clarity, 4K, photo-realistic, commercial product photography, no text, no watermark",
        "scene_warm": "Warm natural lighting, cozy home environment, modern interior background, lifestyle photography, shallow depth of field, 4K, photo-realistic",
        "scene_outdoor": "Outdoor natural lighting, lifestyle scene in nature, environmental context, golden hour, 4K photography, cinematic",
        "ins_style": "Instagram-style aesthetic, warm tones, flat lay composition, trendy, social media photography, aesthetic color grading, 4K",
        "minimal": "Minimalist composition, clean neutral background (light gray), negative space, soft shadows, premium feel, high-end product photography, 4K",
        "russian_local": "Russian local scene, winter atmosphere, Moscow or Saint Petersburg context, culturally relevant setting, 4K photography",
    }

    style = custom_prompt if style_preset == "custom" and custom_prompt else style_fragments.get(style_preset, style_fragments["white_bg"])
    product_name = title_ru or title_cn
    desc_clean = (description_ru or "").replace("\n", " ")[:300]

    return [
        {
            "role": "hero",
            "prompt": f"Professional e-commerce product hero shot of {product_name}. {style}. Key features: {desc_clean}. {category_hint}",
            "use_reference": True,
        },
        {
            "role": "lifestyle",
            "prompt": f"Lifestyle scene showing {product_name} in real use. {style}. Person using the product casually. 4K, photo-realistic.",
            "use_reference": True,
        },
        {
            "role": "feature",
            "prompt": f"Feature highlight illustration for {product_name}. Split layout: left side shows product, right side shows 3 key benefits with icons. Modern infographic style, bold colors, clear typography. Based on: {desc_clean[:200]}. 4K, vector style, commercial design.",
            "use_reference": False,  # 信息图不用参考图
        },
        {
            "role": "detail",
            "prompt": f"Close-up macro shot of {product_name} material and craftsmanship details. Sharp focus on texture, stitching, edges. {style}. 4K, photo-realistic.",
            "use_reference": True,
        },
        {
            "role": "package",
            "prompt": f"Package contents display for {product_name}. Floating composition showing the product, accessories, manual, and packaging box. {style}. 4K, commercial product photography.",
            "use_reference": True,
        },
    ]
```

**`generate_listing_pack()` 改造**:

```python
async def generate_listing_pack_v2(
    self,
    product_title_cn: str,
    product_title_ru: str,
    product_description_ru: str,
    category_hint: str = "",
    reference_urls: Optional[List[str]] = None,
    style_preset: str = "white_bg",
    custom_prompt: str = "",
    strength: float = 0.5,
    n_images: int = 5,
) -> List[Dict]:
    """生成一组 listing 图片（v2: 支持参考图 + 风格预设）"""

    prompts = build_listing_prompts_v2(
        title_cn=product_title_cn,
        title_ru=product_title_ru,
        description_ru=product_description_ru,
        category_hint=category_hint,
        style_preset=style_preset,
        custom_prompt=custom_prompt,
    )

    async def gen_one(i: int, p: Dict) -> Dict:
        try:
            if reference_urls and p.get("use_reference", True):
                # 用参考图生成（nano-banana-ext 图生图）
                images = await self.generate_with_reference(
                    prompt=p["prompt"],
                    reference_urls=reference_urls,
                    model="nano-banana-ext",
                    n=1,
                    size="1024x1024",
                    strength=strength,
                )
            else:
                # 纯文生图（信息图等）
                images = await self.generate_text_to_image(
                    prompt=p["prompt"],
                    model="nano-banana-ext",
                    n=1,
                    size="1024x1024",
                )

            if images:
                return {
                    "role": p["role"],
                    "prompt": p["prompt"],
                    "image": images[0],
                    "used_reference": p.get("use_reference", True) and bool(reference_urls),
                }
            return {"role": p["role"], "prompt": p["prompt"], "error": "生成返回空"}
        except Exception as e:
            logger.error(f"生成第 {i+1} 张图失败: {e}")
            return {"role": p["role"], "prompt": p["prompt"], "error": str(e)}

    tasks = [gen_one(i, p) for i, p in enumerate(prompts)]
    results = await asyncio.gather(*tasks)
    return results
```

**验收标准**:
- Given 请求包含 reference_urls 且 style_preset="white_bg", When 调用 generate-listing-v2, Then 4 张图(hero/lifestyle/detail/package)用 nano-banana-ext 图生图，1 张(feature)用文生图
- Given 请求 style_preset="custom" 且 custom_prompt 非空, When 生成, Then 使用用户自定义 prompt 片段
- Given 请求未提供 reference_urls, When 生成, Then 5 张全部用文生图（兼容旧流程）
- Given nano-banana-ext 生成失败, When fallback 触发, Then 用 gpt-image-2 重试（现有 fallback 逻辑保留）
- Given 5 张图并行生成, When 全部完成, Then 返回结果数组，每项含 role/url/prompt/used_reference

---

### F5: 生成结果展示 + OSS 上传 + 回填

**方案**: 生成完成后，结果显示在商品详情抽屉的"生成图片"区域，支持上传 OSS + 回填到商品。

**结果展示布局**:
```
┌──────────────────────────────────────┐
│  生成图片 (5张)         [上传全部到OSS]  │
├──────────────────────────────────────┤
│  #1 主图 (白底)  used_reference: 是    │
│  ┌──────────┐                        │
│  │          │  [上传OSS] [设为主图]     │
│  │   图片   │  [重新生成] [下载]        │
│  │          │                        │
│  └──────────┘                        │
│  prompt: "Professional e-commerce..." │
├──────────────────────────────────────┤
│  #2 场景图 (家居)  used_reference: 是   │
│  ┌──────────┐                        │
│  │          │  [上传OSS] [设为主图]     │
│  │   图片   │  [重新生成] [下载]        │
│  │          │                        │
│  └──────────┘                        │
├──────────────────────────────────────┤
│  ...（#3 卖点图 / #4 细节图 / #5 包装图）│
└──────────────────────────────────────┘
```

**验收标准**:
- Given 5 张图生成完成, When 结果区域渲染, Then 显示 5 张图卡片，按角色顺序排列
- Given 每张图卡片, When 用户查看, Then 显示: 缩略图/角色名/风格名/是否用了参考图/prompt(可展开)
- Given 用户点击"上传全部到OSS", When 上传完成, Then 每张图显示 OSS 公网 URL + 复制按钮
- Given 用户点击某张图的"设为主图", When 操作完成, Then 该图 URL 写入 Product.images[0]，原图片下移
- Given OSS 上传完成, When 用户查看商品列表, Then 缩略图更新为新生成的图

---

## 七、完整用户流程

```
大B哥打开 1688 详情页
    │
    ▼
插件采集 → extractors.js 提取 15 张图片 URL
    │
    ▼
popup.html 显示采集摘要 + 3x2 图片预览 ◄── F1-B
    │
    ▼
点击"一键导入" → 图片 URL 存入 Product.images
    │
    ▼
大B哥打开商品列表(Products.vue)
    │
    ▼
看到每行有缩略图 + "15张"标注 ◄── F1-A
    │
    ▼
点击商品标题 → 侧边抽屉打开 ◄── F1-C
    │
    ▼
看到完整图库(15张采集图 + 0张生成图)
    │
    ▼
点选 2 张参考图 → 蓝色边框高亮 ◄── F2
    │
    ▼
点击"生成 Listing 图" → 弹出生成配置面板 ◄── F3
    │
    ▼
选择"纯白底电商图"风格 → 点击"开始生成"
    │
    ▼
后端: generate_listing_pack_v2() ◄── F4
  ├─ #1 主图: nano-banana-ext 图生图(strength=0.4)
  ├─ #2 场景图: nano-banana-ext 图生图(strength=0.5)
  ├─ #3 卖点图: nano-banana-ext 文生图(信息图)
  ├─ #4 细节图: nano-banana-ext 图生图(strength=0.5)
  └─ #5 包装图: nano-banana-ext 图生图(strength=0.4)
    │
    ▼
5张图返回 → 显示在"生成图片"区域 ◄── F5
    │
    ▼
大B哥查看效果 → 满意 → "上传全部到OSS"
    │
    ▼
获得 5 个 OSS 公网 URL → 可复制/回填到商品
    │
    ▼
点击 #1 主图的"设为主图" → Product.images[0] 更新
    │
    ▼
回到商品列表 → 缩略图已更新为 AI 生成的主图
```

---

## 八、数据模型变更

### Product 表新增字段

```sql
-- 无需新增表，只需扩展 images 字段的 JSON 结构

-- 旧结构: images = ["url1", "url2", ...]
-- 新结构: images = [
--   {"url": "https://...", "source": "1688", "type": "original"},
--   {"url": "https://...", "source": "ai", "type": "hero", "style": "white_bg", "oss_url": "https://oss..."},
--   {"url": "https://...", "source": "ai", "type": "lifestyle", "style": "scene_warm", "oss_url": "https://oss..."},
--   ...
-- ]

-- 兼容策略: 读取时如果元素是字符串，自动转为 {"url": str, "source": "1688", "type": "original"}
```

> 注意: 不破坏现有数据。旧数据(纯字符串数组)在读取时做兼容转换，新数据用对象数组。

### 新增表: image_generation_records (可选，用于记录生成历史)

```sql
CREATE TABLE image_generation_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER REFERENCES products(id),
    reference_urls JSON,          -- 使用的参考图 URL
    style_preset VARCHAR(50),     -- 风格预设
    custom_prompt TEXT,           -- 自定义 prompt
    strength FLOAT,               -- 参考强度
    model VARCHAR(50),            -- 使用的模型
    result_urls JSON,             -- 生成的图片 URL
    status VARCHAR(30),           -- pending/success/failed
    error_message TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);
```

> 此表为 P2 优先级，MVP 阶段可以不建表，生成结果直接存在内存/前端。后续需要生成历史时再建。

---

## 九、API 设计

### 新增 API

| 方法 | 路径 | 说明 | 优先级 |
|------|------|------|--------|
| POST | `/api/images/generate-listing-v2` | 参考图+风格预设生成5张listing图 | P0 |
| GET | `/api/products/{id}/images` | 获取商品的所有图片(采集+生成) | P0 |
| POST | `/api/products/{id}/images/set-main` | 设置某张图为商品主图 | P1 |
| POST | `/api/images/upload` | 上传图片到OSS(已有，复用) | P0 |
| POST | `/api/images/regenerate-single` | 重新生成单张图 | P2 |

### `POST /api/images/generate-listing-v2` 详细设计

**请求**:
```json
{
  "product_id": 123,
  "reference_urls": ["https://cbu01.alicdn.com/xxx.jpg"],
  "style_preset": "white_bg",
  "custom_prompt": "",
  "strength": 0.5,
  "size": "1024x1024"
}
```

**响应(成功)**:
```json
{
  "success": true,
  "images": [
    {
      "role": "hero",
      "url": "https://oss.example.com/listing/gen-xxx.png",
      "prompt": "Professional e-commerce product hero shot of ...",
      "model": "nano-banana-ext",
      "used_reference": true,
      "fallback": null
    },
    {
      "role": "feature",
      "url": "https://oss.example.com/listing/gen-yyy.png",
      "prompt": "Feature highlight illustration for ...",
      "model": "gpt-image-2",
      "used_reference": false,
      "fallback": "gpt-image-2"
    }
  ],
  "duration_seconds": 45.3
}
```

**响应(部分失败)**:
```json
{
  "success": true,
  "images": [
    {"role": "hero", "url": "...", "used_reference": true},
    {"role": "lifestyle", "url": "...", "used_reference": true},
    {"role": "feature", "error": "生成失败: timeout"},
    {"role": "detail", "url": "...", "used_reference": true},
    {"role": "package", "url": "...", "used_reference": true}
  ],
  "duration_seconds": 38.1,
  "partial_failure": true
}
```

---

## 十、非功能需求

| 类别 | 要求 | 优先级 |
|------|------|--------|
| 性能 | 5 张图并行生成，总耗时 < 90s（p95）；单张图生成 < 30s | P0 |
| 可用性 | nano-banana-ext 失败时自动 fallback 到 gpt-image-2（现有逻辑保留） | P0 |
| 兼容性 | 旧数据(images 为字符串数组)读取时自动兼容转换，不报错 | P0 |
| 图片防盗链 | 1688 图片展示时加 `referrerpolicy="no-referrer"`；如仍被拦截，提供"代理转发"选项 | P0 |
| 并发限制 | 同一用户同时只允许一个生成任务（防止 credits 消耗过快） | P1 |
| 成本控制 | 每次生成 5 张图约消耗 0.4-0.5 credits；前端显示预估消耗 | P1 |
| 图标方案 | 统一 SVG 图标库（具体由架构师按项目选型锁定，不预设具体库） | P0 |

---

## 十一、边界条件

| 场景 | 处理方式 |
|------|----------|
| 采集图片为空(0张) | 图库显示"未采集到图片"空状态；"生成 Listing 图"按钮禁用，提示"请先采集商品图片" |
| 采集图片只有 1 张 | 可选为参考图；提示"建议选择商品主体清晰的图片作为参考" |
| 参考图 URL 失效(403/404) | 生成前预检参考图可达性；不可达时提示"参考图无法访问，请重新选择" |
| 生成全部失败 | 返回错误 + 建议检查 Opus API Key 余额（koozhan.com） |
| 部分图生成成功，部分失败 | 返回部分成功结果，失败图显示"生成失败 - [重试]"按钮 |
| OSS 未配置 | "上传到OSS"按钮禁用，提示"请先在设置中配置阿里 OSS" |
| 网络超时(>5分钟) | 前端显示"生成超时，请重试"；后端任务超时自动取消 |
| 用户切换页面/关闭抽屉 | 生成任务在后台继续，完成后通过通知提示用户 |
| 生成结果含 NSFW 内容 | Opus 模型侧安全过滤；如返回错误，提示"内容安全检查未通过，请调整 prompt" |

---

## 十二、埋点方案

| 事件 | 触发时机 | 属性 |
|------|----------|------|
| `product_images_viewed` | 用户打开商品详情抽屉 | product_id, image_count |
| `reference_image_selected` | 用户选中参考图 | product_id, selected_count, image_indices |
| `listing_generate_clicked` | 用户点击"开始生成" | product_id, style_preset, has_custom_prompt, reference_count |
| `listing_generate_completed` | 生成完成 | product_id, success_count, failed_count, duration_seconds, model_used |
| `listing_generate_failed` | 生成失败 | product_id, error_type, error_message |
| `oss_upload_clicked` | 用户点击上传到OSS | product_id, image_count |
| `set_main_image_clicked` | 用户点击"设为主图" | product_id, image_role |

---

## 十三、Backlog（MVP 后迭代）

### F6: 参考强度(strength)滑块
- 用户可调节参考图的影响程度(0.1-0.9)
- 滑块旁显示实时说明："0.3=轻微参考 / 0.5=均衡 / 0.7=高度还原"
- Effort: 1 人月

### F7: 单张重新生成
- 对不满意的某张图单独重新生成
- 可换风格/prompt，不影响其他图
- Effort: 2 人月

### F8: 水印/中文文字消除
- 借鉴妙手的"智能消除图片元素"功能
- 采集图片预处理：自动检测并消除中文水印/文字标注
- 可用 OCR 识别 + inpainting 模型
- Effort: 5 人月

### F9: 俄罗斯本土场景扩展包
- 借鉴 CaptainAI 的俄罗斯本土化场景
- 新增预设: 莫斯科红场/贝加尔湖/俄式厨房/冬季雪景/圣彼得堡街道
- 每个预设附带场景描述 + 推荐品类
- Effort: 2 人月

### F10: A/B 多版本生成
- 同一角色生成 2-3 个版本
- 用户对比选择最佳
- 记录选择数据用于优化 prompt
- Effort: 4 人月

### F11: 竞品差评驱动卖点图
- 借鉴 CaptainAI: 抓取竞品差评关键词
- 自动生成"对比优势"卖点图（如竞品差评"容易掉漆"→ 我们的图标注"加厚防掉漆"）
- Effort: 6 人月

---

## 十四、给架构师的技术要点

1. **`generate_listing_pack_v2()` 改造重点**: 4 张图用 `generate_with_reference()`，1 张(feature)用 `generate_text_to_image()`。现有并行逻辑(`asyncio.gather`)保留。

2. **1688 图片防盗链**: 前端 `<img>` 加 `referrerpolicy="no-referrer"`。如果仍被拦截，后端新增代理接口 `GET /api/images/proxy?url=xxx`，服务端下载后返回(加 cache)。

3. **images 字段兼容**: 后端序列化时检测 `images` 元素类型——字符串自动包装为 `{"url": str, "source": "1688", "type": "original"}`。

4. **生成结果存储**: MVP 阶段生成结果不持久化（前端内存），用户上传 OSS 后才存入 `Product.images`。后续如需生成历史，再建 `image_generation_records` 表。

5. **并发控制**: 后端用内存锁(或 Redis)限制同一 user_id 同时只能有一个 generate-listing-v2 任务。

6. **前端组件拆分**: 新建 `ProductImageGallery.vue`(图库组件) + `ListingGeneratePanel.vue`(生成配置面板) + `GeneratedImageCard.vue`(结果卡片)。嵌入 Products.vue 的抽屉中。

---

## 十五、给设计师的 UI 要点

1. **整体风格**: 沿用现有暗色主题(`#0f1923` 背景 / `#4fc3f7` 主色 / `#1e2d3d` 边框)，与 Products.vue 和 ImageLab.vue 保持一致。

2. **图库网格**: `grid-template-columns: repeat(auto-fill, minmax(120px, 1fr))`，每张图 `aspect-ratio: 1`，圆角 `8px`。

3. **参考图选中态**: 蓝色边框(`2px solid #4fc3f7`) + 右上角勾选标记(对勾图标) + 半透明蓝色遮罩(`rgba(79,195,247,0.15)`)。

4. **风格预设卡片**: 类似现有 mode-tab 样式，每个卡片含图标 + 名称，选中态 `border-color: #4fc3f7` + `background: rgba(79,195,247,0.15)`。禁止使用紫色到粉色渐变方案。禁止使用 emoji 作为功能图标，用文字描述图标(如"白底图标"/"家居图标"/"户外图标")。

5. **生成进度**: 5 个进度条横向排列，每个对应一个角色(hero/lifestyle/feature/detail/package)，状态: pending→processing→done/failed。

6. **侧边抽屉(Drawer)**: 从右侧滑入，宽度 `min(640px, 90vw)`，带遮罩层 `rgba(0,0,0,0.6)`。

7. **图标说明**: 所有图标用统一 SVG 图标库(具体库由架构师选型锁定)。风格预设卡片的图标用文字描述:
   - white_bg → "纯白色方块图标"
   - scene_warm → "房屋轮廓图标"
   - scene_outdoor → "山峦太阳图标"
   - ins_style → "相机方框图标"
   - minimal → "简约线条图标"
   - russian_local → "雪花洋葱顶图标"
