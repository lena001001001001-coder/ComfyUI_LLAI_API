"""LLAI Seedance 视频，使用平台网页已公开的参数子集。"""

import base64
import json
from io import BytesIO
from urllib.parse import quote

import requests
import comfy.model_management
from comfy_api.latest._input_impl.video_types import VideoFromFile

from .config import API_PATHS, CN_SEEDANCE2_API_BASE, CN_SEEDANCE2_PROFILES
from .nodes_ll_veo_3_1 import LLVeo31, _field, _video_url
from .utils import tensor2pil


class LLDoubaoSeedance2(LLVeo31):
    FIXED_API_BASE = CN_SEEDANCE2_API_BASE
    CATEGORY = "LLAI/Doubao"
    DESCRIPTION = "无图为文生视频；连接 image1 为首帧图生视频。尺寸、时长按所选模型适配。"

    @classmethod
    def INPUT_TYPES(cls):
        sizes = list(dict.fromkeys(s for p in CN_SEEDANCE2_PROFILES.values() for s in p["sizes"]))
        return {
            "required": {
                "model": (list(CN_SEEDANCE2_PROFILES), {"llai_seedance_profiles": CN_SEEDANCE2_PROFILES}),
                "apikey": ("STRING", {"default": "", "tooltip": "填写平台 API 密钥"}),
                "prompt": ("STRING", {"multiline": True}),
                "size": (sizes, {"default": "1280x720", "tooltip": "输出尺寸；2.5 额外支持横、竖屏 1080p。"}),
                "duration": (["5", "10"], {"default": "5"}),
            },
            "optional": {
                "image1": ("IMAGE", {"forceInput": True, "tooltip": "可选首帧图像，单张 IMAGE；不连接即文生视频。"}),
                "poll_interval": ("INT", {"default": 5, "min": 1, "max": 60}),
                "max_wait_time": ("INT", {"default": 1200, "min": 60, "max": 7200}),
                "api_base": ([CN_SEEDANCE2_API_BASE + "/"], {"default": CN_SEEDANCE2_API_BASE + "/"}),
            },
        }

    @classmethod
    def INPUT_LABELS(cls):
        return {"model": "模型", "apikey": "API 密钥", "prompt": "提示词", "size": "尺寸 / 分辨率",
                "duration": "时长（秒）", "poll_interval": "查询间隔（秒）", "max_wait_time": "最长等待（秒）"}

    def _url(self, kind, task_id=""):
        # 原生任务完成后必须返回视频 URL，不使用其他模型的 content 路径。
        if kind == "content":
            self._error(f"任务 {task_id} 已完成但响应缺少视频地址，请查看平台任务记录。")
        return self.FIXED_API_BASE + API_PATHS["video_seedance2"][kind].format(task_id=quote(str(task_id), safe=""))

    def _prepare(self, model, prompt, size, duration, image1=None):
        profile = CN_SEEDANCE2_PROFILES.get(model)
        if not profile:
            self._error("不支持的 Seedance 模型。")
        if not str(prompt or "").strip():
            self._error("请填写提示词。")
        if size not in profile["sizes"] or str(duration) not in profile["durations"]:
            self._error(f"{model} 不支持所选尺寸或时长，请重新选择。")
        content = [{"type": "text", "text": str(prompt).strip()}]
        if image1 is not None:
            if len(image1.shape) == 4 and image1.shape[0] != 1:
                self._error("image1 只接受单张图像，不能输入图像批次。")
            buffer = BytesIO()
            tensor2pil(image1)[0].convert("RGB").save(buffer, format="PNG")
            uri = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")
            content.append({"type": "image_url", "image_url": {"url": uri}, "role": "first_frame"})
        return {"model": model, "content": content, "size": size, "duration": int(duration)}

    def _submit(self, apikey, payload):
        try:
            response = requests.post(self._url("create"), headers={"Authorization": f"Bearer {apikey}"},
                                     json=payload, timeout=(30, 300))
        except requests.RequestException:
            self._error("提交连接异常，平台可能已接收任务；请检查任务记录，避免重复提交计费。")
        raw = self._response(response, apikey, "提交视频")
        task_id = _field(raw, ("task_id", "id", "request_id", "taskId"))
        if not task_id and isinstance(raw.get("data"), (str, int)):
            task_id = str(raw["data"])
        if not task_id:
            self._error("提交响应缺少任务 ID，请检查平台任务记录，避免重复提交。")
        return task_id, raw

    def _query(self, apikey, task_id, timeout=60):
        status, url, raw = super()._query(apikey, task_id, timeout)
        # 原生 Seedance 返回 content.video_url；仅查结果包装，不遍历输入参考图。
        task = raw
        for _ in range(8):
            if not isinstance(task, dict):
                break
            url = url or _video_url(task.get("content"))
            task = task.get("data")
        return status, url, raw

    def generate(self, model, apikey, prompt, size, duration, image1=None, poll_interval=5, max_wait_time=1200,
                 api_base=CN_SEEDANCE2_API_BASE + "/"):
        if str(api_base).strip().rstrip("/") != self.FIXED_API_BASE:
            self._error("api_base 请选择 https://cn.llai.xin/。")
        apikey = str(apikey or "").strip()
        if not apikey:
            self._error("请填写 apikey。")
        payload = self._prepare(model, prompt, size, duration, image1)
        comfy.model_management.throw_exception_if_processing_interrupted()
        task_id, submitted = self._submit(apikey, payload)
        print(f"[LLAI] LL-doubao-seedance2-video 已提交任务 {task_id}")
        url, queried = self._poll(apikey, task_id, max(1, int(poll_interval)), max(1, int(max_wait_time)))
        try:
            path = self._download(url, apikey, task_id)
        except requests.RequestException:
            self._error(f"任务 {task_id} 已生成，但下载失败，请在平台下载，勿重复提交。")
        def sanitize(value):
            if isinstance(value, str):
                return "[图像数据已省略]" if value.startswith("data:image/") else value.replace(apikey, "[已隐藏密钥]")
            if isinstance(value, list):
                return [sanitize(item) for item in value]
            if isinstance(value, dict):
                return {key: sanitize(item) for key, item in value.items()}
            return value
        result = {"task_id": task_id, "mode": "image-to-video" if image1 is not None else "text-to-video",
                  "payload": payload, "submit": submitted, "query": queried, "video_url": url}
        return VideoFromFile(path), task_id, json.dumps(sanitize(result), ensure_ascii=False, indent=2), url
