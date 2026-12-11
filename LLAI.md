# ComfyUI_LLAI_API

新增 [`LL-doubao-seedance2-video`](docs/LL_DOUBAO_SEEDANCE2.md)：支持 Seedance 2.0、2.0 Fast、2.5，固定平台且底部 api_base 显示地址；尺寸随模型适配，支持 5/10 秒和可选首帧 `image1`。

`ComfyUI_LLAI_API` 是一个面向 LLAI 中转站的 ComfyUI 扩展，提供文本、图片、视频、音频、批量处理与辅助工具节点。

当前项目的主品牌是 `LLAI`，默认中转站地址为：

```text
https://api.llaiapi.host/
```

`doc.kuai.host` 只作为接口结构参考，不作为本项目默认运行地址。

## 主要节点

新增 [`LL-veo-3-1-video`](docs/LL_VEO_3_1.md)：固定调用 `https://cn.llai.xin/`，模型支持 fast、标准版、components；图像端口自动切换首尾帧/三参考图，支持无图文生视频。具体参数与文档差异见使用说明。

| 节点 | 用途 |
| --- | --- |
| LLAI API Settings | 统一配置任务类型、平台、api_format、base、模型和 API Key |
| LLAI Text Generator | 文本生成、多模态理解 |
| LLAI Image Generator | 文生图、图像编辑 |
| LLAI Video Generator | Grok / Veo 视频生成 |
| LLAI Sound Generator | Suno 音乐生成 |
| LLAI Notice | 通知与状态提示 |

项目里也包含若干分类节点，例如：

```text
LLAI/Grok
LLAI/GrokImage
LLAI/GPTImage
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

`LL-Grok Video` 和 `LL-grok-imagine-video` 在节点底部提供 `api_base` 下拉框：第一项 `https://cn.llai.xin/`（新建节点默认），第二项 `https://api.llaiapi.host/`。任务提交和查询使用所选地址，API Key 需对应所选平台；旧 Grok 工作流已保存的地址会保留。
- Veo: `veo3.1`, `veo3.1-fast`, `veo_3_1-lite`, `veo_3_1-lite-4K`, `veo_3_1-fast-4K`

### 图片

- banana-pro（Nano Banana Pro 线路）: `gemini-3-pro-image`、`gemini-3-pro-image-preview`
- banana-2（Nano Banana 2 线路）: `gemini-nano-banana-2.1`、`gemini-3.1-flash-image`、`gemini-3.1-flash-image-preview`、`gemini-3.1-flash-lite-image`、`gemini-2.5-flash-image`
- banana-3 专用节点: `gemini-nano-banana-3`
- gpt-image2: `gpt-image-2`
- GPT Image 2.5 专用节点：`gpt-image-2.5-sunburst`、`gpt-image-2.5-flare`、`gpt-image-2.5-sunburst-c`、`gpt-image-2.5-flare-c`

`LL-Banana-image` 固定调用 `https://cn.llai.xin/`：节点上不显示 task_type、platform、api_format、api_base 这四行，执行时一律按 `image` + `v1beta/models` + `cn.llai.xin` 提交，旧工作流里保存的其它地址也会被纠正；模型下拉覆盖上面 7 款香蕉模型，切换模型自动匹配各自的画幅与 1K/2K/4K 分辨率（Lite 与旧版只出 1K，Pro 不支持 1:4/4:1/1:8/8:1）。

`LL-gemini-nano-banana-3` 固定调用 `https://cn.llai.xin/` 的 `gemini-nano-banana-3`，功能模式以两行三列单选按钮直接展示，选中项高亮，保留原有参数联动及工作流保存格式；面板提供生图、图像分层、抠图、联网生成和图像放大五种模式；分辨率支持 1K/2K/4K/8K 和符合官方限制的自定义像素尺寸（图像放大为 2K/4K/8K），思维档位为 `minimal`、`medium`、`high`。透明PNG按钮已移除，旧工作流中的该模式在界面加载时映射到抠图；原有透明输出能力保留。提示词框设置最低高度，避免生图模式额外参数行挤占编辑空间，并保留随节点拉伸的能力。`search_type` 行始终隐藏，保留其原值、工作流字段及联网请求行为。特殊模式会自动收敛背景、输出格式、联网开关、搜索类型和不适用的画幅/尺寸控件。SVG 图层和遮罩编辑功能已移除，不再提供 `mask` 输入或发送对应请求。为避免旧工作流输出连线错位，保留原输出端口顺序，`svg_path`、`svg_text`、`svg` 和 `media` 仅作为兼容空输出。界面加载旧SVG图层或遮罩编辑模式时回落到生图；绕过界面提交这两种已移除模式会提示重新选择。其他节点的 SVG 功能不受影响。

`LL GPT Image 2.5 Generator` 固定调用 `https://cn.llai.xin/`，不显示 API 地址下拉框；支持文生图和连接参考图后的图生图，并按 GPT Image 2.5 文档提供比例、1K/2K/4K 分辨率和质量选项。普通模型支持 `low`、`medium`、`high`、`xhigh`、`max`、`auto`；两个 `-c` 模型支持 `low`、`medium`、`high`、`auto`。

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

新增节点 [`LL-vidu-q3-video`](docs/LL_VIDU_Q3.md)：viduq3-mix、viduq2-pro、viduq3 三款模型、参数联动和最多七个独立 IMAGE 接点。固定使用指定平台的 Vidu 原生接口，节点底部 api_base 显示 https://cn.llai.xin/。默认 viduq3-mix，均需参考图；具体限制见节点文档。

## License

MIT


### LL-kling-video

新增固定平台 Kling 视频节点，支持四类功能、模型参数联动及灰色图像端口。详见 [LL-kling-video 使用说明](docs/LL_KLING.md)。
