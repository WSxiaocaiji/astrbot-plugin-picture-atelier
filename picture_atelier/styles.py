"""出图参数与工作流构造（v0.2.0）。

核心思路：**复刻她现役那条 ComfyUI 管线**，再在上面做「可调档位」。
现役管线（读自 companion 的 runtime\\extensions\\image\\config.json）：
    waiIllustriousSDXL_v170
    + LoraLoader(xy_final.safetensors, strength 0.5)
    + ConditioningCombine(node6 用户提示词, node10 画师串+外貌锚定)
    + node7 长负面词
    + KSampler(steps 32, cfg 6.0, euler_ancestral, normal)

本插件在它之上增加三个自由度：
    画师串（artist）  叠在锚定串前面，改变整体质感
    比例（aspect）    竖图 832x1216 / 方图 1024x1024 / 横图 1216x832
    画质档（quality） standard 原图 / 2k 长边 2048 / 4k 长边 3840（4x-UltraSharp 放大）
"""

CKPT = "waiIllustriousSDXL_v170.safetensors"
LORA = "xy_final.safetensors"
LORA_STRENGTH = 0.5

# node 10：画师串 + 外貌锚定（她固定的那一长串，原样复刻）
# 质量词：每张都会带，跟身份无关。
QUALITY_TAGS = "masterpiece, best quality, newest, absurdres, highres, very awa"

# 身份锚定：小元本人的外貌描述。这一段是「不管提示词写什么都强行带上」的，
# 所以想画别的角色时必须关掉或改写它（控制台「身份锚定」卡）。
ANCHOR_IDENTITY = (
    "1girl, solo, young adult, adult, tall female, medium breasts, long legs, slim waist, "
    "blue hair, gradient hair, very long hair, wavy hair, ahoge, fin ears, blue eyes, "
    "maid, maid headdress, white apron, blue bow, blue gemstone brooch, thighhighs, "
    "tail, fluke"
)

# 兼容旧引用：完整锚定串 = 质量词 + 身份描述
ANCHOR = QUALITY_TAGS + ", " + ANCHOR_IDENTITY

# 特征保真：尾巴/鳍耳被画丢时，勾「保留鲸尾与鳍耳」会把这串前置到提示词。
# 只用无歧义词（cetacean tail / fluke / tail fin）；不要写 whale tail——那在 danbooru 上是「丁字裤背影」。
# 别跟构图词（from behind 等）一起用，会把姿势带偏。
TRAIT_BOOST = "(cetacean tail, fluke, tail fin:1.15), (fin ears:1.1), "

# 去重：提示词里已经写了尾巴/耳朵相关词时，就别再叠一遍（避免 1.15×1.15 的重复加权）。
TRAIT_TAIL_KEYS = ("cetacean tail", "cetacean", "fluke", "tail fin", "tailfin", "whale tail", "fish tail", "mermaid tail")
TRAIT_EAR_KEYS = ("fin ears", "fin-ears", "fin ear", "whale fin ears", "webbed ears", "ear fins")


def boost_for_prompt(prompt: str) -> str:
    """按提示词内容返回需要补的强化串；已经有了的部分不重复加。"""
    p = (prompt or "").lower()
    parts = []
    if not any(k in p for k in TRAIT_TAIL_KEYS):
        parts.append("(cetacean tail, fluke, tail fin:1.15)")
    if not any(k in p for k in TRAIT_EAR_KEYS):
        parts.append("(fin ears:1.1)")
    return ", ".join(parts) + ", " if parts else ""

# node 7：她固定的长负面词（原样复刻，别乱删——里面全是防止跑偏的约束）
NEGATIVE = (
    "worst quality, old, early, low quality, lowres, signature, username, bad id, "
    "bad twitter id, english commentary, logo, bad hands, mutated hands, mammal, anthro, "
    "furry, ambiguous_form, feral, semi-anthro, white hair, silver hair, grey hair, "
    "cat ears, extra tail, multiple tails, loli, child, chibi, fat, chubby, male, 1boy, "
    "short hair, huge breasts, gigantic breasts, hyper breasts, oversized breasts, "
    "oversaturated, neon hair, cyan hair, bad face, deformed face, distorted face, "
    "extra fingers, fused fingers, watermark, text, red eyes, brown hair, "
    "extra feet, extra legs, three legs, fused legs, missing feet, missing legs, petite, "
    "childlike, baby face, underage, small breasts, flat chest, child body, kid, aged down"
)

# 画师串预设：叠在 ANCHOR 之前。权重用 (artist:xxx:0.6) 形式，Illustrious 系认这个写法。
ARTISTS = {
    "none": {
        "label": "不叠画师串",
        "summary": "跟她现在完全一致，只靠锚定串 + LoRA。最稳，风格最熟。",
        "string": "",
        "speed": "最快",
    },
    "ethereal": {
        "label": "通透梦幻 · ciloranko + wlop",
        "summary": "空气感、体积光、皮肤通透，最接近你给的那几张星空/水晶图。",
        "string": (
            "(artist:ciloranko:0.8), (artist:wlop:0.55), (artist:guweiz:0.4), "
            "intricate details, luminous, cinematic lighting, depth of field"
        ),
        "speed": "同速",
    },
    "crystal": {
        "label": "水晶冷光 · rella + ask",
        "summary": "高对比冷调、玻璃/宝石反光、粒子光点，适合水晶与雕塑场景。",
        "string": (
            "(artist:rella:0.75), (artist:ask_(askzy):0.55), (artist:ciloranko:0.5), "
            "crystalline, iridescent, glowing particles, extremely detailed"
        ),
        "speed": "同速",
    },
    "soft": {
        "label": "柔光治愈 · anmi + fuzichoco",
        "summary": "柔焦、低对比、暖调，日常与室内场景更耐看。",
        "string": (
            "(artist:anmi:0.7), (artist:fuzichoco:0.5), "
            "soft lighting, dreamy, pastel colors, gentle atmosphere"
        ),
        "speed": "同速",
    },
    "poster": {
        "label": "海报排版 · kieed + mika pikazo",
        "summary": "平面构成感、大字块与小装饰，适合做成封面/海报那两张的路线。",
        "string": (
            "(artist:kieed:0.6), (artist:mika_pikazo:0.5), "
            "graphic design, typography, poster layout, bold composition"
        ),
        "speed": "同速",
    },
}

# 每个预设拆成「画师 + 附加提示词」，给控制台的配方编辑器用：
# artists = [{"name": ..., "weight": 0.0-1.2}]，tags = 逗号分隔的附加词。
ARTIST_PIECES = {
    "none": {"artists": [], "tags": ""},
    "ethereal": {
        "artists": [
            {"name": "ciloranko", "weight": 0.8},
            {"name": "wlop", "weight": 0.55},
            {"name": "guweiz", "weight": 0.4},
        ],
        "tags": "intricate details, luminous, cinematic lighting, depth of field",
    },
    "crystal": {
        "artists": [
            {"name": "rella", "weight": 0.75},
            {"name": "ask_(askzy)", "weight": 0.55},
            {"name": "ciloranko", "weight": 0.5},
        ],
        "tags": "crystalline, iridescent, glowing particles, extremely detailed",
    },
    "soft": {
        "artists": [
            {"name": "anmi", "weight": 0.7},
            {"name": "fuzichoco", "weight": 0.5},
        ],
        "tags": "soft lighting, dreamy, pastel colors, gentle atmosphere",
    },
    "poster": {
        "artists": [
            {"name": "kieed", "weight": 0.6},
            {"name": "mika_pikazo", "weight": 0.5},
        ],
        "tags": "graphic design, typography, poster layout, bold composition",
    },
}

ASPECTS = {
    "landscape_large": {"label": "横版 1536x1024（横图更清楚）", "width": 1536, "height": 1024,
                        "summary": "同样构图但像素多 55%，适合电脑壁纸、横幅背景"},
    "banner": {"label": "横幅 1536x512（3:1 名片封面）", "width": 1536, "height": 512,
               "summary": "QQ 名片封面/头图比例，出完可直接上传，不用再裁"},
    "banner_wide": {"label": "横幅 1920x640（3:1 更宽）", "width": 1920, "height": 640,
                    "summary": "3:1 大横幅，电脑头图、公众号首图"},
    "square_large": {"label": "方版 1280x1280（头像/方图大图）", "width": 1280, "height": 1280,
                      "summary": "方图大尺寸，社交头像、封面用"},
    "portrait": {"label": "竖图 832x1216", "width": 832, "height": 1216, "summary": "手机壁纸、全身像"},
    "portrait_large": {
        "label": "竖图 1024x1536（脸更清楚）",
        "width": 1024,
        "height": 1536,
        "summary": "同样构图但像素多 50%，脸和眼睛细节明显更好，慢约 30%",
    },
    "square": {"label": "方图 1024x1024", "width": 1024, "height": 1024, "summary": "头像、头像框"},
    "landscape": {"label": "横图 1216x832", "width": 1216, "height": 832, "summary": "电脑壁纸、横构图"},
}

COVER_RATIO = 3.0            # QQ 名片封面显示比例
COVER_MAX_WIDTH = 1620       # 导出时长边上限（再大 QQ 也会降采样）
COVER_TARGET_KB = (300, 700) # 目标体积区间
COVER_ANCHOR = 0.12          # 竖向裁切锚点：0=顶部，0.5=居中

TILE_BBOX = 1024        # 分块重绘：每块边长
TILE_OVERLAP = 192      # 分块重叠（越大接缝越淡，但块数不变、耗时略增）
TILE_DENOISE = 0.22     # 分块重绘强度（0.2~0.25 最稳；再高会出现整块的亮度跳变）
TILE_STEPS = 10         # 分块重绘步数
TILE_FEATHER = 96       # 拼接羽化半径（64~128）
TILE_NOISE_FEATHER = 48 # 噪声蒙版羽化
TILE_IRREGULARITY = 0.08  # 不规则蒙版，接缝更不容易对齐成直线

QUALITY_TIERS = {
    "2k_tile": {"label": "2K · 分块重绘（最实）", "long_edge": 2048, "detail": True, "tiled": True,
                "summary": "先 1.5x 重绘，再按 1024 块逐块重绘；裁切不糊，耗时最长"},
    "4k_tile": {"label": "4K · 分块重绘（最实）", "long_edge": 3840, "detail": True, "tiled": True,
                "summary": "放大到 4K 后按 1024 块逐块重绘，每块都是真像素；约 4~8 分钟"},
    "standard": {"label": "标准（原图）", "long_edge": 0, "summary": "不放大，出图最快"},
    "2k": {"label": "2K（长边 2048）", "long_edge": 2048, "summary": "4x-UltraSharp 放大后缩到 2048，细节明显更实"},
    "4k": {"label": "4K（长边 3840）", "long_edge": 3840, "summary": "长边 3840，显存与时间都要多一些"},
    "2k_detail": {
        "label": "2K · 细节重绘",
        "long_edge": 2048,
        "detail": True,
        "summary": "先 1.5 倍重绘一遍再放大：脸和眼睛明显更实，多花约 15 秒",
    },
    "4k_detail": {
        "label": "4K · 细节重绘",
        "long_edge": 3840,
        "detail": True,
        "summary": "细节重绘 + 长边 3840，最慢但最抗糊",
    },
}

UPSCALE_MODEL = "4x-UltraSharp.pth"

# ---------------------------------------------------------------- 底模与 Anima 档

BASES = {
    "sdxl": {
        "label": "SDXL",
        "summary": "wai/NoobAI 那套 SDXL 底模：有她的身份 LoRA(xy_final)，画师串用 (artist:name:w) 写法。",
    },
    "anima": {
        "label": "Anima",
        "summary": "CircleStone 的 2B 模型，需要 UNET + Qwen3-0.6B 文本编码器 + Qwen-Image VAE；30 步 / cfg 4 / er_sde 起步，画师要写 @name。没有她的身份 LoRA。",
    },
}

ANIMA_FILES = {
    "unet": "anima-aesthetic-v1.1.safetensors",
    "te": "qwen_3_06b_base.safetensors",
    "vae": "qwen_image_vae.safetensors",
}

def lora_arch(name: str) -> str:
    """按文件名前缀判断 LoRA 架构（我们下载时统一加过前缀）。空串表示未知。"""
    low = (name or "").strip().lower()
    if low.startswith("anima-"):
        return "anima"
    if low.startswith("sdxl-") or low.startswith("xy"):
        return "sdxl"
    return ""


def arch_ok(name: str, base: str) -> bool:
    """LoRA 架构是否与当前底模匹配；未知架构一律放行，避免误伤用户自定义文件。"""
    arch = lora_arch(name)
    if not arch:
        return True
    base = (base or "sdxl").strip().lower()
    if base == "anima":
        return arch == "anima"
    return arch == "sdxl"


ANIMA_PREFIX = "masterpiece, best quality, score_7, safe, "
ANIMA_NEGATIVE = (
    "worst quality, low quality, score_1, score_2, score_3, artist name, blurry, "
    "jpeg artifacts, chromatic aberration"
)
MODES = {
    "comfort": {
        "base": "sdxl",
        "label": "现役档",
        "summary": "35 步 / cfg 6 / euler_ancestral，通透梦幻(ethereal)画师串 + 细节 LoRA，1024x1536 竖图 + 2K 细节重绘。",
        "steps": 35,
        "cfg": 6.0,
        "sampler": "euler_ancestral",
        "scheduler": "normal",
        "artist": "ethereal",
        "aspect": "portrait_large",
        "quality": "2k_detail",
        "extra_lora": "SDXL-细节-DetailTweakerXL.safetensors",
        "extra_lora_weight": 0.35,
        "extra_lora_trigger": "",
        "face_detail": True,
        "trait_boost": True,
    },
    "refined": {
        "base": "sdxl",
        "label": "精致档",
        "summary": "同一套底子，40 步 / dpmpp_2m_sde + karras，默认通透梦幻画师串 + 2K。",
        "steps": 40,
        "cfg": 6.0,
        "sampler": "dpmpp_2m_sde",
        "scheduler": "karras",
        "artist": "ethereal",
        "aspect": "portrait_large",
        "quality": "2k_detail",
        "prompt_prefix": "(detailed eyes:1.2), intricate iris, sharp focus, ",
        "face_detail": True,
        "face_denoise": 0.4,
        "face_bbox_threshold": 0.5,
        "extra_lora": "",
        "extra_lora_weight": 0.0,
        "extra_lora_trigger": "",
    },

    "anima": {
        "base": "anima",
        "label": "Anima 实验档",
        "summary": "Anima-Aesthetic：30 步 / cfg 4 / er_sde + simple，画师写 @name；没有她的身份 LoRA，出的是风格不是她本人。",
        "steps": 30,
        "cfg": 4.0,
        "sampler": "er_sde",
        "scheduler": "simple",
        "artist": "none",
        "aspect": "portrait",
        "quality": "standard",
        "extra_lora": "",
        "extra_lora_weight": 0.0,
        "extra_lora_trigger": "",
        "unet_name": ANIMA_FILES["unet"],
        "te_name": ANIMA_FILES["te"],
        "vae_name": ANIMA_FILES["vae"],
        "prompt_prefix": ANIMA_PREFIX,
    },
}

MODE_ORDER = ["refined", "comfort", "anima"]

SAMPLERS = [
    "euler_ancestral", "euler", "er_sde", "dpmpp_2m_sde", "dpmpp_2m_sde_gpu",
    "dpmpp_sde", "dpmpp_2m", "dpmpp_2s_ancestral", "res_multistep", "ddim", "uni_pc", "lcm",
]
SCHEDULERS = ["normal", "karras", "exponential", "sgm_uniform", "simple", "ddim_uniform"]

# 给控制台渲染用：按重要性和使用频率排好序
PARAM_FIELDS = [
    {
        "key": "artist", "label": "画师串", "type": "artist",
        "hint": "决定整体质感的最大变量。空着=跟她现在完全一致；叠画师串会明显改变笔触与光影风格。",
        "recommend": "想要你给的那种通透感，选「通透梦幻」；日常聊天用「不叠」最稳。",
    },
    {
        "key": "aspect", "label": "比例", "type": "select", "options": "aspects",
        "hint": "画布形状。SDXL 在 1:1 到 2:3 附近最稳，极端长条容易画崩。",
        "recommend": "手机壁纸竖图，头像方图，电脑壁纸横图。",
    },
    {
        "key": "quality", "label": "画质档", "type": "select", "options": "qualities",
        "hint": "标准=原图直接出；2K/4K 是出完再用 UltraSharp 放大，不改变构图，只补细节与分辨率。",
        "recommend": "平时标准，发图/收藏用 2K；4K 只在真要打印或裁切时用，更慢。",
    },
    {
        "key": "steps", "label": "步数", "type": "number", "min": 12, "max": 60, "step": 1,
        "hint": "采样迭代次数。太低会糊、太高收益递减且更慢。",
        "recommend": "28–32 足够；精致档 40 更细，45 以上基本看不出来。",
    },
    {
        "key": "cfg", "label": "CFG", "type": "number", "min": 3.0, "max": 10.0, "step": 0.5,
        "hint": "提示词约束强度。高=更贴提示词但更僵、色彩更硬；低=更自由但容易跑题。",
        "recommend": "6.0 是她现役值，别乱动；画面发灰可到 6.5，想要松弛感降到 5.5。",
    },
    {
        "key": "sampler", "label": "采样器", "type": "select", "options": "samplers",
        "hint": "决定收敛方式。euler_ancestral 是她现役；dpmpp_2m_sde 更细腻但慢一点。",
        "recommend": "日常 euler_ancestral，追求细节 dpmpp_2m_sde。",
    },
    {
        "key": "scheduler", "label": "调度器", "type": "select", "options": "schedulers",
        "hint": "噪声下降曲线。配 dpmpp 系列常用 karras。",
        "recommend": "euler 配 normal，dpmpp 配 karras。",
    },
    {
        "key": "lora_strength", "label": "LoRA 强度", "type": "number", "min": 0.0, "max": 1.0, "step": 0.05,
        "hint": "xy_final 是她这条线的角色 LoRA。太低不像她，太高会僵、衣服容易糊成一片。",
        "recommend": "0.5 现役值；想更贴合她可到 0.55–0.6，超过 0.7 容易崩。",
    },
    {
        "key": "seed", "label": "种子", "type": "number", "min": -1, "max": 2147483647, "step": 1,
        "hint": "同一提示词+同一参数下，种子决定构图。想微调就固定种子只改参数。",
        "recommend": "-1 随机；满意后把这次种子记下来，方便复现。",
    },
    {
        "key": "negative_extra", "label": "额外负面词", "type": "text",
        "hint": "追加到她那串长负面词后面。只用来临时压制具体问题。",
        "recommend": "常用：bad hands, extra fingers, blurry；平时留空。",
    },
]


def artist_list() -> list[dict]:
    out = []
    for key in ("none", "ethereal", "crystal", "soft", "poster"):
        item = dict(ARTISTS[key])
        item["key"] = key
        out.append(item)
    return out


def artist_string(key: str, custom: str = "") -> str:
    custom = (custom or "").strip()
    if custom:
        return custom
    item = ARTISTS.get(key or "none") or ARTISTS["none"]
    return item.get("string", "")


def compose_artist(artists=None, tags: str = "") -> str:
    """把配方（画师列表 + 附加词）拼回 prompt 片段。给控制台与外部调用共用。"""
    parts = []
    for row in artists or []:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").strip()
        if not name:
            continue
        try:
            weight = float(row.get("weight"))
        except (TypeError, ValueError):
            weight = 0.6
        weight = max(0.0, min(1.5, weight))
        parts.append(f"(artist:{name}:{weight:g})")
    tail = (tags or "").strip().strip(",")
    if tail:
        parts.append(tail)
    return ", ".join(parts)


def artist_pieces(key: str) -> dict:
    item = ARTIST_PIECES.get(key or "none") or ARTIST_PIECES["none"]
    return {
        "artists": [dict(row) for row in item.get("artists", [])],
        "tags": item.get("tags", ""),
        "string": artist_string(key, ""),
    }


def mode_list() -> list[dict]:
    out = []
    for key in MODE_ORDER:
        item = dict(MODES[key])
        item["key"] = key
        out.append(item)
    return out


def get_mode(key: str) -> dict:
    item = dict(MODES.get(key or "refined") or MODES["refined"])
    item["key"] = key if key in MODES else "refined"
    return item


def aspect_box(key: str) -> tuple[int, int]:
    item = ASPECTS.get(key or "portrait") or ASPECTS["portrait"]
    return int(item["width"]), int(item["height"])


def output_box(width: int, height: int, quality: str) -> tuple[int, int]:
    """按画质档算最终输出尺寸（长边锁到档位，短边按比例）。standard 原样返回。"""
    tier = QUALITY_TIERS.get(quality or "standard") or QUALITY_TIERS["standard"]
    long_edge = int(tier.get("long_edge") or 0)
    if long_edge <= 0:
        return width, height
    if width >= height:
        out_w = long_edge
        out_h = int(round(height * long_edge / width))
    else:
        out_h = long_edge
        out_w = int(round(width * long_edge / height))
    out_w = max(64, out_w // 8 * 8)
    out_h = max(64, out_h // 8 * 8)
    return out_w, out_h


def options_payload() -> dict:
    """控制台用：一次性拿到所有下拉项、字段说明与建议值。"""
    return {
        "modes": mode_list(),
        "artists": artist_list(),
        "artist_pieces": {k: artist_pieces(k) for k in ARTIST_PIECES},
        "aspects": [{"key": k, **v} for k, v in ASPECTS.items()],
        "qualities": [{"key": k, **v} for k, v in QUALITY_TIERS.items()],
        "samplers": SAMPLERS,
        "schedulers": SCHEDULERS,
        "fields": PARAM_FIELDS,
        "anchor": ANCHOR,
        "quality_tags": QUALITY_TAGS,
        "anchor_identity": ANCHOR_IDENTITY,
        "negative": NEGATIVE,
        "checkpoint": CKPT,
        "lora": LORA,
        "upscale_model": UPSCALE_MODEL,
        "bases": [{"key": k, **v} for k, v in BASES.items()],
        "anima_files": dict(ANIMA_FILES),
        "anima_prefix": ANIMA_PREFIX,
        "anima_negative": ANIMA_NEGATIVE,
        "tile_defaults": {
            "denoise": TILE_DENOISE,
            "overlap": TILE_OVERLAP,
            "feather": TILE_FEATHER,
            "irregularity": TILE_IRREGULARITY,
            "steps": TILE_STEPS,
            "bbox": TILE_BBOX,
        },
    }



def _add_tiled(wf: dict, image_ref, out_w: int, out_h: int, model_ref, clip_ref, vae_ref,
               positive_ref, negative_ref, seed: int, cfg: float, sampler: str, scheduler: str,
               steps: int, denoise: float, bbox: int = TILE_BBOX,
               overlap: int = TILE_OVERLAP, feather: int = TILE_FEATHER,
               noise_feather: int = TILE_NOISE_FEATHER,
               irregularity: float = TILE_IRREGULARITY) -> str:
    """在已放大到目标尺寸的图上做分块重绘，返回新图节点引用（字符串 id）。

    Impact Pack 的 MakeTileSEGS + SEGSUpscaler：把图切成 bbox 大小的块、逐块低 denoise 重采样，
    每块都是模型重新画出来的像素（不是插值），所以放大后裁切也不糊。
    """
    wf["50"] = {
        "class_type": "ImpactMakeTileSEGS",
        "inputs": {
            "images": image_ref,
            "bbox_size": int(bbox),
            "crop_factor": 1.0,
            "min_overlap": int(overlap),
            "filter_segs_dilation": 20,
            "mask_irregularity": float(irregularity),
            "irregular_mask_mode": "Reuse fast",
        },
    }
    wf["51"] = {
        "class_type": "SEGSUpscaler",
        "inputs": {
            "image": image_ref,
            "segs": ["50", 0],
            "model": model_ref,
            "clip": clip_ref,
            "vae": vae_ref,
            "rescale_factor": 1.0,
            "resampling_method": "lanczos",
            "supersample": "false",
            "rounding_modulus": 8,
            "seed": int(seed),
            "steps": int(steps),
            "cfg": float(cfg),
            "sampler_name": sampler,
            "scheduler": scheduler,
            "positive": positive_ref,
            "negative": negative_ref,
            "denoise": float(denoise),
            "feather": int(feather),
            "inpaint_model": False,
            "noise_mask_feather": int(noise_feather),
        },
    }
    return "51"

def build_workflow(
    prompt: str,
    negative_extra: str = "",
    artist: str = "none",
    artist_custom: str = "",
    width: int = 832,
    height: int = 1216,
    steps: int = 32,
    cfg: float = 6.0,
    sampler: str = "euler_ancestral",
    scheduler: str = "normal",
    lora_strength: float = LORA_STRENGTH,
    seed: int = 0,
    quality: str = "standard",
    upscale_model: str = UPSCALE_MODEL,
    extra_lora: str = "",
    extra_lora_weight: float = 0.0,
    extra_lora_trigger: str = "",
    char_lora: str = LORA,
    char_lora_strength: float = LORA_STRENGTH,
    trait_boost: bool = False,
    detail_pass: bool = False,
    detail_denoise: float = 0.45,
    detail_steps: int = 14,
    prompt_prefix: str = "",
    face_detail: bool = False,
    face_denoise: float = 0.4,
    face_bbox_threshold: float = 0.5,
    tile_denoise: float = TILE_DENOISE,
    tile_overlap: int = TILE_OVERLAP,
    tile_feather: int = TILE_FEATHER,
    tile_irregularity: float = TILE_IRREGULARITY,
    tile_steps: int = TILE_STEPS,
    char_lora_enabled: bool = True,
    negative_override: bool = False,
    anchor_enabled: bool = True,
    anchor_identity: str = "",
) -> dict:
    """构造 API 格式工作流：复刻现役管线 + 可选放大 + 可选附加 LoRA。"""
    char_lora = (char_lora or "").strip() or LORA
    char_strength = float(char_lora_strength if char_lora_strength is not None else LORA_STRENGTH)
    extra_lora = (extra_lora or "").strip()
    extra_lora_weight = float(extra_lora_weight or 0.0)
    trigger = (extra_lora_trigger or "").strip()
    if trigger:
        prompt = trigger + ", " + (prompt or "1girl, solo")
    prefix = (prompt_prefix or "").strip()
    if prefix:
        prompt = prefix + " " + (prompt or "1girl, solo")
    artist_text = artist_string(artist, artist_custom)
    ident = (anchor_identity or "").strip() if anchor_identity else (ANCHOR_IDENTITY if anchor_enabled else "")
    anchor_text = ", ".join([p for p in (artist_text, QUALITY_TAGS, ident) if p])
    extra_neg = (negative_extra or "").strip()
    if negative_override and extra_neg:
        negative_text = extra_neg
    else:
        negative_text = ", ".join([p for p in (NEGATIVE, extra_neg) if p])

    model_ref = ["20", 0] if char_lora_enabled else ["4", 0]
    clip_ref = ["20", 1] if char_lora_enabled else ["4", 1]

    wf: dict = {
        "4": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": CKPT}},
        **({
            "20": {
                "class_type": "LoraLoader",
                "inputs": {
                    "lora_name": char_lora,
                    "strength_model": char_strength,
                    "strength_clip": char_strength,
                    "model": ["4", 0],
                    "clip": ["4", 1],
                },
            },
        } if char_lora_enabled else {}),
        "6": {"class_type": "CLIPTextEncode", "inputs": {"text": (boost_for_prompt(prompt) if trait_boost else "") + (prompt or "1girl, solo"), "clip": clip_ref}},
        "10": {"class_type": "CLIPTextEncode", "inputs": {"text": anchor_text, "clip": clip_ref}},
        "11": {
            "class_type": "ConditioningCombine",
            "inputs": {"conditioning_1": ["6", 0], "conditioning_2": ["10", 0]},
        },
        "7": {"class_type": "CLIPTextEncode", "inputs": {"text": negative_text, "clip": clip_ref}},
        "5": {"class_type": "EmptyLatentImage", "inputs": {"width": int(width), "height": int(height), "batch_size": 1}},
        "3": {
            "class_type": "KSampler",
            "inputs": {
                "seed": int(seed),
                "steps": int(steps),
                "cfg": float(cfg),
                "sampler_name": sampler,
                "scheduler": scheduler,
                "denoise": 1.0,
                "model": model_ref,
                "positive": ["11", 0],
                "negative": ["7", 0],
                "latent_image": ["5", 0],
            },
        },
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["3", 0], "vae": ["4", 2]}},
    }

    out_w, out_h = output_box(width, height, quality)
    need_upscale = (out_w, out_h) != (int(width), int(height))

    # 细节重绘：先 latent 放大 1.5 倍、用低 denoise 再采一遍，专治脸/眼睛被小尺寸糊掉。
    tier = QUALITY_TIERS.get(quality or "standard") or QUALITY_TIERS["standard"]
    do_detail = bool(detail_pass) or bool(tier.get("detail"))
    src_image = ["8", 0]
    if do_detail:
        wf["33"] = {
            "class_type": "LatentUpscale",
            "inputs": {
                "upscale_method": "nearest-exact",
                "width": int(round(int(width) * 1.5)) // 8 * 8,
                "height": int(round(int(height) * 1.5)) // 8 * 8,
                "crop": "disabled",
                "samples": ["3", 0],
            },
        }
        wf["34"] = {
            "class_type": "KSampler",
            "inputs": {
                "seed": int(seed),
                "steps": int(detail_steps or 14),
                "cfg": float(cfg),
                "sampler_name": sampler,
                "scheduler": scheduler,
                "denoise": float(detail_denoise or 0.45),
                "model": model_ref,
                "positive": ["11", 0],
                "negative": ["7", 0],
                "latent_image": ["33", 0],
            },
        }
        wf["35"] = {"class_type": "VAEDecode", "inputs": {"samples": ["34", 0], "vae": ["4", 2]}}
        src_image = ["35", 0]

    # 面部重绘（ADetailer 等价物）：Impact Pack 的 FaceDetailer，检测脸 → 只重绘脸 → 贴回。
    if bool(face_detail):
        wf["40"] = {
            "class_type": "UltralyticsDetectorProvider",
            "inputs": {"model_name": "bbox/face_yolov8m.pt"},
        }
        wf["41"] = {
            "class_type": "FaceDetailer",
            "inputs": {
                "image": src_image,
                "model": model_ref,
                "clip": clip_ref,
                "vae": ["4", 2],
                "positive": ["11", 0],
                "negative": ["7", 0],
                "bbox_detector": ["40", 0],
                "guide_size": 768,
                "guide_size_for": True,
                "max_size": 1024,
                "seed": int(seed),
                "steps": max(16, int(detail_steps or 18)),
                "cfg": float(cfg),
                "sampler_name": sampler,
                "scheduler": scheduler,
                "denoise": float(face_denoise),
                "feather": 5,
                "noise_mask": True,
                "force_inpaint": True,
                "bbox_threshold": float(face_bbox_threshold or 0.5),
                "bbox_dilation": 10,
                "bbox_crop_factor": 3.0,
                "sam_detection_hint": "center-1",
                "sam_dilation": 0,
                "sam_threshold": 0.93,
                "sam_bbox_expansion": 0,
                "sam_mask_hint_threshold": 0.7,
                "sam_mask_hint_use_negative": "False",
                "drop_size": 10,
                "wildcard": "",
                "cycle": 1,
            },
        }
        src_image = ["41", 0]

    if need_upscale:
        wf["30"] = {"class_type": "UpscaleModelLoader", "inputs": {"model_name": upscale_model}}
        wf["31"] = {
            "class_type": "ImageUpscaleWithModel",
            "inputs": {"upscale_model": ["30", 0], "image": src_image},
        }
        wf["32"] = {
            "class_type": "ImageScale",
            "inputs": {
                "image": ["31", 0],
                "upscale_method": "lanczos",
                "width": out_w,
                "height": out_h,
                "crop": "disabled",
            },
        }
        sharp_src = ["32", 0]
        if bool(tier.get("tiled")):
            tiled_id = _add_tiled(wf, ["32", 0], out_w, out_h, ["20", 0], ["20", 1], ["4", 2],
                                  ["11", 0], ["7", 0], int(seed), float(cfg), sampler, scheduler,
                                  max(6, min(20, int(tile_steps))), max(0.05, min(0.45, float(tile_denoise))),
                                  bbox=TILE_BBOX, overlap=max(32, min(512, int(tile_overlap))),
                                  feather=max(16, min(192, int(tile_feather))),
                                  irregularity=max(0.0, min(0.3, float(tile_irregularity))))
            sharp_src = [tiled_id, 0]
        wf["36"] = {"class_type": "ImageSharpen", "inputs": {"image": sharp_src, "sharpen_radius": 1, "sigma": 0.6, "alpha": 1.0}}
        wf["9"] = {"class_type": "SaveImage", "inputs": {"images": ["36", 0], "filename_prefix": "小元作品/插件/atelier"}}
    else:
        wf["9"] = {"class_type": "SaveImage", "inputs": {"images": src_image, "filename_prefix": "小元作品/插件/atelier"}}

    # 附加 LoRA：串在角色 LoRA(xy_final) 之后，把它下游所有引用改指到 21。
    if extra_lora and extra_lora_weight > 0:
        wf["21"] = {
            "class_type": "LoraLoader",
            "inputs": {
                "lora_name": extra_lora,
                "strength_model": extra_lora_weight,
                "strength_clip": extra_lora_weight,
                "model": model_ref,
                "clip": clip_ref,
            },
        }
        for node_id, node in wf.items():
            if node_id == "21":
                continue
            inputs = node.get("inputs") or {}
            for key, val in list(inputs.items()):
                if isinstance(val, list) and len(val) == 2 and val[0] == "20":
                    inputs[key] = ["21", val[1]]

    return wf

def build_anima_workflow(
    prompt: str,
    negative_extra: str = "",
    width: int = 832,
    height: int = 1216,
    steps: int = 30,
    cfg: float = 4.0,
    sampler: str = "er_sde",
    scheduler: str = "simple",
    seed: int = 0,
    quality: str = "standard",
    upscale_model: str = UPSCALE_MODEL,
    extra_lora: str = "",
    extra_lora_weight: float = 0.0,
    extra_lora_trigger: str = "",
    unet_name: str = "",
    te_name: str = "",
    vae_name: str = "",
    prompt_prefix: str = "",
    negative_override: bool = False,
) -> dict:
    """构造 Anima 工作流：UNETLoader + CLIPLoader(Qwen3) + VAELoader。"""
    extra_lora = (extra_lora or "").strip()
    extra_lora_weight = float(extra_lora_weight or 0.0)
    trigger = (extra_lora_trigger or "").strip()
    body = (prompt or "1girl, solo").strip()
    if trigger:
        body = trigger + ", " + body
    prefix = (prompt_prefix or ANIMA_PREFIX).strip()
    positive = (prefix + " " + body).strip() if prefix else body
    _aneg = (negative_extra or "").strip()
    negative = _aneg if (negative_override and _aneg) else ", ".join([p for p in (ANIMA_NEGATIVE, _aneg) if p])

    wf: dict = {
        "44": {"class_type": "UNETLoader", "inputs": {"unet_name": unet_name or ANIMA_FILES["unet"], "weight_dtype": "default"}},
        "45": {"class_type": "CLIPLoader", "inputs": {"clip_name": te_name or ANIMA_FILES["te"], "type": "stable_diffusion", "device": "default"}},
        "15": {"class_type": "VAELoader", "inputs": {"vae_name": vae_name or ANIMA_FILES["vae"]}},
        "11": {"class_type": "CLIPTextEncode", "inputs": {"text": positive, "clip": ["45", 0]}},
        "12": {"class_type": "CLIPTextEncode", "inputs": {"text": negative, "clip": ["45", 0]}},
        "28": {"class_type": "EmptyLatentImage", "inputs": {"width": int(width), "height": int(height), "batch_size": 1}},
        "19": {
            "class_type": "KSampler",
            "inputs": {
                "seed": int(seed),
                "steps": int(steps),
                "cfg": float(cfg),
                "sampler_name": sampler,
                "scheduler": scheduler,
                "denoise": 1.0,
                "model": ["44", 0],
                "positive": ["11", 0],
                "negative": ["12", 0],
                "latent_image": ["28", 0],
            },
        },
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["19", 0], "vae": ["15", 0]}},
    }

    if extra_lora and extra_lora_weight > 0:
        wf["21"] = {
            "class_type": "LoraLoaderModelOnly",
            "inputs": {"lora_name": extra_lora, "strength_model": extra_lora_weight, "model": ["44", 0]},
        }
        wf["19"]["inputs"]["model"] = ["21", 0]

    out_w, out_h = output_box(width, height, quality)
    if (out_w, out_h) != (int(width), int(height)):
        wf["30"] = {"class_type": "UpscaleModelLoader", "inputs": {"model_name": upscale_model}}
        wf["31"] = {"class_type": "ImageUpscaleWithModel", "inputs": {"upscale_model": ["30", 0], "image": ["8", 0]}}
        wf["32"] = {
            "class_type": "ImageScale",
            "inputs": {
                "image": ["31", 0],
                "upscale_method": "lanczos",
                "width": out_w,
                "height": out_h,
                "crop": "disabled",
            },
        }
        wf["36"] = {"class_type": "ImageSharpen", "inputs": {"image": ["32", 0], "sharpen_radius": 1, "sigma": 0.6, "alpha": 1.0}}
        wf["9"] = {"class_type": "SaveImage", "inputs": {"images": ["36", 0], "filename_prefix": "小元作品/插件/atelier"}}
    else:
        wf["9"] = {"class_type": "SaveImage", "inputs": {"images": ["8", 0], "filename_prefix": "小元作品/插件/atelier"}}
    return wf


def mode_base(key: str) -> str:
    return (get_mode(key) or {}).get("base") or "sdxl"


def _apply_actor_prefix(workflow: dict, actor: str = "her") -> dict:
    """把保存前缀改成按作者分目录：小元作品/插件/她|我/atelier。"""
    sub = "我" if str(actor).strip().lower() in {"me", "self", "owner", "user"} else "她"
    node = workflow.get("9") if isinstance(workflow, dict) else None
    if isinstance(node, dict) and isinstance(node.get("inputs"), dict):
        node["inputs"]["filename_prefix"] = f"小元作品/插件/{sub}/atelier"
    return workflow
