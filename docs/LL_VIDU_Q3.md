# LL-vidu-q3-video

分类 `LLAI/Vidu`，注册 ID `LLViduQ3`。固定调用 `https://cn.llai.xin/`，节点底部的 `api_base` 一行显示 `https://cn.llai.xin/`，仅展示固定地址，不改变请求参数及工作流保存顺序。提供模型、apikey、多行提示词、尺寸比例、分辨率、时长、种子、音画同步、背景音乐和水印设置。

## 模型与输入

| 模型 | 独立图像接点 | 分辨率 | 时长（逐秒可选） | 不接图 |
| --- | --- | --- | --- | --- |
| `viduq3-mix` | 1–7 张参考图 | 720p / 1080p | 1–16 秒 | 提示连接参考图 |
| `viduq2-pro` | 1–7 张参考图 | 540p / 720p / 1080p | 1–10 秒 | 提示连接参考图 |
| `viduq3` | 1–7 张参考图 | 540p / 720p / 1080p | 3–16 秒 | 提示连接参考图 |

下拉框仅保留上述三款模型，默认 viduq3-mix、720p、5 秒。三款模型均需 1–7 张参考图；无图时在本地提示，不自动更换模型，也不提交不支持的请求。旧工作流若保存了已移除的模型，请手动重新选择。

将“加载图像”节点的 IMAGE 输出连接到 `image1`、`image2` 等圆形接点，每个接点只接受一张图，不能接图像批次。参考图按编号顺序收集，可以只连接其中某个接点。

切换模型时自动更新分辨率、时长及声音选项，保留七个参考图接点和现有连接。

## 尺寸与其他参数

- `size` 是尺寸比例，`resolution` 是清晰度档位，不虚构平台未声明的精确输出像素。支持 `16:9 / 9:16 / 1:1 / 4:3 / 3:4 / auto`。
- 上传时保留图像原始尺寸并编码为 PNG。节点要求至少 128×128 像素，宽高比严格在 1:4 与 4:1 之间。含 Base64 的整个 JSON 请求不能超过 20 MB，超出时请缩小图像。
- `seed=0` 由平台随机，重新排队会重新生成；非零种子遵循 ComfyUI 缓存。
- `audio` 默认“平台默认”，不发送此字段。Q3 的参考图模式可显式开启/关闭；Q2 Pro 没有明确的开关字段说明，使用平台默认。
- `bgm` 只在Q2 Pro、且不超过 8 秒时可开启；切换到其他参数会自动关闭。
- `watermark` 默认关闭；开启时优先返回平台提供的 `watermarked_url`。
- `poll_interval` 隐藏并默认保留 5 秒；它与 `max_wait_time` 仅影响本地轮询。提交不自动重试；查询遇到限流/服务器或网络异常最多连续重试 5 次。超时后先到平台查任务记录，避免重复生成。

输出依次为 `video`、`task_id`、`response`、`video_url`。`video` 接内置 `SaveVideo` 保存；`response` 是参数和任务摘要，不包含上传图像的 Base64。

## 使用示例

重启 ComfyUI 并刷新网页，搜索 `LL-vidu-q3-video`。填写平台密钥及提示词，选择模型与参数，将 `video` 连接视频保存节点后运行。必须连接 1–7 张参考图。

[API 格式示例](../examples/ll_vidu_q3_api.json)包含默认 viduq3-mix 节点、`LoadImage` 和 `SaveVideo`，密钥留空。使用前将 `reference.png` 替换为已上传的参考图文件名。

## 接口核对记录（2026-09-15）

用户提供的 [通用接口链接](https://docs.llai.xin/en/reference/grok?op=post-v1-videos)当前显示 Grok 的 `/v1/videos`、6/10 秒说明，不能作为 Vidu 专属契约。平台 [模型页](https://cn.llai.xin/pricing?keyword=viduq)及公开 `/api/pricing_new` 为这些型号列出的是 Vidu 原生端点。节点使用平台实际的 `/ent/v2/*`，不把 Vidu 原生字段硬塞进未确认支持这些型号的 `/v1/videos`。

| 用途 | 请求 | 文档 |
| --- | --- | --- |
| 参考图 | `POST /ent/v2/reference2video` | [非主体调用](https://docs.llai.xin/en/reference/vidu?op=post-ent-v2-reference2video&leaf=436639948) |
| 查询 | `GET /ent/v2/tasks/{task_id}/creations` | [任务结果](https://docs.llai.xin/en/reference/vidu?op=get-ent-v2-tasks-id-creations) |

JSON 使用 `model/prompt/duration/resolution/seed/watermark`；参考图模式传 `aspect_ratio` 和有序 `images` Data URI 数组。成功结果读取 `creations[].url`，并兼容嵌套 data、task_id/id/request_id/taskId、state/status 等包装。该原生接口没有 `/content` 下载端点，成功但暂时无 URL 时继续查询。

网页端“Try Now”要求登录，本次未登录或实际生成；已读取平台公开发布的 `/lab` 前端配置及请求构造代码（`assets/js/index-DsT5prVr.js`）。其通用配置给 Q3 提供 5/8/10/16 秒快捷选项，Q2 为 5/8/10 秒，Vidu 请求使用 JSON 原生端点。另有一些宽泛回退配置与专属文档/模型端点表不一致：

- Q3/Q3 Mix 的通用前端回退表包含文生/单图模式，但平台端点表只列参考生；本节点按参考生处理。
- 通用前端展示的运动幅度在 Q2/Q3 参考模式无效，节点不提供该无效设置；参考音频字段被文档标为预留，未启用。视频参考、主体库、音色 ID 属于其他输入能力，本节点聚焦图像输入。

已完成离线请求契约、边界校验、轮询、前端模型切换与工作流恢复测试；未做付费生成验证。

## 提交阶段返回 502 / 503 / 504

这表示平台网关或上游服务异常。如果尚未返回任务 ID，节点无法进入轮询，`max_wait_time` 也尚未生效。先在平台任务/请求记录中确认是否已经创建或扣费，再决定是否重试；节点不会自动重发创建请求。模型列表返回成功只能确认密钥能访问模型列表，不能证明生成通道正常。需要平台结合失败时间、模型和提交接口查询上游日志，才能确定具体的网关故障原因。
