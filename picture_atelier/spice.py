"""第三方「NSFW 提示词选择器」节点的桥接层（仅控制台使用）。

它不自己写词库：选项列表和拼接逻辑全部来自已安装的 ComfyUI 自定义节点
`ComfyUI-NSFW-PromptSelector/prompt_selector.py`（纯 Python，无 torch 依赖），
这里只负责 import 它、把选项透给前端、把前端选择回传给它。

刻意不做成 llm_tool：小元拿不到这个能力，只有用户在控制台里手动用。
"""
from __future__ import annotations

import importlib.util
import re
import os
import threading
from typing import Any

DEFAULT_PATH = (
    "D:/ComfyUI/ComfyUI_windows_portable/ComfyUI/custom_nodes/"
    "ComfyUI-NSFW-PromptSelector/prompt_selector.py"
)

_LOCK = threading.Lock()
_CACHE: dict[str, Any] = {}

# 前端下拉的字段名 -> 节点类上的选项属性名
OPTION_FIELDS = {
    "triggers": "触发词选项",
    "scenes": "场景类型选项",
    "poses": "动作姿态选项",
    "outfits": "服饰选项",
    "moods": "情绪氛围选项",
    "camera": "运镜方式选项",
    "angles": "机位角度选项",
    "lights": "光源类型选项",
    "light_types": "光线类型选项",
    "lens_types": "镜头类型选项",
    "focal": "焦距选项",
    "tones": "色调选项",
    "styles": "视觉风格选项",
    "effects": "特效镜头选项",
    "filters": "镜头滤镜选项",
    "quality": "质量等级选项",
    "neg_presets": "负面提示词预设选项",
    "random_modes": "随机选择选项",
    "presets": "预设选项",
}

# 前端字段 -> 节点方法的关键字参数
KWARGS = {
    "scenes": "场景类型",
    "poses": "动作姿态",
    "outfits": "服饰",
    "moods": "情绪氛围",
    "camera": "运镜方式",
    "angles": "机位角度",
    "lights": "光源类型",
    "light_types": "光线类型",
    "lens_types": "镜头类型",
    "focal": "焦距",
    "tones": "色调",
    "styles": "视觉风格",
    "effects": "特效镜头",
    "filters": "镜头滤镜",
    "quality": "质量等级",
    "neg_presets": "负面提示词类型",
    "random_modes": "随机选择",
    "presets": "预设配置",
    "prefix": "自定义前缀",
    "suffix": "自定义后缀",
    "neg_custom": "自定义负面提示词",
    "w_scene": "权重_场景",
    "w_pose": "权重_动作",
    "w_outfit": "权重_服饰",
    "w_mood": "权重_情绪",
}


class SpiceUnavailable(RuntimeError):
    pass


def _load_class(path: str):
    path = (path or DEFAULT_PATH).strip()
    if not os.path.isfile(path):
        raise SpiceUnavailable(f"没找到节点文件：{path}（先在 ComfyUI 里装好这个自定义节点）")
    with _LOCK:
        cached = _CACHE.get(path)
        if cached is not None:
            return cached
        spec = importlib.util.spec_from_file_location("picture_atelier_spice_selector", path)
        if spec is None or spec.loader is None:
            raise SpiceUnavailable(f"无法加载：{path}")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        cls = getattr(mod, "NSFWPromptSelector", None)
        if cls is None:
            raise SpiceUnavailable("节点文件里没有 NSFWPromptSelector 类")
        _CACHE[path] = cls
        return cls


def available(path: str = "") -> dict:
    try:
        cls = _load_class(path)
        return {"ok": True, "path": path or DEFAULT_PATH, "class": cls.__name__}
    except SpiceUnavailable as exc:
        return {"ok": False, "error": str(exc), "path": path or DEFAULT_PATH}


def options(path: str = "") -> dict:
    cls = _load_class(path)
    out: dict[str, list] = {}
    for field, attr in OPTION_FIELDS.items():
        vals = getattr(cls, attr, None)
        out[field] = list(vals) if isinstance(vals, (list, tuple)) else []
    return {"available": True, "options": out}


def compose(payload: dict, path: str = "") -> dict:
    cls = _load_class(path)
    inst = cls()
    kwargs: dict[str, Any] = {}

    raw = payload.get("triggers") or []
    if isinstance(raw, str):
        raw = [raw]
    kwargs["触发词"] = [t for t in raw if t] or ["——"]

    for field, alias in KWARGS.items():
        if field in ("w_scene", "w_pose", "w_outfit", "w_mood"):
            try:
                kwargs[alias] = float(payload.get(field, 1.0))
            except (TypeError, ValueError):
                kwargs[alias] = 1.0
        elif field in ("prefix", "suffix", "neg_custom"):
            kwargs[alias] = str(payload.get(field) or "")
        else:
            val = payload.get(field)
            val = str(val).strip() if val is not None else ""
            kwargs[alias] = val or "——"

    # 必填项兜底（节点要求 15 个必填键）
    for attr in ("场景类型", "动作姿态", "服饰", "情绪氛围", "运镜方式", "机位角度",
                 "光源类型", "光线类型", "镜头类型", "焦距", "色调", "视觉风格",
                 "特效镜头", "镜头滤镜"):
        kwargs.setdefault(attr, "——")

    result = inst.generate_nsfw_prompt(**kwargs)
    positive, negative, full = (list(result) + ["", "", ""])[:3]
    return {
        "positive": str(positive or ""),
        "negative": str(negative or ""),
        "full": str(full or ""),
    }

def _norm_tag(tag):
    """归一化用于比较：去外层括号/权重后缀、小写、下划线视同空格、压缩空白。"""
    s = tag.strip().strip(",").strip()
    while True:
        before = s
        s = re.sub(r"^[（(]+", "", s)
        s = re.sub(r"[)）]+$", "", s)
        s = re.sub(r":\s*[0-9]*\.?[0-9]+\s*$", "", s)   # 去掉 (tag:1.2) 这类权重
        s = s.strip()
        if s == before:
            break
    s = s.replace("_", " ")
    return re.sub(r"\s+", " ", s).lower()


def dedupe_tags(text, sep=", "):
    """按标签去重（忽略大小写/空白/括号），保留首次出现的位置。

    同一标签重复出现时：若某次带权重 `(x:1.2)`、另一次不带，则保留带权重的那次（放在首次位置）。
    返回 (新文本, 去掉的条数)。
    """
    if not text:
        return text, 0
    parts = [p for p in re.split(r"\s*,\s*", str(text)) if p.strip()]
    kept, index, removed = [], {}, 0
    for raw in parts:
        key = _norm_tag(raw)
        if not key:
            continue
        if key in index:
            removed += 1
            prev = kept[index[key]]
            if (":" in raw) and (":" not in prev):
                kept[index[key]] = raw.strip()
            continue
        index[key] = len(kept)
        kept.append(raw.strip())
    return sep.join(kept), removed
