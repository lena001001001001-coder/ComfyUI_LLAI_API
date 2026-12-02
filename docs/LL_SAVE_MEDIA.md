# LL Save Media

统一保存与预览节点，分类 `LLAI/Utils`，注册 ID `LLSaveMedia`。

连接一次：`LL GPT Image 2.6.media → LL Save Media.media`。之后只需在生成节点选择原图、GIF或SVG，无需更换接收节点或连线。

- PNG：保存原图，显示静态预览，保留透明通道。
- GIF：保存原始动图，保留帧时长和文件循环信息；预览支持自动播放、播放/暂停、进度拖动、倍速与下载。
- SVG：保存原始矢量文件，显示栅格预览；下载取得的是SVG原文件。

根据文件实际内容识别类型。`文件名前缀` 默认 `LLAI/Media/LL_Media`，文件保存在ComfyUI的output目录内，自动编号，不覆盖旧文件。`循环播放`只控制GIF播放器，不修改保存文件。生成节点仍保留其自动保存的原文件。

接收节点输出 `media` 和 `file_path`。仅需这一条media连线，不必再并联“保存图像”“保存SVG”和“LL Play GIF”。旧输出口保持原有类型和顺序；旧保存SVG分支在原图/GIF模式下仍没有SVG数据。

修改后重启ComfyUI并刷新浏览器。旧节点加载工作流时会补充media输出；若页面仍缓存旧定义，可重新添加生成节点。

可拖入的示例：[统一保存工作流](../workflows/ll_gpt_image26_save_media.json)。填写自己的API密钥后执行。

离线验证：`python test/test_ll_save_media.py`、`node test/test_ll_play_gif_ui.mjs`；覆盖三种格式连续切换、原文件字节保留、GIF帧时长和前端播放器状态。未调用付费生成接口。
