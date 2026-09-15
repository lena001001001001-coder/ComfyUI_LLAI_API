# LL-veo-3-1-video

固定调用 `https://cn.llai.xin/`，分类 `LLAI/Veo3`，注册 ID 为 `LLVeo31`。

节点底部 `api_base` 显示固定地址 `https://cn.llai.xin/`，仅提供该地址选项。

| 模型 | 图像输入 | 尺寸 | 分辨率 | 时长 |
| --- | --- | --- | --- | --- |
| `veo_3_1-fast` | 0 张文生；1 张首帧；2 张首尾帧 | 1280x720 / 720x1280 | 720p | 8 秒 |
| `veo_3_1` | 0 张文生；1 张首帧；2 张首尾帧 | 1280x720 / 720x1280 | 720p | 8 秒 |
| `veo_3_1-components` | 0 张文生；1–3 张参考图，不作为尾帧 | 1280x720 / 720x1280 | 720p | 8 秒 |

## 使用方法

另附 [ComfyUI API 格式示例](../examples/ll_veo_3_1_api.json)，密钥留空。示例连接内置 SaveVideo；填写自己的密钥后才能执行。

1. 重启 ComfyUI 并刷新网页，搜索 `LL-veo-3-1-video`。
2. 选择模型，填写该平台的 `apikey` 和多行 `prompt`，选择 `size`。建议使用英文提示词。
3. 文生视频不连接图像；图生视频将“加载图像”的 IMAGE 输出连接到独立的 `image1`、`image2`、`image3` 端口，每个端口一张图像。标准版/fast 的尾帧不能单独输入。
4. 切换模型时自动适配图像连接点、图像用途和可选参数。切换到标准版/fast 时，已连接的 image3 会保留并提示不支持，运行前需断开或换回 components，防止静默丢失参考图。
5. 输出 `video` 可连接 ComfyUI 视频保存节点；另有 `task_id`、`response`、`video_url`。

`watermark` 对应接口同名字段，默认 false。平台说明三款模型会自动生成音频；此接口未给出独立音频、seed、负向提示词参数，因此未虚构这些开关。`poll_interval` 和 `max_wait_time` 只控制本地查询行为。相同输入遵循 ComfyUI 的执行缓存。

## 接口与核对记录（2026-09-15）

- [用户提供的接口入口](https://docs.llai.xin/en/reference/grok?op=post-v1-videos)默认显示 Grok；使用其侧栏 **Veo → OpenAI video format** 的 [Veo 创建接口](https://docs.llai.xin/en/reference/grok?op=post-v1-videos&leaf=370109881)。
- `POST /v1/videos`，multipart/form-data。字段为 `model`、`prompt`、`seconds`、`size`、`watermark`；参考图按顺序作为重复的 `input_reference` 文件部分上传。无图时不传该字段。分辨率由尺寸体现，不额外发送文档未定义的 resolution 字段。
- [查询接口](https://docs.llai.xin/en/reference/grok?op=get-v1-videos-id&leaf=370109885)：`GET /v1/videos/{id}`。成功但无视频地址时使用 `GET /v1/videos/{id}/content`。
- [平台模型页](https://cn.llai.xin/pricing)搜索 `veo_3_1`，三款均标注 8 秒；standard/fast 标注首尾帧和文生。components 卡片简介混用了“4K / first-frame”措辞，与创建接口的“1–3 张参考图”说明不一致；本节点以具体接口字段和明确列出的模型能力为准。
- 创建接口尺寸说明列出 `1280x720`、`720x1280`，示例却使用 `16x9`。节点采用字段说明中的明确像素尺寸。未确认这三款模型支持 1080p/4K 或 4/6 秒，不加入这些选项，也不会偷偷替换为其他模型。
- “Try Now”跳转到登录页，本次未能核对登录后的生成表单。接口没有明确给出上传图像像素/文件体积上限；节点转为 PNG 上传，保留原图尺寸，不将输出视频尺寸误用作参考图输入限制。
- 多图字段排列、实际输出尺寸及水印效果仍需使用该平台密钥实测；本次仅做离线请求与响应测试，未调用收费生成接口。

提交连接超时不会自动重提，查询对临时网络错误、429、5xx 最多连续重试五次。报错显示任务 ID，超时/下载失败请先查看平台记录，避免重复生成收费。支持取消本地等待，但取消 ComfyUI 不代表取消平台已提交的任务。
