"""LLAI Veo 3.1：固定平台、自动文生/图生视频、独立图像输入。"""

import json
import os
import tempfile
import time
from io import BytesIO
from urllib.parse import quote, urlparse

import requests
import comfy.model_management
import folder_paths
from comfy.comfy_types import IO
from comfy_api.latest._input_impl.video_types import VideoFromFile

from .config import API_PATHS, CN_VEO31_API_BASE, CN_VEO31_PROFILES
from .utils import tensor2pil


SUCCESS = {"success", "succeed", "succeeded", "completed", "complete", "done", "finished"}
FAILURE = {"fail", "failed", "error", "cancel", "cancelled", "canceled"}


def _field(raw, keys):
    """先读当前任务，再读响应包装；不递归到 input，避免误取参考图。"""
    if isinstance(raw, dict):
        for key in keys:
            value = raw.get(key)
            if isinstance(value, (str, int, float)) and not isinstance(value, bool):
                if str(value).strip():
                    return str(value).strip()
        for key in ("data", "result", "detail"):
            found = _field(raw.get(key), keys)
            if found:
                return found
    return ""


def _video_url(raw):
    if isinstance(raw, str):
        return raw.strip() if urlparse(raw.strip()).scheme in ("http", "https") else ""
    if isinstance(raw, list):
        return next((url for item in raw if (url := _video_url(item))), "")
    if isinstance(raw, dict):
        for key in ("video_url", "download_url", "output_url", "file_url", "url",
                    "output", "data", "result", "results", "videos", "video", "clips", "detail"):
            url = _video_url(raw.get(key))
            if url:
                return url
    return ""


def _failure_reason(raw):
    reason = _field(raw, ("fail_reason", "failReason", "failedReason", "errorMessage", "last_error"))
    if reason:
        return reason
    if isinstance(raw, dict):
        for key in ("error", "last_error", "data", "result", "detail"):
            value = raw.get(key)
            if isinstance(value, str) and key in ("error", "last_error"):
                return value
            reason = _failure_reason(value)
            if reason:
                return reason
        return str(raw.get("message") or "")
    return ""


class LLVeo31:
    FIXED_API_BASE = CN_VEO31_API_BASE
    CATEGORY = "LLAI/Veo3"
    FUNCTION = "generate"
    RETURN_TYPES = (IO.VIDEO, "STRING", "STRING", "STRING")
    RETURN_NAMES = ("video", "task_id", "response", "video_url")
    DESCRIPTION = "LL-veo-3-1-video：cn.llai.xin 专用。无图为文生视频；fast/标准版支持首尾帧，components 支持最多三张参考图。已确认输出为 720p、8 秒，自带音频。"

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "model": (list(CN_VEO31_PROFILES), {"default": "veo_3_1-components", "llai_veo_profiles": CN_VEO31_PROFILES}),
                "apikey": ("STRING", {"default": "", "tooltip": "填写 cn.llai.xin 的 API Key"}),
                "prompt": ("STRING", {"multiline": True, "tooltip": "视频提示词，建议使用英文描述动作、场景、镜头和声音。"}),
                "size": (["1280x720", "720x1280"], {"default": "1280x720", "tooltip": "1280x720 横屏 16:9；720x1280 竖屏 9:16"}),
                "resolution": (["720p"], {"default": "720p", "tooltip": "本节点三款模型的接口已确认尺寸为 720p。"}),
                "duration": (["8"], {"default": "8", "tooltip": "这三款平台模型均标注 8 秒。"}),
                "watermark": ("BOOLEAN", {"default": False, "tooltip": "对应接口 watermark 字段，默认 false。"}),
            },
            "optional": {
                "image1": ("IMAGE", {"forceInput": True, "tooltip": "首帧；components 模式下为参考图 1。每个连接点只接受单张图像。"}),
                "image2": ("IMAGE", {"forceInput": True, "tooltip": "尾帧（须同时提供首帧）；components 模式下为参考图 2。"}),
                "image3": ("IMAGE", {"forceInput": True, "tooltip": "仅 components 支持的参考图 3。"}),
                "poll_interval": ("INT", {"default": 5, "min": 1, "max": 60}),
                "max_wait_time": ("INT", {"default": 1200, "min": 60, "max": 7200}),
                "api_base": ([CN_VEO31_API_BASE + "/"], {"default": CN_VEO31_API_BASE + "/", "tooltip": "本节点固定调用的平台地址。"}),
            },
        }

    @classmethod
    def INPUT_LABELS(cls):
        return {"model": "模型", "apikey": "API 密钥", "prompt": "提示词", "size": "尺寸",
                "resolution": "分辨率", "duration": "时长（秒）", "watermark": "水印",
                "poll_interval": "查询间隔（秒）", "max_wait_time": "最长等待（秒）"}

    def _url(self, kind, task_id=""):
        path = API_PATHS["video_v1/videos"]["veo_" + kind]
        return self.FIXED_API_BASE + path.format(task_id=quote(str(task_id), safe=""))

    def _error(self, message, apikey=""):
        text = str(message)
        if apikey:
            text = text.replace(apikey, "[已隐藏密钥]")
        raise RuntimeError("[LLAI] " + text[:1000])

    def _response(self, response, apikey, context):
        if not 200 <= response.status_code < 300:
            self._error(f"{context}失败：HTTP {response.status_code}，{response.text[:600]}", apikey)
        try:
            raw = response.json()
        except ValueError:
            self._error(f"{context}返回非 JSON 数据，请检查平台接口。", apikey)
        if not isinstance(raw, dict):
            self._error(f"{context}返回的数据格式无效。", apikey)
        if raw.get("error") or raw.get("code") not in (None, 0, "0", 200, "200"):
            self._error(f"{context}失败：{_failure_reason(raw) or '平台返回错误'}", apikey)
        return raw

    def _prepare(self, model, prompt, size, resolution, duration, watermark, images):
        profile = CN_VEO31_PROFILES.get(model)
        if not profile:
            self._error("不支持的模型。")
        if not str(prompt or "").strip():
            self._error("请填写提示词。")
        for value, choices, label in ((size, profile["sizes"], "尺寸"),
                                      (resolution, profile["resolutions"], "分辨率"),
                                      (str(duration), profile["durations"], "时长")):
            if value not in choices:
                self._error(f"{model} 不支持{label} {value}，可选值：{', '.join(choices)}")
        if any(image is not None for image in images[profile["max_images"]:]):
            self._error(f"{model} 最多支持 {profile['max_images']} 张图，请断开 image3 或选择 components。")
        if profile["image_mode"] == "frames" and images[1] is not None and images[0] is None:
            self._error("尾帧 image2 需要同时连接首帧 image1。")
        files = []
        for index, image in enumerate(images, 1):
            if image is None:
                continue
            if len(image.shape) == 4 and image.shape[0] != 1:
                self._error(f"image{index} 必须为单张图像，不能输入图像批次。")
            pil = tensor2pil(image)[0].convert("RGB")
            buffer = BytesIO()
            pil.save(buffer, format="PNG")
            # 重复同名 multipart 字段，按首帧/尾帧或参考图顺序上传。
            files.append(("input_reference", (f"image{index}.png", buffer.getvalue(), "image/png")))
        payload = {"model": model, "prompt": str(prompt).strip(), "size": size,
                   "seconds": str(duration), "watermark": "true" if watermark else "false"}
        return payload, files

    def _submit(self, apikey, payload, files):
        # 无图时也使用 multipart，省略 input_reference 即文生视频。
        parts = [(key, (None, value)) for key, value in payload.items()] + files
        try:
            response = requests.post(self._url("create"), headers={"Authorization": f"Bearer {apikey}"},
                                     files=parts, timeout=(30, 300))
        except requests.RequestException:
            self._error("提交连接异常，平台可能已接收任务；请先检查平台任务记录，避免重复提交计费。")
        raw = self._response(response, apikey, "提交视频")
        task_id = _field(raw, ("task_id", "id", "request_id", "taskId"))
        if not task_id and isinstance(raw.get("data"), (str, int)):
            task_id = str(raw["data"])
        if not task_id:
            self._error("提交响应缺少任务 ID，请检查平台任务记录，避免重复提交。")
        return task_id, raw

    def _query(self, apikey, task_id, timeout=60):
        response = requests.get(self._url("query", task_id),
                                headers={"Authorization": f"Bearer {apikey}"}, timeout=timeout)
        if response.status_code == 429 or response.status_code >= 500:
            raise requests.RequestException(f"HTTP {response.status_code}")
        raw = self._response(response, apikey, "查询视频")
        return _field(raw, ("status", "state")).lower(), _video_url(raw), raw

    def _poll(self, apikey, task_id, poll_interval, max_wait_time):
        deadline = time.monotonic() + max_wait_time
        errors = 0
        while time.monotonic() < deadline:
            comfy.model_management.throw_exception_if_processing_interrupted()
            try:
                status, url, raw = self._query(apikey, task_id, min(60, max(0.1, deadline - time.monotonic())))
                errors = 0
            except requests.RequestException:
                errors += 1
                if errors >= 5:
                    self._error(f"任务 {task_id} 连续 5 次查询失败，请到平台查看任务状态。")
            else:
                if status in FAILURE:
                    self._error(f"任务 {task_id} 失败：{_failure_reason(raw) or status}", apikey)
                if status in SUCCESS:
                    return url or self._url("content", task_id), raw
                if url and not status:
                    return url, raw
            wake = min(deadline, time.monotonic() + poll_interval)
            while time.monotonic() < wake:
                comfy.model_management.throw_exception_if_processing_interrupted()
                time.sleep(min(0.25, max(0, wake - time.monotonic())))
        self._error(f"等待任务 {task_id} 超时；平台可能仍在生成，请到平台查看，勿重复提交。")

    def _download(self, url, apikey, task_id):
        # 只有固定平台同源地址接收密钥，第三方视频 CDN 不接收密钥。
        same_origin = (urlparse(url).scheme, urlparse(url).netloc) == ("https", urlparse(self.FIXED_API_BASE).netloc)
        headers = {"Authorization": f"Bearer {apikey}"} if same_origin else {}
        temp_path = None
        try:
            with requests.get(url, headers=headers, stream=True, timeout=(30, 120)) as response:
                response.raise_for_status()
                content_type = response.headers.get("Content-Type", "").lower()
                if "json" in content_type or "text/" in content_type:
                    self._error(f"任务 {task_id} 下载返回非视频内容，请通过 video_url 检查结果。")
                fd, temp_path = tempfile.mkstemp(suffix=".mp4", dir=folder_paths.get_temp_directory())
                with os.fdopen(fd, "wb") as output:
                    for chunk in response.iter_content(1024 * 1024):
                        comfy.model_management.throw_exception_if_processing_interrupted()
                        output.write(chunk)
                if not os.path.getsize(temp_path):
                    self._error(f"任务 {task_id} 下载到空视频。")
            return temp_path
        except BaseException:
            if temp_path and os.path.exists(temp_path):
                os.unlink(temp_path)
            raise

    def generate(self, model, apikey, prompt, size, resolution, duration, watermark,
                 image1=None, image2=None, image3=None, poll_interval=5, max_wait_time=1200,
                 api_base=CN_VEO31_API_BASE + "/"):
        if str(api_base).rstrip("/") != self.FIXED_API_BASE:
            self._error("本节点仅支持 https://cn.llai.xin/。")
        apikey = str(apikey or "").strip()
        if not apikey:
            self._error("请填写 cn.llai.xin 的 apikey。")
        payload, files = self._prepare(model, prompt, size, resolution, duration, watermark, [image1, image2, image3])
        comfy.model_management.throw_exception_if_processing_interrupted()
        task_id, submitted = self._submit(apikey, payload, files)
        print(f"[LLAI] LL-veo-3-1-video 已提交任务 {task_id}，模式：{'图生视频' if files else '文生视频'}")
        url, queried = self._poll(apikey, task_id, max(1, int(poll_interval)), max(1, int(max_wait_time)))
        try:
            path = self._download(url, apikey, task_id)
        except requests.RequestException:
            self._error(f"任务 {task_id} 已生成，但视频下载失败；请在平台下载，勿重复提交。")
        result = {"task_id": task_id, "mode": "image-to-video" if files else "text-to-video",
                  "image_count": len(files), "payload": payload, "submit": submitted, "query": queried, "video_url": url}
        text = json.dumps(result, ensure_ascii=False, indent=2).replace(apikey, "[已隐藏密钥]")
        return VideoFromFile(path), task_id, text, url
