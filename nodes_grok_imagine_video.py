import json
import os
import re
import tempfile
import time
from io import BytesIO

import requests
import comfy.utils  # type: ignore[reportMissingImports]
import folder_paths  # type: ignore[reportMissingImports]
from comfy.comfy_types import IO  # type: ignore[reportMissingImports]
from comfy_api.latest._input_impl.video_types import VideoFromFile  # type: ignore[reportMissingImports]
from comfy_execution.graph_utils import ExecutionBlocker  # type: ignore[reportMissingImports]

from .utils import tensor2pil
from .config import API_PATHS, DEFAULT_MODELS, get_config, GROK_VIDEO_API_BASES
from .config import CN_GROK_IMAGINE_RATIOS, CN_GROK_IMAGINE_DURATIONS, is_cn_grok_base


GROK_IMAGINE_VIDEO_DURATION = ["6", "10", "15", "30"]
GROK_IMAGINE_VIDEO_ASPECT_RATIOS = ["16:9", "9:16", "1:1", "3:2", "2:3"]
GROK_IMAGINE_VIDEO_RESOLUTIONS = ["480p", "720p"]
GROK_IMAGINE_VIDEO_AFTER_CONTROL = ["randomize", "preserve", "loop"]


def _download_video_to_tempfile(url, timeout=120, headers=None):
    resp = requests.get(url, headers=headers, stream=True, timeout=timeout)
    resp.raise_for_status()
    content_type = resp.headers.get("Content-Type", "")
    ext = ".mp4"
    if "webm" in content_type:
        ext = ".webm"
    elif "quicktime" in content_type:
        ext = ".mov"
    temp_dir = folder_paths.get_temp_directory()
    os.makedirs(temp_dir, exist_ok=True)
    fd, temp_path = tempfile.mkstemp(suffix=ext, dir=temp_dir)
    try:
        with os.fdopen(fd, "wb") as f:
            for chunk in resp.iter_content(chunk_size=8192):
                f.write(chunk)
    except Exception:
        os.unlink(temp_path)
        raise
    return temp_path


class RelayGrokImagineVideo:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "prompt": ("STRING", {"multiline": True}),
                "model": (["grok-imagine-video", "grok-imagine-video-1.5-preview"], {"default": "grok-imagine-video"}),
                "api_key": ("STRING", {"default": ""}),
                "resolution": (GROK_IMAGINE_VIDEO_RESOLUTIONS, {"default": "720p"}),
                "aspect_ratio": (GROK_IMAGINE_VIDEO_ASPECT_RATIOS, {"default": "16:9"}),
            },
            "optional": {
                "image1": ("IMAGE", {"forceInput": True}),
                "image2": ("IMAGE", {"forceInput": True}),
                "image3": ("IMAGE", {"forceInput": True}),
                "duration": (list(dict.fromkeys(GROK_IMAGINE_VIDEO_DURATION + CN_GROK_IMAGINE_DURATIONS)), {"default": "10"}),
                "after_control": (GROK_IMAGINE_VIDEO_AFTER_CONTROL, {"default": "randomize"}),
                "api_base": (GROK_VIDEO_API_BASES, {"default": GROK_VIDEO_API_BASES[0]}),
            },
        }

    RETURN_TYPES = (IO.VIDEO, "STRING", "STRING", "STRING")
    RETURN_NAMES = ("video", "task_id", "response", "video_url")
    FUNCTION = "generate_grok_imagine_video"
    CATEGORY = "ComfyUI_LLAI_API"

    def __init__(self):
        self.timeout = 300

    def _err(self, msg):
        full_msg = "[llaiapi] " + msg
        print(full_msg)
        raise RuntimeError(full_msg)

    def _response_json(self, resp, context):
        try:
            return resp.json()
        except ValueError:
            body = (resp.text or "").strip() or "<empty response body>"
            self._err(context + " returned non-JSON response: HTTP " + str(resp.status_code) + " - " + body[:500])

    def _headers_auth(self, api_key):
        return {"Authorization": "Bearer " + api_key}

    def _get_api_key(self, api_key):
        if api_key and str(api_key).strip():
            return str(api_key).strip()
        return get_config().get("api_key", "")

    def _image_to_base64_uri(self, image_tensor):
        try:
            import base64
            pil_image = tensor2pil(image_tensor)[0]
            buffered = BytesIO()
            pil_image.save(buffered, format="PNG")
            b64 = base64.b64encode(buffered.getvalue()).decode("utf-8")
            return "data:image/png;base64," + b64
        except Exception as e:
            self._err("Error converting image to base64: " + str(e))

    def _image_to_media_ref(self, image_tensor):
        data_uri = self._image_to_base64_uri(image_tensor)
        if not data_uri:
            return None
        return {"url": data_uri, "type": "image", "mime_type": "image/png"}

    def _is_url_like(self, value):
        return isinstance(value, str) and re.match(r"^https?://", value.strip(), re.IGNORECASE)

    def _first_string(self, raw, keys):
        if isinstance(raw, dict):
            for key in keys:
                value = raw.get(key)
                if isinstance(value, str) and value.strip():
                    return value
                if isinstance(value, dict):
                    nested = self._first_string(value, keys)
                    if nested:
                        return nested
        if isinstance(raw, list):
            for item in raw:
                nested = self._first_string(item, keys)
                if nested:
                    return nested
        return ""

    def _unwrap_payload(self, raw):
        if not isinstance(raw, dict):
            return {}
        data_field = raw.get("data")
        if isinstance(data_field, dict):
            merged = dict(data_field)
            for key in ("fail_reason", "last_error", "error", "message", "video_url", "url", "download_url", "output_url", "file_url", "status", "state"):
                if key not in merged and key in raw:
                    merged[key] = raw[key]
            return merged
        return raw

    def _extract_video_url(self, data):
        if not isinstance(data, dict):
            return ""
        for key in ("video_url", "url", "download_url", "output_url", "file_url", "output"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return value
            if isinstance(value, dict):
                nested = self._extract_video_url(value)
                if nested:
                    return nested
        for nest_key in ("video", "data", "result"):
            nested = data.get(nest_key)
            if isinstance(nested, dict):
                found = self._extract_video_url(nested)
                if found:
                    return found
            if isinstance(nested, list):
                for item in nested:
                    if isinstance(item, dict):
                        found = self._extract_video_url(item)
                        if found:
                            return found
                    elif isinstance(item, str) and item.strip():
                        return item
        return ""

    def _extract_status(self, raw):
        payload = self._unwrap_payload(raw)
        status = payload.get("status") or payload.get("state") or raw.get("status") or raw.get("state") or ""
        return str(status).lower().strip(), payload

    def _normalize_prompt(self, prompt):
        value = str(prompt or "").strip()
        if not value:
            self._err("prompt 不能为空，请先填写后再运行")
        return value

    def _submit(self, base_url, api_key, model, prompt, resolution, aspect_ratio, duration, after_control, images):
        cn_base = is_cn_grok_base(base_url)
        if cn_base:
            if str(duration) not in CN_GROK_IMAGINE_DURATIONS:
                self._err("cn.llai.xin Imagine 时长必须为 1–15 秒")
            if aspect_ratio not in CN_GROK_IMAGINE_RATIOS:
                self._err("cn.llai.xin Imagine 比例仅支持 16:9、9:16、1:1")
            allowed_resolutions = GROK_IMAGINE_VIDEO_RESOLUTIONS + (["1080p"] if model == "grok-1.5-video" else [])
            if resolution not in allowed_resolutions:
                self._err("cn.llai.xin Imagine 分辨率仅支持 480p、720p")
        url = base_url.rstrip("/") + "/v1/videos/generations"
        payload = {
            "model": model or "grok-imagine-video",
            "prompt": prompt,
            "resolution": str(resolution or "").strip(),
            "duration": int(duration),
            "aspect_ratio": str(aspect_ratio or "").strip(),
        }
        if not cn_base and after_control and after_control != "randomize":
            payload["after_control"] = after_control
        if not payload["aspect_ratio"]:
            payload["aspect_ratio"] = "16:9"

        ref_images = []
        for item in images:
            if not item:
                continue
            if isinstance(item, dict):
                ref_images.append(item)
            elif self._is_url_like(item) or str(item).startswith("data:image/"):
                ref_images.append({"url": item, "type": "image", "mime_type": "image/png"})

        if ref_images:
            if cn_base:
                refs = [{"url": item["url"]} for item in ref_images]
                if len(refs) == 1:
                    payload["image"] = refs[0]
                else:
                    payload["reference_images"] = refs
            else:
                payload["reference_images"] = ref_images

        print("[llaiapi] POST " + url)
        print("[llaiapi] payload=" + json.dumps(payload, ensure_ascii=False)[:800])
        resp = requests.post(url, headers=self._headers_auth(api_key), json=payload, timeout=self.timeout)
        print("[llaiapi] -> " + str(resp.status_code))
        if resp.status_code != 200:
            self._err("grok-imagine-video create error: " + str(resp.status_code) + " - " + resp.text[:500])
        raw = self._response_json(resp, "grok-imagine-video create " + url)
        task_id = raw.get("task_id") or raw.get("id") or raw.get("request_id") or self._first_string(raw, ["task_id", "id", "request_id"])
        if not task_id:
            self._err("grok-imagine-video create response missing task id")
        return str(task_id), raw, payload

    def _query(self, base_url, api_key, task_id):
        url = base_url.rstrip("/") + f"/v1/videos/{task_id}"
        resp = requests.get(url, headers=self._headers_auth(api_key), timeout=self.timeout)
        if resp.status_code != 200:
            self._err("grok-imagine-video query error: " + str(resp.status_code) + " - " + resp.text[:500])
        raw = self._response_json(resp, "grok-imagine-video query " + url)
        status, payload = self._extract_status(raw)
        video_url = self._extract_video_url(payload) or self._extract_video_url(raw)
        return status, video_url, raw

    def _poll(self, base_url, api_key, task_id, poll_interval, max_wait_time):
        start = time.time()
        last_raw = None
        last_status = ""
        while True:
            status, video_url, raw = self._query(base_url, api_key, task_id)
            last_raw = raw
            last_status = status
            if video_url and status in ("success", "succeed", "completed", "complete", "done", "finished", "succeeded"):
                return video_url, raw
            if status in ("fail", "failed", "error", "cancel", "cancelled", "canceled"):
                self._err("grok-imagine-video task failed: " + json.dumps(raw, ensure_ascii=False)[:500])
            if video_url and not status:
                return video_url, raw
            if time.time() - start >= max_wait_time:
                hint = " last_status=" + last_status if last_status else ""
                self._err("grok-imagine-video timeout after " + str(max_wait_time) + "s" + hint)
            time.sleep(max(1, int(poll_interval)))
        return "", last_raw

    def generate_grok_imagine_video(self, prompt, model, api_key, resolution, aspect_ratio, duration, image1=None, image2=None, image3=None, image4=None, image5=None, image6=None, image7=None, after_control="randomize", api_base=GROK_VIDEO_API_BASES[0]):
        base_url = (api_base or GROK_VIDEO_API_BASES[0]).strip().rstrip("/")
        prompt = self._normalize_prompt(prompt)
        images = []
        for image in (image1, image2, image3, image4, image5, image6, image7):
            if image is not None:
                images.append(self._image_to_media_ref(image))
        api_key = str(api_key or "").strip()
        if not api_key:
            self._err("API key not found. Please fill api_key first.")

        task_id, submit_raw, payload = self._submit(base_url, api_key, model, prompt, resolution, aspect_ratio, duration, after_control, images)
        if isinstance(submit_raw, dict):
            submit_raw = self._unwrap_payload(submit_raw)
        video_url, query_raw = self._poll(base_url, api_key, task_id, 5, 600)

        temp_path = _download_video_to_tempfile(video_url, headers=self._headers_auth(api_key))
        result = {
            "task_id": task_id,
            "submit": submit_raw,
            "query": query_raw,
            "payload": payload,
            "video_url": video_url,
        }
        return (VideoFromFile(temp_path), task_id, json.dumps(result, ensure_ascii=False, indent=2), video_url)


NODE_CLASS_MAPPINGS = {
    "RelayGrokImagineVideo": RelayGrokImagineVideo,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "RelayGrokImagineVideo": "LL grok-imagine-video",
}
