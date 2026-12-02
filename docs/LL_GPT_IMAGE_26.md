# LL GPT Image 2.6

节点分类 `LLAI/GPTImage`，注册 ID `LLGPTImage26Generator`，显示名 **LL GPT Image 2.6**。参照 `LL GPT Image 2.5 Generator` 的模型、密钥、提示词、比例、尺寸与参考图布局，新增独立节点；原 2.5 节点和工作流继续保留。

## 模型与平台

固定使用 `https://cn.llai.xin/`；底部 api_base 仅展示这一地址，不能由通用 API 地址选择器覆盖。使用该平台的 API Key。四款模型为：

- `gpt-image-2.6-sunburst`
- `gpt-image-2.6-sunburst-c`
- `gpt-image-2.6-flare`
- `gpt-image-2.6-flare-c`

平台模型列表实际使用小写 `-c`，下拉框遵循实际 ID；函数调用中的大写 `-C` 会规范为小写。模型权限由平台密钥决定。

## 三种生图模式

| 模式 | 行为 | 专属设置 |
| --- | --- | --- |
| 原图 | PNG 原图，支持文生图或最多16张参考图编辑；可开启透明背景 | 透明底开关 |
| GIF | 原生 GIF 动图，支持文生图与参考图编辑，保存原文件中的时长和循环信息 | 帧数2–16，默认9；每帧≥20ms，默认200ms，按10ms取整 |
| SVG | 原生 SVG 矢量生成，仅支持文生图；参考图接口置灰、禁止连接，已有连线自动断开 | 作者模型默认 `gpt-6-luna`，推理强度默认 `low` |

切回原图或 GIF 后，参考图接口恢复可用，需要重新连接已断开的参考图。重载 SVG 工作流也会清理参考图连线；通过 API 绕过前端传入参考图时，后端仍会在请求前报错。

模式专属选项（透明底开关、GIF帧数/时长、SVG作者模型/推理强度）会随节点宽度缩放，隐藏后再次显示也会更新宽度。前端更新后刷新页面即可加载。

GIF 需平台对应权限；每帧尺寸×帧数须满足上游预算。文档未给出总预算数字，节点不臆造限制。手动切入 GIF 时，将 2K/4K 降到文档示例使用的 1K；仍可手动修改，重载已保存的工作流不会重置尺寸。超限时请减小帧数或尺寸。

SVG 请求携带 `svg.model` 和可选 `svg.reasoning.effort`，参考图渲染和作者模型 token 按平台规则分别计费。作者模型的推理强度可选值取决于平台支持。SVG 预览使用 `resvg-py`，已加入 `requirements.txt`；缺失依赖时会在付费请求之前提示安装。

## 比例与尺寸

比例：`auto`、`1:1`、`2:3`、`3:2`、`4:3`、`3:4`、`4:5`、`5:4`、`9:16`、`16:9`、`9:21`、`21:9`、`1:3`、`3:1`。尺寸：`auto / 1K / 2K / 4K`，默认2K。

- `size=auto`：发送 `auto`，由模型决定尺寸，此时比例不强制生效。
- 固定档位：按比例计算16倍数的宽高，比例限制1:3～3:1、最长边3840、总像素655,360～8,294,400。2K目标像素2048²，4K目标像素8,294,400；边长限制优先。
- 1K的1:1、3:2、2:3分别使用文档推荐的1024×1024、1536×1024、1024×1536，其余比例按约1MP计算。
- `ratio=auto` 且固定档位：使用第一张参考图比例，无参考图时用1:1；参考图超出允许比例时提示手动选择。
- 大于2560×1440属于平台实验能力。GIF尺寸是每帧尺寸。

画质提供 `low / medium / high / xhigh / max / auto`；复杂度提供平台默认、low、medium、high，独立于画质。平台未发布 `-c` 的单独2.6参数表，采用2.6系列契约，具体授权以平台响应为准。

## 输出和保存

推荐连接新增的 `media → LL Save Media.media`：同一条连线自动保存和预览PNG、GIF、SVG，切换模式不再需要更换保存节点。参阅 [LL Save Media说明](LL_SAVE_MEDIA.md)。`media` 在原有六个输出口后追加，兼容旧工作流。

- `image`：原图、SVG的栅格预览，或GIF全部帧的IMAGE批次。透明图保留alpha；GIF帧批次为RGB，时长在响应中记录。
- `response`：平台JSON和本地输出路径、实际尺寸、GIF各帧时长。
- `image_url`：平台返回URL时保留原URL；只有base64响应时为空，使用 `file_path`。
- `file_path`：自动保存到 `ComfyUI/output/LLAI/GPTImage26/` 的原文件绝对路径。GIF和SVG不会被转换成静态PNG保存。
- `svg_text`：SVG源码；其他模式为空。SVG预览PNG另存为 `.preview.png`。
- `svg`：ComfyUI原生SVG类型，在SVG模式下连接“保存SVG”的 `svg` 输入。原图/GIF模式不提供SVG数据；原有五个输出口顺序不变。

保存矢量图请连接 `LL GPT Image 2.6.svg → 保存SVG.svg`；`image → 保存图像` 保存的是栅格预览，`svg_text` 是文本，不能直接连接原生“保存SVG”。升级插件后重启ComfyUI并刷新页面；已有节点若未出现 `svg` 输出口，重新添加该节点。

节点自身显示预览，无需连接保存节点也能执行。若下游节点只接受RGB，请转换透明图的alpha通道。后续再用SaveImage保存GIF的IMAGE输出会得到逐帧图片，完整动图请取 `file_path`。

需要播放控件时，连接 `file_path → LL Play GIF.file_path`（保留原始帧时长），或连接 `image → LL Play GIF.images`。参阅 [LL Play GIF说明](LL_PLAY_GIF.md)。

`seed` 只用于ComfyUI触发重新执行，不作为平台参数，不保证相同种子重复出图。请求超时、连接中断或平台报错不会自动重发付费生成。仅当代理TCP连接明确被拒绝（例如WinError 10061，请求尚未发送到平台）时，本次请求会尝试一次直连；媒体下载采用同样处理，不修改系统代理或其他节点，保持HTTPS证书验证。

如果错误提示 `ProxyError`，请检查ComfyUI启动器或系统代理是否可用。`ReadTimeout` 表示等待响应超时，平台可能已经接收任务，请先检查平台记录再决定是否重新生成。修改Python代码后需要重启ComfyUI才能加载修复。

## 接口与验证来源

2026-11-14核对：

- 平台模型配置：`https://cn.llai.xin/api/pricing_new` 和四款模型的 `/api/model_preset?model=...`。
- 平台接口文档：`https://docs.llai.xin/reference/v1?op=post-v1-images-generations`、`https://docs.llai.xin/reference/v1?op=post-v1-images-edits`。
- 文档公开规范：`https://docs.llai.xin/api/docs/public/specs/platform/v1?locale=zh`，`POSTV1ImagesGenerations_GptImage26` / `POSTV1ImagesEdits_GptImage26`。文档个别示例仍使用旧 `format`，实现采用规范明确要求的 `output_format`。
- 无图：POST `/v1/images/generations` JSON；有图：POST `/v1/images/edits` multipart，重复 `image` 字段，总计最多16张，包含各接点输入批次。同步返回，不轮询。

离线测试覆盖四模型×三模式请求、全部比例/档位、参考图、嵌套返回、PNG/GIF/SVG原文件与预览、前端切换和工作流重载。未使用密钥进行付费生成实测。

- 可拖入ComfyUI的[画布工作流](../workflows/ll_gpt_image26.json)，填写密钥后运行。
- [API工作流](../examples/ll_gpt_image26_api.json)，供ComfyUI `/prompt` 客户端使用。

测试命令（使用安装ComfyUI依赖的Python）：

```powershell
python test/test_ll_gpt_image26.py
node test/test_ll_gpt_image26_ui.mjs
```
