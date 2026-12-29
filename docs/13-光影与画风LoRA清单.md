# 画图 LoRA 清单（从两份画风表扒出来的，只挑我们能用的）

> 来源：`F:\百度网盘\下载内容\画风分享\anima优选画风分享.xlsx`、`光辉系优选画风分享.xlsx`
> 适配判断标准：底模是 `waiIllustriousSDXL_v160/v170`、`noobaiXLNAIXL_vPred10Version`、`anima` 系的，我们都能直接用（我们的底模是 `waiIllustriousSDXL_v170`）。
> 最后更新：2026-12-02

## 一、光影 LoRA（你要的就是这个）

### Dramatic Lighting Slider（唯一真正的光影 LoRA）

| 项 | 值 |
|---|---|
| 名称 | Dramatic Lighting Slider [Pony, Illustrious] |
| 类型 | 光影滑条（控制打光强弱，不是画风） |
| Civitai | https://civitai.com/models/1105685 |
| 文件 | `SDXL-光影-Dramatic Lighting Slider.safetensors`（2026-12-02 加了架构前缀），**7.7 MB** |
| 直链 | https://civitai.com/api/download/models/1242203?fileId=1147529 |
| 前置 | 需要登录 Civitai；未登录会被跳到 `auth.civitai.com/login` |
| 表里的用法 | `<lora:Dramatic Lighting Slider:5>`（作者那套 UI 是 0–10 刻度，等于我们的 **0.5**），常配 `shadow`、`backlighting`、`sunlight`、`sunshine` |
| 我们插件的建议 | 权重 **0.35–0.5**（0–1.2 刻度）；超过 0.6 会开始压构图、改眼型 |
| 触发词 | 无固定触发词，靠上面的光影词 + 权重控制 |

下载后放到：`D:\ComfyUI\ComfyUI_windows_portable\ComfyUI\models\loras\`
然后在插件控制台「附加 LoRA」里选它、给权重、按需填光影词（如 `backlighting, sunlight`）。

> 备注：它的 v1.0 登记底模是 Pony，但标题挂了 Illustrious，表里的光辉系样例（wai 底模）确实在用，属于跨底模可用的滑条类 LoRA。真跑的时候先看 4 张对比再定要不要留。

## 二、画风 / 画师 LoRA（不是光影，但能提质感）

| LoRA | Civitai | 适合 | 我们插件建议权重 |
|---|---|---|---|
| TRT | https://civitai.com/models/825880?modelVersionId=1060051 | 高对比、硬光摄影感 | 0.45–0.6 |
| 748cm | https://civitai.com/models/1049532 | 柔和厚涂、色块感 | 0.4–0.55 |
| qiandaiyiyu（千代纸羽） | https://civitai.com/models/1264338 | 清亮日系、干净背景 | 0.4–0.55 |
| konya-karasue | https://civitai.com/models/1015964 | 情绪化、氛围浓 | 0.4–0.5 |
| deadpurity | https://civitai.com/models/1457134 | 冷调、去饱和 | 0.35–0.5 |
| anime-in-real | https://civitai.com/models/1979448 | 二次元转写实 | 0.35–0.45（高易崩脸） |
| anima-style | https://civitai.com/models/2735097 | anima 底模原生画风 | 0.5–0.7 |
| anima-style-s1w00p2 | https://civitai.com/models/2654483 | anima 风格变体 | 0.4–0.55 |
| hu45h11w | https://civitai.com/models/2753686 | 强笔触、插画感 | 0.4–0.5 |
| kieed | https://civitai.com/models/2012383 | 海报排版、平面构成 | 0.4–0.55 |
| si-arknights-endfield | https://civitai.com/models/2834394 | 终末地风格、机能风 | 0.45–0.6 |
| priestess | https://civitai.com/models/1161646 | 圣职白袍、冷光 | 0.4–0.5 |
| chisa_stryIXL | https://civitai.com/models/827184 | 少女、清透 | 0.4–0.5 |
| kipfel | https://civitai.com/models/1433447 | 软萌、暖调 | 0.4–0.5 |

## 三、和她的身份 LoRA 怎么共存

她的身份靠 `xy_final.safetensors @ 0.5`。叠第二个 LoRA 的经验：

- 总权重预算：`身份 0.5 + 附加 ≤ 0.6`，两项加起来别超过 1.1，否则脸会漂。
- 优先保证眼睛和耳朵（`blue eyes`、`fin ears`）还在：跑了发现变色，就往提示词补锚定词，或者把附加 LoRA 降 0.1。
- 光影类 LoRA 和画师串**可以同时用**，但第一次试只开一个变量，固定 seed 才有可比性。

## 四、下载不了怎么办

Civitai 现在下载要登录。三条路：

1. 你浏览器登录后手动下（7.7 MB，最快）；
2. 把你的 Civitai API Key 给我，我在 `D:\小元运维\05-维护\` 下写个带 token 的下载脚本（token 只落本地文件，不外传）；
3. 表里那些画师 LoRA 同理，先挑 1–2 个试，别一次全下（每个 100–200 MB）。

## 五、表格里的起手式（可直接抄进提示词）

- anima 系：`masterpiece, best quality, very aesthetic, ultra quality`
  负向：`worst quality, low quality, score_1, score_2, score_3, blurry, jpeg artifacts, extra fingers, missing fingers`
- 光辉系：`masterpiece, best quality, amazing quality, very awa, absurdres, newest, very aesthetic, highres, high-quality`
  负向：`worst quality, normal quality, anatomical nonsense, bad anatomy, interlocked fingers, extra fingers, watermark, transparent, low quality, bad toes, deformed toes`

---

## 命名规则（2026-12-02 起）

`ComfyUI\models\loras` 里所有 LoRA 文件名前面都标了**适用模型**，选的时候不会选错：

| 前缀 | 含义 | 例 |
|---|---|---|
| `SDXL-角色-` | SDXL 的角色/身份 LoRA | `SDXL-角色-xy3_ep08.safetensors` |
| `SDXL-光影-` | SDXL 的光影 LoRA | `SDXL-光影-Dramatic Lighting Slider.safetensors`、`SDXL-光影-SLE_v2.safetensors`（188 MB） |
| `Anima-光影-` | Anima 专用光影 LoRA | `Anima-光影-棱彩光辉.safetensors`（43.9 MB）、`Anima-暗光滑条.safetensors`（12.3 MB） |

例外：`xy_final.safetensors` 故意保留原名，因为**她原生出图工作流按这个名字引用**，改名她就出不了图。它和 `SDXL-角色-xy3_ep08.safetensors` 的 SHA256 完全一致，是同一份文件。

判断一个新下载的 LoRA 属于哪种架构：读文件头的键名——含 `lora_unet_down_blocks_*` 是 SDXL、含 `lora_unet_blocks_*` + `networks.lora_anima` 是 Anima、含 `transformer.transformer_blocks.*` 是 FLUX（后者我们两条路线都用不了）。