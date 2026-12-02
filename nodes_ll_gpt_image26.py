"""LL GPT Image 2.6：cn.llai.xin 原图、GIF 与 SVG 同步接口。"""

import base64
import json
import math
import re
import uuid
from io import BytesIO
from pathlib import Path
from urllib.parse import unquote_to_bytes, urlparse
from xml.etree import ElementTree

import folder_paths
import requests
from PIL import Image, ImageSequence

from .config import (
    API_PATHS, CN_GPT_IMAGE26_API_BASE, CN_GPT_IMAGE26_MODELS,
    CN_GPT_IMAGE26_QUALITIES, CN_GPT_IMAGE26_RATIOS, CN_GPT_IMAGE26_SIZES,
    get_node_api_key, save_node_settings,
)
from .nodes_image_generator import _plain_api_key
from .utils import pil2tensor, tensor2pil


class LLGPTImage26Generator:
    FIXED_API_BASE = CN_GPT_IMAGE26_API_BASE
    MODEL_LIST = CN_GPT_IMAGE26_MODELS
    MODEL_DEFAULT = MODEL_LIST[0]
    MODES = ["原图", "GIF", "SVG"]
    MAX_IMAGES = 16
    RETURN_TYPES = ("IMAGE", "STRING", "STRING", "STRING", "STRING", "SVG", "LLAI_MEDIA")
    RETURN_NAMES = ("image", "response", "image_url", "file_path", "svg_text", "svg", "media")
    FUNCTION = "generate"
    CATEGORY = "LLAI/GPTImage"
    OUTPUT_NODE = True
    DESCRIPTION = "固定使用 cn.llai.xin。原图/GIF 支持最多16张参考图；SVG仅文生图。原文件自动保存在 output/LLAI/GPTImage26。"

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "model": (cls.MODEL_LIST, {"default": cls.MODEL_DEFAULT}),
                "apikey": ("STRING", {"default": ""}),
                "prompt": ("STRING", {"multiline": True}),
                "generation_mode": (cls.MODES, {"default": "原图", "tooltip": "SVG仅支持文生图；GIF需要平台对应权限。"}),
                "ratio": (CN_GPT_IMAGE26_RATIOS, {"default": "1:1"}),
                "size": (CN_GPT_IMAGE26_SIZES, {"default": "2K", "tooltip": "auto由模型选择尺寸；宽高为16倍数，比例1:3～3:1，单边≤3840，总像素655360～8294400。超过2560×1440属实验能力。GIF为每帧尺寸，总预算由平台校验。"}),
                "quality": (CN_GPT_IMAGE26_QUALITIES, {"default": "medium"}),
                "complexity": (["平台默认", "low", "medium", "high"], {"default": "平台默认"}),
                "transparent": ("BOOLEAN", {"default": False, "tooltip": "仅原图模式：请求透明背景PNG。"}),
                "frame_count": ("INT", {"default": 9, "min": 2, "max": 16}),
                "frame_duration_ms": ("INT", {"default": 200, "min": 20, "max": 655350, "step": 10}),
                "svg_model": ("STRING", {"default": "gpt-6-luna", "tooltip": "SVG作者模型，按平台文档默认gpt-6-luna；作者模型tokens另行计费。"}),
                "svg_reasoning": (["平台默认", "none", "minimal", "low", "medium", "high", "xhigh", "max"], {"default": "low"}),
                "seed": ("INT", {"default": 0, "min": 0, "max": 0xffffffffffffffff, "control_after_generate": True, "tooltip": "仅用于ComfyUI重新执行；平台未声明seed参数，不保证可复现。"}),
                "timeout": ("INT", {"default": 1800, "min": 30, "max": 9999}),
            },
            "optional": {f"image{i}": ("IMAGE",) for i in range(1, cls.MAX_IMAGES + 1)},
            "hidden": {"unique_id": "UNIQUE_ID"},
        }

    @classmethod
    def INPUT_LABELS(cls):
        return {"model": "模型", "apikey": "API密钥", "prompt": "提示词",
                "generation_mode": "生图模式", "ratio": "比例", "size": "尺寸",
                "quality": "画质", "complexity": "复杂度", "transparent": "透明底开关",
                "frame_count": "GIF帧数", "frame_duration_ms": "每帧时长(ms)",
                "svg_model": "SVG作者模型", "svg_reasoning": "SVG推理强度",
                "seed": "执行种子", "timeout": "超时(秒)",
                **{f"image{i}": f"参考图{i}" for i in range(1, cls.MAX_IMAGES + 1)}}

    @staticmethod
    def _choice(name, value, choices):
        if value not in choices:
            raise ValueError(f"{name}不支持：{value}")
        return value

    @staticmethod
    def _integer(name, value, low, high):
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise ValueError(f"{name}必须为{low}～{high}的整数")
        return value

    @classmethod
    def resolve_size(cls, ratio, size, images):
        cls._choice("比例", ratio, CN_GPT_IMAGE26_RATIOS)
        cls._choice("尺寸", size, CN_GPT_IMAGE26_SIZES)
        if size == "auto":
            return "auto"
        if ratio == "auto":
            aspect = images[0].width / images[0].height if images else 1.0
        else:
            w, h = map(int, ratio.split(":"))
            aspect = w / h
        if not 1 / 3 <= aspect <= 3:
            raise ValueError("参考图比例超出1:3～3:1，请手动选择比例或将尺寸设为auto。")
        standard = {1.0: "1024x1024", 1.5: "1536x1024", 2 / 3: "1024x1536"}
        if size == "1K" and aspect in standard:
            return standard[aspect]
        target = {"1K": 1048576, "2K": 4194304, "4K": 8294400}[size]
        candidates = []
        for w in range(16, 3841, 16):
            base = int(w / aspect / 16) * 16
            for h in (base, base + 16):
                if not 16 <= h <= 3840 or not 1 / 3 <= w / h <= 3:
                    continue
                if 655360 <= w * h <= target:
                    score = abs(math.log(w / h / aspect)) + (target - w * h) / target
                    candidates.append((score, w, h))
        if not candidates:
            raise ValueError("无法生成符合平台限制的尺寸，请修改比例。")
        _, w, h = min(candidates)
        return f"{w}x{h}"

    def _prepare(self, model, prompt, generation_mode, ratio, size, quality, complexity,
                 transparent, frame_count, frame_duration_ms, svg_model, svg_reasoning, images):
        # Accept uppercase -C from API callers; the provider lists lowercase -c.
        model = str(model).strip().lower()
        self._choice("模型", model, self.MODEL_LIST)
        self._choice("生图模式", generation_mode, self.MODES)
        self._choice("画质", quality, CN_GPT_IMAGE26_QUALITIES)
        self._choice("复杂度", complexity, ["平台默认", "low", "medium", "high"])
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 32000:
            raise ValueError("提示词不能为空，且不能超过32000个字符。")
        if len(images) > self.MAX_IMAGES:
            raise ValueError("参考图总数不能超过16张（包含各接点中的批次）。")
        if generation_mode == "SVG" and images:
            raise ValueError("SVG仅支持文生图，请断开所有image参考图，或切换原图/GIF模式。")
        payload = {"model": model, "prompt": prompt, "n": 1,
                   "size": self.resolve_size(ratio, size, images), "quality": quality,
                   "output_format": {"原图": "png", "GIF": "gif", "SVG": "svg"}[generation_mode]}
        if complexity != "平台默认":
            payload["complexity"] = complexity
        if generation_mode == "原图" and transparent:
            payload["background"] = "transparent"
        if generation_mode == "GIF":
            payload["frame_count"] = self._integer("GIF帧数", frame_count, 2, 16)
            duration = self._integer("每帧时长", frame_duration_ms, 20, 655350)
            payload["frame_duration_ms"] = min(655350, ((duration + 5) // 10) * 10)
        if generation_mode == "SVG":
            if not str(svg_model).strip():
                raise ValueError("SVG模式必须填写SVG作者模型，例如gpt-6-luna。")
            self._choice("SVG推理强度", svg_reasoning, self.INPUT_TYPES()["required"]["svg_reasoning"][0])
            payload["svg"] = {"model": str(svg_model).strip()}
            if svg_reasoning != "平台默认":
                payload["svg"]["reasoning"] = {"effort": svg_reasoning}
        return payload

    @staticmethod
    def _proxy_connection_refused(error):
        if not isinstance(error, requests.exceptions.ProxyError):
            return False
        # Walk requests/urllib3 wrappers. Only a refused TCP connection is
        # known to have failed before the generation request could be sent.
        pending, seen = [error], set()
        while pending:
            current = pending.pop()
            if id(current) in seen:
                continue
            seen.add(id(current))
            if isinstance(current, ConnectionRefusedError):
                return True
            if isinstance(current, OSError) and (
                getattr(current, "winerror", None) == 10061
                or getattr(current, "errno", None) in (10061, 111, 61)
            ):
                return True
            # Older urllib3 stores the OS error only in NewConnectionError text.
            if type(current).__name__ == "NewConnectionError" and re.search(
                r"\[(?:WinError 10061|Errno (?:10061|111|61))\]", str(current)
            ):
                return True
            for name in ("reason", "original_error", "__cause__", "__context__"):
                nested = getattr(current, name, None)
                if isinstance(nested, BaseException):
                    pending.append(nested)
            pending.extend(arg for arg in getattr(current, "args", ()) if isinstance(arg, BaseException))
        return False

    @classmethod
    def _request(cls, method, url, **options):
        try:
            return getattr(requests, method.lower())(url, **options)
        except requests.exceptions.ProxyError as exc:
            if not cls._proxy_connection_refused(exc):
                raise
            print("[LLAI] GPT Image 2.6：代理连接被拒绝，请求尚未发往平台；本次改用直连。")
        # Scope the bypass to this request; keep SSL verification enabled and
        # leave other nodes and the user's proxy configuration unchanged.
        with requests.Session() as session:
            session.trust_env = False
            return session.request(method.upper(), url, **options)

    @staticmethod
    def _network_error(error, stage):
        if isinstance(error, requests.exceptions.ProxyError):
            reason = "代理连接失败，请检查ComfyUI启动器或系统代理配置"
        elif isinstance(error, requests.exceptions.SSLError):
            reason = "HTTPS证书或TLS连接失败，请检查证书和网络"
        elif isinstance(error, requests.exceptions.ConnectTimeout):
            reason = "建立连接超时，请检查网络"
        elif isinstance(error, requests.exceptions.ReadTimeout):
            reason = "等待平台响应超时"
        elif isinstance(error, requests.exceptions.ConnectionError):
            reason = "网络连接失败或中断，请检查网络"
        else:
            reason = "网络请求失败"
        suffix = "请先检查平台记录，避免重复生成扣费。" if stage == "生成请求" else "生成可能已成功，请先检查平台记录中的原文件。"
        return RuntimeError(f"LL GPT Image 2.6 {stage}：{reason}（{type(error).__name__}）；{suffix}")

    def _submit(self, payload, images, api_key, timeout):
        paths = API_PATHS["image_v1/images"]
        url = self.FIXED_API_BASE + paths["edit" if images else "generate"]
        options = {"headers": {"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
                   "timeout": (30, timeout), "allow_redirects": False}
        if images:
            files = []
            for i, image in enumerate(images):
                buf = BytesIO()
                image.save(buf, format="PNG")
                # Platform 2.6 docs explicitly require repeated image fields.
                files.append(("image", (f"image_{i + 1}.png", buf.getvalue(), "image/png")))
            options.update(data={k: str(v) for k, v in payload.items()}, files=files)
        else:
            options["json"] = payload
        print(f"[LLAI] GPT Image 2.6 {payload['output_format']} {payload['size']} {len(images)}张参考图")
        try:
            response = self._request("post", url, **options)
            try:
                if not 200 <= response.status_code < 300:
                    detail = response.text[:1000].replace(api_key, "***")
                    raise RuntimeError(f"LL GPT Image 2.6 HTTP {response.status_code}: {detail}")
                try:
                    result = response.json()
                except ValueError as exc:
                    raise RuntimeError("平台返回非JSON内容，请检查接口或稍后查询平台记录。") from exc
            finally:
                response.close()
        except requests.RequestException as exc:
            raise self._network_error(exc, "生成请求") from exc
        if isinstance(result, dict) and (result.get("error") or result.get("success") is False):
            detail = str(result.get("error") or result.get("message") or "请求失败").replace(api_key, "***")
            raise RuntimeError(f"LL GPT Image 2.6：{detail[:1000]}")
        return result

    @classmethod
    def _media(cls, value, prefer_svg=False):
        """Accept nested image records, base64/data URIs, URLs, and raw SVG."""
        if isinstance(value, list):
            for item in value:
                found = cls._media(item, prefer_svg)
                if found:
                    return found
        elif isinstance(value, dict):
            if prefer_svg:
                for key, kind in (("svg", "svg"), ("svg_text", "svg"), ("svg_url", "url"), ("svg_b64_json", "base64")):
                    if isinstance(value.get(key), str) and value[key].strip():
                        return kind, value[key]
            for key in ("b64_json", "base64", "svg", "svg_text"):
                if isinstance(value.get(key), str) and value[key].strip():
                    return ("svg" if key.startswith("svg") else "base64", value[key])
            for key in ("data", "images", "results", "output", "url", "image_url", "download_url", "output_url", "file_url"):
                found = cls._media(value.get(key), prefer_svg)
                if found:
                    return found
        elif isinstance(value, str):
            value = value.strip()
            if value.startswith("data:image/"):
                return "data", value
            if value.startswith(("https://", "http://")):
                return "url", value
            if value.startswith(("<svg", "<?xml")):
                return "svg", value
        return None

    @classmethod
    def _read_media(cls, kind, value, timeout):
        if kind == "url":
            if urlparse(value).scheme not in {"http", "https"}:
                raise ValueError("平台返回的媒体URL无效。")
            # Never forward the platform API key to a media host.
            try:
                response = cls._request("get", value, timeout=(30, timeout))
                try:
                    response.raise_for_status()
                    return response.content
                finally:
                    response.close()
            except requests.RequestException as exc:
                raise cls._network_error(exc, "下载结果") from exc
        if value.startswith("data:"):
            header, data = value.split(",", 1)
            return base64.b64decode(data) if ";base64" in header else unquote_to_bytes(data)
        if kind == "svg":
            return value.encode("utf-8")
        return base64.b64decode(value)

    @staticmethod
    def _svg_type():
        try:
            from comfy_api.latest import io
            return io.SVG.Type
        except (ImportError, AttributeError) as exc:
            raise RuntimeError("SVG输出需要支持SVG类型的ComfyUI版本，请更新ComfyUI后重启。") from exc

    @staticmethod
    def _svg_renderer():
        try:
            import resvg_py
        except ImportError as exc:
            raise RuntimeError("SVG预览需要resvg-py，请使用ComfyUI的Python安装本插件requirements.txt后重启。") from exc
        return resvg_py

    def _save_result(self, raw, mode):
        svg_text = ""
        durations = []
        if mode == "SVG":
            svg_text = raw.decode("utf-8-sig")
            try:
                root = ElementTree.fromstring(svg_text)
            except ElementTree.ParseError as exc:
                raise RuntimeError("平台未返回有效SVG矢量文件。") from exc
            if root.tag.split("}")[-1] != "svg":
                raise RuntimeError("平台未返回SVG矢量文件，请检查平台权限与响应。")
            # Preview a sanitized copy: generated SVG must not read local files.
            for element in root.iter():
                for name, value in list(element.attrib.items()):
                    if name.split("}")[-1] == "href" and not value.startswith(("#", "data:image/")):
                        del element.attrib[name]
            preview = self._svg_renderer().svg_to_bytes(svg_string=ElementTree.tostring(root, encoding="unicode"))
            with Image.open(BytesIO(preview)) as image:
                frames = [image.convert("RGBA")]
            extension = "svg"
        else:
            with Image.open(BytesIO(raw)) as image:
                extension = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp", "GIF": "gif"}.get(image.format)
                if not extension or (mode == "GIF" and (image.format != "GIF" or getattr(image, "n_frames", 1) < 2)):
                    raise RuntimeError("平台未返回所选格式的有效图片/多帧GIF，请检查平台权限与响应。")
                frames = []
                for frame in ImageSequence.Iterator(image):
                    frames.append(frame.convert("RGBA").copy())
                    durations.append(frame.info.get("duration", 0))
        output_dir = Path(folder_paths.get_output_directory()) / "LLAI" / "GPTImage26"
        output_dir.mkdir(parents=True, exist_ok=True)
        path = output_dir / f"LL_GPT_Image26_{uuid.uuid4().hex}.{extension}"
        path.write_bytes(raw)
        preview_path = path
        if mode == "SVG":
            preview_path = path.with_suffix(".preview.png")
            preview_path.write_bytes(preview)
        # IMAGE is a frame batch; file_path preserves GIF timing or SVG vectors.
        has_alpha = mode != "GIF" and any(frame.getchannel("A").getextrema()[0] < 255 for frame in frames)
        tensor = pil2tensor(frames, preserve_alpha=has_alpha)
        ui = {"images": [{"filename": preview_path.name, "subfolder": "LLAI/GPTImage26", "type": "output"}]}
        if mode == "GIF":
            ui["animated"] = (True,)
        return tensor, str(path), svg_text, durations, ui

    def generate(self, model, apikey, prompt, generation_mode="原图", ratio="1:1", size="2K",
                 quality="medium", complexity="平台默认", transparent=False, frame_count=9,
                 frame_duration_ms=200, svg_model="gpt-6-luna", svg_reasoning="low",
                 seed=0, timeout=1800, unique_id=None, **kwargs):
        timeout = self._integer("超时", timeout, 30, 9999)
        images = []
        for i in range(1, self.MAX_IMAGES + 1):
            tensor = kwargs.get(f"image{i}")
            if tensor is not None:
                images.extend(tensor2pil(tensor))
                if len(images) > self.MAX_IMAGES:
                    raise ValueError("参考图总数不能超过16张（包含各接点中的批次）。")
        payload = self._prepare(model, prompt, generation_mode, ratio, size, quality, complexity,
                                transparent, frame_count, frame_duration_ms, svg_model, svg_reasoning, images)
        svg_type = None
        if generation_mode == "SVG":
            self._svg_renderer()  # Check before making a billable request.
            svg_type = self._svg_type()
        key = _plain_api_key(apikey) or (get_node_api_key(unique_id) if unique_id is not None else "")
        if not key:
            raise ValueError("请填写cn.llai.xin平台的API密钥。")
        if unique_id is not None:
            save_node_settings(unique_id, api_key=key, base_url=self.FIXED_API_BASE)
        result = self._submit(payload, images, key, timeout)
        media = self._media(result, prefer_svg=generation_mode == "SVG")
        if not media:
            raise RuntimeError("平台响应未包含图片、GIF或SVG数据，请检查平台任务记录。")
        kind, value = media
        raw = self._read_media(kind, value, timeout)
        tensor, path, svg_text, durations, ui = self._save_result(raw, generation_mode)
        # Append the native SVG port without changing existing workflow slot indices.
        svg = svg_type([BytesIO(raw)]) if svg_type is not None else None
        info = {"api_response": result, "llai_output": {"file_path": path, "mode": generation_mode,
                "size": payload["size"], "frame_durations_ms": durations}}
        return {"ui": ui, "result": (tensor, json.dumps(info, ensure_ascii=False).replace(key, "***"),
                                             value if kind == "url" else "", path, svg_text, svg,
                                             {"file_path": path, "preview": ui["images"][0]})}
