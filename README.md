# 小元的画板（astrbot_plugin_picture_atelier）

本地 ComfyUI 出图：可调画师串 / 比例 / 2K–4K 画质，附控制台与画廊

## 功能

- 对接本地 ComfyUI（默认 127.0.0.1:8188），排队与回收产物
- 复刻现役管线：waiIllustrious 底模 + 个人 LoRA，可调画师串、比例、画质
- 控制台 + 画廊：看历史出图、健康检查、GPU 忙时的让路门禁

## 安装

1. 把本仓库放进 AstrBot 的插件目录：`data/plugins/`（或直接在插件管理里从仓库安装）。
2. 在插件配置页按需填写下面的项，保存后重载插件。
3. 依赖：纯 Python 实现，无额外安装（见 `requirements.txt` 是否为空）。

## 配置

- `comfy_url`：ComfyUI 地址
- `comfy_output_dir`：ComfyUI 输出目录（读产物用）
- `default_model / default_lora`：默认底模与 LoRA 文件名

## 说明

- 本插件为作者自用插件整理而成，按现状（as-is）提供，欢迎 issue / PR。
- 默认路径为占位值，请按自己机器的实际情况改。

## 许可

MIT，见 [LICENSE](LICENSE)。
