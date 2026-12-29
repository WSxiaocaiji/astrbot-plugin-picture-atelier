"""精致图画师 · 小元（v0.2.0）

复刻她现役那条 ComfyUI 管线（waiIllustrious + xy_final LoRA + 画师串/外貌锚定 + 长负面词），
在它上面开放四个可调档：画师串、比例、画质（标准/2K/4K）、以及采样细节。
插件只加能力，不改她现役的画图配置。
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.message_components import Image
from astrbot.api.star import Context, Star, StarTools, register
from astrbot.api.web import error_response, json_response, request

from .picture_atelier import styles as style_mod
from .picture_atelier.comfy import ComfyClient, ComfyError
from .picture_atelier import spice as spice_mod
from .picture_atelier.engine import RenderEngine

PLUGIN_NAME = "astrbot_plugin_picture_atelier"
VERSION = "0.10.3"

_PAINT_PAUSE_FILE = r"C:\xiaoyuan-activity\state\paint_paused"
_GAME_PAUSE_FILE = r"C:\xiaoyuan-activity\state\game_pause"
_PAINT_GAME_EXES = {
    "genshinimpact.exe", "yuanshen.exe", "starrail.exe", "zenlesszonezero.exe",
    "league of legends.exe", "valorant.exe", "cs2.exe", "r5apex.exe",
    "overwatch.exe", "eldenring.exe", "blackmythwukong.exe", "stardew valley.exe",
    "balatro.exe", "wutheringwaves.exe", "hogwarts legacy.exe", "cyberpunk2077.exe",
    "thefinals.exe", "naraka.exe", "arknightsendfield.exe", "bilibili.exe",
}


def _paint_busy_reason() -> str:
    """显卡让路判定：训练 / 你在打游戏 / 手动喊停 期间不让画室抢显卡。空串=可以画。"""
    from pathlib import Path

    if Path(_PAINT_PAUSE_FILE).exists():
        return "画室今天先歇着（维护/训练期间不占显卡），等会儿再画"
    if Path(_GAME_PAUSE_FILE).exists():
        return "你正忙着呢，画室先让一让，等你有空再画"
    try:
        import psutil
    except Exception:
        return ""
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            name = (proc.info.get("name") or "").lower()
        except Exception:
            continue
        if name in _PAINT_GAME_EXES or name.endswith("-win64-shipping.exe"):
            return "你在打游戏，画室先让一让，等你打完再画"
        if "python" in name:
            try:
                cmd = " ".join(proc.cmdline() or [])
            except Exception:
                continue
            if "sdxl_train_network" in cmd or "resume_char80" in cmd:
                return "LoRA 还在训练，画室先让一让，别把显卡抢了"
    return ""



def _json(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False)


_INFLIGHT: dict[str, "asyncio.Task"] = {}


@register(PLUGIN_NAME, "lead", "精致图画师：本地 ComfyUI 出图（画师串 / 比例 / 2K-4K 可调）", VERSION)
class PictureAtelierPlugin(Star):
    def __init__(self, context: Context, config: dict | None = None):
        super().__init__(context)
        self.config = config or {}
        try:
            data_dir = StarTools.get_data_dir(PLUGIN_NAME)
        except Exception:  # 桩测试或异常环境
            data_dir = Path(__file__).parent / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        self.data_dir = Path(data_dir)
        self._comfy_client: ComfyClient | None = None
        self._engine_cache: RenderEngine | None = None
        self._register_web_apis()
        logger.info(f"[picture_atelier] data dir: {self.data_dir}")

    # ------------------------------------------------------------ 基础配置
    def _cfg(self, key: str, default: Any = None) -> Any:
        if key in self.config and self.config.get(key) is not None:
            return self.config.get(key)
        return default

    def _enabled(self) -> bool:
        return bool(self._cfg("enable", True))

    def _comfy(self) -> ComfyClient:
        base = str(self._cfg("comfy_base_url", "http://127.0.0.1:8188"))
        timeout = float(self._cfg("timeout", 300))
        if self._comfy_client is None or self._comfy_client.base_url != base.rstrip("/"):
            self._comfy_client = ComfyClient(base, timeout)
        return self._comfy_client

    def _engine(self) -> RenderEngine:
        if self._engine_cache is None:
            self._engine_cache = RenderEngine(self.data_dir, self._comfy(), self._cfg("comfy_output_dir", ""))
        else:
            self._engine_cache.comfy = self._comfy()
        return self._engine_cache

    def _denied(self, event: AstrMessageEvent, tool: str) -> str:
        if not self._enabled():
            return _json({"ok": False, "error": "画师插件已关闭（控制台 → 设置 → 启用画师）"})
        if self._cfg("admin_only", False) and not event.is_admin():
            logger.info(f"[picture_atelier] {tool} denied: not admin")
            return _json({"ok": False, "error": "画师插件只对管理员开放"})
        return ""

    def _companion_hooks(self, event):
        """打开/关闭 companion 的外部图捕获窗口（失败静默），让插件出图进产出图库。"""
        try:
            import importlib.util
            base = Path(__file__).resolve().parent.parent / "astrbot_plugin_private_companion" / "astrbot_host"
            path = base / "core_reply_external_images.py"
            if not path.exists():
                return None
            spec = importlib.util.spec_from_file_location("_xy_companion_external_images", str(path))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
        except Exception:
            return None

    async def _attach(self, event: AstrMessageEvent, images: list[dict], actor: str = "her") -> None:
        comps = []
        for item in images[:4]:
            path = Path(item.get("path", ""))
            if path.exists():
                comps.append(Image.fromFileSystem(str(path)))
        if comps:
            hooks = self._companion_hooks(event) if str(actor).lower() != "me" else None
            try:
                if hooks is not None:
                    try:
                        hooks.observe_external_tool_begin(event, "picture_render", {"prompt": "", "source": "picture_atelier"})
                    except Exception:
                        hooks = None
                await event.send(event.chain_result(comps))
                if hooks is not None:
                    try:
                        hooks.observe_external_tool_send_returned(event, event.chain_result(comps))
                    except Exception:
                        pass
            except Exception as exc:  # 发图失败不影响出图结果
                logger.warning(f"[picture_atelier] 发图失败: {exc}")
            finally:
                if hooks is not None:
                    try:
                        hooks.observe_external_tool_end(event, "picture_render")
                    except Exception:
                        pass

    # ------------------------------------------------------------ 工具
    @filter.llm_tool(name="picture_styles")
    async def tool_styles(self, event: AstrMessageEvent) -> str:
        """查看画图档位、画师串预设、比例与画质档，以及每个参数的建议值。

        画图前不确定该用什么参数就先调这个。

        Returns:
            string: JSON，含 modes / artists / aspects / qualities / fields（字段说明与建议值）
        """
        deny = self._denied(event, "picture_styles")
        if deny:
            return deny
        payload = style_mod.options_payload()
        payload["presets"] = self._engine().load_presets()
        payload["defaults"] = self._settings()
        return _json({"ok": True, **payload})

    @filter.llm_tool(name="picture_render")
    async def tool_render(
        self,
        event: AstrMessageEvent,
        prompt: str,
        mode: str = "",
        artist: str = "",
        aspect: str = "",
        quality: str = "",
        steps: int = 0,
        cfg: float = 0.0,
        sampler: str = "",
        scheduler: str = "",
        lora_strength: float = -1.0,
        seed: int = -1,
        negative_extra: str = "",
        extra_lora: str = "",
        extra_lora_weight: float = -1.0,
        extra_lora_trigger: str = "",
    ) -> str:
        """用本地 ComfyUI 画图，并把图直接发到聊天里。

        Args:
            prompt(string): 英文 Danbooru 标签，逗号分隔，例如 "1girl, solo, night balcony, city lights, looking at viewer, soft light"
            mode(string): refined（精致档，用她调好的参数；默认）或 comfort（现役档，快一点）
            artist(string): 画师串预设 none/ethereal/crystal/soft/poster，留空用档位默认
            aspect(string): portrait（竖图 832x1216）/ square（方图 1024）/ landscape（横图 1216x832）
            quality(string): 留空＝跟档位存档（现役/精致默认 2k_detail，长边 2048）；standard＝原图 832x1216（只有她明确要「原图」时才用）；2k_detail＝2K 细节重绘；2k_tile/4k_tile＝分块重绘（很慢，尽量别用）
            steps(number): 采样步数，留 0 用档位默认
            cfg(number): 提示词强度，留 0 用档位默认（6.0）
            sampler(string): 采样器，留空用档位默认
            scheduler(string): 调度器，留空用档位默认
            lora_strength(number): LoRA 强度 0~1，-1 表示用默认 0.5
            seed(number): 随机种子，-1 随机
            negative_extra(string): 追加负面词
            extra_lora(string): 附加 LoRA 文件名（ComfyUI/models/loras 里的），想叠光影/风格 LoRA 时用，留空不加
            extra_lora_weight(number): 附加 LoRA 权重 0~1，-1 用档位默认（光影类一般 0.35~0.5）
            extra_lora_trigger(string): 附加 LoRA 的触发词，会自动加到提示词最前面

        Returns:
            string: JSON，含落盘路径、尺寸、参数、耗时
        """
        deny = self._denied(event, "picture_render")
        if deny:
            return deny
        params = dict(
            prompt=prompt,
            mode=mode or str(self._cfg("default_mode", "refined")),
            aspect=aspect,
            quality=(quality or ""),
            artist=artist or str(self._cfg("default_artist", "")),
            steps=(steps or ""),
            cfg=(cfg or ""),
            sampler=sampler,
            scheduler=scheduler,
            lora_strength=("" if float(lora_strength) < 0 else float(lora_strength)),
            seed=int(seed if seed is not None else -1),
            negative_extra=negative_extra,
            extra_lora=extra_lora,
            extra_lora_weight=("" if float(extra_lora_weight) < 0 else float(extra_lora_weight)),
            extra_lora_trigger=extra_lora_trigger,
            actor="her",
        )
        if not bool(self._cfg("async_render", True)):
            return await self._render_sync(event, params)
        key = str(getattr(event, "unified_msg_origin", "") or "default")
        prev = _INFLIGHT.get(key)
        if prev is not None and not prev.done():
            note = "上一张还在画，这张排在它后面；画好会按顺序发出来，你可以先聊别的。"
        else:
            note = "已经开始画了（大约 1~4 分钟），画好会直接把图发到聊天里；这期间可以先聊别的。"
        task = asyncio.create_task(self._render_and_deliver(event, params, prev))
        _INFLIGHT[key] = task
        task.add_done_callback(lambda t, k=key: _INFLIGHT.pop(k, None) if _INFLIGHT.get(k) is t else None)
        return _json({"ok": True, "started": True, "note": note})

    def _register_created_image(self, result, params) -> None:
        """新图落盘后同步进创作账本（任何失败都不影响出图）。"""
        try:
            payload = result if isinstance(result, dict) else {}
            path = str(payload.get("path") or payload.get("file") or payload.get("output") or "")
            if not path:
                return
            import importlib.util as _ilu
            spec = _ilu.spec_from_file_location(
                "xy_creations", r"C:\xiaoyuan-activity\src\creations.py")
            module = _ilu.module_from_spec(spec)
            spec.loader.exec_module(module)
            prompt = str((params or {}).get("prompt") or "").strip()
            module.record_image(prompt[:40] or "一张画", path, source="picture_atelier",
                                meta={"prompt": prompt[:200],
                                      "mode": str((params or {}).get("mode") or "")})
        except Exception:  # noqa: BLE001
            pass

    async def _render_sync(self, event: AstrMessageEvent, params: dict) -> str:
        busy = _paint_busy_reason()
        if busy:
            return _json({"ok": False, "error": busy})
        try:
            result = await self._engine().render(**params)
            self._register_created_image(result, params)
        except ComfyError as exc:
            return _json({"ok": False, "error": str(exc)})
        except Exception as exc:
            logger.exception("[picture_atelier] render failed")
            return _json({"ok": False, "error": f"出图失败：{exc}"})
        if bool(self._cfg("send_images", True)):
            await self._attach(event, result["images"], actor=params.get("actor", "her"))
        return _json(
            {
                "ok": True,
                "mode": result["mode_label"],
                "artist": result["artist_label"],
                "size": f"{result['params']['width']}x{result['params']['height']}",
                "params": result["params"],
                "elapsed": result["elapsed"],
                "images": [{"file": i["rel"], "seed": i["seed"]} for i in result["images"]],
                "note": "图已经发到聊天里了。" if bool(self._cfg("send_images", True)) else "图已存到画廊。",
            }
        )

    async def _render_and_deliver(self, event: AstrMessageEvent, params: dict, prev=None) -> None:
        busy = _paint_busy_reason()
        if busy:
            await self._notify(event, busy)
            return
        if prev is not None and not prev.done():
            try:
                await asyncio.shield(prev)
            except Exception:
                pass
        try:
            result = await self._engine().render(**params)
            self._register_created_image(result, params)
        except ComfyError as exc:
            logger.warning(f"[picture_atelier] async render failed: {exc}")
            try:
                await self._comfy().interrupt()
            except Exception:
                pass
            await self._free_comfy()
            await self._notify(event, f"唔，这张没画出来：{exc}")
            return
        except Exception as exc:
            logger.exception("[picture_atelier] async render crashed")
            await self._free_comfy()
            await self._notify(event, f"唔，画的时候出了点岔子：{exc}")
            return
        if bool(self._cfg("send_images", True)):
            await self._attach(event, result["images"], actor=params.get("actor", "her"))
        await self._free_comfy()
        await self._notify(
            event,
            f"画好了（{result['mode_label']} · {result['elapsed']}s · {result['params']['width']}x{result['params']['height']}）",
        )

    async def _free_comfy(self) -> None:
        if not bool(self._cfg("free_after_render", True)):
            return
        try:
            ok = await self._comfy().free()
            logger.info(f"[picture_atelier] free vram ok={ok}")
        except Exception as exc:
            logger.debug(f"[picture_atelier] free vram failed: {exc}")

    async def _notify(self, event: AstrMessageEvent, text: str) -> None:
        try:
            await event.send(event.plain_result(text))
        except Exception as exc:
            logger.warning(f"[picture_atelier] 通知发送失败: {exc}")

    @filter.llm_tool(name="picture_export_cover")
    async def tool_export_cover(self, event: AstrMessageEvent, filename: str = "", anchor: float = 0.0) -> str:
        """把已经画好的一张图裁成 QQ 名片封面（3:1 横条）并转成可直接上传的 jpg。

        Args:
            filename (string): 图片文件名，例如 atelier_00106_.png；留空就用画廊里最新的一张
            anchor (number): 竖向取景位置，0=自动（默认偏上），0.5=居中，1=贴底
        """
        deny = self._denied(event, "picture_export_cover")
        if deny:
            return self._fail("picture_export_cover", deny)
        name = (filename or "").strip()
        try:
            if not name:
                rows = self._engine().gallery(limit=1)
                if not rows:
                    return self._fail("picture_export_cover", "画廊里还没有图，先画一张")
                name = str(rows[0].get("rel") or "")
            info = self._engine().export(name, kind="qq_cover", anchor=float(anchor or 0))
        except Exception as exc:  # noqa: BLE001
            logger.debug("[picture_atelier] export tool failed: %s", exc)
            return self._fail("picture_export_cover", str(exc))
        return self._ok(tool="picture_export_cover", **info,
                        note="已导出 %dx%d、%s KB，可直接上传" % (info["width"], info["height"], info["kb"]))

    @filter.llm_tool(name="picture_gallery")
    async def tool_gallery(self, event: AstrMessageEvent, limit: int = 8) -> str:
        """看她最近画过的图（文件名、档位、画师串、提示词、尺寸）。

        Args:
            limit(number): 返回多少条，默认 8

        Returns:
            string: JSON 列表
        """
        deny = self._denied(event, "picture_gallery")
        if deny:
            return deny
        return _json({"ok": True, "items": self._engine().gallery(limit)})

    @filter.llm_tool(name="picture_health")
    async def tool_health(self, event: AstrMessageEvent) -> str:
        """检查画图后端（ComfyUI）在不在、显存够不够、有哪些 checkpoint / 放大模型。

        Returns:
            string: JSON
        """
        deny = self._denied(event, "picture_health")
        if deny:
            return deny
        try:
            health = await self._comfy().health()
            ckpts = await self._comfy().checkpoints()
            upscalers = await self._comfy().upscalers()
        except ComfyError as exc:
            return _json({"ok": False, "error": str(exc)})
        return _json(
            {
                "ok": True,
                "health": health,
                "checkpoints": ckpts,
                "upscalers": upscalers,
                "stats": self._engine().stats(),
            }
        )

    @filter.llm_tool(name="picture_manual")
    async def tool_manual(self, event: AstrMessageEvent) -> str:
        """画精致图的套路说明（画师串怎么挑、比例画质怎么选、提示词怎么写、常见坑）。

        Returns:
            string: 纯文本手册摘要
        """
        deny = self._denied(event, "picture_manual")
        if deny:
            return deny
        return _json({"ok": True, "manual": MANUAL_TEXT})


    @filter.on_llm_request()
    async def hint_draw_here(self, event: AstrMessageEvent, request) -> None:
        try:
            if not bool(self._cfg("her_draw_via_atelier", False)):
                return
            hint = (
                "【画图走 picture_atelier】需要画图时一律调用 picture_render"
                "（mode=comfort 就是平时那套；mode=refined 是精致图档），不要再走旧的 image_generation。"
                "参数已经在控制台设好，你只需要写好英文 Danbooru 提示词。"
            )
            base = getattr(request, "system_prompt", "") or ""
            request.system_prompt = base.rstrip() + "\n\n" + hint
        except Exception as exc:  # pragma: no cover
            logger.debug(f"[picture_atelier] hint hook skipped: {exc}")

    # ------------------------------------------------------------ 命令
    @filter.command_group("画")
    def picture_group(self):
        """画图小命令：/画 档位"""

    @picture_group.command("档位")
    async def cmd_styles(self, event: AstrMessageEvent):
        lines = []
        for item in style_mod.mode_list():
            lines.append(f"· {item['key']}（{item['label']}）：{item['steps']} 步、{item['sampler']}｜{item['summary']}")
        lines.append("画师串：" + "、".join(f"{k}={v['label']}" for k, v in style_mod.ARTISTS.items()))
        lines.append("画质：" + "、".join(f"{k}={v['label']}" for k, v in style_mod.QUALITY_TIERS.items()))
        yield event.plain_result("画图档位：\n" + "\n".join(lines))

    # ------------------------------------------------------------ Web API
    def _register_web_apis(self) -> None:
        routes = [
            ("page/overview", self.page_overview, ["GET"], "概览"),
            ("page/options", self.page_options, ["GET"], "参数与说明"),
            ("page/render", self.page_render, ["POST"], "出图"),
            ("page/gallery", self.page_gallery, ["GET"], "画廊"),
            ("page/export", self.page_export, ["POST"], "导出可上传的 jpg（默认 QQ 封面）"),
            ("page/health", self.page_health, ["GET"], "后端状态"),
            ("page/interrupt", self.page_interrupt, ["POST"], "中断当前任务"),
            ("page/settings", self.page_settings, ["GET"], "读设置"),
            ("page/settings/save", self.page_settings_save, ["POST"], "存设置"),
            ("page/presets", self.page_presets, ["GET"], "画师串预设"),
            ("page/spice", self.page_spice, ["GET"], "第三方提示词选择器：可选项目录"),
            ("page/spice/compose", self.page_spice_compose, ["POST"], "第三方提示词选择器：拼提示词"),
            ("page/presets/save", self.page_presets_save, ["POST"], "存画师串预设"),
            ("page/presets/delete", self.page_presets_delete, ["POST"], "删画师串预设"),
            ("page/image", self.page_image, ["GET"], "取图"),
        ]
        for endpoint, handler, methods, desc in routes:
            try:
                self.context.register_web_api(f"/{PLUGIN_NAME}/{endpoint}", handler, methods, desc)
            except Exception as exc:
                logger.warning(f"[picture_atelier] 注册 {endpoint} 失败: {exc}")

    def _settings(self) -> dict:
        return {
            "enable": self._enabled(),
            "admin_only": bool(self._cfg("admin_only", False)),
            "send_images": bool(self._cfg("send_images", True)),
            "comfy_base_url": str(self._cfg("comfy_base_url", "http://127.0.0.1:8188")),
        "comfy_output_dir": str(self._cfg("comfy_output_dir", "")),
            "timeout": float(self._cfg("timeout", 300)),
            "default_mode": str(self._cfg("default_mode", "refined")),
            "default_artist": str(self._cfg("default_artist", "")),
            "her_draw_via_atelier": bool(self._cfg("her_draw_via_atelier", False)),
        }

    async def page_overview(self):
        stats = self._engine().stats()
        health: dict = {}
        ckpts: list[str] = []
        upscalers: list[str] = []
        try:
            health = await self._comfy().health()
            ckpts = await self._comfy().checkpoints()
            upscalers = await self._comfy().upscalers()
        except ComfyError as exc:
            health = {"up": False, "error": str(exc)}
        queue = {"running": 0, "pending": 0}
        try:
            queue = await self._comfy().queue()
        except ComfyError:
            pass
        return json_response(
            {
                "ok": True,
                "version": VERSION,
                "health": health,
                "queue": queue,
                "checkpoints": ckpts,
                "upscalers": upscalers,
                "settings": self._settings(),
                "stats": stats,
                "gallery": self._engine().gallery(12),
                "presets": self._engine().load_presets(),
            }
        )

    async def page_options(self):
        payload = style_mod.options_payload()
        engine = self._engine()
        payload["presets"] = engine.load_presets()
        payload["modes"] = engine.load_modes()
        payload["mode_defaults"] = engine._mode_defaults()
        payload["mode_meta"] = engine.mode_meta()
        payload["warnings"] = engine.mode_warnings()
        payload["settings"] = self._settings()
        try:
            loras = await self._comfy().loras()
        except Exception as exc:
            logger.debug("[picture_atelier] loras failed: %s", exc)
            loras = []
        payload["loras"] = loras
        for key, fn in (("unets", "unets"), ("text_encoders", "text_encoders"), ("vaes", "vaes")):
            try:
                payload[key] = await getattr(self._comfy(), fn)()
            except Exception as exc:
                logger.debug("[picture_atelier] %s failed: %s", key, exc)
                payload[key] = []
        return json_response({"ok": True, **payload})

    async def page_render(self):
        busy = _paint_busy_reason()
        if busy:
            return json_response({"ok": False, "error": busy})
        body = await request.json(default={})
        prompt = str(body.get("prompt") or "").strip()
        try:
            result = await self._engine().render(
                prompt=prompt,
                mode=str(body.get("mode") or self._cfg("default_mode", "refined")),
                aspect=str(body.get("aspect") or ""),
                quality=str(body.get("quality") or ""),
                artist=str(body.get("artist") or ""),
                artist_custom=str(body.get("artist_custom") or ""),
                actor="me",
                steps=body.get("steps", ""),
                cfg=body.get("cfg", ""),
                sampler=str(body.get("sampler") or ""),
                scheduler=str(body.get("scheduler") or ""),
                lora_strength=body.get("lora_strength", ""),
                seed=int(body.get("seed") if body.get("seed") is not None else -1),
                negative_extra=str(body.get("negative_extra") or ""),
                negative_override=(None if body.get("negative_override") is None else bool(body.get("negative_override"))),
                char_lora_enabled=(None if body.get("char_lora_enabled") is None else bool(body.get("char_lora_enabled"))),
                anchor_enabled=(None if body.get("anchor_enabled") is None else bool(body.get("anchor_enabled"))),
                anchor_identity=(None if body.get("anchor_identity") is None else str(body.get("anchor_identity"))),
                extra_lora=str(body.get("extra_lora") or ""),
                extra_lora_weight=body.get("extra_lora_weight", ""),
                extra_lora_trigger=str(body.get("extra_lora_trigger") or ""),
            )
        except ComfyError as exc:
            return error_response(str(exc))
        except Exception as exc:
            logger.exception("[picture_atelier] page_render failed")
            return error_response(f"出图失败：{exc}")
        return json_response({"ok": True, **result})

    async def page_gallery(self):
        limit = int(request.query.get("limit", 24) or 24)
        return json_response({"ok": True, "items": self._engine().gallery(limit)})

    async def page_health(self):
        try:
            health = await self._comfy().health()
            ckpts = await self._comfy().checkpoints()
            upscalers = await self._comfy().upscalers()
            queue = await self._comfy().queue()
        except ComfyError as exc:
            return json_response({"ok": False, "error": str(exc)})
        return json_response(
            {"ok": True, "health": health, "checkpoints": ckpts, "upscalers": upscalers, "queue": queue}
        )

    async def page_spice(self):
        """返回第三方节点提供的下拉目录（控制台自用，不开放给小元）。"""
        try:
            data = spice_mod.options(str(self._cfg("spice_selector_path", "") or ""))
        except spice_mod.SpiceUnavailable as exc:
            return json_response({"available": False, "error": str(exc)})
        except Exception as exc:
            logger.warning("[picture_atelier] page_spice failed: %s", exc)
            return json_response({"available": False, "error": str(exc)})
        return json_response({"available": True, **data})

    async def page_spice_compose(self):
        """把控制台的选择交给第三方节点拼成 正面/负面/完整 三段文本。"""
        body = await request.json(default={})
        try:
            result = spice_mod.compose(body or {}, str(self._cfg("spice_selector_path", "") or ""))
        except spice_mod.SpiceUnavailable as exc:
            return error_response(str(exc))
        except Exception as exc:
            logger.exception("[picture_atelier] page_spice_compose failed")
            return error_response(f"拼接失败：{exc}")
        pos, dup_pos = spice_mod.dedupe_tags(result.get("positive") or "")
        neg, dup_neg = spice_mod.dedupe_tags(result.get("negative") or "")
        full, _dup_full = spice_mod.dedupe_tags(result.get("full") or "")
        result.update({
            "positive": pos,
            "negative": neg,
            "full": full or (pos + (", " + neg if neg else "")),
            "dedupe": {"positive": dup_pos, "negative": dup_neg, "total": dup_pos + dup_neg},
        })
        return json_response({"ok": True, **result})

    async def page_export(self):
        """把画廊里的图导出成可直接上传的 jpg（默认 QQ 名片封面 3:1）。"""
        body = await request.json(default={}) or {}
        name = str(body.get("filename") or body.get("rel") or "").strip()
        kind = str(body.get("kind") or "qq_cover")
        try:
            info = self._engine().export(
                name,
                kind=kind,
                anchor=float(body.get("anchor") or 0),
                ratio=float(body.get("ratio") or 0),
                max_width=int(body.get("max_width") or 0),
            )
        except Exception as exc:  # noqa: BLE001
            logger.debug("[picture_atelier] export failed: %s", exc)
            return error_response(str(exc))
        return json_response(
            {"ok": True, **info,
             "note": "已导出 %dx%d、%s KB，可直接上传" % (info["width"], info["height"], info["kb"])}
        )

    async def page_interrupt(self):
        ok = await self._comfy().interrupt()
        return json_response({"ok": ok, "message": "已让 ComfyUI 中断当前任务" if ok else "中断失败"})

    async def page_settings(self):
        return json_response({"ok": True, "settings": self._settings()})

    async def page_settings_save(self):
        body = await request.json(default={})
        allowed = {
            "enable": bool,
            "admin_only": bool,
            "send_images": bool,
            "comfy_base_url": str,
        "comfy_output_dir": str,
            "timeout": float,
            "default_mode": str,
            "default_artist": str,
            "her_draw_via_atelier": bool,
        }
        for key, caster in allowed.items():
            if key not in body:
                continue
            try:
                value = body[key]
                if caster is bool:
                    self.config[key] = bool(value)
                elif caster is float:
                    self.config[key] = max(30.0, min(1800.0, float(value)))
                else:
                    self.config[key] = str(value)
            except (TypeError, ValueError):
                continue
        if self.config.get("default_mode") not in style_mod.MODES:
            self.config["default_mode"] = "refined"
        if self.config.get("default_artist") not in style_mod.ARTISTS:
            self.config["default_artist"] = ""
        try:
            self.config.save_config()
        except Exception as exc:
            logger.warning(f"[picture_atelier] save_config 失败: {exc}")
        modes = None
        if isinstance(body.get("modes"), dict):
            try:
                modes = self._engine().save_modes(body["modes"])
            except Exception as exc:
                logger.warning(f"[picture_atelier] 保存档位参数失败: {exc}")
        payload = {"ok": True, "settings": self._settings()}
        if modes is not None:
            payload["modes"] = modes
        return json_response(payload)

    async def page_presets(self):
        return json_response({"ok": True, "presets": self._engine().load_presets()})

    async def page_presets_save(self):
        body = await request.json(default={})
        try:
            rows = self._engine().save_preset(str(body.get("name") or ""), str(body.get("artist") or ""))
        except ComfyError as exc:
            return error_response(str(exc))
        return json_response({"ok": True, "presets": rows})

    async def page_presets_delete(self):
        body = await request.json(default={})
        rows = self._engine().delete_preset(str(body.get("name") or ""))
        return json_response({"ok": True, "presets": rows})

    async def page_image(self):
        rel = str(request.query.get("rel", "") or "")
        base = self.data_dir.resolve()
        target = (base / rel).resolve()
        if not str(target).startswith(str(base)) or not target.exists():
            return error_response("图片不存在")
        from astrbot.api.web import file_response

        return file_response(target, content_type="image/png")


MANUAL_TEXT = """画图的档位、画质与画师串怎么选：

1) 先判断意图。她要「跟她平时一样 / 涩图路线」→ mode=comfort；要「精致 / 壁纸感 / 很美」→ mode=refined（默认）。
2) 画师串是最大的质感变量：
   - none：不叠，跟她现在完全一致，最稳。
   - ethereal：通透梦幻（ciloranko+wlop），空气感、体积光，最像星空水晶那类参考图。
   - crystal：水晶冷光（rella+ask），高对比冷调、宝石反光、粒子光点。
   - soft：柔光治愈（anmi+fuzichoco），日常室内更耐看。
   - poster：海报排版（kieed+mika pikazo），平面构成感。
   权重写法 (artist:名字:0.6)，0.4~0.8 之间最稳，超过 1.0 容易崩。
3) 比例：portrait 832x1216（手机壁纸/全身）、square 1024（头像）、landscape 1216x832（电脑壁纸）。
4) 画质：standard 原图最快；2k 长边 2048、4k 长边 3840，都是出完再用 4x-UltraSharp 放大，不改构图只补细节。
5) 参数默认值：steps 32（精致档 40）、cfg 6.0、sampler euler_ancestral（精致档 dpmpp_2m_sde）、scheduler normal（精致档 karras）、LoRA 强度 0.5。
6) 提示词写英文 Danbooru 标签，顺序：主体 → 动作/姿势 → 服装 → 场景 → 光线/氛围 → 镜头/画质。
   例：1girl, solo, sitting on windowsill, white shirt, night city, neon reflections, looking at viewer, soft rim light, depth of field。
7) 手崩加 bad hands, extra fingers；画面脏加 jpeg artifacts, text, watermark；不要堆 quality 词，锚定串已经带了。
8) 固定 seed 只改一个参数，能对比出每个参数的真实影响。
9) 4070 8G：标准档约 15–25 秒，2K 约 25–40 秒，4K 约 60–120 秒；串行出图，一次一张。"""


__all__ = ["PictureAtelierPlugin"]
