"""LLAI WAN / HappyHorse 视频，参数与平台公开体验区保持一致。"""

import json
from io import BytesIO
from urllib.parse import quote, urlparse

import requests
import comfy.model_management
from comfy_api.latest._input_impl.video_types import VideoFromFile

from .config import API_PATHS, CN_WAN_VIDEO_API_BASE, CN_WAN_VIDEO_PROFILES, CN_WAN_IMAGE_UPLOAD
from .nodes_ll_veo_3_1 import LLVeo31, SUCCESS, _field, _video_url, _failure_reason
from .utils import tensor2pil


def task_data(raw):
    """万相 output 是任务结果，request_id 仅为请求跟踪 ID。"""
    if isinstance(raw, dict):
        for key in ("output", "data", "result"):
            if isinstance(raw.get(key), dict):
                return task_data(raw[key])
    return raw


class LLWanVideo(LLVeo31):
    FIXED_API_BASE = CN_WAN_VIDEO_API_BASE
    CATEGORY = "LLAI/WAN"
    DESCRIPTION = "I2V 必须连接首帧，R2V 必须连接参考图。图像将上传到平台网页使用的图床。"

    @classmethod
    def INPUT_TYPES(cls):
        # 保留旧模型的后端配置，仅从当前节点可选列表中移除。
        profiles = {name: profile for name, profile in CN_WAN_VIDEO_PROFILES.items() if name != "wan3.0-video"}
        return {"required": {
            "model": (list(profiles), {"default": "happyhorse-1.1-r2v", "llai_wan_profiles": profiles}),
            "apikey": ("STRING", {"default": "", "tooltip": "填写平台 API Key"}),
            "prompt": ("STRING", {"default": "", "multiline": True, "rows": 4, "placeholder": "prompt"}),
            "size": (["720P", "1080P", "480P"], {"default": "720P", "tooltip": "输出分辨率；I2V 的宽高比随首帧。"}),
            "ratio": (["16:9", "9:16", "1:1", "4:3", "3:4", "4:5", "5:4", "9:21", "21:9", "auto"], {"default": "16:9"}),
            "duration": ([str(i) for i in range(2, 31)], {"default": "5"}),
            "image_mode": (["auto", "firstlast", "reference"], {"default": "auto", "tooltip": "auto：单图首帧、多图参考；firstlast：image1 首帧 + image2 尾帧；reference：全部为参考图。无图仍为文生视频。"}),
            "watermark": ("BOOLEAN", {"default": False}),
            "audio": ("BOOLEAN", {"default": True, "tooltip": "仅 WAN 3.0 提供音频开关；WAN 2.6 I2V 固定有声。"}),
            "prompt_extend": ("BOOLEAN", {"default": True}),
            "negative_prompt": ("STRING", {"default": "", "multiline": True}),
            "api_base": (["https://cn.llai.xin", "https://cn.llai.xin/"], {"default": "https://cn.llai.xin", "tooltip": "LLAI 视频接口地址"}),
        }, "optional": {
            **{f"image{i}": ("IMAGE", {"forceInput": True, "tooltip": "单张图像；自动编码为 PNG。编码后最多 20MB，大图按平台方式压缩。"}) for i in range(1, 10)},
            "poll_interval": ("INT", {"default": 5, "min": 1, "max": 60}),
            "max_wait_time": ("INT", {"default": 1800, "min": 60, "max": 7200}),
        }}

    @classmethod
    def INPUT_LABELS(cls):
        return {"model": "模型", "apikey": "API 密钥", "prompt": "提示词", "size": "尺寸 / 分辨率",
                "ratio": "宽高比", "duration": "时长（秒）", "image_mode": "图像用途",
                "watermark": "水印", "audio": "生成音频", "prompt_extend": "提示词扩写",
                "negative_prompt": "负面提示词", "api_base": "API Base", "poll_interval": "查询间隔（秒）", "max_wait_time": "最长等待（秒）"}

    def _url(self, kind, task_id=""):
        return self.FIXED_API_BASE + API_PATHS["video_cn_wan"][kind].format(task_id=quote(str(task_id), safe=""))

    def _prepare(self, model, prompt, size, ratio, duration, image_mode, watermark, audio, prompt_extend, negative_prompt, images):
        profile = CN_WAN_VIDEO_PROFILES.get(model)
        if not profile:
            self._error("不支持的模型。")
        if not str(prompt or "").strip():
            self._error("请填写提示词。")
        for value, choices, label in ((size, profile["sizes"], "尺寸"), (ratio, profile["ratios"], "宽高比"),
                                      (str(duration), profile["durations"], "时长"), (image_mode, profile["image_modes"], "图像用途")):
            if value not in choices:
                self._error(f"{model} 不支持{label} {value}；可选：{', '.join(choices)}")
        count = sum(image is not None for image in images)
        if not count and not profile["text_to_video"]:
            self._error(f"{model} 不支持文生视频，请连接图像。")
        limit = 2 if image_mode == "firstlast" else profile["max_images"]
        if any(image is not None for image in images[limit:]):
            self._error(f"当前模型/图像用途仅支持 image1 至 image{limit}，请断开灰色接点。")
        if count and any(image is None for image in images[:count]):
            self._error("请从 image1 开始连续连接图像，避免参考图编号错位。")
        if count and image_mode == "firstlast" and count != 2:
            self._error("首尾帧需要同时连接 image1 和 image2。")
        # 先校验所有图片，再进行上传，参数无效时不产生网络请求。
        files = []
        for index, image in enumerate(images[:count], 1):
            if len(image.shape) != 4 or image.shape[0] != 1 or image.shape[-1] not in (3, 4):
                self._error(f"image{index} 需要单张 IMAGE，不能输入图像批次。")
            pil = tensor2pil(image)[0].convert("RGB")
            buffer = BytesIO()
            pil.save(buffer, format="PNG")
            content, extension, mime = buffer.getvalue(), "png", "image/png"
            if len(content) > 20 * 1024 * 1024:
                self._error(f"image{index} 编码后超过网页端的 20MB 限制，请先缩小图像。")
            if len(content) > 4 * 1024 * 1024:
                pil.thumbnail((4096, 4096))
                buffer = BytesIO()
                pil.save(buffer, format="JPEG", quality=92)
                content, extension, mime = buffer.getvalue(), "jpg", "image/jpeg"
            files.append((f"image{index}.{extension}", content, mime))
        payload = {"model": model, "input": {"prompt": str(prompt).strip()},
                   "parameters": {"resolution": size, "duration": int(duration), "watermark": bool(watermark)}}
        if ratio != "auto":
            payload["parameters"]["ratio"] = ratio
        if profile["advanced"]:
            payload["parameters"].update(audio=bool(audio), prompt_extend=bool(prompt_extend))
            if str(negative_prompt or "").strip():
                payload["input"]["negative_prompt"] = str(negative_prompt).strip()
        roles = (["first_frame", "last_frame"] if image_mode == "firstlast" else
                 ["reference_image"] * count if image_mode == "reference" or count > 1 else ["first_frame"])
        return payload, files, roles[:count]

    def _upload_image(self, file):
        # 与平台网页使用相同图床；此请求不携带 API 密钥。
        try:
            response = requests.post(CN_WAN_IMAGE_UPLOAD, files={"file": file}, timeout=(30, 120))
            raw = self._response(response, "", "上传参考图")
            url = _field(raw, ("url",))
            if urlparse(url).scheme not in ("http", "https"):
                self._error("图床未返回有效图片地址。")
            return url
        except requests.RequestException:
            self._error("参考图上传失败，尚未提交视频生成任务。")

    def _submit(self, apikey, payload):
        try:
            response = requests.post(self._url("create"), headers={"Authorization": f"Bearer {apikey}",
                                     "X-DashScope-Async": "enable"}, json=payload, timeout=(30, 300))
        except requests.RequestException:
            self._error("提交连接异常，平台可能已接收任务，请查看任务记录，避免重复提交。")
        raw = self._response(response, apikey, "提交视频")
        task_id = _field(task_data(raw), ("task_id", "taskId", "id")) or _field(raw, ("task_id", "taskId", "id"))
        if not task_id and isinstance(raw.get("data"), (str, int)):
            task_id = str(raw["data"])
        if not task_id:
            self._error("提交响应缺少任务 ID，请查看平台记录；request_id 不是视频任务 ID。")
        return task_id, raw

    def _query(self, apikey, task_id, timeout=60):
        response = requests.get(self._url("query", task_id), headers={"Authorization": f"Bearer {apikey}"}, timeout=timeout)
        if response.status_code == 429 or response.status_code >= 500:
            raise requests.RequestException(f"HTTP {response.status_code}")
        raw = self._response(response, apikey, "查询视频")
        task = task_data(raw)
        status = (_field(task, ("task_status", "status", "state")) or _field(raw, ("status", "state"))).lower()
        url = _video_url(task) or _video_url(raw)
        if status in SUCCESS and not url:
            self._error(f"任务 {task_id} 已完成但未返回视频地址，请到平台查看结果，勿重复提交。")
        # 父类轮询保留中断、超时与重试处理；data 便于统一读取失败原因。
        return status, url, {"data": task, "raw": raw}

    def generate(self, model, apikey, prompt, size, ratio, duration, image_mode="auto", watermark=False,
                 audio=True, prompt_extend=True, negative_prompt="", image1=None, image2=None, image3=None,
                 image4=None, image5=None, image6=None, image7=None, image8=None, image9=None,
                 poll_interval=5, max_wait_time=1800, api_base="https://cn.llai.xin"):
        apikey = str(apikey or "").strip()
        if not apikey:
            self._error("请填写 apikey。")
        payload, files, roles = self._prepare(model, prompt, size, ratio, duration, image_mode, watermark,
            audio, prompt_extend, negative_prompt, [image1, image2, image3, image4, image5, image6, image7, image8, image9])
        urls = []
        for file in files:
            comfy.model_management.throw_exception_if_processing_interrupted()
            urls.append(self._upload_image(file))
        if urls:
            if model == "wan2.6-i2v":
                payload["input"]["img_url"] = urls[0]
            else:
                payload["input"]["media"] = [{"type": role, "url": url} for role, url in zip(roles, urls)]
        comfy.model_management.throw_exception_if_processing_interrupted()
        task_id, submitted = self._submit(apikey, payload)
        print(f"[LLAI] LL-wan-video 已提交任务 {task_id}")
        url, queried = self._poll(apikey, task_id, max(1, int(poll_interval)), max(1, int(max_wait_time)))
        try:
            path = self._download(url, apikey, task_id)
        except requests.RequestException:
            self._error(f"任务 {task_id} 已生成但下载失败，请到平台下载，勿重复提交。")
        result = {"task_id": task_id, "mode": "image-to-video" if files else "text-to-video",
                  "payload": payload, "submit": submitted, "query": queried, "video_url": url}
        return VideoFromFile(path), task_id, json.dumps(result, ensure_ascii=False, indent=2).replace(apikey, "[已隐藏密钥]"), url

