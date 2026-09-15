# LL-kling-video

节点分类 `LLAI/Kling`，搜索 `LL-kling-video`。平台固定为 `https://cn.llai.xin`，节点底部 api_base 显示固定平台地址，不可切换到其他地址。填写 apikey，视频输出连接 ComfyUI 的视频保存/预览节点。输出为 `video`、`task_id`、`response`、`video_url`。

当前模型下拉框提供四款模型，已移除 `kling-video` 和 `kling-advanced-lip-sync`。下文普通 Kling 与对口型内容仅作为旧版接口兼容说明。

## 参数与素材

| 模型 | 图像连接点 | 时长 | 其他参数 |
|---|---|---|---|
| kling-video | image1 首帧，image2 尾帧 | V3 为 3–15 秒，其余版本 5/10 秒 | 版本、std/pro，V3 可选 4k；负面提示词、CFG、支持版本的声音开关 |
| kling-omni-video | 最多 4 张参考图，与网页面板一致 | V3 Omni 为 3–15 秒，O1 为 5/10 秒 | std/pro，V3 Omni 可选 4k 和声音 |
| kling-3.0-turbo | 1 张首帧 | 3–15 秒 | 720p/1080p |
| kling-motion-control | 1 张人物图，必需 | 跟随参考视频 | 参考视频 URL、std/pro、人物朝向、保留原声 |
| kling-avatar-image2video | 1 张人物图，必需 | 跟随音频（2–300 秒） | std/pro；音频 URL/Base64 或音频 ID 二选一 |
| kling-advanced-lip-sync | 不支持，全部置灰 | 跟随已有素材 | 人脸识别会话 ID、face_id、音频、剪辑和插入时间、音量 |

前三类无图自动文生视频，有图自动图生视频。动作控制和数字人本身不支持纯文生视频，缺少必需素材会在提交前提示。对口型不接受图像；提示词和尺寸栏始终保留，但对口型接口不使用提示词，尺寸显示“跟随素材”。

文生视频尺寸比例支持 16:9、9:16、1:1。图生视频的实际比例由参考图/上游决定，Turbo 图生不发送会被上游忽略的比例字段。原生 Kling 的公开接口提供 std/pro/4k 模式，没有声明每种模式统一的像素尺寸，因此分辨率显示“由生成模式决定”，不会虚构固定 720p/1080p 映射。

每个 IMAGE 接点只接收单张图像，不能输入批次。当前节点图像校验为两边至少 300px、宽高比 0.4–2.5；PNG 编码后最多 10MB（Turbo 50MB）。普通 Kling 与 Omni 的上游具体素材限制仍以当前平台校验为准。

Turbo 需要可公开访问的首帧 URL：执行时自动上传至网页使用的临时图床 `https://imageproxy.zhongzhuan.chat/api/upload`，API 密钥不发送给图床。其他图像接口直接使用 Base64。

动作控制参考视频：MP4/MOV，≤100MB，边长 340–3850px，至少 3 秒；人物朝向选择 image 时最长 10 秒，video 时最长 30 秒。

数字人音频：MP3/WAV/M4A/AAC，≤5MB，2–300 秒。对口型音频：MP3/WAV/M4A，≤5MB，2–60 秒。URL 素材的文件大小、时长和内容由平台校验。音频 ID 必须是平台最近 30 天生成的有效音频。

对口型使用已有 `POST /kling/v1/videos/identify-face` 返回的 session_id 和 face_id，与网页面板一致；本节点不自动发起额外人脸识别计费请求。识别原视频须 MP4/MOV、≤100MB、2–60 秒、720p/1080p、边长 512–2160px。剪辑/插入时间单位是毫秒，至少有 2 秒有效音频，且须与识别的人脸可对口型区间匹配。

切换模型后，下拉值自动调整。不可用图像端口置灰且拒绝新连线；已有连线保留以便切回模型恢复，运行前需要断开当前不适用的连接，避免静默丢弃素材。

## 接口与核对来源

接口使用各功能的原生 Kling JSON 路径，查询为相应创建路径后追加 `/{task_id}`：

- 普通视频：`/kling/v1/videos/text2video` 或 `/kling/v1/videos/image2video`。
- Omni：`/kling/v1/videos/omni-video`。
- Turbo：`/kling/text-to-video/kling-3.0-turbo` 或 `/kling/image-to-video/kling-3.0-turbo`。
- 动作控制：`/kling/v1/videos/motion-control`。
- 数字人：`/kling/v1/videos/avatar/image2video`。
- 对口型：`/kling/v1/videos/advanced-lip-sync`。

2026-09-15 核对 [接口文档](https://docs.llai.xin/en/reference/kling)、[模型中心](https://cn.llai.xin/pricing?keyword=kling) 及平台公开前端参数/请求配置。用户提供的 Grok `/v1/videos` 页面不是这六类功能的统一请求契约。登录后的实际参数面板未验证；已核对公开前端代码中的版本、时长、模式、Omni 4 图和 Turbo 字段。

已提供离线模拟接口测试和前端联动测试，未进行收费生成测试。安装后重启 ComfyUI 并刷新浏览器。超时或下载失败后先在平台查任务，避免重复提交计费。
