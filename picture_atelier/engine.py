"""出图引擎：按档位/画师串/比例/画质组工作流 → 提交 → 取图 → 存档 + 记账（v0.2.0）。"""

from __future__ import annotations

import json
import random
import time
from pathlib import Path

from . import styles as style_mod
from .comfy import ComfyClient, ComfyError



def style_mod_cover_ratio():
    return float(getattr(style_mod, "COVER_RATIO", 3.0))


def style_mod_cover_width():
    return int(getattr(style_mod, "COVER_MAX_WIDTH", 1620))


def style_mod_cover_anchor():
    return float(getattr(style_mod, "COVER_ANCHOR", 0.12))


def style_mod_cover_kb():
    return getattr(style_mod, "COVER_TARGET_KB", (300, 700))

class RenderEngine:
    def __init__(self, data_dir: Path, comfy: ComfyClient, comfy_output_dir: str = ""):
        self.data_dir = Path(data_dir)
        self.comfy = comfy
        self.comfy_output_dir = str(comfy_output_dir or "").strip()
        self.gallery_dir = self.data_dir / "gallery"
        self.gallery_dir.mkdir(parents=True, exist_ok=True)
        self.index_path = self.data_dir / "gallery.json"

    # ------------------------------------------------------------ 预设存储
    @property
    def preset_path(self) -> Path:
        return self.data_dir / "presets.json"

    def load_presets(self) -> list[dict]:
        if not self.preset_path.exists():
            return []
        try:
            data = json.loads(self.preset_path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def save_preset(self, name: str, artist: str) -> list[dict]:
        name = (name or "").strip()[:24]
        artist = (artist or "").strip()
        if not name or not artist:
            raise ComfyError("给这个画师串起个名字，并填上内容")
        rows = self.load_presets()
        rows = [r for r in rows if r.get("name") != name]
        rows.append({"name": name, "artist": artist, "ts": time.strftime("%Y-%m-%d %H:%M:%S")})
        self.preset_path.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        return rows

    def delete_preset(self, name: str) -> list[dict]:
        rows = [r for r in self.load_presets() if r.get("name") != (name or "").strip()]
        self.preset_path.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        return rows

    # ------------------------------------------------------------ 档位参数
    @property
    def modes_path(self):
        return self.data_dir / "modes.json"

    def _mode_defaults(self):
        out = {}
        for key, cfg in style_mod.MODES.items():
            out[key] = {
                "base": str(cfg.get("base") or "sdxl"),
                "steps": int(cfg["steps"]),
                "cfg": float(cfg["cfg"]),
                "sampler": cfg["sampler"],
                "scheduler": cfg["scheduler"],
                "lora_strength": float(style_mod.LORA_STRENGTH),
                "char_lora": style_mod.LORA,
        "char_lora_enabled": True,
        "anchor_enabled": True,
        "anchor_identity": "",
        "negative_override": False,
                "detail_denoise": float(cfg.get("detail_denoise") or 0.5),
                "detail_steps": int(cfg.get("detail_steps") or 18),
                "face_detail": bool(cfg.get("face_detail")),
                "face_denoise": float(cfg.get("face_denoise") or 0.4),
                "face_bbox_threshold": float(cfg.get("face_bbox_threshold") or 0.5),
                "tile_denoise": float(cfg.get("tile_denoise") or style_mod.TILE_DENOISE),
                "tile_overlap": int(cfg.get("tile_overlap") or style_mod.TILE_OVERLAP),
                "tile_feather": int(cfg.get("tile_feather") or style_mod.TILE_FEATHER),
                "tile_irregularity": float(cfg.get("tile_irregularity") or style_mod.TILE_IRREGULARITY),
                "tile_steps": int(cfg.get("tile_steps") or style_mod.TILE_STEPS),
                "trait_boost": bool(cfg.get("trait_boost")),
                "prompt_prefix": str(cfg.get("prompt_prefix") or ""),
                "artist": cfg["artist"],
                "aspect": cfg["aspect"],
                "quality": cfg["quality"],
                "extra_lora": str(cfg.get("extra_lora") or ""),
                "extra_lora_weight": float(cfg.get("extra_lora_weight") or 0.0),
                "extra_lora_trigger": str(cfg.get("extra_lora_trigger") or ""),
                "unet_name": str(cfg.get("unet_name") or style_mod.ANIMA_FILES["unet"]),
                "te_name": str(cfg.get("te_name") or style_mod.ANIMA_FILES["te"]),
                "vae_name": str(cfg.get("vae_name") or style_mod.ANIMA_FILES["vae"]),
                "prompt_prefix": str(cfg.get("prompt_prefix") or style_mod.ANIMA_PREFIX),
            }
        return out

    def mode_meta(self):
        """档位的展示信息（label/summary），给控制台渲染用。"""
        out = {}
        for key, cfg in style_mod.MODES.items():
            out[key] = {
                "label": cfg.get("label") or key,
                "summary": cfg.get("summary") or "",
                "base": cfg.get("base") or "sdxl",
            }
        return out

    def load_modes(self):
        base = self._mode_defaults()
        if self.modes_path.exists():
            try:
                saved = json.loads(self.modes_path.read_text(encoding="utf-8"))
            except Exception:
                saved = {}
            if isinstance(saved, dict):
                for key, row in saved.items():
                    if key not in base or not isinstance(row, dict):
                        continue
                    for field, value in row.items():
                        if (field in base[key] or field == "artist_custom") and value not in (None, ""):
                            base[key][field] = value
        # 护栏：存档里的漂移（画师串、异架构 LoRA、越界步数）在加载时自动纠正
        changed = False
        for key, row in base.items():
            if self._sanitize_mode(row):
                changed = True
        if changed:
            try:
                self.modes_path.write_text(
                    json.dumps(base, ensure_ascii=False, indent=1), encoding="utf-8"
                )
            except Exception:
                pass
        return base

    def _sanitize_mode(self, row: dict) -> bool:
        changed = False
        artist = str(row.get("artist") or "none")
        if artist not in style_mod.ARTISTS:
            row["artist"] = "none"
            changed = True
        if row.get("artist") in (None, "", "none") and row.get("artist_custom"):
            row["artist_custom"] = ""
            changed = True
        step = row.get("steps")
        try:
            step = int(step)
        except Exception:
            step = 32
        step = max(4, min(60, step))
        if step != row.get("steps"):
            row["steps"] = step
            changed = True
        name = str(row.get("extra_lora") or "")
        if name and not style_mod.arch_ok(name, str(row.get("base") or "sdxl")):
            row["extra_lora"] = ""
            row["extra_lora_weight"] = 0.0
            changed = True
        return changed

    def mode_warnings(self) -> list[str]:
        """把容易踩的漂移显式讲出来，供控制台/工具展示。"""
        out: list[str] = []
        try:
            modes = self.load_modes()
        except Exception:
            return out
        for key in ("comfort", "refined"):
            row = modes.get(key) or {}
            label = "现役档" if key == "comfort" else "精致档"
            if row.get("artist") not in (None, "", "none"):
                label_name = (style_mod.ARTISTS.get(str(row.get("artist"))) or {}).get("label") or row.get("artist")
                out.append(f"{label}正在叠画师串「{label_name}」，这会让画风偏离她的原生观感。")
            if not row.get("anchor_enabled", True):
                out.append(f"{label}的身份锚定是关的：尾巴/鳍耳/发色不会被强制补回。")
            if not row.get("char_lora_enabled", True):
                out.append(f"{label}的角色 LoRA 是关的：脸会变成通用蓝发女孩。")
        return out

    def save_modes(self, payload):
        current = self.load_modes()
        for key, row in (payload or {}).items():
            if key not in current or not isinstance(row, dict):
                continue
            cur = current[key]
            if "steps" in row and str(row["steps"]).strip() not in ("", "0"):
                cur["steps"] = max(8, min(80, int(float(row["steps"]))))
            if "cfg" in row and str(row["cfg"]).strip() not in ("", "0"):
                cur["cfg"] = max(1.0, min(15.0, round(float(row["cfg"]), 2)))
            if "lora_strength" in row and str(row["lora_strength"]).strip() not in ("",):
                cur["lora_strength"] = max(0.0, min(1.2, round(float(row["lora_strength"]), 2)))
            if "detail_denoise" in row and str(row["detail_denoise"]).strip() not in ("",):
                cur["detail_denoise"] = max(0.2, min(0.75, round(float(row["detail_denoise"]), 2)))
            if "detail_steps" in row and str(row["detail_steps"]).strip() not in ("",):
                cur["detail_steps"] = int(max(8, min(40, int(row["detail_steps"]))))
            if "prompt_prefix" in row:
                cur["prompt_prefix"] = str(row.get("prompt_prefix") or "").strip()[:400]
            if "face_detail" in row:
                cur["face_detail"] = bool(row.get("face_detail"))
            if "face_denoise" in row and str(row["face_denoise"]).strip() not in ("",):
                cur["face_denoise"] = max(0.2, min(0.7, round(float(row["face_denoise"]), 2)))
            if "face_bbox_threshold" in row and str(row["face_bbox_threshold"]).strip() not in ("",):
                cur["face_bbox_threshold"] = max(0.2, min(0.9, round(float(row["face_bbox_threshold"]), 2)))
            if "tile_denoise" in row and str(row["tile_denoise"]).strip() not in ("",):
                cur["tile_denoise"] = max(0.05, min(0.45, round(float(row["tile_denoise"]), 2)))
            if "tile_overlap" in row and str(row["tile_overlap"]).strip() not in ("",):
                cur["tile_overlap"] = max(32, min(512, int(round(float(row["tile_overlap"]) / 32.0) * 32)))
            if "tile_feather" in row and str(row["tile_feather"]).strip() not in ("",):
                cur["tile_feather"] = max(16, min(192, int(float(row["tile_feather"]))))
            if "tile_irregularity" in row and str(row["tile_irregularity"]).strip() not in ("",):
                cur["tile_irregularity"] = max(0.0, min(0.3, round(float(row["tile_irregularity"]), 2)))
            if "tile_steps" in row and str(row["tile_steps"]).strip() not in ("",):
                cur["tile_steps"] = max(6, min(20, int(float(row["tile_steps"]))))
            if "trait_boost" in row:
                cur["trait_boost"] = bool(row.get("trait_boost"))
            if "char_lora_enabled" in row:
                cur["char_lora_enabled"] = bool(row.get("char_lora_enabled"))
            if "anchor_enabled" in row:
                cur["anchor_enabled"] = bool(row.get("anchor_enabled"))
            if "anchor_identity" in row:
                cur["anchor_identity"] = str(row.get("anchor_identity") or "").strip()[:900]
            if "negative_override" in row:
                cur["negative_override"] = bool(row.get("negative_override"))
            if "char_lora" in row:
                cur["char_lora"] = str(row.get("char_lora") or "").strip()[:200] or cur.get("char_lora", style_mod.LORA)
            if row.get("sampler") in style_mod.SAMPLERS:
                cur["sampler"] = row["sampler"]
            if row.get("scheduler") in style_mod.SCHEDULERS:
                cur["scheduler"] = row["scheduler"]
            if row.get("artist") in style_mod.ARTISTS:
                cur["artist"] = row["artist"]
            if "artist_custom" in row:
                cur["artist_custom"] = str(row.get("artist_custom") or "").strip()[:1200]
            if row.get("aspect") in style_mod.ASPECTS:
                cur["aspect"] = row["aspect"]
            if row.get("quality") in style_mod.QUALITY_TIERS:
                cur["quality"] = row["quality"]
            if "extra_lora" in row:
                cur["extra_lora"] = str(row.get("extra_lora") or "").strip()[:200]
            if "extra_lora_weight" in row and str(row["extra_lora_weight"]).strip() != "":
                cur["extra_lora_weight"] = max(0.0, min(1.2, round(float(row["extra_lora_weight"]), 2)))
            if "extra_lora_trigger" in row:
                cur["extra_lora_trigger"] = str(row.get("extra_lora_trigger") or "").strip()[:160]
            if "unet_name" in row:
                cur["unet_name"] = str(row.get("unet_name") or "").strip()[:200] or cur.get("unet_name", "")
            if "te_name" in row:
                cur["te_name"] = str(row.get("te_name") or "").strip()[:200] or cur.get("te_name", "")
            if "vae_name" in row:
                cur["vae_name"] = str(row.get("vae_name") or "").strip()[:200] or cur.get("vae_name", "")
            if "prompt_prefix" in row:
                cur["prompt_prefix"] = str(row.get("prompt_prefix") or "").strip()[:400]
        self.modes_path.write_text(json.dumps(current, ensure_ascii=False, indent=1), encoding="utf-8")
        return current

    # ---------------------------------------------------------------- 索引
    def _load_index(self) -> list[dict]:
        if not self.index_path.exists():
            return []
        try:
            data = json.loads(self.index_path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _save_index(self, rows: list[dict], keep: int = 400) -> None:
        rows = rows[-keep:]
        self.index_path.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")

    def _comfy_output_dirs(self) -> list[Path]:
        """ComfyUI 的 output 目录（可配一个，默认本地便携版路径）。"""
        dirs: list[Path] = []
        raw = str(getattr(self, "comfy_output_dir", "") or "").strip()
        if raw:
            dirs.append(Path(raw))
        dirs.append(Path("D:/ComfyUI/ComfyUI_windows_portable/ComfyUI/output"))
        seen, out = set(), []
        for d in dirs:
            key = str(d).lower()
            if key in seen:
                continue
            seen.add(key)
            if d.is_dir():
                out.append(d)
        return out

    def _find_external(self, name: str) -> Path | None:
        """在 ComfyUI output 里按文件名（忽略子目录）找图。"""
        base = Path(name).name if name else ""
        if not base:
            return None
        for root in self._comfy_output_dirs():
            hit = root / base
            if hit.is_file():
                return hit
            try:
                for p in root.rglob(base):
                    if p.is_file():
                        return p
            except OSError:
                continue
        return None

    def export(self, rel_or_name: str, kind: str = "qq_cover", anchor: float = 0.0,
               ratio: float = 0.0, max_width: int = 0) -> dict:
        """把画廊里的图导出成可直接上传的 jpg。"""
        from . import export as export_mod

        rel = str(rel_or_name or "").strip().replace("/", "\\")
        src = self.data_dir / rel if rel else None
        if src is None or not src.is_file():
            cand = None
            for row in self.gallery(limit=200):
                if str(row.get("rel", "")).endswith(rel) or rel in str(row.get("rel", "")):
                    cand = self.data_dir / str(row["rel"])
                    break
            src = cand
        if src is None or not src.is_file():
            src = self._find_external(rel)
        if src is None or not src.is_file():
            raise FileNotFoundError("找不到这张图（画廊和 ComfyUI output 都没有），确认文件名或先出图")
        stamp = time.strftime("%Y%m%d-%H%M%S")
        out_dir = self.data_dir / "exports"
        if kind == "qq_cover":
            r = float(ratio or style_mod_cover_ratio())
            mw = int(max_width or style_mod_cover_width())
            dst = out_dir / ("%s-cover-%dx%d.jpg" % (stamp, mw, int(round(mw / r))))
            return export_mod.export_cover(src, dst, ratio=r, max_width=mw,
                                           anchor=float(anchor if anchor > 0 else style_mod_cover_anchor()),
                                           target_kb=style_mod_cover_kb())
        dst = out_dir / ("%s-share.jpg" % stamp)
        return export_mod.export_scaled(src, dst)

    def gallery(self, limit: int = 12) -> list[dict]:
        rows = self._load_index()
        out = []
        for row in rows[-max(1, int(limit)):][::-1]:
            path = self.data_dir / row.get("rel", "")
            if path.exists():
                item = dict(row)
                item["exists"] = True
                out.append(item)
        return out

    def stats(self) -> dict:
        rows = self._load_index()
        recent = rows[-5:]
        by_mode = {}
        for r in rows:
            key = r.get("mode") or r.get("style") or "refined"
            by_mode[key] = by_mode.get(key, 0) + 1
        elapsed = [r.get("elapsed") or 0 for r in rows[-20:] if r.get("elapsed")]
        return {
            "total": len(rows),
            "last_at": recent[-1]["ts"] if recent else "",
            "avg_elapsed": round(sum(elapsed) / len(elapsed), 1) if elapsed else 0,
            "by_mode": by_mode,
            "by_quality": {k: sum(1 for r in rows if r.get("quality") == k) for k in style_mod.QUALITY_TIERS},
            "by_artist": {k: sum(1 for r in rows if r.get("artist") == k) for k in style_mod.ARTISTS},
        }

    # ---------------------------------------------------------------- 缩略图
    @staticmethod
    def _thumb_b64(path: Path, width: int = 320) -> str:
        try:
            import base64
            import io

            from PIL import Image

            with Image.open(path) as img:
                img = img.convert("RGB")
                ratio = width / float(img.width)
                img = img.resize((width, max(1, int(img.height * ratio))), Image.LANCZOS)
                buf = io.BytesIO()
                img.save(buf, format="JPEG", quality=72, optimize=True)
            return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
        except Exception:
            return ""

    # ---------------------------------------------------------------- 出图
    async def render(
        self,
        prompt: str,
        mode: str = "refined",
        aspect: str = "",
        quality: str = "",
        artist: str = "",
        artist_custom: str = "",
        steps: object = "",
        cfg: object = "",
        sampler: str = "",
        scheduler: str = "",
        lora_strength: object = "",
        seed: int = -1,
        negative_extra: str = "",
        negative_override: object = None,
        char_lora_enabled: object = None,
        anchor_enabled: object = None,
        anchor_identity: object = None,
        extra_lora: str = "",
        extra_lora_weight: object = "",
        extra_lora_trigger: str = "",
        actor: str = "her",
    ) -> dict:
        prompt = (prompt or "").strip()
        if len(prompt) < 4:
            raise ComfyError("提示词太短了，至少写几个英文标签，比如「1girl, night balcony, city lights」")

        cfg_mode = style_mod.get_mode(mode)
        saved = self.load_modes().get(cfg_mode["key"], {}) or {}
        aspect = aspect or saved.get("aspect") or cfg_mode["aspect"]
        quality = quality or saved.get("quality") or cfg_mode["quality"]
        artist = artist or saved.get("artist") or cfg_mode["artist"]
        artist_custom = (artist_custom or "").strip() or str(saved.get("artist_custom") or "")
        width, height = style_mod.aspect_box(aspect)
        out_w, out_h = style_mod.output_box(width, height, quality)

        steps = int(float(steps)) if str(steps).strip() not in ("", "0", "0.0", "None") else int(saved.get("steps") or cfg_mode["steps"])
        cfg = float(cfg) if str(cfg).strip() not in ("", "0", "0.0", "None") else float(saved.get("cfg") or cfg_mode["cfg"])
        sampler = sampler or saved.get("sampler") or cfg_mode["sampler"]
        scheduler = scheduler or saved.get("scheduler") or cfg_mode["scheduler"]
        lora = float(lora_strength) if str(lora_strength).strip() not in ("", "-1", "-1.0", "None") else float(saved.get("lora_strength") or style_mod.LORA_STRENGTH)
        seed = int(seed) if int(seed) >= 0 else random.randint(1, 4294967295)

        extra_lora = (extra_lora or "").strip() or str(saved.get("extra_lora") or "")
        extra_trigger = (extra_lora_trigger or "").strip() or str(saved.get("extra_lora_trigger") or "")
        if str(extra_lora_weight).strip() not in ("", "-1", "-1.0", "None"):
            extra_weight = float(extra_lora_weight)
        else:
            extra_weight = float(saved.get("extra_lora_weight") or 0.0)
        if not extra_lora:
            extra_weight = 0.0

        base = style_mod.mode_base(mode)
        if (out_w, out_h) != (width, height):
            upscalers = await self.comfy.upscalers()
            if style_mod.UPSCALE_MODEL not in upscalers:
                raise ComfyError(
                    f"没有放大模型「{style_mod.UPSCALE_MODEL}」，2K/4K 档用不了。"
                    f"把它放进 ComfyUI/models/upscale_models，或改成「标准」档。现有：{', '.join(upscalers[:6]) or '空'}"
                )

        if base == "anima":
            unet = str(saved.get("unet_name") or style_mod.ANIMA_FILES["unet"])
            te = str(saved.get("te_name") or style_mod.ANIMA_FILES["te"])
            vae = str(saved.get("vae_name") or style_mod.ANIMA_FILES["vae"])
            unets = await self.comfy.unets()
            if unet not in unets:
                raise ComfyError(f"ComfyUI 的 diffusion_models 里没有「{unet}」。现有：{', '.join(unets[:6]) or '空'}")
            tes = await self.comfy.text_encoders()
            if te not in tes:
                raise ComfyError(f"text_encoders 里没有「{te}」。现有：{', '.join(tes[:6]) or '空'}")
            vaes = await self.comfy.vaes()
            if vae not in vaes:
                raise ComfyError(f"vae 目录里没有「{vae}」。现有：{', '.join(vaes[:6]) or '空'}")
            workflow = style_mod.build_anima_workflow(
                prompt=prompt,
                negative_extra=negative_extra,
                width=width,
                height=height,
                steps=steps,
                cfg=cfg,
                sampler=sampler,
                scheduler=scheduler,
                seed=seed,
                quality=quality,
                extra_lora=extra_lora,
                extra_lora_weight=extra_weight,
                extra_lora_trigger=extra_trigger,
                unet_name=unet,
                te_name=te,
                vae_name=vae,
                prompt_prefix=str(saved.get("prompt_prefix") or style_mod.ANIMA_PREFIX),
            )
        else:
            ckpts = await self.comfy.checkpoints()
            if style_mod.CKPT not in ckpts:
                raise ComfyError(f"ComfyUI 里没有 checkpoint「{style_mod.CKPT}」。现有：{', '.join(ckpts[:6])}")
            workflow = style_mod.build_workflow(
                prompt=prompt,
                negative_extra=negative_extra,
                artist=artist,
                artist_custom=artist_custom,
                width=width,
                height=height,
                steps=steps,
                cfg=cfg,
                sampler=sampler,
                scheduler=scheduler,
                lora_strength=lora,
                seed=seed,
                quality=quality,
                extra_lora=extra_lora,
                trait_boost=bool(saved.get("trait_boost")),
                extra_lora_weight=extra_weight,
                extra_lora_trigger=extra_trigger,
                char_lora_enabled=(
                bool(saved.get("char_lora_enabled", True)) if char_lora_enabled is None else bool(char_lora_enabled)
            ),
            negative_override=(
                bool(saved.get("negative_override", False)) if negative_override is None else bool(negative_override)
            ),
            anchor_enabled=(
                bool(saved.get("anchor_enabled", True)) if anchor_enabled is None else bool(anchor_enabled)
            ),
            anchor_identity=(
                str(saved.get("anchor_identity") or "") if anchor_identity is None else str(anchor_identity or "")
            ),
            char_lora=str(saved.get("char_lora") or style_mod.LORA),
                char_lora_strength=lora,
                detail_denoise=float(saved.get("detail_denoise") or 0.5),
                detail_steps=int(saved.get("detail_steps") or 18),
                prompt_prefix=str(saved.get("prompt_prefix") or ""),
                face_detail=bool(saved.get("face_detail")),
                face_denoise=float(saved.get("face_denoise") or 0.4),
                face_bbox_threshold=float(saved.get("face_bbox_threshold") or 0.5),
            tile_denoise=float(saved.get("tile_denoise") or style_mod.TILE_DENOISE),
            tile_overlap=int(saved.get("tile_overlap") or style_mod.TILE_OVERLAP),
            tile_feather=int(saved.get("tile_feather") or style_mod.TILE_FEATHER),
            tile_irregularity=float(saved.get("tile_irregularity") or style_mod.TILE_IRREGULARITY),
            tile_steps=int(saved.get("tile_steps") or style_mod.TILE_STEPS),
            )

        started = time.time()
        try:
            workflow = style_mod._apply_actor_prefix(workflow, actor)
        except Exception:
            pass
        prompt_id = await self.comfy.submit(workflow)
        entry = await self.comfy.wait(prompt_id)
        elapsed = round(time.time() - started, 1)

        images = []
        for node_out in (entry.get("outputs") or {}).values():
            for img in node_out.get("images") or []:
                if not img.get("filename"):
                    continue
                raw = await self.comfy.view(
                    img["filename"], img.get("subfolder", ""), img.get("type", "output")
                )
                day = time.strftime("%Y-%m-%d")
                folder = self.gallery_dir / day
                folder.mkdir(parents=True, exist_ok=True)
                name = f"{time.strftime('%H%M%S')}-{seed}.png"
                path = folder / name
                path.write_bytes(raw)
                images.append(
                    {
                        "path": str(path),
                        "rel": str(path.relative_to(self.data_dir)),
                        "filename": name,
                        "seed": seed,
                        "elapsed": elapsed,
                        "size": f"{out_w}x{out_h}",
                        "thumb": self._thumb_b64(path),
                    }
                )

        if not images:
            raise ComfyError("出图完成但没拿到图片文件，去 ComfyUI 的 output 目录看看")

        artist_label = "自定义" if artist_custom else (style_mod.ARTISTS.get(artist) or {}).get("label", artist)
        rows = self._load_index()
        for item in images:
            rows.append(
                {
                    "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "rel": item["rel"],
                    "mode": cfg_mode["key"],
                    "mode_label": cfg_mode["label"],
                    "style": cfg_mode["key"],
                    "style_label": cfg_mode["label"],
                    "artist": artist,
                    "artist_label": artist_label,
                    "artist_custom": artist_custom,
                    "aspect": aspect,
                    "quality": quality,
                    "prompt": prompt,
                    "width": out_w,
                    "height": out_h,
                    "steps": steps,
                    "cfg": cfg,
                    "sampler": sampler,
                    "scheduler": scheduler,
                    "lora_strength": lora,
                    "extra_lora": extra_lora,
                    "extra_lora_weight": extra_weight,
                    "extra_lora_trigger": extra_trigger,
                    "seed": seed,
                    "elapsed": elapsed,
                    "thumb": item.get("thumb", ""),
                }
            )
        self._save_index(rows)

        warnings = []
        low = (prompt or "").lower()
        if "whale tail" in low:
            warnings.append("提示词里的 whale tail 在 danbooru 上是「丁字裤背影」，想要鲸尾请改写成 cetacean tail / fluke / tail fin")
        if "whale fin ears" in low:
            warnings.append("whale fin ears 不是标准标签，建议用 fin ears")
        boost = style_mod.boost_for_prompt(prompt) if bool(saved.get("trait_boost")) else ""

        return {
            "images": images,
            "mode": cfg_mode["key"],
            "mode_label": cfg_mode["label"],
            "artist": artist,
            "artist_label": artist_label,
            "artist_string": style_mod.artist_string(artist, artist_custom),
            "aspect": aspect,
            "quality": quality,
            "checkpoint": style_mod.CKPT,
            "prompt": prompt,
            "boost_applied": bool(boost),
            "warnings": warnings,
            "params": {
                "width": out_w,
                "height": out_h,
                "base_width": width,
                "base_height": height,
                "steps": steps,
                "cfg": cfg,
                "sampler": sampler,
                "scheduler": scheduler,
                "lora_strength": lora,
                "seed": seed,
                "quality": quality,
                "extra_lora": extra_lora,
                "extra_lora_weight": extra_weight,
                "extra_lora_trigger": extra_trigger,
            },
            "elapsed": elapsed,
            "prompt_id": prompt_id,
        }
