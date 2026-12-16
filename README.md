# ComfyUI_LLAI_API

`ComfyUI_LLAI_API` 是一个面向 LLAI 中转站的 ComfyUI 扩展，提供文本、图片、视频、音频、批量处理与辅助工具节点。

当前项目的主品牌是 `LLAI`，默认中转站地址为：

```text
https://api.llaiapi.host/
```

`doc.kuai.host` 只作为接口结构参考，不作为本项目默认运行地址。

`LL-Grok Video` 和 `LL-grok-imagine-video` 底部的 `api_base` 下拉框仅提供两个地址，依次为 `https://cn.llai.xin/`（新建节点默认）和 `https://api.llaiapi.host/`。提交与查询任务均使用选中的地址，请填写对应平台的 API Key。旧 Grok 工作流已保存的地址会保留，可手动切换。

## 主要节点

新增 [`LL-vidu-q3-video`](docs/LL_VIDU_Q3.md)：固定平台，底部 api_base 显示 https://cn.llai.xin/，仅支持 viduq3-mix、viduq2-pro、viduq3 三款模型，按模型联动时长、分辨率及独立图像接点（最多七张）。默认 viduq3-mix，需连接 1～7 张参考图。附 [API 工作流示例](examples/ll_vidu_q3_api.json)。

新增 [`LL-doubao-seedance2-video`](docs/LL_DOUBAO_SEEDANCE2.md)：固定平台（底部 api_base 显示地址），支持 Seedance 2.0、2.0 Fast、2.5，按模型联动尺寸，提供 5/10 秒选择。可选 `image1` 首帧接点，未连接时自动文生视频。

新增 [`LL-veo-3-1-video`](docs/LL_VEO_3_1.md)：固定调用 `https://cn.llai.xin/`，支持 `veo_3_1-fast`、`veo_3_1`、`veo_3_1-components`。无图自动文生视频，有图自动图生视频，按模型适配首尾帧或最多三张参考图；已确认参数为横/竖屏 720p、8 秒。

| 节点 | 用途 |
| --- | --- |
| LLAI API Settings | 统一配置任务类型、平台、api_format、base、模型和 API Key |
| LLAI Text Generator | 文本生成、多模态理解 |
| LLAI Image Generator | 文生图、图像编辑 |
| [LL Play GIF](docs/LL_PLAY_GIF.md) | GIF动图播放器，接收图像帧批次或GIF文件路径，支持播放/暂停、逐帧、进度和下载 |
| [LL Save Media](docs/LL_SAVE_MEDIA.md) | 连接2.6的media，自动保存和预览PNG/GIF/SVG，切换模式无需换线，GIF带播放控件 |
| [LL GPT Image 2.6](docs/LL_GPT_IMAGE_26.md) | 固定cn.llai.xin，四款2.6模型，原图/GIF/SVG三模式，按平台规则适配比例尺寸，自动保存原文件 |
| LL GPT Image 2.5 Generator | 固定调用 `https://cn.llai.xin/`，支持 `gpt-image-2.5-sunburst`、`gpt-image-2.5-flare`、`gpt-image-2.5-sunburst-c`、`gpt-image-2.5-flare-c`，以及文生图和图生图 |
| LL-Banana-image | 固定调用 `https://cn.llai.xin/`，平台 7 款香蕉模型（Nano Banana 2.1 / 2 / 2 Lite / Pro / 旧版）；切换模型时自动匹配该模型支持的画幅与 1K/2K/4K 分辨率 |
| LL-gemini-nano-banana-3 | 固定调用 `gemini-nano-banana-3`，功能模式以两行三列单选按钮展示，支持生图、图像分层、抠图、联网生成、图像放大；图像分层支持 3～6 层数量按钮（默认 4 层，包含背景层）；已移除SVG图层和遮罩编辑 |
| LL-doubao-seedream-4.5-文生图 | Doubao Seedream 4.5 文生图，支持 2K、4K 和官方像素范围内的常用尺寸 |
| LL-doubao-seedream-4.5 | Doubao Seedream 4.5 文生图与图生图合并节点；不连接参考图时文生图，连接参考图时图生图，最多支持 14 张参考图 |
| LL-doubao-seedream-4.0-文生图 | Doubao Seedream 4.0 文生图，节点提供 1K、2K、4K 档位，宽高比按官方要求写入提示词 |
| LL-doubao-seedream-4.0 | Doubao Seedream 4.0 文生图与图生图合并节点；不连接参考图时文生图，连接参考图时图生图，最多支持 14 张参考图 |
| LL-doubao-seedream-4.0-文生图-批量 | 在 Seedream 4.0 相同参数下按顺序批量生成 1-2000 次 |
| LL-doubao-seedream-5.0pro-文生图 | Doubao Seedream 5.0 Pro 文生图，使用 1K、1.5K、2K 官方档位和独立比例映射 |
| LL-doubao-seedream-5.0pro | Doubao Seedream 5.0 Pro 文生图与图生图合并节点；不连接参考图时文生图，连接参考图时图生图，最多支持 10 张参考图 |
| LL-doubao-seedream-5.0lite | Doubao Seedream 5.0 Lite 文生图与图生图合并节点；支持 2K、3K，不连接参考图时文生图，连接参考图时图生图，最多支持 14 张参考图 |
| LLAI Video Generator | Grok / Veo 视频生成 |
| LLAI Sound Generator | Suno 音乐生成 |
| LLAI Notice | 通知与状态提示 |

`LL-gemini-nano-banana-3` 的图像分层需要连接参考图。选择分层数量后，节点会要求先返回修复后的背景，再返回保持原画布位置与尺寸的透明 PNG 前景图层，数量以按钮选择为准，提示词用于补充分层内容。各层按接口返回顺序输出为 IMAGE 批次。层数通过提示词约束，不发送其他平台专用的 `metadata.num_layers` 字段；模型仍可能不遵循要求，节点会显示要求/实际层数，并在 `response` 的 `layer_count_check` 中记录核对结果，保留全部实际图片，不自动重试或复制补层。修改后需重启 ComfyUI 并刷新页面。

项目里也包含若干分类节点，例如：

```text
LLAI/Grok
LLAI/GrokImage
LLAI/GPTImage
LLAI/Doubao
LLAI/NanoBanana
LLAI/Gemini
LLAI/Kling
LLAI/WAN
LLAI/Sora2
LLAI/Utils
```

## 安装

把仓库放到 ComfyUI 的 `custom_nodes` 目录下：

```text
ComfyUI/custom_nodes/ComfyUI_LLAI_API/
```

重启 ComfyUI 后即可在 `LLAI` 分类下使用节点。

## 默认中转站

默认 base 列表以 `https://api.llaiapi.host/` 
```

用户可以在设置节点里添加自定义 base。API Key 会按节点保存，不要把真实 key 提交到仓库。

本插件所有密钥输入栏统一显示前 6 位明文，其余字符逐个替换为 `*`，总长度与原密钥一致（不超过 6 位时全部显示）。画布和编辑框均使用此规则，支持粘贴、更换和清空密钥，加载已有工作流后自动应用。遮罩仅用于界面显示，执行请求和工作流保存仍使用真实密钥。

## 支持的 API 形式

### 视频

| api_format | 说明 |
| --- | --- |
| `v1/video` | `/v1/video/create` + `/v1/video/query?id={task_id}` |
| `v1/videos` | `/v1/videos` + `/v1/videos/{task_id}` |
| `v2/videos` | `/v2/videos/generations` + `/v2/videos/generations/{task_id}` |
| `runninghub-/openapi/v2` | RunningHub 视频格式 |

### 图片

| api_format | 说明 |
| --- | --- |
| `v1beta/models` | Gemini 风格生成接口 |
| `v1/images` | OpenAI Images 风格接口 |
| `v1/chat/completions` | Chat Completions 风格多模态接口 |
| `runninghub-/openapi/v2` | RunningHub 图片格式 |

### 音频

| api_format | 说明 |
| --- | --- |
| `suno/submit` | LLAI Suno 接口 |
| `runninghub-/openapi/v2` | RunningHub Suno 格式 |

### 文本

| api_format | 说明 |
| --- | --- |
| `v1beta/models` | Gemini 风格文本/多模态 |
| `v1/chat/completions` | Chat Completions 风格文本/多模态 |
| `runninghub-/v1` | RunningHub 文本格式 |

## 常用模型

### 视频

- Grok: `grok-video-3-10s`, `grok-video-3`, `grok-videos`
- Veo: `veo3.1`, `veo3.1-fast`, `veo_3_1-lite`, `veo_3_1-lite-4K`, `veo_3_1-fast-4K`

### 图片

- banana-pro（Nano Banana Pro 线路）: `gemini-3-pro-image`, `gemini-3-pro-image-preview`
- banana-2（Nano Banana 2 线路）: `gemini-nano-banana-2.1`, `gemini-3.1-flash-image`, `gemini-3.1-flash-image-preview`, `gemini-3.1-flash-lite-image`, `gemini-2.5-flash-image`
- gpt-image2: `gpt-image-2`
- Doubao: `doubao-seedream-4-5-251128`
- Doubao Seedream 4.0: `doubao-seedream-4-0-250828`
- Doubao Seedream 5.0 Pro: `doubao-seedream-5-0-pro-260628`
- Doubao Seedream 5.0 Lite: `doubao-seedream-5-0-260128`

### 音频

- Suno: `suno_music_open`, `suno_music`

### 文本

- GeminiText: `gemini-3.1-flash-lite-preview`, `gemini-3-flash-preview`, `gemini-3.1-pro-preview`
- OpenaiText: `claude-opus-4-6`, `grok-4.1`

## 典型工作流

- 文生视频
- 图生视频
- 文生图
- 图像编辑
- 多模态理解
- Suno 歌曲生成
- 批量 CSV 任务

仓库里已经带有一些 `workflows/` 和 `examples/` 示例文件，可以直接参考。

## 配置文件

本地配置保存在：

```text
relay_config.json
```

其中包含：

- 自定义 base
- 自定义模型
- 节点级 API Key

## 测试

常用检查命令：

```powershell
python diagnose.py
python test/test_labels.py
python test/test_csv_nodes.py
python -m py_compile .\config.py .\__init__.py .\nodes_api_settings.py .\nodes_video_generator.py .\nodes_image_generator.py .\nodes_sound_generator.py .\nodes_text_generator.py
node --check .\js\relay_api_settings.js
```

## 说明

- 新增文档、注释和界面文案请使用 `LLAI`、`llaiapi` 或 `llai`
- 旧的 `Relay...` 名称属于兼容标识，尽量不要继续扩展新的旧品牌命名
- 真实 API Key 不要写进仓库文件

## License

MIT


### LL-kling-video

新增固定平台 Kling 视频节点，支持六款模型、按型号联动时长/分辨率/参考图数量及灰色图像端口，新增 Kling V4 与 V4 Flash。详见 [LL-kling-video 使用说明](docs/LL_KLING.md)。
