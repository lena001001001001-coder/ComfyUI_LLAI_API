import json
import re
import time
import base64
import requests
import comfy.utils  # type: ignore[reportMissingImports]
import torch
from io import BytesIO
from PIL import Image

from .utils import tensor2pil, pil2tensor
from .config import (
    FORMAT_MODELS,
    API_PATHS,
    get_api_base_list,
    get_config,
    get_current_base_url,
    get_node_api_key,
    save_node_settings,
)


def _post_with_timing(label, session_post_kwargs):
    """封装带细分耗时的 POST。
    返回 (resp, t_ttfb, t_body, first_chunk_dt, chunks_trace)
    - t_ttfb: 从发请求到收到响应头的时间（服务端"憋"的时间）
    - t_body: 从响应头到读完整个 body 的时间（带宽/CDN 传输的时间）
    - first_chunk_dt: 从收到响应头到第一个 body chunk 的时间（若 >0 明显 > 0，
      说明中转即使回了 200 头也还在流式憋 body）
    - chunks_trace: 关键 chunk 的采样时间戳（秒, 距离开始发请求的相对时间）
    """
    url = session_post_kwargs.pop("url")
    t0 = time.time()
    resp = requests.post(url, stream=True, **session_post_kwargs)
    t_ttfb = time.time() - t0

    # 流式读 body，记录第一个 chunk 到来的时间，以及每 1MB 的时间戳，
    # 方便肉眼看出中间有没有"憋一段、再出一段"的阶梯式拖延
    buf = bytearray()
    first_chunk_at = None
    chunks_trace = []
    next_mark = 1024 * 1024  # 每 1MB 打一次点
    for chunk in resp.iter_content(chunk_size=64 * 1024):
        if not chunk:
            continue
        if first_chunk_at is None:
            first_chunk_at = time.time() - t0
        buf.extend(chunk)
        if len(buf) >= next_mark:
            chunks_trace.append((len(buf), time.time() - t0))
            next_mark += 1024 * 1024

    t_total = time.time() - t0
    t_body = t_total - t_ttfb
    first_chunk_dt = (first_chunk_at - t_ttfb) if first_chunk_at is not None else 0.0

    # 把流式读出来的内容塞回 resp，让下游 resp.content / resp.text / resp.json() 照常工作
    resp._content = bytes(buf)

    trace_txt = " | ".join(f"{sz/1024/1024:.1f}MB@{t:.1f}s" for sz, t in chunks_trace[:6])
    print(
        f"[RelayAPI][{label}] ttfb={t_ttfb:.1f}s body={t_body:.1f}s "
        f"firstChunkAfterHdr={first_chunk_dt:.1f}s size={len(buf)/1024:.1f}KB"
        + (f" | trace: {trace_txt}" if trace_txt else "")
    )

    return resp


# Platform-specific ratio lists.
IMAGE_RATIOS_BASE = ["auto", "1:1", "2:3", "3:2", "4:3", "3:4", "9:16", "16:9", "9:21", "21:9"]
IMAGE_RATIOS_EXTREME = ["1:4", "4:1", "1:8", "8:1"]
GPT_IMAGE2_EXTRA_RATIOS = ["1:3", "3:1"]
BANANA2_RATIOS = IMAGE_RATIOS_BASE + IMAGE_RATIOS_EXTREME
BANANA_PRO_RATIOS = ["1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9"]
GPT_IMAGE2_RATIOS = IMAGE_RATIOS_BASE + GPT_IMAGE2_EXTRA_RATIOS
IMAGE_RATIOS = IMAGE_RATIOS_BASE + IMAGE_RATIOS_EXTREME + GPT_IMAGE2_EXTRA_RATIOS
IMAGE_RATIOS_BY_PLATFORM = {
    "banana-pro": BANANA_PRO_RATIOS,
    "banana-2": BANANA2_RATIOS,
    "banana-3": [
        "1:1", "16:9", "9:16", "4:3", "3:4", "2:3", "3:2",
        "4:5", "5:4", "21:9", "1:4", "4:1", "1:8", "8:1",
    ],
    "gpt-image2": GPT_IMAGE2_RATIOS,
    "gpt-image2.5": GPT_IMAGE2_RATIOS,
}

# gpt-image2 尺寸规则：最大边 <= 3840，宽高都是 16 的倍数，总像素 <= 8294400。
GPT_IMAGE2_RATIO_VALUES = {
    "1:1":  1 / 1,
    "3:2":  3 / 2,
    "2:3":  2 / 3,
    "4:3":  4 / 3,
    "3:4":  3 / 4,
    "16:9": 16 / 9,
    "9:16": 9 / 16,
    "21:9": 21 / 9,
    "9:21": 9 / 21,
    "1:3":  1 / 3,
    "3:1":  3 / 1,
}
GPT_IMAGE2_1K_RATIO_SIZES = {
    "1:1":  "1248x1248",
    "3:2":  "1536x1024",
    "2:3":  "1024x1536",
    "4:3":  "1440x1072",
    "3:4":  "1072x1440",
    "16:9": "1744x896",
    "9:16": "896x1744",
    "21:9": "1904x816",
    "9:21": "816x1904",
    "1:3":  "720x2160",
    "3:1":  "2160x720",
}
GPT_IMAGE2_SIZE_TARGET_PIXELS = {
    "2K": 4194304,   # 2048 * 2048
    "4K": 8294400,   # 2880 * 2880 == 3840 * 2160
}
IMAGE_SIZES = ["1K", "2K", "4K"]
GPT_IMAGE2_QUALITIES = ["low", "medium", "high", "auto"]
GPT_IMAGE25_QUALITIES = ["low", "medium", "high", "xhigh", "max", "auto"]
GPT_IMAGE25_C_QUALITIES = ["low", "medium", "high", "auto"]
# Deprecated internal slot. Kept to avoid shifting saved workflow widget values.
GPT_IMAGE2_FORMATS = ["jpeg", "png", "webp"]
GPT_IMAGE2_MODERATIONS = ["auto", "low"]
GPT_IMAGE2_MAX_EDGE = 3840
GPT_IMAGE2_MAX_PIXELS = 8294400
GPT_IMAGE2_DEFAULT_TIMEOUT = 1800
GPT_IMAGE2_TIMEOUTS = {
    "1K": GPT_IMAGE2_DEFAULT_TIMEOUT,
    "2K": GPT_IMAGE2_DEFAULT_TIMEOUT,
    "4K": GPT_IMAGE2_DEFAULT_TIMEOUT,
}
BANANA_IMAGE_TIMEOUTS = {
    "1K": 300,
    "2K": 500,
    "4K": 800,
}
BANANA_IMAGE_MAX_ATTEMPTS = 4
BANANA_IMAGE_RETRY_DELAY = 2
GPT_IMAGE2_MAX_ATTEMPTS = 3
GPT_IMAGE2_RETRY_DELAY = 3


def _unique_values(values):
    return list(dict.fromkeys(values))

# 香蕉系模型能力表。模型清单取自 https://cn.llai.xin/api/pricing（287 个模型里
# 的全部 Gemini 图像模型），尺寸与画幅按各模型官方规格核对（2026-12-08）：
#   - Nano Banana Pro（gemini-3-pro-image / -preview）：1K/2K/4K，10 种常规画幅，
#     不支持 1:4、4:1、1:8、8:1 这类极端画幅。
#   - Nano Banana 2 / 2.1（gemini-3.1-flash-image / gemini-nano-banana-2.1）：
#     1K/2K/4K，常规画幅 + 1:4、4:1、1:8、8:1。
#   - Nano Banana 2 Lite（gemini-3.1-flash-lite-image）：只出 1K，画幅同上。
#   - Nano Banana 旧版（gemini-2.5-flash-image）：只出 1K，常规画幅。
# "auto" 表示不传 aspectRatio，让模型跟随参考图或自行决定。
BANANA_EXTREME_RATIOS = ["1:4", "4:1", "1:8", "8:1"]
BANANA_STANDARD_RATIOS = _unique_values(["auto"] + BANANA_PRO_RATIOS)
BANANA_WIDE_RATIOS = _unique_values(BANANA_PRO_RATIOS + BANANA_EXTREME_RATIOS)
BANANA_RATIOS_ALL = _unique_values(["auto"] + BANANA_WIDE_RATIOS)
BANANA_SIZES_ALL = ["1K", "2K", "4K"]
NANO_BANANA3_MODEL = "gemini-nano-banana-3"
NANO_BANANA3_RATIOS = _unique_values(["auto"] + IMAGE_RATIOS_BY_PLATFORM["banana-3"])
NANO_BANANA3_CUSTOM_SIZE = "自定义尺寸"
NANO_BANANA3_SIZES = ["1K", "2K", "4K", "8K", NANO_BANANA3_CUSTOM_SIZE]
NANO_BANANA3_UPSCALE_SIZES = ["2K", "4K", "8K"]
NANO_BANANA3_THINKING_LEVELS = ["minimal", "medium", "high"]
NANO_BANANA3_BACKGROUNDS = ["auto", "transparent", "opaque"]
NANO_BANANA3_OUTPUT_FORMATS = ["auto", "png", "jpeg"]
NANO_BANANA3_RESPONSE_FORMATS = ["base64", "url"]
NANO_BANANA3_FEATURE_MODES = [
    "standard",
    "transparent_png",
    "layer_decomposition",
    "object_segmentation",
    "search_grounded",
    "direct_upscale",
]
NANO_BANANA3_FEATURE_MODE_LABELS = {
    "standard": "生图",
    "transparent_png": "透明PNG",
    "layer_decomposition": "图像分层",
    "object_segmentation": "抠图",
    "search_grounded": "联网生成",
    "direct_upscale": "图像放大",
}
# Keep the legacy transparent mode callable without showing a separate button.
NANO_BANANA3_FEATURE_MODE_CHOICES = [
    NANO_BANANA3_FEATURE_MODE_LABELS[mode]
    for mode in NANO_BANANA3_FEATURE_MODES if mode != "transparent_png"
]
NANO_BANANA3_FEATURE_MODE_ALIASES = {
    **{mode: mode for mode in NANO_BANANA3_FEATURE_MODES},
    **{label: mode for mode, label in NANO_BANANA3_FEATURE_MODE_LABELS.items()},
    "对象分割": "object_segmentation",
    "标准生成": "standard",
    "图层分解": "layer_decomposition",
    "直接放大": "direct_upscale",
}
NANO_BANANA3_MAX_IMAGES = 14
NANO_BANANA3_LAYER_COUNT_MIN = 3
NANO_BANANA3_LAYER_COUNT_MAX = 6
NANO_BANANA3_SEARCH_TYPES = ["网页搜索", "图片搜索", "网页+图片"]
NANO_BANANA3_SEARCH_TYPE_ALIASES = {
    "网页搜索": {"webSearch": {}},
    "web": {"webSearch": {}},
    "web_search": {"webSearch": {}},
    "图片搜索": {"imageSearch": {}},
    "image": {"imageSearch": {}},
    "image_search": {"imageSearch": {}},
    "网页+图片": {"webSearch": {}, "imageSearch": {}},
    "web_image": {"webSearch": {}, "imageSearch": {}},
    "web+image": {"webSearch": {}, "imageSearch": {}},
}
NANO_BANANA3_CUSTOM_SIZE_MIN_AREA = 512 * 512
NANO_BANANA3_CUSTOM_SIZE_MAX_AREA = 2048 * 2048

BANANA_MODEL_PROFILES = {
    "gemini-nano-banana-2.1": {
        "label": "Nano Banana 2.1",
        "ratios": BANANA_RATIOS_ALL,
        "sizes": ["1K", "2K", "4K"],
    },
    "gemini-3.1-flash-image": {
        "label": "Nano Banana 2 正式版",
        "ratios": BANANA_RATIOS_ALL,
        "sizes": ["1K", "2K", "4K"],
    },
    "gemini-3.1-flash-image-preview": {
        "label": "Nano Banana 2 预览版",
        "ratios": BANANA_RATIOS_ALL,
        "sizes": ["1K", "2K", "4K"],
    },
    "gemini-3.1-flash-lite-image": {
        "label": "Nano Banana 2 Lite",
        "ratios": BANANA_RATIOS_ALL,
        "sizes": ["1K"],
    },
    "gemini-3-pro-image": {
        "label": "Nano Banana Pro 正式版",
        "ratios": BANANA_STANDARD_RATIOS,
        "sizes": ["1K", "2K", "4K"],
    },
    "gemini-3-pro-image-preview": {
        "label": "Nano Banana Pro 预览版",
        "ratios": BANANA_STANDARD_RATIOS,
        "sizes": ["1K", "2K", "4K"],
    },
    "gemini-2.5-flash-image": {
        "label": "Nano Banana 旧版",
        "ratios": BANANA_STANDARD_RATIOS,
        "sizes": ["1K"],
    },
}

# 下拉框顺序：新的在前，旧的在后。
BANANA_MODEL_IDS = [
    "gemini-nano-banana-2.1",
    "gemini-3.1-flash-image",
    "gemini-3.1-flash-image-preview",
    "gemini-3.1-flash-lite-image",
    "gemini-3-pro-image",
    "gemini-3-pro-image-preview",
    "gemini-2.5-flash-image",
]

# 平台 -> 该平台线路下的模型家族（前端按这个过滤模型下拉框）。
BANANA_MODELS_BY_PLATFORM = {
    "banana-2": [
        "gemini-nano-banana-2.1",
        "gemini-3.1-flash-image",
        "gemini-3.1-flash-image-preview",
        "gemini-3.1-flash-lite-image",
        "gemini-2.5-flash-image",
    ],
    "banana-pro": [
        "gemini-3-pro-image",
        "gemini-3-pro-image-preview",
    ],
}


def get_banana_profile(model):
    """按模型取支持的画幅/尺寸；未登记的模型返回 None。"""
    return BANANA_MODEL_PROFILES.get((model or "").strip())


PRO_MAX_IMAGES = 14
FLASH_MAX_IMAGES = 14
GPT_IMAGE2_MAX_IMAGES = 16
ALL_MAX_IMAGES = max(PRO_MAX_IMAGES, FLASH_MAX_IMAGES, GPT_IMAGE2_MAX_IMAGES)


class RelayImageGenerator:
    @classmethod
    def INPUT_TYPES(cls):
        optional = {
            "info": ("STRING", {"default": "", "forceInput": True}),
        }
        for i in range(1, ALL_MAX_IMAGES + 1):
            optional[f"image{i}"] = ("IMAGE",)

        inputs = {
            "required": {
                "prompt": ("STRING", {"multiline": True}),
                "ratio": (IMAGE_RATIOS, {"default": "1:1"}),
                "size": (IMAGE_SIZES, {"default": "2K"}),
                "quality": (GPT_IMAGE2_QUALITIES, {"default": "medium"}),
                "format": (GPT_IMAGE2_FORMATS, {"default": "jpeg"}),
                "moderation": (GPT_IMAGE2_MODERATIONS, {"default": "low"}),
                "seed": ("INT", {"default": 0, "min": 0, "max": 0xffffffffffffffff, "control_after_generate": True}),
            },
            "optional": optional,
        }
        inputs["required"]["timeout"] = ("INT", {"default": GPT_IMAGE2_DEFAULT_TIMEOUT, "min": 30, "max": 9999})
        return inputs

    RETURN_TYPES = ("IMAGE", "STRING", "STRING")
    RETURN_NAMES = ("image", "response", "image_url")
    FUNCTION = "generate_image"
    CATEGORY = "ComfyUI_LLAI_API"

    def __init__(self):
        self.timeout = 300

    def _err(self, msg):
        full_msg = f"[RelayAPI] {msg}"
        print(full_msg)
        raise RuntimeError(full_msg)

    def _banana_timeout(self, size):
        return BANANA_IMAGE_TIMEOUTS.get(size, self.timeout)

    def _normalize_choice(self, name, value, allowed, default):
        if value in allowed:
            return value
        print(f"[RelayAPI] normalize {name}: {value!r} -> {default!r}")
        return default

    def _normalize_timeout(self, timeout, default=GPT_IMAGE2_DEFAULT_TIMEOUT):
        try:
            value = int(timeout)
        except (TypeError, ValueError):
            return default
        if value <= 0:
            return default
        return max(30, min(value, 9999))

    def _image_result_timeout(self, platform, size, timeout=None):
        if platform in {"gpt-image2", "gpt-image2.5"}:
            return self._gpt_image2_timeout(size, timeout)
        return self._banana_timeout(size)

    def _get_api_key(self, api_key):
        if api_key and api_key.strip():
            return api_key.strip()
        return get_config().get('api_key', '')

    def _image_to_base64(self, image_tensor):
        pil_image = tensor2pil(image_tensor)[0]
        buffered = BytesIO()
        pil_image.save(buffered, format="PNG")
        return base64.b64encode(buffered.getvalue()).decode('utf-8')

    def _image_to_bytes(self, image_tensor):
        pil_image = tensor2pil(image_tensor)[0]
        buffered = BytesIO()
        pil_image.save(buffered, format="PNG")
        return buffered.getvalue()

    # ══════════════════════════════════════
    #  native — Gemini 原生（多图 inline_data）
    # ══════════════════════════════════════
    def _gemini_generate(self, base_url, api_key, model, prompt, ratio, size,
                         images, seed, pbar):
        paths = API_PATHS.get("image_v1beta/models", {})
        path_tpl = paths.get("generate", "/v1beta/models/{model}:generateContent")
        url = f"{base_url}{path_tpl.format(model=model)}"
        timeout = self._banana_timeout(size)

        parts = [{"text": prompt}]

        for i, img in enumerate(images):
            pbar.update_absolute(15 + i * 2)
            b64 = self._image_to_base64(img)
            parts.append({
                "inline_data": {
                    "mime_type": "image/png",
                    "data": b64,
                }
            })

        image_config = {}
        if ratio and ratio != "auto":
            image_config["aspectRatio"] = ratio
        if size and size != "auto":
            image_config["imageSize"] = size

        payload = {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {
                "responseModalities": ["TEXT", "IMAGE"],
                "imageConfig": image_config,
            },
        }

        headers = {"Authorization": f"Bearer {api_key}"}
        last_result = None

        for attempt in range(1, BANANA_IMAGE_MAX_ATTEMPTS + 1):
            pbar.update_absolute(35 + attempt * 8)
            print(
                f"[LLAI] POST {url} (Gemini image, {len(images)} images, "
                f"attempt={attempt}/{BANANA_IMAGE_MAX_ATTEMPTS}, timeout={timeout}s)"
            )
            resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
            print(f"[LLAI] Gemini image attempt {attempt} -> HTTP {resp.status_code}")
            if resp.status_code != 200:
                self._err(f"Gemini error: {resp.status_code} - {resp.text[:500]}")

            try:
                result = resp.json()
            except ValueError:
                self._err(f"Gemini returned non-JSON content: {resp.text[:500]}")

            last_result = result
            if self._response_has_image(result):
                return result

            summary = self._gemini_response_summary(result)
            print(f"[LLAI] Gemini response has no image; retrying route: {summary}")
            if attempt < BANANA_IMAGE_MAX_ATTEMPTS:
                time.sleep(BANANA_IMAGE_RETRY_DELAY * attempt)

        self._err(
            "中转站连续返回了非图片响应，模型可能被错误路由到聊天渠道。"
            f" 已尝试 {BANANA_IMAGE_MAX_ATTEMPTS} 次；最后响应: "
            f"{self._gemini_response_summary(last_result)}"
        )

    def _normalize_nano_banana3_search_types(self, search_type):
        search_types = NANO_BANANA3_SEARCH_TYPE_ALIASES.get(search_type, {"webSearch": {}})
        return dict(search_types)

    def _normalize_nano_banana3_custom_size(self, width, height):
        try:
            width = int(width)
            height = int(height)
        except (TypeError, ValueError):
            self._err("自定义尺寸需要填写有效的宽度和高度。")
        if width <= 0 or height <= 0:
            self._err("自定义尺寸宽度和高度必须大于 0。")
        area = width * height
        ratio = max(width / height, height / width)
        if area < NANO_BANANA3_CUSTOM_SIZE_MIN_AREA:
            self._err("自定义尺寸总像素过低，请至少接近 512x512。")
        if area > NANO_BANANA3_CUSTOM_SIZE_MAX_AREA:
            self._err("自定义尺寸总像素过高，请控制在约 2048x2048 像素以内。")
        if ratio > 8:
            self._err("自定义尺寸宽高比不能超过 8:1 或 1:8。")
        return f"{width}x{height}"

    def _normalize_nano_banana3_options(self, feature_mode, ratio, size, thinking_level,
                                        background, output_format, response_format,
                                        use_search, timeout, images,
                                        custom_width=1024, custom_height=1024,
                                        search_type="网页搜索", layer_count=None):
        if feature_mode in {"binary_mask_edit", "遮罩编辑", "svg_layering", "SVG图层"}:
            self._err("SVG图层和遮罩编辑功能已移除，请重新选择功能模式。")
        feature_mode = NANO_BANANA3_FEATURE_MODE_ALIASES.get(feature_mode, feature_mode)
        feature_mode = self._normalize_choice(
            "feature_mode", feature_mode, NANO_BANANA3_FEATURE_MODES, "standard"
        )
        requested_layers = None
        if feature_mode == "layer_decomposition":
            background = "auto"
            use_search = False
            if layer_count is not None:
                if isinstance(layer_count, bool) or not str(layer_count).isdigit():
                    self._err("分层数量必须是 3～6 之间的整数，包含背景层。")
                requested_layers = int(layer_count)
                if not NANO_BANANA3_LAYER_COUNT_MIN <= requested_layers <= NANO_BANANA3_LAYER_COUNT_MAX:
                    self._err("分层数量必须在 3～6 层之间，包含背景层。")
                if not images:
                    self._err("图像分层需要连接参考图，请将需要分层的图片连接到 image1。")
        if feature_mode == "transparent_png":
            background = "transparent"
            output_format = "png"
        if feature_mode in {"layer_decomposition", "object_segmentation"}:
            output_format = "png"
            if feature_mode == "object_segmentation":
                background = "transparent"
        if feature_mode == "search_grounded":
            use_search = True
        if feature_mode == "direct_upscale":
            output_format = "png"
            use_search = False
            thinking_level = "medium"
            if not images:
                self._err("direct_upscale 需要至少连接一张参考图。")

        ratio = self._normalize_choice("ratio", ratio, NANO_BANANA3_RATIOS, "1:1")
        if feature_mode == "direct_upscale":
            allowed_sizes = NANO_BANANA3_UPSCALE_SIZES
            size_default = "4K"
        else:
            allowed_sizes = NANO_BANANA3_SIZES
            size_default = "2K"
        size = self._normalize_choice("size", size, allowed_sizes, size_default)
        thinking_level = self._normalize_choice(
            "thinking_level", thinking_level, NANO_BANANA3_THINKING_LEVELS, "medium"
        )
        background = self._normalize_choice(
            "background", background, NANO_BANANA3_BACKGROUNDS, "auto"
        )
        output_format = self._normalize_choice(
            "output_format", output_format, NANO_BANANA3_OUTPUT_FORMATS, "auto"
        )
        response_format = self._normalize_choice(
            "response_format", response_format, NANO_BANANA3_RESPONSE_FORMATS, "base64"
        )

        if background == "transparent":
            output_format = "png"
        if size == NANO_BANANA3_CUSTOM_SIZE:
            size = self._normalize_nano_banana3_custom_size(custom_width, custom_height)
            ratio = "auto"

        request_timeout = self._normalize_timeout(timeout, default=900)
        if size == "8K" or (size in {"4K", "8K"} and thinking_level == "high"):
            request_timeout = max(request_timeout, 900)
        elif feature_mode in {"layer_decomposition", "object_segmentation", "direct_upscale"}:
            request_timeout = max(request_timeout, 600)
        else:
            request_timeout = max(request_timeout, 300)

        options = {
            "feature_mode": feature_mode,
            "ratio": ratio,
            "size": size,
            "thinking_level": thinking_level,
            "background": background,
            "output_format": output_format,
            "response_format": response_format,
            "use_search": bool(use_search),
            "search_types": self._normalize_nano_banana3_search_types(search_type),
            "timeout": request_timeout,
        }
        if requested_layers is not None:
            options["layer_count"] = requested_layers
        return options

    def _nano_banana3_payload(self, prompt, ratio, size, images,
                              feature_mode, thinking_level, background,
                              output_format, response_format, use_search,
                              search_types=None, layer_count=None):
        if feature_mode == "layer_decomposition" and layer_count is not None:
            # The documented API has no layer-count field; encode the count in the instruction.
            prompt = (
                f"Decompose the provided image into {layer_count} separate full-canvas registered "
                "PNG layers in one response. Return the inpainted background as the first image, "
                "followed by transparent RGBA foreground elements in z-order. Preserve the "
                "original canvas dimensions and exact positions. "
                f"{prompt or ''}\n"
                f"Return exactly {layer_count} separate image parts in total, including the "
                "background. This selected count takes precedence over a different count in "
                "the user's text. Do not return a merged preview, contact sheet or duplicate layers."
            )
        text_part = None
        if feature_mode != "direct_upscale" and prompt:
            text_part = {"text": prompt}

        image_parts = []
        for img in images:
            image_part = {
                "inline_data": {
                    "mime_type": "image/png",
                    "data": self._image_to_base64(img),
                }
            }
            image_parts.append(image_part)

        parts = ([text_part] if text_part else []) + image_parts

        if feature_mode == "direct_upscale":
            if prompt and prompt.strip():
                print("[LLAI] Nano Banana 3 direct_upscale 会忽略 prompt；上游要求 image-only input。")
            # 上游直接放大要求不带文本；确保 parts 里只有图片。
            parts = [part for part in parts if "inline_data" in part]

        image_config = {}
        if feature_mode == "direct_upscale":
            image_config["task"] = "UPSCALE"

        if feature_mode != "direct_upscale" and ratio and ratio != "auto" and "x" not in str(size):
            image_config["aspectRatio"] = ratio
        if size and size != "auto":
            image_config["imageSize"] = size
        if background != "auto":
            image_config["background"] = background.upper()
        if feature_mode == "layer_decomposition" and layer_count is not None:
            image_config["background"] = "AUTO"
        if output_format != "auto":
            image_config["imageOutputOptions"] = {
                "mimeType": f"image/{output_format}",
            }
        elif background == "transparent":
            image_config["imageOutputOptions"] = {
                "mimeType": "image/png",
            }

        generation_config = {
            "responseModalities": ["IMAGE"] if feature_mode == "layer_decomposition" and layer_count is not None else ["TEXT", "IMAGE"],
            "imageConfig": image_config,
        }
        if feature_mode != "direct_upscale":
            generation_config["thinkingConfig"] = {
                "thinkingLevel": thinking_level.upper(),
                "includeThoughts": False,
            }
            if feature_mode == "layer_decomposition" and layer_count is not None:
                generation_config["thinkingConfig"].pop("includeThoughts")

        payload = {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": generation_config,
        }
        if response_format == "url":
            payload["response_format"] = "url"
        if use_search and feature_mode not in {"direct_upscale", "layer_decomposition"}:
            search_types = search_types or {"webSearch": {}}
            payload["tools"] = [{"googleSearch": {"searchTypes": search_types}}]

        return payload

    def _nano_banana3_generate(self, base_url, api_key, prompt, ratio, size,
                               images, pbar, feature_mode="standard",
                               thinking_level="medium", background="auto",
                               output_format="auto", response_format="base64",
                               use_search=False, timeout=900,
                               custom_width=1024, custom_height=1024,
                               search_type="网页搜索", layer_count=None):
        options = self._normalize_nano_banana3_options(
            feature_mode, ratio, size, thinking_level, background,
            output_format, response_format, use_search, timeout, images,
            custom_width=custom_width, custom_height=custom_height,
            search_type=search_type, layer_count=layer_count,
        )
        paths = API_PATHS.get("image_v1beta/models", {})
        path_tpl = paths.get("generate", "/v1beta/models/{model}:generateContent")
        url = f"{base_url}{path_tpl.format(model=NANO_BANANA3_MODEL)}"
        payload = self._nano_banana3_payload(
            prompt, options["ratio"], options["size"], images,
            options["feature_mode"], options["thinking_level"],
            options["background"], options["output_format"],
            options["response_format"], options["use_search"],
            search_types=options["search_types"], layer_count=options.get("layer_count"),
        )

        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        pbar.update_absolute(35)
        print(
            f"[LLAI] POST {url} (Nano Banana 3, mode={options['feature_mode']}, "
            f"ratio={options['ratio']}, size={options['size']}, "
            f"thinking={options['thinking_level']}, timeout={options['timeout']}s)"
        )
        resp = requests.post(url, headers=headers, json=payload, timeout=options["timeout"])
        pbar.update_absolute(75)
        print(f"[LLAI] Nano Banana 3 -> HTTP {resp.status_code}")
        if resp.status_code != 200:
            self._err(f"Nano Banana 3 error: {resp.status_code} - {resp.text[:800]}")
        try:
            result = resp.json()
        except ValueError:
            self._err(f"Nano Banana 3 returned non-JSON content: {resp.text[:800]}")
        if not self._extract_images(result):
            self._err(f"Nano Banana 3 响应里没有图片: {json.dumps(result, ensure_ascii=False)[:800]}")
        result["_nano_banana3_options"] = options
        return result

    def _response_has_image(self, result):
        if not isinstance(result, dict):
            return False
        for candidate in result.get("candidates") or []:
            if not isinstance(candidate, dict):
                continue
            parts = ((candidate.get("content") or {}).get("parts") or [])
            for part in parts:
                if not isinstance(part, dict):
                    continue
                inline = part.get("inlineData") or part.get("inline_data") or {}
                if isinstance(inline, dict) and inline.get("data"):
                    return True
        return False

    def _gemini_response_summary(self, result):
        if not isinstance(result, dict):
            return repr(result)[:300]
        summaries = []
        for candidate in result.get("candidates") or []:
            if not isinstance(candidate, dict):
                continue
            finish_reason = candidate.get("finishReason") or candidate.get("finish_reason")
            if finish_reason:
                summaries.append(f"finishReason={finish_reason}")
            for part in ((candidate.get("content") or {}).get("parts") or []):
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    text = " ".join(part["text"].split())
                    if text:
                        summaries.append(f"text={text[:160]!r}")
                        break
        if summaries:
            return ", ".join(summaries)[:400]
        return json.dumps(result, ensure_ascii=False)[:400]

    # ══════════════════════════════════════
    #  openai — OpenAI Images 兼容
    # ══════════════════════════════════════
    def _multiple_of_16(self, value):
        return max(16, int(value) // 16 * 16)

    def _multiple_of_16_ceil(self, value):
        return max(16, ((int(value) + 15) // 16) * 16)

    def _multiple_of_16_nearest(self, value):
        return max(16, int(round(value / 16)) * 16)

    def _gpt_image2_size_from_ratio(self, ratio_key, size):
        ratio_value = GPT_IMAGE2_RATIO_VALUES.get(ratio_key)
        if not ratio_value:
            return "auto"

        if size == "1K":
            return GPT_IMAGE2_1K_RATIO_SIZES.get(ratio_key, "auto")

        target_pixels = min(
            GPT_IMAGE2_SIZE_TARGET_PIXELS.get(size, GPT_IMAGE2_SIZE_TARGET_PIXELS["2K"]),
            GPT_IMAGE2_MAX_PIXELS,
        )
        width = (target_pixels * ratio_value) ** 0.5
        height = (target_pixels / ratio_value) ** 0.5

        scale = min(GPT_IMAGE2_MAX_EDGE / max(width, height), 1.0)
        if scale < 1.0:
            width *= scale
            height *= scale

        base_w = self._multiple_of_16_nearest(width)
        base_h = self._multiple_of_16_nearest(height)
        best = None
        for dw in range(-16, 17):
            for dh in range(-16, 17):
                w = base_w + dw * 16
                h = base_h + dh * 16
                if w < 16 or h < 16:
                    continue
                if w > GPT_IMAGE2_MAX_EDGE or h > GPT_IMAGE2_MAX_EDGE:
                    continue
                area = w * h
                if area > target_pixels or area > GPT_IMAGE2_MAX_PIXELS:
                    continue
                area_gap = (target_pixels - area) / target_pixels
                ratio_gap = abs((w / h) - ratio_value) / ratio_value
                score = area_gap + ratio_gap
                if best is None or score < best[0]:
                    best = (score, w, h)

        if best is not None:
            return f"{best[1]}x{best[2]}"

        w = self._multiple_of_16(width)
        h = self._multiple_of_16(height)
        while w * h > target_pixels or w * h > GPT_IMAGE2_MAX_PIXELS:
            if w >= h:
                w -= 16
            else:
                h -= 16
        return f"{w}x{h}"

    def _gpt_image2_size(self, ratio, size, images):
        # 命中具体比例时按 size 档位计算最终像素尺寸
        if ratio in GPT_IMAGE2_RATIO_VALUES:
            return self._gpt_image2_size_from_ratio(ratio, size)

        # auto + 有参考图：按参考图的宽高比从所有档位里挑最接近的
        if ratio == "auto" and images:
            img = tensor2pil(images[0])[0]
            w, h = img.size
            if h <= 0:
                return self._gpt_image2_size_from_ratio("1:1", size)
            target = w / h
            best_key = min(
                GPT_IMAGE2_RATIO_VALUES.keys(),
                key=lambda k: abs(GPT_IMAGE2_RATIO_VALUES[k] - target),
            )
            return self._gpt_image2_size_from_ratio(best_key, size)

        # AUTO 无参考图，或其它未识别值，交给 API 自行决定
        return "auto"

    def _gpt_image2_timeout(self, size, timeout=None):
        if timeout is not None:
            return self._normalize_timeout(timeout)
        return GPT_IMAGE2_TIMEOUTS.get(size, self.timeout)

    def _gpt_image2_generate(self, base_url, api_key, model, prompt, ratio, size,
                             quality, moderation, images, timeout, pbar):
        paths = API_PATHS.get("image_v1/images", {})
        image_size = self._gpt_image2_size(ratio, size, images)
        timeout = self._gpt_image2_timeout(size, timeout)
        headers = {"Authorization": f"Bearer {api_key}", "Accept": "application/json"}
        print(
            f"[RelayAPI] gpt-image2 params | ratio={ratio} | ui_size={size} | "
            f"api_size={image_size} | quality={quality} | moderation={moderation} | "
            f"timeout={timeout}s"
        )

        if images:
            url = f"{base_url}{paths.get('gpt_image2_edit', '/v1/images/edits')}"
            # 显式要 b64_json：实测三家中转里
            #   - bltc / t8star：url 模式会走慢速通道（或不支持），120s 内跑不完；
            #                    b64 模式则走快速通道，bltc ~70s、t8star ~100s 稳定出图
            #   - yunwu：b64 / url 都能通，b64 稍慢但稳定
            # 所以统一用 b64_json 保三家都稳
            data_dict = {
                "model": model,
                "prompt": prompt,
                "size": image_size,
                "n": "1",
                "quality": quality,
                "moderation": moderation,
            }
            files_list = []
            for i, img in enumerate(images[:GPT_IMAGE2_MAX_IMAGES]):
                pbar.update_absolute(15 + i * 2)
                img_bytes = self._image_to_bytes(img)
                # OpenAI 官方多图编辑字段名是 image[]；单图也兼容
                files_list.append(
                    ("image[]", (f"image_{i+1}.png", BytesIO(img_bytes), "image/png"))
                )

            pbar.update_absolute(40)
            print(f"[RelayAPI] POST {url} (gpt-image2 edit, {len(files_list)} images, size={image_size}, timeout={timeout}s)")
            resp = _post_with_timing("gpt-image2 edit", {
                "url": url, "headers": headers, "data": data_dict,
                "files": files_list, "timeout": timeout,
            })
        else:
            url = f"{base_url}{paths.get('gpt_image2_generate', '/v1/images/generations')}"
            # 同 edit 分支的理由：显式要 b64_json，三家都稳
            payload = {
                "model": model,
                "prompt": prompt,
                "size": image_size,
                "n": 1,
                "quality": quality,
                "moderation": moderation,
            }

            pbar.update_absolute(40)
            print(f"[RelayAPI] POST {url} (gpt-image2 create, size={image_size}, timeout={timeout}s)")
            resp = _post_with_timing("gpt-image2 create", {
                "url": url, "headers": headers, "json": payload,
                "timeout": timeout,
            })

        pbar.update_absolute(75)
        print(f"[RelayAPI] -> {resp.status_code}")
        if resp.status_code != 200:
            self._err(f"gpt-image2 error: {resp.status_code} - {resp.text[:500]}")
        return resp.json()

    def _gpt_image2_openai_generate(self, base_url, api_key, model, prompt, ratio, size,
                                    quality, moderation, images, timeout, pbar,
                                    background="auto", output_format=None):
        paths = API_PATHS.get("image_v1/images", {})
        image_size = self._gpt_image2_size(ratio, size, images)
        timeout = self._gpt_image2_timeout(size, timeout)
        headers = {"Authorization": f"Bearer {api_key}", "Accept": "application/json"}
        print(
            f"[RelayAPI] gpt-image2 params | ratio={ratio} | ui_size={size} | "
            f"api_size={image_size} | quality={quality} | moderation={moderation} | "
            f"timeout={timeout}s"
        )

        if images:
            url = f"{base_url}{paths.get('edit', '/v1/images/edits')}"
            # 显式要 b64_json，理由见上方 _gpt_image2_generate 的注释
            data_dict = {
                "model": model,
                "prompt": prompt,
                "size": image_size,
                "n": "1",
                "quality": quality,
                "moderation": moderation,
            }
            if background and background != "auto":
                data_dict["background"] = background
            if output_format:
                data_dict["output_format"] = output_format
            files_list = []
            for i, img in enumerate(images[:GPT_IMAGE2_MAX_IMAGES]):
                pbar.update_absolute(15 + i * 2)
                img_bytes = self._image_to_bytes(img)
                # OpenAI 官方多图编辑字段名是 image[]；单图也兼容
                files_list.append(
                    ("image[]", (f"image_{i+1}.png", BytesIO(img_bytes), "image/png"))
                )

            request_label = "gpt-image2 openai edit"
            request_kwargs = {
                "headers": headers, "data": data_dict,
                "files": files_list, "timeout": timeout,
            }
            request_description = f"edit, {len(files_list)} images"
        else:
            url = f"{base_url}{paths.get('generate', '/v1/images/generations')}"
            # 显式要 b64_json，理由见上方 _gpt_image2_generate 的注释
            payload = {
                "model": model,
                "prompt": prompt,
                "size": image_size,
                "n": 1,
                "quality": quality,
                "moderation": moderation,
            }
            if background and background != "auto":
                payload["background"] = background
            if output_format:
                payload["output_format"] = output_format

            request_label = "gpt-image2 openai create"
            request_kwargs = {
                "headers": headers, "json": payload,
                "timeout": timeout,
            }
            request_description = "create"

        last_result = None
        last_error = ""
        for attempt in range(1, GPT_IMAGE2_MAX_ATTEMPTS + 1):
            pbar.update_absolute(35 + attempt * 10)
            print(
                f"[LLAI] POST {url} (gpt-image2 {request_description}, size={image_size}, "
                f"attempt={attempt}/{GPT_IMAGE2_MAX_ATTEMPTS}, timeout={timeout}s)"
            )
            resp = _post_with_timing(
                f"{request_label} attempt {attempt}",
                {"url": url, **request_kwargs},
            )
            print(f"[LLAI] gpt-image2 attempt {attempt} -> HTTP {resp.status_code}")

            if resp.status_code != 200:
                last_error = f"HTTP {resp.status_code}: {resp.text[:500]}"
                if resp.status_code not in {408, 409, 425, 429, 500, 502, 503, 504}:
                    self._err(f"gpt-image2 error: {last_error}")
            else:
                try:
                    result = resp.json()
                except ValueError:
                    result = None
                    last_error = f"返回内容不是 JSON: {resp.text[:500]}"
                if isinstance(result, dict):
                    last_result = result
                    if self._response_has_openai_image(result):
                        return result
                    last_error = self._openai_image_response_summary(result)

            if attempt < GPT_IMAGE2_MAX_ATTEMPTS:
                print(f"[LLAI] gpt-image2 response has no usable image; retrying: {last_error}")
                time.sleep(GPT_IMAGE2_RETRY_DELAY * attempt)

        self._err(
            "GPT-Image2 连续没有返回可用图片，可能是中转站渠道错误或临时不可用。"
            f" 已尝试 {GPT_IMAGE2_MAX_ATTEMPTS} 次；最后响应: "
            f"{self._openai_image_response_summary(last_result) if last_result else last_error}"
        )

    def _response_has_openai_image(self, result):
        if not isinstance(result, dict):
            return False
        data = result.get("data")
        if isinstance(data, dict):
            data = data.get("data") or data.get("images") or [data]
        if isinstance(data, list):
            for item in data:
                if not isinstance(item, dict):
                    continue
                image_url = item.get("image_url")
                nested_url = image_url.get("url") if isinstance(image_url, dict) else image_url
                if item.get("b64_json") or item.get("url") or nested_url or item.get("output_url") or item.get("download_url"):
                    return True
        for candidate in result.get("candidates") or []:
            for part in ((candidate.get("content") or {}).get("parts") or []):
                inline = part.get("inlineData") or part.get("inline_data") or {}
                if isinstance(inline, dict) and inline.get("data"):
                    return True
        for choice in result.get("choices") or []:
            content = (choice.get("message") or {}).get("content")
            if isinstance(content, str) and ("data:image/" in content or "http" in content):
                return True
            if isinstance(content, list):
                for part in content:
                    if not isinstance(part, dict):
                        continue
                    image_url = part.get("image_url")
                    if image_url or (isinstance(part.get("text"), str) and "data:image/" in part["text"]):
                        return True
        return False

    def _openai_image_response_summary(self, result):
        if not isinstance(result, dict):
            return repr(result)[:400]
        error = result.get("error")
        if isinstance(error, dict):
            message = error.get("message") or error.get("error")
            if message:
                return f"error={str(message)[:350]}"
        for key in ("message", "detail", "status", "code"):
            if result.get(key) not in (None, ""):
                return f"{key}={str(result[key])[:350]}"
        return json.dumps(result, ensure_ascii=False)[:400]

    def _openai_text2img(self, base_url, api_key, model, prompt, ratio, size, seed, pbar):
        paths = API_PATHS.get("image_v1/images", {})
        url = f"{base_url}{paths.get('generate', '/v1/images/generations')}"
        timeout = self._banana_timeout(size)

        payload = {
            "model": model,
            "prompt": prompt,
            "response_format": "url",
            "image_size": size,
            "n": 1,
        }
        if ratio and ratio != "auto":
            payload["aspect_ratio"] = ratio
        pbar.update_absolute(40)
        print(f"[RelayAPI] POST {url} (OpenAI text2img, timeout={timeout}s)")
        headers = {"Authorization": f"Bearer {api_key}"}
        resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
        pbar.update_absolute(75)
        print(f"[RelayAPI] -> {resp.status_code}")
        if resp.status_code != 200:
            self._err(f"Image create error: {resp.status_code} - {resp.text[:500]}")
        return resp.json()

    def _openai_chat_image(self, base_url, api_key, model, prompt, ratio, size,
                           images, seed, pbar):
        paths = API_PATHS.get("image_v1/chat/completions", {})
        url = f"{base_url}{paths.get('chat', '/v1/chat/completions')}"
        timeout = self._banana_timeout(size)

        chat_prompt = prompt
        if ratio and ratio != "auto":
            chat_prompt = (
                f"请生成宽高比为 {ratio} 的图片，严格保持这个画面比例。\n"
                + prompt.lstrip()
            )

        content = [{"type": "text", "text": chat_prompt}]
        for i, img in enumerate(images):
            pbar.update_absolute(15 + i * 2)
            b64 = self._image_to_base64(img)
            uri = f"data:image/png;base64,{b64}" if b64 else ""
            if not uri:
                self._err(f"Failed to convert image {i + 1}.")
            content.append({"type": "image_url", "image_url": {"url": uri}})

        payload = {
            "model": model,
            "messages": [{"role": "user", "content": content}],
            "modalities": ["text", "image"],
            "stream": False,
            "max_tokens": 4096,
            "n": 1,
        }
        pbar.update_absolute(40)
        print(f"[RelayAPI] POST {url} (OpenAI chat image, {len(images)} images, timeout={timeout}s)")
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
        pbar.update_absolute(75)
        print(f"[RelayAPI] -> {resp.status_code}")
        if resp.status_code != 200:
            self._err(f"Image chat error: {resp.status_code} - {resp.text[:500]}")
        return resp.json()

    def _openai_edit(self, base_url, api_key, model, prompt, ratio, size,
                     images, seed, pbar):
        paths = API_PATHS.get("image_v1/images", {})
        url = f"{base_url}{paths.get('edit', '/v1/images/edits')}"
        timeout = self._banana_timeout(size)

        data_dict = {
            "model": model,
            "prompt": prompt,
            "response_format": "url",
            "image_size": size,
            "n": "1",
        }
        if ratio and ratio != "auto":
            data_dict["aspect_ratio"] = ratio
        files_list = []
        for i, img in enumerate(images):
            pbar.update_absolute(15 + i * 2)
            img_bytes = self._image_to_bytes(img)
            files_list.append(
                ("image", (f"image_{i+1}.png", BytesIO(img_bytes), "image/png"))
            )

        pbar.update_absolute(40)
        print(f"[RelayAPI] POST {url} (OpenAI edit, {len(images)} images, timeout={timeout}s)")
        headers = {"Authorization": f"Bearer {api_key}"}
        resp = requests.post(url, headers=headers, data=data_dict,
                             files=files_list, timeout=timeout)
        pbar.update_absolute(75)
        print(f"[RelayAPI] -> {resp.status_code}")
        if resp.status_code != 200:
            self._err(f"Image edit error: {resp.status_code} - {resp.text[:500]}")
        return resp.json()

    # ══════════════════════════════════════
    #  提取结果
    # ══════════════════════════════════════
    def _extract_image(self, result, b64_only=False):
        """抽出响应里的图数据，返回 (type, data)。
        type 只会是 "base64" 或 "url"。
        优先使用 b64_json；如果中转只返回 url，则下载 url。
        """
        data_list = result.get("data", [])
        if isinstance(data_list, dict):
            data_list = data_list.get("data") or data_list.get("images") or [data_list]
        if data_list:
            item = data_list[0]
            # 先找 b64_json：中间有时
            # 响应里同时带 url 和 b64_json，优先用 b64 省掉一次 CDN 下载
            # （yunwu 的 b64_json 里会带 data:image/webp;base64, 前缀，
            # _base64_to_tensor 里已经做了剥离处理）
            b64 = item.get("b64_json", "")
            if b64:
                return "base64", b64

            if not b64_only:
                image_url = item.get("image_url")
                if isinstance(image_url, dict):
                    image_url = image_url.get("url", "")
                img_url = (item.get("url") or image_url
                           or item.get("output_url") or item.get("download_url"))
                if img_url:
                    return "url", img_url

        # 下面这几种兜底格式（Gemini candidates / chat choices）在 b64_only
        # 模式下只接受 base64，不接受 url/markdown 这种
        candidates = result.get("candidates", [])
        for c in candidates:
            parts = (c.get("content") or {}).get("parts", [])
            for p in parts:
                inline = p.get("inlineData") or p.get("inline_data") or {}
                if inline.get("data"):
                    return "base64", inline["data"]

        # 兼容部分中转：把图塞在 choices[*].message.content 里，
        # 格式可能是 markdown ![alt](url)、纯 url、或 data:image/...;base64,xxx
        choices = result.get("choices", [])
        for c in choices:
            content = (c.get("message") or {}).get("content", "")
            if isinstance(content, list):
                parts = []
                for item in content:
                    if not isinstance(item, dict):
                        continue
                    if isinstance(item.get("text"), str):
                        parts.append(item["text"])
                    image_url = item.get("image_url")
                    if isinstance(image_url, dict) and isinstance(image_url.get("url"), str):
                        parts.append(image_url["url"])
                    elif isinstance(image_url, str):
                        parts.append(image_url)
                content = "\n".join(parts)
            if not isinstance(content, str) or not content:
                continue
            import re
            # data URI 是 base64 的变种，b64_only 也允许
            m = re.search(r"data:image/[a-zA-Z0-9.+-]+;base64,([A-Za-z0-9+/=\s]+)", content)
            if m:
                return "base64", m.group(1).strip()
            if b64_only:
                continue
            # markdown 图片 / 裸 url，只在允许 url 兜底时才认
            m = re.search(r"!\[[^\]]*\]\((https?://[^\s)]+)\)", content)
            if m:
                return "url", m.group(1)
            m = re.search(r"https?://\S+?\.(?:png|jpg|jpeg|webp|gif)(?:\?\S*)?", content, re.I)
            if m:
                return "url", m.group(0)

        if b64_only:
            self._err(
                f"gpt-image2 响应里没有 b64_json 字段（GPT image 模型默认应返回 base64，"
                f"但中转返了别的结构）：{json.dumps(result)[:500]}"
            )
        self._err(f"No image in response: {json.dumps(result)[:500]}")

    def _extract_images(self, result, b64_only=False):
        """抽出响应里的所有图片；多图层/分割任务会返回多个 image part。"""
        images = []

        def add(kind, value, mime=""):
            mime = (mime or "").lower()
            if mime == "image/svg+xml":
                return
            if value:
                images.append((kind, value))

        data_list = result.get("data", []) if isinstance(result, dict) else []
        if isinstance(data_list, dict):
            data_list = data_list.get("data") or data_list.get("images") or [data_list]
        if isinstance(data_list, list):
            for item in data_list:
                if not isinstance(item, dict):
                    continue
                mime = item.get("mime_type") or item.get("mimeType") or ""
                if item.get("b64_json"):
                    add("base64", item.get("b64_json"), mime)
                if not b64_only:
                    image_url = item.get("image_url")
                    if isinstance(image_url, dict):
                        image_url = image_url.get("url", "")
                    add("url", item.get("url") or image_url or item.get("output_url") or item.get("download_url"), mime)

        for candidate in result.get("candidates", []) if isinstance(result, dict) else []:
            parts = (candidate.get("content") or {}).get("parts", [])
            for part in parts:
                inline = part.get("inlineData") or part.get("inline_data") or {}
                if inline.get("data"):
                    add("base64", inline["data"], inline.get("mimeType") or inline.get("mime_type") or "")
                if not b64_only:
                    file_data = part.get("fileData") or part.get("file_data") or {}
                    file_uri = file_data.get("fileUri") or file_data.get("file_uri") or file_data.get("url")
                    if isinstance(file_uri, str) and file_uri.startswith("http"):
                        add("url", file_uri, file_data.get("mimeType") or file_data.get("mime_type") or "")

        for step in result.get("steps", []) if isinstance(result, dict) else []:
            if not isinstance(step, dict):
                continue
            for item in step.get("content", []) or []:
                if not isinstance(item, dict):
                    continue
                if item.get("type") == "image" or item.get("mime_type") or item.get("mimeType"):
                    mime = item.get("mime_type") or item.get("mimeType") or ""
                    if item.get("data"):
                        add("base64", item.get("data"), mime)
                    elif not b64_only and item.get("url"):
                        add("url", item.get("url"), mime)
                    elif not b64_only and item.get("file_uri"):
                        add("url", item.get("file_uri"), mime)

        return images

    @staticmethod
    def _media_mime_summary(result):
        mimes = []

        def add(value):
            if isinstance(value, str) and value and value not in mimes:
                mimes.append(value)

        def walk(value):
            if isinstance(value, list):
                for item in value:
                    walk(item)
                return
            if not isinstance(value, dict):
                return
            add(value.get("mime_type") or value.get("mimeType") or value.get("mime"))
            inline = value.get("inlineData") or value.get("inline_data")
            if isinstance(inline, dict):
                add(inline.get("mimeType") or inline.get("mime_type") or inline.get("mime"))
            file_data = value.get("fileData") or value.get("file_data")
            if isinstance(file_data, dict):
                add(file_data.get("mimeType") or file_data.get("mime_type") or file_data.get("mime"))
            for nested in value.values():
                if isinstance(nested, (dict, list)):
                    walk(nested)

        walk(result)
        return ", ".join(mimes) if mimes else "未发现媒体 MIME"

    def _download_image(self, url, timeout=60, preserve_alpha=False):
        t0 = time.time()
        resp = requests.get(url, timeout=timeout)
        resp.raise_for_status()
        content = resp.content
        print(f"[RelayAPI] download {len(content)/1024:.1f}KB in {time.time()-t0:.1f}s timeout={timeout}s | {url}")
        try:
            pil_image = Image.open(BytesIO(content))
            img = pil_image.convert("RGBA" if preserve_alpha else "RGB")
        except Exception as e:
            # 下载回来的不是图：通常是 HTML 错误页 / 重定向 / 半截文件。
            # 把 content-type 和前 200 字节打出来，方便定位是中转的哪一步翻车
            ctype = resp.headers.get("Content-Type", "")
            head_txt = content[:200].decode("utf-8", errors="replace")
            self._err(
                f"下载到的内容不是图片 (url={url}, status={resp.status_code}, "
                f"content-type={ctype}, size={len(content)}B)\n"
                f"前 200 字节：{head_txt}\n原始错误：{e}"
            )
        return pil2tensor(img, preserve_alpha=preserve_alpha)

    def _base64_to_tensor(self, b64_data, preserve_alpha=False):
        # 去掉可能存在的 data URI 前缀，例如 data:image/png;base64,
        s = b64_data.strip()
        if s.startswith("data:"):
            comma = s.find(",")
            if comma != -1:
                s = s[comma + 1:]
        # base64 里允许有空白/换行，decode 前先清掉
        s = "".join(s.split())

        try:
            img_bytes = base64.b64decode(s, validate=False)
        except Exception as e:
            self._err(
                f"base64 解码失败：{e}\n"
                f"原始前 200 字符：{b64_data[:200]!r}"
            )

        try:
            pil_image = Image.open(BytesIO(img_bytes))
            img = pil_image.convert("RGBA" if preserve_alpha else "RGB")
        except Exception as e:
            # 打印解码出的二进制头部，判断是不是图（PNG: 89 50 4E 47；JPEG: FF D8 FF）
            head_hex = img_bytes[:16].hex(" ")
            head_txt = img_bytes[:200].decode("utf-8", errors="replace")
            self._err(
                f"base64 解出的内容不是图片 (bytes={len(img_bytes)})\n"
                f"前 16 字节 hex：{head_hex}\n"
                f"前 200 字节文本：{head_txt}\n原始错误：{e}"
            )
        return pil2tensor(img, preserve_alpha=preserve_alpha)

    # ══════════════════════════════════════
    #  RunningHub — /openapi/v2 异步提交+轮询
    # ══════════════════════════════════════
    def _rh_upload_image(self, base_url, api_key, image_tensor):
        url = f"{base_url}/openapi/v2/media/upload/binary"
        img_bytes = self._image_to_bytes(image_tensor)
        files = {"file": ("image.png", BytesIO(img_bytes), "image/png")}
        resp = requests.post(url, headers={"Authorization": f"Bearer {api_key}"}, files=files, timeout=60)
        if resp.status_code != 200:
            self._err(f"RH upload error: {resp.status_code} - {resp.text[:500]}")
        data = resp.json()
        if data.get("code") != 0:
            self._err(f"RH upload failed: code={data.get('code')} msg={data.get('message', '')}")
        download_url = (data.get("data") or {}).get("download_url") or (data.get("data") or {}).get("downloadUrl") or (data.get("data") or {}).get("url")
        if not download_url:
            self._err(f"RH upload: no download_url in {json.dumps(data)[:500]}")
        return download_url

    def _rh_poll(self, base_url, api_key, task_id, timeout=600):
        query_url = f"{base_url}/openapi/v2/query"
        start = time.time()
        interval = 2
        while time.time() - start < timeout:
            time.sleep(interval)
            interval = min(interval + 1, 6)
            try:
                resp = requests.post(
                    query_url,
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json={"taskId": task_id},
                    timeout=30,
                )
                if resp.status_code != 200:
                    print(f"[RelayAPI] RH query HTTP {resp.status_code}")
                    continue
                data = resp.json()
                status = (data.get("status") or (data.get("data") or {}).get("status") or "").upper()
                if status == "FAILED":
                    reason = data.get("errorMessage") or json.dumps(data.get("failedReason") or {})
                    self._err(f"RH task failed: {reason}")
                if status in ("SUCCESS", "COMPLETED", "DONE"):
                    return data
            except requests.exceptions.Timeout:
                continue
            except RuntimeError:
                raise
            except Exception as e:
                print(f"[RelayAPI] RH poll error: {e}")
                continue
        self._err(f"RH polling timeout after {round(time.time() - start, 1)}s")

    def _rh_image_generate(self, base_url, api_key, model, prompt, ratio, size, quality,
                           images, pbar):
        paths = API_PATHS.get("image_runninghub-/openapi/v2", {})
        has_images = len(images) > 0

        image_urls = []
        if has_images:
            for i, img in enumerate(images):
                pbar.update_absolute(15 + i * 3)
                url = self._rh_upload_image(base_url, api_key, img)
                image_urls.append(url)

        size_map = {"1K": "1k", "2K": "2k", "4K": "4k"}
        resolution = size_map.get((size or "").upper(), "2k")
        aspect_ratio = ratio if ratio and ratio != "auto" else "1:1"

        payload = {
            "prompt": prompt,
            "aspectRatio": aspect_ratio,
            "resolution": resolution,
            "quality": quality or "medium",
        }
        if image_urls:
            payload["imageUrls"] = image_urls

        if has_images:
            endpoint = paths.get("edit", f"/openapi/v2/{model}/image-to-image")
        else:
            endpoint = paths.get("create", f"/openapi/v2/{model}/text-to-image")
        url = f"{base_url}{endpoint.format(model=model)}"

        pbar.update_absolute(40)
        print(f"[RelayAPI] POST {url} (RH image, {len(images)} images, model={model})")
        resp = requests.post(
            url,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=payload,
            timeout=self.timeout,
        )
        pbar.update_absolute(50)
        if resp.status_code != 200:
            self._err(f"RH image submit error: {resp.status_code} - {resp.text[:500]}")

        result = resp.json()
        task_id = result.get("taskId") or result.get("task_id") or result.get("id")
        if not task_id:
            self._err(f"RH image: no taskId in {json.dumps(result)[:500]}")

        if result.get("status", "").upper() == "FAILED":
            self._err(f"RH image task failed immediately: {result.get('errorMessage', '')}")

        print(f"[RelayAPI] RH image task created: {task_id}")
        pbar.update_absolute(55)

        poll_data = self._rh_poll(base_url, api_key, task_id, timeout=600)
        pbar.update_absolute(85)
        return poll_data

    def _rh_extract_image(self, poll_data):
        for container in (poll_data, poll_data.get("data") or {}):
            if not isinstance(container, dict):
                continue
            for key in ("image_url", "output_url", "download_url", "file_url", "url"):
                val = container.get(key)
                if isinstance(val, dict):
                    inner = val.get("url") or val.get("download_url")
                    if isinstance(inner, str) and inner.startswith("http"):
                        return inner
                if isinstance(val, str) and val.startswith("http"):
                    return val
            output = container.get("output")
            if isinstance(output, dict):
                for k in ("url", "image_url", "download_url"):
                    v = output.get(k)
                    if isinstance(v, str) and v.startswith("http"):
                        return v
            results = container.get("results") or container.get("images") or []
            if isinstance(results, list):
                for item in results:
                    if isinstance(item, str) and item.startswith("http"):
                        return item
                    if isinstance(item, dict):
                        for k in ("url", "image_url", "download_url", "output_url"):
                            v = item.get(k)
                            if isinstance(v, str) and v.startswith("http"):
                                return v
        return None

    # ══════════════════════════════════════
    #  主入口
    # ══════════════════════════════════════
    def _resolve_model_params(self, platform, model, ratio, size):
        """把界面上的 ratio/size 收敛到当前模型真正支持的取值。

        香蕉系按"具体模型"限制（同一平台下 Lite 只出 1K、Pro 没有极端画幅）；
        其它平台仍按平台列表处理。返回 (ratio, size, profile)。
        """
        profile = get_banana_profile(model)
        if profile:
            allowed_ratios = profile["ratios"]
            allowed_sizes = profile["sizes"]
        else:
            allowed_ratios = IMAGE_RATIOS_BY_PLATFORM.get(platform, IMAGE_RATIOS_BASE)
            allowed_sizes = IMAGE_SIZES
        ratio = self._normalize_choice("ratio", ratio, allowed_ratios, "1:1")
        size_default = "2K" if "2K" in allowed_sizes else allowed_sizes[0]
        size = self._normalize_choice("size", size, allowed_sizes, size_default)
        return ratio, size, profile

    def generate_image(self, prompt, ratio, size, quality, format, moderation, seed,
                       timeout=GPT_IMAGE2_DEFAULT_TIMEOUT,
                       info="", **kwargs):
        parsed = {}
        if info and info.strip():
            try:
                parsed = json.loads(info)
            except Exception:
                pass

        try:
            api_key = self._get_api_key(parsed.get("apikey", ""))
            if not api_key:
                self._err("API key not found. Please set via Relay API Settings node.")

            raw_base = parsed.get("api_base", "")
            base_url = raw_base.strip().rstrip('/') if raw_base.strip() else get_current_base_url()
            model = parsed.get("model", "")
            api_format = parsed.get("api_format", "v1/images")
            platform = parsed.get("platform", "banana-pro")
            if platform == "gpt-image2" and api_format not in {"v1/images", "runninghub-/openapi/v2"}:
                self._err("gpt-image2 only supports v1/images or runninghub-/openapi/v2.")
            if api_format not in {"v1beta/models", "v1/chat/completions", "v1/images", "runninghub-/openapi/v2"}:
                self._err(f"Unsupported image api_format: {api_format}")
            # 香蕉系节点按"具体模型"限制画幅/尺寸（同一平台下不同模型的
            # imageConfig 能力并不一致，例如 Lite 只出 1K、Pro 没有极端画幅）。
            ratio, size, banana_profile = self._resolve_model_params(
                platform, model, ratio, size
            )
            if banana_profile:
                print(
                    f"[LLAI] banana model={model} ({banana_profile['label']}) | "
                    f"ratio={ratio} | size={size} | "
                    f"supported sizes={banana_profile['sizes']}"
                )
            if platform == "gpt-image2.5":
                quality_options = GPT_IMAGE25_C_QUALITIES if model.endswith("-c") else GPT_IMAGE25_QUALITIES
            else:
                quality_options = GPT_IMAGE2_QUALITIES
            quality_default = "medium"
            quality = self._normalize_choice("quality", quality, quality_options, quality_default)
            moderation = self._normalize_choice("moderation", moderation, GPT_IMAGE2_MODERATIONS, "low")
            request_timeout = self._normalize_timeout(timeout)
            print(f"[RelayAPI] image | {platform} | {api_format} | {base_url} | {model}")

            images = []
            for i in range(1, ALL_MAX_IMAGES + 1):
                img = kwargs.get(f"image{i}")
                if img is not None:
                    images.append(img)

            has_images = len(images) > 0

            pbar = comfy.utils.ProgressBar(100)
            pbar.update_absolute(10)
            t_total_start = time.time()

            if api_format == "runninghub-/openapi/v2":
                poll_data = self._rh_image_generate(
                    base_url, api_key, model, prompt, ratio, size, quality,
                    images, pbar,
                )
                img_url = self._rh_extract_image(poll_data)
                if not img_url:
                    self._err(f"RH image: no image URL in poll result: {json.dumps(poll_data)[:500]}")
                print(f"[RelayAPI] RH image URL: {img_url}")
                t_api = time.time() - t_total_start
                pbar.update_absolute(90)
                img_tensor = self._download_image(img_url, timeout=120)
                pbar.update_absolute(100)
                resp_json = json.dumps({"code": "success", "url": img_url})
                print(f"[RelayAPI] TIMING total={time.time()-t_total_start:.1f}s api={t_api:.1f}s")
                return (img_tensor, resp_json, img_url)

            elif platform in {"gpt-image2", "gpt-image2.5"}:
                result = self._gpt_image2_openai_generate(
                    base_url, api_key, model, prompt, ratio, size, quality, moderation,
                    images, request_timeout, pbar,
                    background=parsed.get("background", "auto"),
                    output_format=parsed.get("output_format"),
                )
            elif api_format == "v1beta/models":
                result = self._gemini_generate(
                    base_url, api_key, model, prompt, ratio, size,
                    images, seed, pbar,
                )
            elif api_format == "v1/chat/completions":
                result = self._openai_chat_image(
                    base_url, api_key, model, prompt, ratio, size,
                    images, seed, pbar,
                )
            else:
                if has_images:
                    result = self._openai_edit(
                        base_url, api_key, model, prompt, ratio, size,
                        images, seed, pbar,
                    )
                else:
                    result = self._openai_text2img(
                        base_url, api_key, model, prompt, ratio, size, seed, pbar,
                    )

            t_api = time.time() - t_total_start
            pbar.update_absolute(80)
            # Prefer b64_json when available; accept url-only relay responses too.
            img_type, img_data = self._extract_image(result)

            preserve_alpha = parsed.get("background") == "transparent"
            if img_type == "url":
                print(f"[RelayAPI] Downloading image: {img_data}")
                t_dec0 = time.time()
                download_kwargs = {
                    "timeout": max(60, self._image_result_timeout(platform, size, request_timeout)),
                }
                if preserve_alpha:
                    download_kwargs["preserve_alpha"] = True
                img_tensor = self._download_image(img_data, **download_kwargs)
                t_dec = time.time() - t_dec0
                pbar.update_absolute(100)
                resp_json = json.dumps({"code": "success", "url": img_data})
                print(f"[RelayAPI] TIMING total={time.time()-t_total_start:.1f}s api={t_api:.1f}s decode(url)={t_dec:.1f}s")
                return (img_tensor, resp_json, img_data)
            else:
                t_dec0 = time.time()
                img_tensor = self._base64_to_tensor(img_data, preserve_alpha=preserve_alpha)
                t_dec = time.time() - t_dec0
                pbar.update_absolute(100)
                resp_json = json.dumps({"code": "success", "type": "base64"})
                print(f"[RelayAPI] TIMING total={time.time()-t_total_start:.1f}s api={t_api:.1f}s decode(b64)={t_dec:.1f}s")
                return (img_tensor, resp_json, "")

        except Exception as e:
            print(f"[LLAI] image generation failed: {e}")
            raise


def _format_models(platform, api_format):
    models = FORMAT_MODELS.get(platform, {}).get(api_format, [])
    return models if models else [""]


def _plain_api_key(apikey):
    key = (apikey or "").strip()
    if key and key.isascii() and "*" not in key and "\u2022" not in key:
        return key
    return ""


class _RelayCompleteImageGenerator(RelayImageGenerator):
    PLATFORM = ""
    API_FORMAT = "v1/images"
    MODEL_DEFAULT = ""
    MODEL_LIST = [""]
    RATIO_LIST = IMAGE_RATIOS_BASE
    SIZE_LIST = IMAGE_SIZES
    MAX_IMAGES = 1
    INCLUDE_GPT_OPTIONS = False

    @classmethod
    def _input_types(cls):
        api_base_list = get_api_base_list()
        model_list = cls.MODEL_LIST if cls.MODEL_LIST else [cls.MODEL_DEFAULT]
        platform_list = getattr(cls, "PLATFORM_LIST", None) or [cls.PLATFORM]

        required = {
            "task_type": (["image"], {"default": "image"}),
            "platform": (platform_list, {"default": cls.PLATFORM}),
            "api_format": ([cls.API_FORMAT], {"default": cls.API_FORMAT}),
            "api_base": (api_base_list, {"default": api_base_list[0]}),
            "model": (model_list, {"default": cls.MODEL_DEFAULT or model_list[0]}),
            "apikey": ("STRING", {"default": ""}),
            "prompt": ("STRING", {"multiline": True}),
            "ratio": (cls.RATIO_LIST, {"default": "1:1"}),
            "size": (cls.SIZE_LIST, {"default": "2K"}),
        }
        if cls.INCLUDE_GPT_OPTIONS:
            required["quality"] = (GPT_IMAGE2_QUALITIES, {"default": "medium"})
            required["moderation"] = (GPT_IMAGE2_MODERATIONS, {"default": "low"})
        required["seed"] = ("INT", {
            "default": 0,
            "min": 0,
            "max": 0xffffffffffffffff,
            "control_after_generate": True,
        })
        if cls.INCLUDE_GPT_OPTIONS:
            required["timeout"] = ("INT", {"default": GPT_IMAGE2_DEFAULT_TIMEOUT, "min": 30, "max": 9999})

        optional = {}
        for i in range(1, cls.MAX_IMAGES + 1):
            optional[f"image{i}"] = ("IMAGE",)

        return {
            "required": required,
            "optional": optional,
            "hidden": {
                "unique_id": "UNIQUE_ID",
            },
        }

    def _build_info(self, api_base, model, apikey, unique_id, platform=None, api_format=None):
        base_url = (api_base or "").strip().rstrip("/") or get_current_base_url()
        plain_key = _plain_api_key(apikey)

        if plain_key:
            save_node_settings(unique_id, api_key=plain_key, base_url=base_url)
            real_key = plain_key
        else:
            save_node_settings(unique_id, base_url=base_url)
            real_key = get_node_api_key(unique_id) or get_config().get("api_key", "")

        return json.dumps({
            "apikey": real_key,
            "api_base": base_url,
            "model": model or self.MODEL_DEFAULT,
            "platform": platform or self.PLATFORM,
            "api_format": api_format or self.API_FORMAT,
            "task_type": "image",
        })

    def generate_complete_image(self, task_type, platform, api_format, api_base,
                                model, apikey, prompt, ratio, size, seed,
                                quality="medium", moderation="low",
                                timeout=GPT_IMAGE2_DEFAULT_TIMEOUT,
                                unique_id=None, **kwargs):
        transparent = kwargs.pop("透明底开关", kwargs.pop("transparent", False))
        info = self._build_info(api_base, model, apikey, unique_id, platform, api_format)
        if not json.loads(info).get("apikey"):
            self._err("API key not found. Please set apikey on this complete image node.")
        info_data = json.loads(info)
        if transparent:
            info_data["background"] = "transparent"
            info_data["output_format"] = "png"
        return self.generate_image(
            prompt=prompt,
            ratio=ratio,
            size=size,
            quality=quality,
            format="png" if transparent else "jpeg",
            moderation=moderation,
            seed=seed,
            timeout=timeout,
            info=json.dumps(info_data),
            **kwargs,
        )


class RelayGPTImage2Generator(_RelayCompleteImageGenerator):
    PLATFORM = "gpt-image2"
    API_FORMAT = "v1/images"
    MODEL_DEFAULT = "gpt-image-2"
    MODEL_LIST = _format_models(PLATFORM, API_FORMAT)
    RATIO_LIST = GPT_IMAGE2_RATIOS
    MAX_IMAGES = GPT_IMAGE2_MAX_IMAGES
    INCLUDE_GPT_OPTIONS = True

    @classmethod
    def INPUT_TYPES(cls):
        inputs = cls._input_types()
        inputs["required"]["透明底开关"] = ("BOOLEAN", {"default": False})
        return inputs

    RETURN_TYPES = ("IMAGE", "STRING", "STRING")
    RETURN_NAMES = ("image", "response", "image_url")
    FUNCTION = "generate_complete_image"
    CATEGORY = "ComfyUI_LLAI_API"


class LLGPTImage2TransparentGenerator(RelayGPTImage2Generator):
    """GPT Image 2 node with an optional transparent-background request."""

    FIXED_API_BASE = "https://cn.llai.xin"

    @classmethod
    def INPUT_TYPES(cls):
        inputs = super().INPUT_TYPES()
        inputs["required"].pop("api_base", None)
        inputs["required"]["透明底开关"] = ("BOOLEAN", {"default": False})
        return inputs

    def generate_complete_image(self, task_type, platform, api_format, model, apikey,
                                prompt, ratio, size, seed, quality="medium",
                                moderation="low", timeout=GPT_IMAGE2_DEFAULT_TIMEOUT,
                                transparent=False, unique_id=None, **kwargs):
        # The visible widget is named in Chinese; accept the old internal
        # keyword as a compatibility fallback for already-created workflows.
        transparent = kwargs.pop("透明底开关", transparent)
        info = self._build_info(
            self.FIXED_API_BASE, model, apikey, unique_id,
            self.PLATFORM, self.API_FORMAT,
        )
        if not json.loads(info).get("apikey"):
            self._err("API key not found. Please set apikey on this complete image node.")

        parsed = json.loads(info)
        parsed["background"] = "transparent" if transparent else "auto"
        parsed["output_format"] = "png" if transparent else None
        return self.generate_image(
            prompt=prompt,
            ratio=ratio,
            size=size,
            quality=quality,
            format="png" if transparent else "jpeg",
            moderation=moderation,
            seed=seed,
            timeout=timeout,
            info=json.dumps(parsed),
            **kwargs,
        )


class LLGPTImage25Generator(_RelayCompleteImageGenerator):
    """GPT Image 2.5 完整节点，固定调用 cn.llai.xin 且隐藏 API 地址。"""

    PLATFORM = "gpt-image2.5"
    API_FORMAT = "v1/images"
    MODEL_DEFAULT = "gpt-image-2.5-sunburst"
    MODEL_LIST = [
        "gpt-image-2.5-sunburst",
        "gpt-image-2.5-flare",
        "gpt-image-2.5-sunburst-c",
        "gpt-image-2.5-flare-c",
    ]
    RATIO_LIST = GPT_IMAGE2_RATIOS
    MAX_IMAGES = GPT_IMAGE2_MAX_IMAGES
    INCLUDE_GPT_OPTIONS = True
    FIXED_API_BASE = "https://cn.llai.xin"

    @classmethod
    def INPUT_TYPES(cls):
        inputs = cls._input_types()
        # The endpoint is fixed by this node; do not expose the generic base
        # selector that is present on the legacy complete image node.
        inputs["required"].pop("api_base", None)
        inputs["required"]["quality"] = (GPT_IMAGE25_QUALITIES, {"default": "medium"})
        # GPT Image 2.5 uses the service defaults for moderation and the
        # screenshot-style node does not expose a separate moderation widget.
        inputs["required"].pop("moderation", None)
        inputs["required"]["透明底开关"] = ("BOOLEAN", {"default": False})
        return inputs

    RETURN_TYPES = ("IMAGE", "STRING", "STRING")
    RETURN_NAMES = ("image", "response", "image_url")
    FUNCTION = "generate_complete_image"
    CATEGORY = "ComfyUI_LLAI_API"

    def generate_complete_image(
        self,
        task_type,
        platform,
        api_format,
        model,
        apikey,
        prompt,
        ratio,
        size,
        seed,
        quality="medium",
        timeout=GPT_IMAGE2_DEFAULT_TIMEOUT,
        transparent=False,
        unique_id=None,
        **kwargs,
    ):
        _ = task_type
        _ = platform
        _ = api_format
        transparent = kwargs.pop("透明底开关", transparent)
        info = self._build_info(
            self.FIXED_API_BASE,
            model,
            apikey,
            unique_id,
            self.PLATFORM,
            self.API_FORMAT,
        )
        if not json.loads(info).get("apikey"):
            self._err("API key not found. Please set apikey on this complete image node.")
        info_data = json.loads(info)
        if transparent:
            info_data["background"] = "transparent"
            info_data["output_format"] = "png"
        return self.generate_image(
            prompt=prompt,
            ratio=ratio,
            size=size,
            quality=quality,
            format="png" if transparent else "jpeg",
            moderation="low",
            seed=seed,
            timeout=timeout,
            info=json.dumps(info_data),
            **kwargs,
        )


class RelayBanana2ImageGenerator(_RelayCompleteImageGenerator):
    """LL-Banana-image：平台全部香蕉系模型，画幅/分辨率随模型自动匹配。"""

    PLATFORM = "banana-2"
    API_FORMAT = "v1beta/models"
    MODEL_DEFAULT = "gemini-nano-banana-2.1"
    PLATFORM_LIST = ["banana-2", "banana-pro"]
    MODEL_LIST = BANANA_MODEL_IDS
    RATIO_LIST = BANANA_RATIOS_ALL
    SIZE_LIST = BANANA_SIZES_ALL
    MAX_IMAGES = FLASH_MAX_IMAGES
    INCLUDE_GPT_OPTIONS = False
    # 香蕉模型只走 cn.llai.xin；api_base 下拉只保留这一项，旧工作流里保存的
    # 其它地址也会在 _build_info 里被纠正，避免请求发到别的站。
    FIXED_API_BASE = "https://cn.llai.xin"

    @classmethod
    def INPUT_TYPES(cls):
        inputs = cls._input_types()
        inputs["required"]["api_base"] = (
            [cls.FIXED_API_BASE],
            {"default": cls.FIXED_API_BASE},
        )
        return inputs

    def _build_info(self, api_base, model, apikey, unique_id, platform=None, api_format=None):
        saved_base = (api_base or "").strip().rstrip("/")
        if saved_base and saved_base != self.FIXED_API_BASE:
            print(
                f"[LLAI] LL-Banana-image 固定使用 {self.FIXED_API_BASE}，"
                f"已忽略工作流里的 {saved_base}"
            )
        return super()._build_info(
            self.FIXED_API_BASE,
            model,
            apikey,
            unique_id,
            platform or self.PLATFORM,
            api_format or self.API_FORMAT,
        )

    RETURN_TYPES = ("IMAGE", "STRING", "STRING")
    RETURN_NAMES = ("image", "response", "image_url")
    FUNCTION = "generate_complete_image"
    CATEGORY = "ComfyUI_LLAI_API"


class LLGeminiNanoBanana3(RelayImageGenerator):
    """专用 Nano Banana 3 节点，只调用 gemini-nano-banana-3。"""

    FIXED_API_BASE = "https://cn.llai.xin"
    MODEL = NANO_BANANA3_MODEL

    @classmethod
    def INPUT_TYPES(cls):
        optional = {}
        for i in range(1, NANO_BANANA3_MAX_IMAGES + 1):
            optional[f"image{i}"] = ("IMAGE",)
        # Append the new widget so old workflows keep their saved widget indices.
        optional["layer_count"] = ("INT", {
            "default": 4, "min": NANO_BANANA3_LAYER_COUNT_MIN,
            "max": NANO_BANANA3_LAYER_COUNT_MAX, "step": 1,
            "tooltip": "分层总数（含背景层），范围 3～6。以此数量为准；模型不保证严格遵循，返回数量会核对提示，不自动重试。",
        })

        return {
            "required": {
                "apikey": ("STRING", {"default": ""}),
                "prompt": ("STRING", {"default": "", "multiline": True}),
                "feature_mode": (NANO_BANANA3_FEATURE_MODE_CHOICES, {"default": "生图"}),
                "ratio": (NANO_BANANA3_RATIOS, {"default": "1:1"}),
                "size": (NANO_BANANA3_SIZES, {"default": "2K"}),
                "custom_width": ("INT", {"default": 1024, "min": 1, "max": 16384, "step": 8}),
                "custom_height": ("INT", {"default": 1024, "min": 1, "max": 16384, "step": 8}),
                "thinking_level": (NANO_BANANA3_THINKING_LEVELS, {"default": "medium"}),
                "background": (NANO_BANANA3_BACKGROUNDS, {"default": "auto"}),
                "output_format": (NANO_BANANA3_OUTPUT_FORMATS, {"default": "auto"}),
                "response_format": (NANO_BANANA3_RESPONSE_FORMATS, {"default": "base64"}),
                "use_search": ("BOOLEAN", {"default": False}),
                "search_type": (NANO_BANANA3_SEARCH_TYPES, {"default": "网页搜索"}),
                "timeout": ("INT", {"default": 900, "min": 30, "max": 9999}),
                "api_base": ([cls.FIXED_API_BASE], {"default": cls.FIXED_API_BASE, "tooltip": "当前节点固定使用此 API 地址"}),
            },
            "optional": optional,
            "hidden": {
                "unique_id": "UNIQUE_ID",
            },
        }

    # Keep retired SVG output slots empty so saved workflow links do not shift.
    RETURN_TYPES = ("IMAGE", "STRING", "STRING", "STRING", "STRING", "SVG", "LLAI_MEDIA")
    RETURN_NAMES = ("image", "response", "image_url", "svg_path", "svg_text", "svg", "media")
    FUNCTION = "generate_nano_banana3"
    CATEGORY = "ComfyUI_LLAI_API"

    def _get_saved_or_widget_key(self, apikey, unique_id):
        plain_key = _plain_api_key(apikey)
        if plain_key:
            save_node_settings(unique_id, api_key=plain_key, base_url=self.FIXED_API_BASE)
            return plain_key

        save_node_settings(unique_id, base_url=self.FIXED_API_BASE)
        return get_node_api_key(unique_id) or get_config().get("api_key", "")

    def generate_nano_banana3(self, apikey, prompt, feature_mode, ratio, size,
                              custom_width, custom_height, thinking_level,
                              background, output_format, response_format,
                              use_search, search_type, timeout=900,
                              api_base=FIXED_API_BASE, unique_id=None, layer_count=4, **kwargs):
        api_key = self._get_saved_or_widget_key(apikey, unique_id)
        if not api_key:
            self._err("API key not found. Please set apikey on LL-gemini-nano-banana-3.")

        images = []
        for i in range(1, NANO_BANANA3_MAX_IMAGES + 1):
            img = kwargs.get(f"image{i}")
            if img is not None:
                images.append(img)

        pbar = comfy.utils.ProgressBar(100)
        pbar.update_absolute(10)
        t_total_start = time.time()
        result = self._nano_banana3_generate(
            self.FIXED_API_BASE,
            api_key,
            prompt,
            ratio,
            size,
            images,
            pbar,
            feature_mode=feature_mode,
            thinking_level=thinking_level,
            background=background,
            output_format=output_format,
            response_format=response_format,
            use_search=use_search,
            timeout=timeout,
            custom_width=custom_width,
            custom_height=custom_height,
            search_type=search_type,
            layer_count=layer_count,
        )

        options = result.get("_nano_banana3_options", {})
        preserve_alpha = (
            options.get("background") == "transparent"
            or options.get("output_format") == "png"
            or options.get("feature_mode") in {
                "transparent_png",
                "layer_decomposition",
                "object_segmentation",
                "direct_upscale",
            }
        )

        tensors = []
        urls = []
        for img_type, img_data in self._extract_images(result):
            if img_type == "url":
                urls.append(img_data)
                tensors.append(self._download_image(
                    img_data,
                    timeout=max(120, options.get("timeout", 900)),
                    preserve_alpha=preserve_alpha,
                ))
            else:
                tensors.append(self._base64_to_tensor(img_data, preserve_alpha=preserve_alpha))

        if not tensors:
            self._err(f"Nano Banana 3 响应里没有可解码位图: {json.dumps(result, ensure_ascii=False)[:800]}")

        try:
            img_tensor = tensors[0] if len(tensors) == 1 else torch.cat(tensors, dim=0)
        except Exception as exc:
            self._err(f"Nano Banana 3 返回了多张不同尺寸/通道的图片，无法合并为 IMAGE 批次: {exc}")

        pbar.update_absolute(100)
        layer_status = None
        if options.get("feature_mode") == "layer_decomposition" and options.get("layer_count") is not None:
            requested = options["layer_count"]
            actual = len(tensors)
            matched = actual == requested
            message = f"分层结果：要求 {requested} 层，实际返回 {actual} 层（含背景层）。"
            if not matched:
                message += "模型未遵循层数要求；已保留实际图片，未自动重试或复制补层。"
                print(f"[LLAI] WARNING: {message}")
            layer_status = {"requested": requested, "actual": actual, "matched": matched, "message": message}
        resp_json = json.dumps({
            "code": "layer_count_mismatch" if layer_status and not layer_status["matched"] else "success",
            "model": self.MODEL,
            "feature_mode": options.get("feature_mode", feature_mode),
            "image_count": len(tensors),
            "response_format": "url" if urls else "base64",
            "urls": urls,
            "svg_path": "",
            "has_svg": False,
            "mime_summary": self._media_mime_summary(result),
            "options": options,
            **({"layer_count_check": layer_status} if layer_status is not None else {}),
        }, ensure_ascii=False)
        print(f"[LLAI] Nano Banana 3 TIMING total={time.time()-t_total_start:.1f}s images={len(tensors)}")
        outputs = (img_tensor, resp_json, urls[0] if urls else "", "", "", None, {})
        if layer_status is not None:
            return {"ui": {"llai_layer_count": [layer_status]}, "result": outputs}
        return outputs
