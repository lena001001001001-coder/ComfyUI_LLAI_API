# LL-doubao-seedance2-video

分类：`LLAI/Doubao`，注册名：`LLDoubaoSeedance2`。重启 ComfyUI 并刷新页面后搜索节点显示名。

固定调用 `https://cn.llai.xin/`，节点底部 `api_base` 下拉框显示该地址（唯一选项）。apikey 必须为该平台的 API 密钥。

## 参数

| 模型 | 尺寸下拉框 | 时长 | 图像输入 |
| --- | --- | --- | --- |
| doubao-seedance-2-0-260128 | 1280x720、720x1280、960x960 | 5、10 秒 | 1 张首帧 |
| doubao-seedance-2-0-fast-260128 | 1280x720、720x1280、960x960 | 5、10 秒 | 1 张首帧 |
| doubao-seedance-2-5-260628 | 上述尺寸，加 1920x1080、1080x1920 | 5、10 秒 | 1 张首帧 |

`size` 同时选择像素尺寸和分辨率：1280x720 为横屏 720p，720x1280 为竖屏 720p，960x960 为正方形；1920x1080 和 1080x1920 为横、竖屏 1080p。切换模型或载入工作流时，不支持的尺寸回退到该模型第一项。后端也会拒绝不合法组合。

提示词框 `prompt`、密钥栏 `apikey` 和尺寸下拉框始终可见。`image1` 是独立 IMAGE 接点：连接单张图像时自动按首帧图生视频提交，未连接即文生视频。批次图像会报错，不静默丢弃其他图片。时长按网页已公开选项提供 5/10 秒。

输出：`video`（可连接 ComfyUI 保存视频节点）、`task_id`、`response`、`video_url`。查询间隔默认 5 秒，最长等待默认 1200 秒。超时或下载失败后可凭任务 ID 到平台查找，避免重复生成。

## 接口依据与范围

核对日期：2026-09-15。

- 用户提供的[通用视频文档](https://docs.llai.xin/en/reference/grok?op=post-v1-videos)未声明这些 Seedance 型号的参数约束。
- [Seedance 专用文档](https://docs.llai.xin/en/reference/seedance)与[平台网页](https://cn.llai.xin/)的模型配置明确使用 `POST /api/v3/contents/generations/tasks` 和 `GET /api/v3/contents/generations/tasks/{task_id}`。
- 提交 JSON 使用 `model`、`content`、`size`、整数 `duration`，与网页 Seedance 分支一致。图像编码为 PNG data URI，放入 `content[].image_url.url`，角色为 `first_frame`。
- 网页生成表单仅提供上表尺寸、5/10 秒及单张首帧。平台定价表还提到其他分辨率，但定价信息不能证明生成表单对应的像素尺寸或可用参数，因此本节点仅开放表单已列出的选项。
- 文档列出 `last_frame`、`reference_image` 角色，但未明确这三款模型的图片数量上限、单图字节/像素限制。当前实现仅支持网页确认的单张首帧；未声称模型最多只能支持一张。音频开关、seed、水印等未在此 Seedance 表单及 schema 中得到确认，暂不添加。
- 尚未使用真实密钥进行付费生成；data URI 接受情况、平台实际尺寸执行及媒体下载仍需真实工作流验证。

最小工作流：添加本节点，选择模型、填写 apikey 和 prompt、选择 size/duration，将 video 输出连接到保存视频节点。图生视频时，再把加载图像节点的 IMAGE 输出连接到 image1。
