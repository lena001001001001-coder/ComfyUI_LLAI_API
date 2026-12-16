"""LL-kling-video: native Kling requests with model-aware ComfyUI inputs."""
import base64
import json
import math
from io import BytesIO
from urllib.parse import quote, urlparse

import requests
import comfy.model_management
from comfy_api.latest._input_impl.video_types import VideoFromFile

from .kling_config import CN_KLING_API_BASE, CN_KLING_PROFILES, CN_KLING_PATHS
from .nodes_ll_veo_3_1 import LLVeo31, _field, _video_url, SUCCESS
from .utils import tensor2pil


class LLKling(LLVeo31):
    FIXED_API_BASE = CN_KLING_API_BASE
    CATEGORY = "LLAI/Kling"
    DESCRIPTION = "LL-kling-video：自动文生/图生视频；动作控制需要参考视频，数字人需要音频，对口型需要人脸识别会话。"

    @classmethod
    def INPUT_TYPES(cls):
        def choices(key):
            return list(dict.fromkeys(v for p in CN_KLING_PROFILES.values() for v in p[key]))
        return {
            "required": {
                "model": ([name for name in CN_KLING_PROFILES if name not in ("kling-advanced-lip-sync", "kling-video")], {"llai_kling_profiles": CN_KLING_PROFILES}),
                "apikey": ("STRING", {"default": ""}),
                "prompt": ("STRING", {"default": "", "multiline": True}),
                "model_version": (choices("versions"), {"default": "kling-v3"}),
                "size": (choices("sizes"), {"default": "16:9"}),
                "resolution": (choices("resolutions"), {"default": "由生成模式决定", "tooltip": "原生 Kling 使用 std/pro/4k 模式，未声明固定像素分辨率；Turbo 可选 720p/1080p。"}),
                "duration": (choices("durations"), {"default": "5"}),
                "mode": (choices("modes"), {"default": "pro"}),
            },
            "optional": {
                **{f"image{i}": ("IMAGE", {"forceInput": True, "tooltip": "单张图像；普通 Kling 为首帧/尾帧，Omni/V4 Flash 为参考图。"}) for i in range(1, 11)},
                "negative_prompt": ("STRING", {"default": "", "multiline": True}),
                "cfg_scale": ("FLOAT", {"default": 0.5, "min": 0.0, "max": 1.0, "step": 0.05}),
                "sound": ("BOOLEAN", {"default": False}),
                "reference_video_url": ("STRING", {"default": "", "tooltip": "动作控制：MP4/MOV，≤100MB，边长 340–3850px；3–30 秒（朝向 image 时最多 10 秒）。"}),
                "character_orientation": (["image", "video"], {"default": "image"}),
                "keep_original_sound": ("BOOLEAN", {"default": False}),
                "sound_file": ("STRING", {"default": "", "tooltip": "音频 URL 或纯 Base64，≤5MB。数字人 2–300 秒；对口型 2–60 秒。"}),
                "audio_id": ("STRING", {"default": "", "tooltip": "与 sound_file 二选一；使用平台 30 天内生成的音频 ID。"}),
                "session_id": ("STRING", {"default": "", "tooltip": "对口型人脸识别接口返回的 session_id。"}),
                "face_id": ("STRING", {"default": "-1"}),
                "sound_start_time": ("INT", {"default": 0, "min": 0, "max": 60000}),
                "sound_end_time": ("INT", {"default": 5000, "min": 2000, "max": 60000}),
                "sound_insert_time": ("INT", {"default": 0, "min": 0, "max": 60000}),
                "sound_volume": ("FLOAT", {"default": 1.0, "min": 0.0, "max": 2.0, "step": 0.1}),
                "original_audio_volume": ("FLOAT", {"default": 1.0, "min": 0.0, "max": 2.0, "step": 0.1}),
                "poll_interval": ("INT", {"default": 5, "min": 1, "max": 60}),
                "max_wait_time": ("INT", {"default": 1800, "min": 60, "max": 7200}),
            },
        }

    @classmethod
    def INPUT_LABELS(cls):
        return {"model": "模型", "apikey": "API 密钥", "prompt": "提示词", "model_version": "模型版本",
                "size": "尺寸比例", "resolution": "分辨率", "duration": "时长（秒）", "mode": "生成模式",
                "negative_prompt": "负面提示词", "cfg_scale": "提示词引导", "sound": "生成声音",
                "reference_video_url": "参考视频 URL", "character_orientation": "人物朝向参考",
                "keep_original_sound": "保留原声", "sound_file": "音频 URL / Base64", "audio_id": "音频 ID",
                "session_id": "人脸识别会话 ID", "face_id": "人脸 ID", "sound_start_time": "音频起点（毫秒）",
                "sound_end_time": "音频终点（毫秒）", "sound_insert_time": "插入时间（毫秒）",
                "sound_volume": "音频音量", "original_audio_volume": "原视频音量",
                "poll_interval": "查询间隔（秒）", "max_wait_time": "最长等待（秒）"}

    def _images(self, images, model):
        limit = CN_KLING_PROFILES[model]["max_images"]
        if any(image is not None for image in images[limit:]):
            self._error(f"{model} 最多支持 {limit} 个图像输入，请断开灰色端口。")
        if model in ("kling-video", "kling-video-v4") and images[1] is not None and images[0] is None:
            self._error("尾帧 image2 需要同时连接首帧 image1。")
        result = []
        for i, image in enumerate(images[:limit], 1):
            if image is None:
                continue
            if len(image.shape) != 4 or image.shape[0] != 1:
                self._error(f"image{i} 只接受单张图像，不接受图像批次。")
            pil = tensor2pil(image)[0].convert("RGB")
            if min(pil.size) < 300 or not 0.4 <= pil.width / pil.height <= 2.5:
                self._error(f"image{i} 两边至少 300px，宽高比须在 1:2.5 到 2.5:1 之间。")
            buffer = BytesIO()
            pil.save(buffer, format="PNG")
            data = buffer.getvalue()
            max_mb = 50 if model == "kling-3.0-turbo" else 10
            if len(data) > max_mb * 1024 * 1024:
                self._error(f"image{i} 转换为 PNG 后超过 {max_mb}MB。")
            result.append(data)
        return result

    def _prepare_kling(self, model, model_version, prompt, size, resolution, duration, mode, images, options):
        profile = CN_KLING_PROFILES.get(model)
        if not profile:
            self._error("不支持的模型。")
        for value, key in ((model_version, "versions"), (size, "sizes"), (resolution, "resolutions"), (str(duration), "durations"), (mode, "modes")):
            if value not in profile[key]:
                self._error(f"{model} 不支持参数 {key}={value}，请重新选择。")
        image_data = self._images(images, model)
        encoded = [base64.b64encode(data).decode("ascii") for data in image_data]
        prompt = str(prompt or "").strip()
        lip = model == "kling-advanced-lip-sync"
        if not lip and not prompt:
            self._error("请填写提示词。")
        if model == "kling-video-v4":
            ascii_chars = sum(ord(char) < 128 for char in prompt)
            other_chars = len(prompt) - ascii_chars
            prompt_too_long = ascii_chars / 26000 + other_chars / 11000 > 1
        else:
            prompt_too_long = len(prompt) > (26000 if model == "kling-video-v4-flash" else 3072 if model == "kling-3.0-turbo" and not encoded else 2500)
        if prompt_too_long:
            self._error("提示词超过当前模型的长度限制。")
        sound = bool(options.get("sound", False))
        path = CN_KLING_PATHS.get(model)
        body = {"prompt": prompt, "mode": mode}
        if model in ("kling-video", "kling-omni-video", "kling-video-v4", "kling-video-v4-flash"):
            is_v4 = model in ("kling-video-v4", "kling-video-v4-flash")
            is_flash = model == "kling-video-v4-flash"
            v3 = model_version in ("kling-v3", "kling-v3-omni")
            if model in ("kling-video", "kling-omni-video") and not v3 and str(duration) not in ("5", "10"):
                self._error("当前版本只支持 5 或 10 秒。")
            if model in ("kling-video", "kling-omni-video") and mode == "4k" and not v3:
                self._error("4k 模式仅支持 V3 / V3 Omni。")
            if is_flash and (mode != "std" or resolution != "720p"):
                self._error("kling-video-v4-flash 仅支持 std / 720p。")
            if is_v4 and not is_flash and {"std": "720p", "pro": "1080p", "4k": "4k"}.get(mode) != resolution:
                self._error("kling-video-v4 的生成模式与分辨率不匹配，请选择 std/720p、pro/1080p 或 4k/4k。")
            body.update(model_name=model_version, duration=str(duration))
            if not (is_v4 and encoded and not (is_flash and len(encoded) > 1)):
                body["aspect_ratio"] = size
            if model == "kling-omni-video":
                body["multi_shot"] = False
            if is_flash and len(encoded) > 1:
                path = CN_KLING_PATHS["kling-omni-video"]
                body.update(multi_shot=False, mode="std", image_list=[{"image_url": image} for image in encoded])
            elif model == "kling-omni-video":
                if encoded:
                    body["image_list"] = [{"image_url": image} for image in encoded]
            else:
                path = CN_KLING_PATHS["image" if encoded else "text"]
                if is_v4:
                    body["resolution"] = resolution
                if encoded:
                    body["image"] = encoded[0]
                if len(encoded) == 2:
                    body["image_tail"] = encoded[1]
            if model in ("kling-video", "kling-video-v4"):
                negative = str(options.get("negative_prompt", ""))
                cfg = float(options.get("cfg_scale", 0.5))
                if len(negative) > 2500 or not math.isfinite(cfg) or not 0 <= cfg <= 1:
                    self._error("负面提示词最多 2500 字符；cfg_scale 必须在 0–1。")
                body.update(negative_prompt=negative, cfg_scale=cfg)
            if sound:
                if not (v3 or model == "kling-video" and model_version == "kling-v2-6" and mode == "pro"):
                    self._error("当前模型版本/模式不支持生成声音。")
                body["sound"] = "on"
        elif model == "kling-3.0-turbo":
            path = CN_KLING_PATHS["turbo_image" if encoded else "turbo_text"]
            settings = {"resolution": resolution, "duration": int(duration)}
            if encoded:
                body = {"contents": [{"type": "first_frame", "url": ""}, {"type": "prompt", "text": prompt}], "settings": settings}
            else:
                settings["aspect_ratio"] = size
                body = {"prompt": prompt, "settings": settings}
        elif model == "kling-motion-control":
            url = str(options.get("reference_video_url", "")).strip()
            if not encoded or urlparse(url).scheme not in ("http", "https") or not urlparse(url).netloc:
                self._error("动作控制必须连接 image1，并填写公开可访问的参考视频 URL。")
            orientation = options.get("character_orientation", "image")
            if orientation not in ("image", "video"):
                self._error("人物朝向必须为 image 或 video。")
            body.update(model_name=model_version, image_url=encoded[0], video_url=url,
                        character_orientation=orientation, keep_original_sound="yes" if options.get("keep_original_sound") else "no")
        else:
            audio_id = str(options.get("audio_id", "")).strip()
            sound_file = str(options.get("sound_file", "")).strip()
            if bool(audio_id) == bool(sound_file):
                self._error("audio_id 和 sound_file 必须二选一填写。")
            audio = {"audio_id": audio_id} if audio_id else {"sound_file": sound_file}
            if not lip:
                if not encoded:
                    self._error("数字人模型必须连接人物参考图 image1，不支持纯文生视频。")
                body.update(image=encoded[0], **audio)
            else:
                session = str(options.get("session_id", "")).strip()
                face = str(options.get("face_id", "-1")).strip()
                if not session or not face:
                    self._error("请填写人脸识别接口返回的 session_id 和 face_id。")
                start, end, insert = (int(options.get(k, d)) for k, d in (("sound_start_time", 0), ("sound_end_time", 5000), ("sound_insert_time", 0)))
                if start < 0 or end > 60000 or end - start < 2000 or insert < 0 or insert + end - start > 60000:
                    self._error("音频剪辑至少 2 秒，起止与插入区间必须在 0–60 秒内。")
                face_data = dict(face_id=face, sound_start_time=start, sound_end_time=end, sound_insert_time=insert, **audio)
                for k in ("sound_volume", "original_audio_volume"):
                    value = float(options.get(k, 1))
                    if not math.isfinite(value) or not 0 <= value <= 2:
                        self._error("音量必须在 0–2。")
                    face_data[k] = value
                body = {"session_id": session, "face_choose": [face_data]}
        return path, body, image_data

    def _submit_kling(self, apikey, path, body):
        try:
            response = requests.post(self.FIXED_API_BASE + path, headers={"Authorization": f"Bearer {apikey}"}, json=body, timeout=(30, 300))
        except requests.RequestException:
            self._error("提交连接异常，平台可能已接收任务；请检查平台任务记录，避免重复计费。")
        raw = self._response(response, apikey, "提交视频")
        # Prefer task identifiers inside data over a wrapper's request trace ID.
        task = _field(raw.get("data"), ("task_id", "id", "taskId", "request_id")) or _field(raw, ("task_id", "id", "taskId", "request_id"))
        if not task and isinstance(raw.get("data"), (str, int)):
            task = str(raw["data"])
        if not task:
            self._error("提交响应缺少任务 ID，请到平台查看任务记录，勿重复提交。")
        return task, raw

    def _query(self, apikey, task_id, timeout=60):
        response = requests.get(self.FIXED_API_BASE + self._query_path + "/" + quote(str(task_id), safe=""),
                                headers={"Authorization": f"Bearer {apikey}"}, timeout=timeout)
        if response.status_code == 429 or response.status_code >= 500:
            raise requests.RequestException(f"HTTP {response.status_code}")
        raw = self._response(response, apikey, "查询视频")
        data = raw.get("data") if isinstance(raw.get("data"), dict) else raw
        status = _field(data, ("task_status", "status", "state")).lower()
        url = _video_url(data.get("task_result")) or _video_url(data)
        if status in ("failed", "fail", "error", "cancelled", "canceled"):
            self._error(f"任务 {task_id} 失败：{_field(data, ('task_status_msg', 'fail_reason', 'failReason', 'message', 'errorMessage')) or status}", apikey)
        if status in SUCCESS and not url:
            self._error(f"任务 {task_id} 已完成但未返回视频 URL，请到平台查看，勿重复提交。")
        return status, url, raw

    def generate(self, model, apikey, prompt, model_version, size, resolution, duration, mode,
                 image1=None, image2=None, image3=None, image4=None, poll_interval=5, max_wait_time=1800, **options):
        apikey = str(apikey or "").strip()
        if not apikey:
            self._error("请填写 apikey。")
        path, body, images = self._prepare_kling(model, model_version, prompt, size, resolution, duration, mode,
                                                [image1, image2, image3, image4] + [options.pop(f"image{i}", None) for i in range(5, 11)], options)
        comfy.model_management.throw_exception_if_processing_interrupted()
        if model == "kling-3.0-turbo" and images:
            # Same temporary image host used by the platform's public playground.
            try:
                uploaded = requests.post("https://imageproxy.zhongzhuan.chat/api/upload",
                                         files={"file": ("image.png", images[0], "image/png")}, timeout=(30, 120))
                uploaded.raise_for_status()
                url = uploaded.json().get("url", "")
                if urlparse(url).scheme not in ("http", "https") or not urlparse(url).netloc:
                    self._error("临时图床未返回有效图片 URL。")
                body["contents"][0]["url"] = url
            except (requests.RequestException, ValueError):
                self._error("Turbo 首帧上传失败，视频任务尚未提交。")
        task, submitted = self._submit_kling(apikey, path, body)
        self._query_path = path
        print(f"[LLAI] LL-kling-video {model} 已提交任务 {task}")
        url, queried = self._poll(apikey, task, max(1, int(poll_interval)), max(1, int(max_wait_time)))
        try:
            filename = self._download(url, apikey, task)
        except requests.RequestException:
            self._error(f"任务 {task} 已生成，但视频下载失败，请到平台下载，勿重复提交。")
        result = json.dumps({"model": model, "task_id": task, "image_count": len(images), "submit": submitted,
                             "query": queried, "video_url": url}, ensure_ascii=False).replace(apikey, "[已隐藏密钥]")
        return VideoFromFile(filename), task, result, url
