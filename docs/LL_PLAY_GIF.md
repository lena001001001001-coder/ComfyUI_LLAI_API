# LL Play GIF

分类 `LLAI/Utils`，注册 ID `LLPlayGIF`，显示名 **LL Play GIF**。纯本地播放/导出，不请求生成接口。

GPT Image 2.6 的 GIF 模式已经生成原生动图。它的 `image` 输出是多帧 IMAGE 批次，接入“保存图像”会显示多张静态缩略图，看起来像九宫格。请接入本播放器：

```text
LL GPT Image 2.6.file_path → LL Play GIF.file_path（推荐，保留原始帧时长）
或
LL GPT Image 2.6.image     → LL Play GIF.images（用每帧时长重新编码GIF）
```

同时连接时优先使用 `file_path`。播放器运行后自动播放，提供播放/暂停、进度条、0.25×～2×速度和下载GIF。可关闭循环播放，通过进度条选择帧。

- `frame_duration_ms`：IMAGE批次每帧时长，默认200ms；原GIF使用文件自身的每帧时长。
- `loop`：播放器是否循环，默认开启。对图像批次导出的GIF也生效；加载原GIF时不改写原文件的循环设置。
- `images` 输出：解码后的RGB帧批次。
- `file_path` 输出：GIF文件绝对路径。新GIF和输出目录以外的GIF副本保存在 `ComfyUI/output/LLAI/PlayGIF/`；已位于输出目录的原GIF直接复用。
- 播放器使用临时逐帧预览，最长边640px；下载的GIF保持原尺寸。重启后如果临时文件被清理，重新运行播放器即可。
- 单张静态图片仅显示单帧，不会猜测九宫格的切分方式。

重启ComfyUI并刷新页面后搜索 **LL Play GIF**。示例工作流：`workflows/ll_gpt_image26_play_gif.json`。

离线验证：`python test/test_ll_play_gif.py`、`node test/test_ll_play_gif_ui.mjs`。
