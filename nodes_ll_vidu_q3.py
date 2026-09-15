"""LLAI Vidu：按平台实际能力生成参考图视频。"""

import base64
import json
import time
from io import BytesIO
from urllib.parse import quote

import requests
import comfy.model_management
from comfy_api.latest._input_impl.video_types import VideoFromFile

from .config import API_PATHS, CN_VIDU_API_BASE, CN_VIDU_PROFILES
from .nodes_ll_veo_3_1 import LLVeo31, SUCCESS, FAILURE, _field, _failure_reason, _video_url
from .utils import tensor2pil


def vidu_url(raw, watermark=False):
    """Vidu 的 creations 与兼容包装；不读取请求中的参考图 URL。"""
    if isinstance(raw, dict):
        if watermark:
            for key in ("watermarked_url", "watermark_url"):
                url = _video_url(raw.get(key))
                if url:
                    return url
        for key in ("creations", "data", "result", "results", "output"):
            url = vidu_url(raw.get(key), watermark)
            if url:
                return url
    elif isinstance(raw, list):
        return next((url for item in raw if (url := vidu_url(item, watermark))), "")
    return _video_url(raw)


class LLViduQ3(LLVeo31):
    FIXED_API_BASE = CN_VIDU_API_BASE
    CATEGORY = "LLAI/Vidu"
    DESCRIPTION = "LL-vidu-q3-video：支持三款参考图生视频模型，必须连接 1～7 张参考图。参数随模型及图像连接更新。"
    MAX_BODY_BYTES = 20 * 1024 * 1024

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "model": (list(CN_VIDU_PROFILES), {"default": "viduq3-mix", "llai_vidu_profiles": CN_VIDU_PROFILES}),
                "apikey": ("STRING", {"default": "", "tooltip": "填写平台 API 密钥"}),
                "prompt": ("STRING", {"multiline": True, "tooltip": "描述视频动作、场景及声音；最多 5000 字符。"}),
                "size": (["16:9", "9:16", "1:1", "4:3", "3:4", "auto"], {"default": "16:9", "tooltip": "尺寸比例。auto 跟随参考图。"}),
                "resolution": (["720p", "540p", "1080p"], {"default": "720p"}),
                "duration": ([str(v) for v in range(1, 17)], {"default": "5"}),
                "seed": ("INT", {"default": 0, "min": 0, "max": 2147483647, "tooltip": "0 由平台随机选种子；固定种子便于复现。"}),
                "audio": (["平台默认", "开启", "关闭"], {"default": "平台默认", "tooltip": "音画同步；仅在接口明确支持时可选。Q3 参考图模式默认带声音。"}),
                "bgm": (["关闭", "开启"], {"default": "关闭", "tooltip": "背景音乐；仅支持的 Q2 模式且时长不超过 8 秒时可选。"}),
                "watermark": ("BOOLEAN", {"default": False}),
            },
            "optional": {
                **{f"image{i}": ("IMAGE", {"forceInput": True, "tooltip": "单张 IMAGE 接点，按编号顺序使用。参考图最多七张。"}) for i in range(1, 8)},
                "poll_interval": ("INT", {"default": 5, "min": 1, "max": 60}),
                "max_wait_time": ("INT", {"default": 1200, "min": 60, "max": 7200}),
            },
        }

    @classmethod
    def INPUT_LABELS(cls):
        return {"model": "模型", "apikey": "API 密钥", "prompt": "提示词", "size": "尺寸比例",
                "resolution": "分辨率", "duration": "时长（秒）", "seed": "随机种子",
                "audio": "音画同步", "bgm": "背景音乐", "watermark": "水印",
                "poll_interval": "查询间隔（秒）", "max_wait_time": "最长等待（秒）"}

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        # seed=0 表示平台随机；再次排队应创建新视频，而不是命中旧缓存。
        return float("nan") if int(kwargs.get("seed", 0)) == 0 else kwargs.get("seed")

    def _url(self, kind, task_id=""):
        return self.FIXED_API_BASE + API_PATHS["video_vidu"][kind].format(task_id=quote(str(task_id), safe=""))

    def _prepare(self, model, prompt, size, resolution, duration, seed, audio, bgm, watermark, images):
        profile = CN_VIDU_PROFILES.get(model)
        if not profile:
            self._error("不支持的 Vidu 模型，请重新选择 viduq3-mix、viduq2-pro 或 viduq3。")
        count = sum(image is not None for image in images)
        if any(image is not None for image in images[profile["max_images"]:]):
            self._error(f"{model} 只支持 image1～image{profile['max_images']}，请断开超出的图像接点。")
        if not count:
            mode = "text2video"
            if not profile["text_to_video"]:
                self._error(f"{model} 未提供文生视频接口，请连接 1～7 张参考图。")
        elif profile["image_mode"] == "references":
            mode = "reference2video"
        else:
            if images[0] is None:
                self._error("尾帧 image2 需要同时连接首帧 image1。")
            mode = "firstlast" if count == 2 else "image2video"
        prompt = str(prompt or "").strip()
        limit = 5000 if mode == "reference2video" else 2000
        if not prompt or len(prompt) > limit:
            self._error(f"请填写 1～{limit} 字符的提示词。")
        ratios = (["auto"] if mode in ("image2video", "firstlast") else
                  profile["ratios"] + ["auto"] if count else profile["text_ratios"])
        for value, values, label in ((size, ratios, "尺寸比例"), (resolution, profile["resolutions"], "分辨率"),
                                     (str(duration), profile["durations"], "时长")):
            if value not in values:
                self._error(f"{model} 当前模式不支持{label} {value}，可选：{', '.join(values)}")
        if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 2147483647:
            self._error("随机种子必须为 0～2147483647 的整数。")
        if audio not in ("平台默认", "开启", "关闭") or (audio != "平台默认" and mode not in profile["audio_modes"]):
            self._error("当前模型/模式不支持音画同步开关，请选择平台默认。")
        if bgm not in ("关闭", "开启") or (bgm == "开启" and (mode not in profile["bgm_modes"] or int(duration) > 8)):
            self._error("当前模型/模式或时长不支持背景音乐，请关闭背景音乐。")
        payload = {"model": model, "prompt": prompt, "duration": int(duration), "resolution": resolution,
                   "seed": seed, "watermark": bool(watermark)}
        if mode in ("text2video", "reference2video"):
            payload["aspect_ratio"] = size
        if audio != "平台默认":
            payload["audio"] = audio == "开启"
        if mode in profile["bgm_modes"] and int(duration) <= 8:
            payload["bgm"] = bgm == "开启"
        encoded, dimensions = [], []
        for index, image in enumerate(images, 1):
            if image is None:
                continue
            if len(image.shape) != 4 or image.shape[0] != 1 or image.shape[-1] not in (3, 4):
                self._error(f"image{index} 必须是单张 IMAGE，不能输入图像批次。")
            pil = tensor2pil(image)[0].convert("RGB")
            width, height = pil.size
            if min(width, height) < 128 or not 0.25 < width / height < 4:
                self._error(f"image{index} 至少为 128×128 像素，宽高比必须在 1:4 与 4:1 之间。")
            dimensions.append((width, height))
            buffer = BytesIO()
            pil.save(buffer, format="PNG")
            encoded.append("data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii"))
            if sum(len(item) for item in encoded) >= self.MAX_BODY_BYTES:
                self._error("图像编码后的请求超过 20 MB，请先缩小参考图尺寸。")
        if mode == "firstlast":
            first_ratio = dimensions[0][0] / dimensions[0][1]
            last_ratio = dimensions[1][0] / dimensions[1][1]
            if not 0.8 <= first_ratio / last_ratio <= 1.25:
                self._error("首尾帧宽高比需相近，两张图的宽高比之比须在 0.8～1.25 之间。")
        if encoded:
            payload["images"] = encoded
        if len(json.dumps(payload, ensure_ascii=True).encode("utf-8")) > self.MAX_BODY_BYTES:
            self._error("请求超过 20 MB，请先缩小参考图尺寸。")
        return mode, payload

    def _submit(self, apikey, mode, payload):
        started = time.monotonic()
        try:
            response = requests.post(self._url(mode), headers={"Authorization": f"Bearer {apikey}"},
                                     json=payload, timeout=(30, 300))
        except requests.RequestException:
            self._error("提交连接异常，平台可能已接收任务；请先查看平台任务记录，避免重复提交。")
        if response.status_code in (502, 503, 504):
            # 网关可能在上游创建任务后断开，不自动重发会计费的创建请求。
            try:
                reason = _failure_reason(response.json())
            except ValueError:
                reason = ""
            elapsed = time.monotonic() - started
            self._error(
                f"提交视频失败：HTTP {response.status_code}，平台网关或上游服务异常。"
                f"模型 {payload.get('model', '')}，接口 {API_PATHS['video_vidu'][mode]}，等待 {elapsed:.1f} 秒。"
                f"{('平台说明：' + reason + '。') if reason else ''}"
                "未收到任务 ID，尚未进入轮询或下载。请先到平台确认是否已创建任务，再决定是否重试，避免重复计费。"
                "max_wait_time 仅控制提交成功后的轮询，增加它不能解决本次提交错误。",
                apikey,
            )
        raw = self._response(response, apikey, "提交视频")
        task_id = _field(raw, ("task_id", "id", "request_id", "taskId"))
        if not task_id and isinstance(raw.get("data"), (str, int)):
            task_id = str(raw["data"])
        if not task_id:
            self._error("提交响应缺少任务 ID，请查看平台记录，避免重复提交。")
        return task_id, raw

    def _query(self, apikey, task_id, timeout=60, watermark=False):
        response = requests.get(self._url("query", task_id), headers={"Authorization": f"Bearer {apikey}"}, timeout=timeout)
        if response.status_code == 429 or response.status_code >= 500:
            raise requests.RequestException(f"HTTP {response.status_code}")
        raw = self._response(response, apikey, "查询视频")
        return _field(raw, ("state", "status")).lower(), vidu_url(raw, watermark), raw

    def _poll(self, apikey, task_id, poll_interval, max_wait_time, watermark=False):
        deadline = time.monotonic() + max_wait_time
        errors = 0
        while time.monotonic() < deadline:
            comfy.model_management.throw_exception_if_processing_interrupted()
            try:
                status, url, raw = self._query(apikey, task_id, min(60, max(0.1, deadline - time.monotonic())), watermark)
                errors = 0
            except requests.RequestException:
                errors += 1
                if errors >= 5:
                    self._error(f"任务 {task_id} 连续 5 次查询失败，请到平台查看任务状态。")
            else:
                if status in FAILURE:
                    self._error(f"任务 {task_id} 失败：{_failure_reason(raw) or status}", apikey)
                if url and (status in SUCCESS or not status):
                    return url, raw
                # Vidu 没有 /content 下载接口；success 无 URL 时继续查询。
            wake = min(deadline, time.monotonic() + poll_interval)
            while time.monotonic() < wake:
                comfy.model_management.throw_exception_if_processing_interrupted()
                time.sleep(min(0.25, max(0, wake - time.monotonic())))
        self._error(f"等待任务 {task_id} 的视频结果超时，请到平台查看，勿重复提交。")

    def generate(self, model, apikey, prompt, size, resolution, duration, seed=0, audio="平台默认", bgm="关闭", watermark=False,
                 image1=None, image2=None, image3=None, image4=None, image5=None, image6=None, image7=None,
                 poll_interval=5, max_wait_time=1200):
        apikey = str(apikey or "").strip()
        if not apikey:
            self._error("请填写 apikey。")
        mode, payload = self._prepare(model, prompt, size, resolution, duration, seed, audio, bgm, watermark,
                                      [image1, image2, image3, image4, image5, image6, image7])
        comfy.model_management.throw_exception_if_processing_interrupted()
        task_id, _ = self._submit(apikey, mode, payload)
        print(f"[LLAI] LL-vidu-q3-video 已提交任务 {task_id}，模式：{mode}")
        url, raw = self._poll(apikey, task_id, max(1, int(poll_interval)), max(1, int(max_wait_time)), watermark)
        try:
            path = self._download(url, apikey, task_id)
        except requests.RequestException:
            self._error(f"任务 {task_id} 已生成但下载失败，请在平台下载，勿重复提交。")
        # 响应端口仅保留参数与结果摘要，不输出密钥、图像 Base64 或平台回显的输入媒体。
        summary = {"task_id": task_id, "mode": mode, "image_count": len(payload.get("images", [])),
                   "parameters": {k: v for k, v in payload.items() if k != "images"},
                   "status": _field(raw, ("state", "status")), "video_url": url}
        text = json.dumps(summary, ensure_ascii=False, indent=2).replace(apikey, "[已隐藏密钥]")
        return VideoFromFile(path), task_id, text, url
