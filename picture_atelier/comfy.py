"""很薄的 ComfyUI HTTP 客户端：只要能提交工作流、等结果、取图、看健康。"""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

import aiohttp


class ComfyError(RuntimeError):
    """调用 ComfyUI 失败。message 直接给模型/控制台看，所以写人话。"""


class ComfyClient:
    def __init__(self, base_url: str = "http://127.0.0.1:8188", timeout: float = 300.0):
        self.base_url = (base_url or "http://127.0.0.1:8188").rstrip("/")
        self.timeout = float(timeout or 300.0)
        self._client_id = uuid.uuid4().hex

    async def _get(self, path: str, **params) -> Any:
        url = f"{self.base_url}{path}"
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as sess:
                async with sess.get(url, params=params or None) as resp:
                    if resp.status != 200:
                        text = await resp.text()
                        raise ComfyError(f"ComfyUI {path} 返回 HTTP {resp.status}: {text[:300]}")
                    ctype = resp.headers.get("Content-Type", "")
                    if "json" in ctype:
                        return await resp.json()
                    return await resp.read()
        except aiohttp.ClientError as exc:
            raise ComfyError(f"连不上 ComfyUI（{self.base_url}）：{exc}") from exc
        except asyncio.TimeoutError as exc:
            raise ComfyError(f"ComfyUI 响应超时（{path}）") from exc

    async def health(self) -> dict:
        stats = await self._get("/system_stats")
        system = (stats or {}).get("system") or {}
        devices = (stats or {}).get("devices") or []
        dev = devices[0] if devices else {}
        vram_free = float(dev.get("vram_free") or 0) / (1024 ** 3)
        return {
            "up": True,
            "base_url": self.base_url,
            "version": system.get("comfyui_version") or "",
            "device": dev.get("name") or "",
            "vram_free_gb": round(vram_free, 2),
        }


    @staticmethod
    def _combo(options) -> list:
        """新版 ComfyUI 把下拉项写成 ["COMBO", {"options": [...]}]，老版是 [[...], {...}]，两种都要认。"""
        if not isinstance(options, (list, tuple)) or not options:
            return []
        head = options[0]
        if isinstance(head, (list, tuple)):
            return [str(x) for x in head]
        if head == "COMBO" and len(options) > 1 and isinstance(options[1], dict):
            inner = options[1].get("options") or []
            return [str(x) for x in inner]
        return []

    async def object_info(self) -> dict:
        return await self._get("/object_info")

    async def checkpoints(self) -> list[str]:
        info = await self.object_info()
        node = info.get("CheckpointLoaderSimple") or {}
        options = node.get("input", {}).get("required", {}).get("ckpt_name")
        return self._combo(options)

    async def upscalers(self) -> list[str]:
        """放大器模型清单（models/upscale_models）。"""
        info = await self.object_info()
        node = info.get("UpscaleModelLoader") or {}
        options = node.get("input", {}).get("required", {}).get("model_name")
        return self._combo(options)

    async def loras(self) -> list[str]:
        info = await self.object_info()
        node = info.get("LoraLoader") or {}
        options = node.get("input", {}).get("required", {}).get("lora_name")
        return self._combo(options)

    async def unets(self) -> list[str]:
        """diffusion_models 目录下的 UNET（Anima 等分离式底模用）。"""
        info = await self.object_info()
        node = info.get("UNETLoader") or {}
        options = node.get("input", {}).get("required", {}).get("unet_name")
        return self._combo(options)

    async def text_encoders(self) -> list[str]:
        info = await self.object_info()
        node = info.get("CLIPLoader") or {}
        options = node.get("input", {}).get("required", {}).get("clip_name")
        return self._combo(options)

    async def vaes(self) -> list[str]:
        info = await self.object_info()
        node = info.get("VAELoader") or {}
        options = node.get("input", {}).get("required", {}).get("vae_name")
        return self._combo(options)

    async def queue(self) -> dict:
        data = await self._get("/queue")
        return {
            "running": len(data.get("queue_running") or []),
            "pending": len(data.get("queue_pending") or []),
        }

    async def submit(self, workflow: dict) -> str:
        payload = {"prompt": workflow, "client_id": self._client_id}
        url = f"{self.base_url}/prompt"
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60)) as sess:
                async with sess.post(url, json=payload) as resp:
                    body = await resp.json(content_type=None)
                    if resp.status != 200 or not body.get("prompt_id"):
                        node_errors = body.get("node_errors") or body.get("error") or body
                        raise ComfyError(f"ComfyUI 拒收工作流：{json.dumps(node_errors, ensure_ascii=False)[:400]}")
                    return str(body["prompt_id"])
        except aiohttp.ClientError as exc:
            raise ComfyError(f"提交工作流失败：{exc}") from exc

    async def wait(self, prompt_id: str, timeout: float | None = None) -> dict:
        limit = float(timeout or self.timeout)
        deadline = asyncio.get_event_loop().time() + limit
        last_err = ""
        while asyncio.get_event_loop().time() < deadline:
            try:
                history = await self._get(f"/history/{prompt_id}")
            except ComfyError as exc:
                last_err = str(exc)
                history = {}
            entry = (history or {}).get(prompt_id)
            if entry:
                status = entry.get("status") or {}
                if status.get("status_str") == "error":
                    messages = status.get("messages") or []
                    raise ComfyError(f"ComfyUI 执行报错：{json.dumps(messages[-1:], ensure_ascii=False)[:400]}")
                if entry.get("outputs"):
                    return entry
            await asyncio.sleep(0.6)
        raise ComfyError(f"等图超时（{int(limit)} 秒没出结果）{('：' + last_err) if last_err else ''}")

    async def view(self, filename: str, subfolder: str = "", folder_type: str = "output") -> bytes:
        data = await self._get(
            "/view", filename=filename, subfolder=subfolder, type=folder_type
        )
        if not isinstance(data, (bytes, bytearray)):
            raise ComfyError("取图失败：ComfyUI 没有返回图片数据")
        return bytes(data)

    async def free(self, unload_models: bool = True, free_memory: bool = True) -> bool:
        url = f"{self.base_url}/free"
        payload = {"unload_models": bool(unload_models), "free_memory": bool(free_memory)}
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as sess:
                async with sess.post(url, json=payload) as resp:
                    return resp.status == 200
        except aiohttp.ClientError:
            return False

    async def interrupt(self) -> bool:
        url = f"{self.base_url}/interrupt"
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as sess:
                async with sess.post(url, json={}) as resp:
                    return resp.status == 200
        except aiohttp.ClientError:
            return False
