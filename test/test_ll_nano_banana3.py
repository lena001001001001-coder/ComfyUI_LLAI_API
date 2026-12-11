"""Offline Nano Banana 3 regressions without starting the ComfyUI server."""
import base64
import importlib.util
from io import BytesIO
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import Mock, patch

import torch
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


def load_node():
    package = "llai_nano3_test"
    modules = {name: types.ModuleType(name) for name in (package, "comfy", "comfy.utils")}
    modules[package].__path__ = [str(ROOT)]
    modules["comfy"].utils = modules["comfy.utils"]
    modules["comfy.utils"].ProgressBar = lambda _total: Mock()
    with patch.dict(sys.modules, modules):
        for filename in ("config", "utils", "nodes_image_generator"):
            name = package + "." + filename
            spec = importlib.util.spec_from_file_location(name, ROOT / (filename + ".py"))
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)
    return module


N = load_node()


class NanoBanana3Tests(unittest.TestCase):
    def setUp(self):
        self.node = N.LLGeminiNanoBanana3()
        self.image = torch.zeros((1, 24, 32, 3))

    def test_remaining_modes_and_inputs(self):
        inputs = self.node.INPUT_TYPES()
        self.assertEqual(inputs["required"]["feature_mode"][0], [
            "生图", "图像分层", "抠图", "联网生成", "图像放大",
        ])
        self.assertNotIn("mask", inputs["optional"])
        self.assertEqual(len(inputs["optional"]), 14)

    def test_cutout_label_preserves_options_and_legacy_alias(self):
        options = [self.node._normalize_nano_banana3_options(
            label, "16:9", "2K", "high", "auto", "auto", "base64", False, 30,
            [self.image],
        ) for label in ("抠图", "对象分割", "object_segmentation")]
        self.assertEqual(options[0], options[1])
        self.assertEqual(options[0], options[2])
        self.assertEqual(options[0]["feature_mode"], "object_segmentation")
        self.assertEqual(options[0]["background"], "transparent")
        self.assertEqual(options[0]["output_format"], "png")

    def test_renamed_modes_preserve_normalized_options(self):
        for current, legacy, internal in [
            ("生图", "标准生成", "standard"),
            ("图像分层", "图层分解", "layer_decomposition"),
            ("图像放大", "直接放大", "direct_upscale"),
        ]:
            with self.subTest(mode=current):
                options = [self.node._normalize_nano_banana3_options(
                    label, "16:9", "2K", "high", "auto", "auto", "base64", False, 30,
                    [self.image],
                ) for label in (current, legacy, internal)]
                self.assertEqual(options[0], options[1])
                self.assertEqual(options[0], options[2])

    def test_retired_modes_fail_before_http(self):
        for mode in ("SVG图层", "svg_layering", "遮罩编辑", "binary_mask_edit"):
            with self.subTest(mode=mode), patch.object(N.requests, "post") as post:
                with self.assertRaisesRegex(RuntimeError, "已移除"):
                    self.node._nano_banana3_generate(
                        self.node.FIXED_API_BASE, "test-key", "poster", "1:1", "2K",
                        [self.image], Mock(), feature_mode=mode,
                    )
                post.assert_not_called()

    def test_all_remaining_payloads(self):
        for mode in N.NANO_BANANA3_FEATURE_MODES:
            with self.subTest(mode=mode):
                options = self.node._normalize_nano_banana3_options(
                    mode, "16:9", "8K", "high", "auto", "auto", "url", False, 30,
                    [self.image], search_type="网页+图片",
                )
                payload = self.node._nano_banana3_payload(
                    "poster", options["ratio"], options["size"], [self.image],
                    options["feature_mode"], options["thinking_level"], options["background"],
                    options["output_format"], options["response_format"], options["use_search"],
                    search_types=options["search_types"],
                )
                config = payload["generationConfig"]
                self.assertEqual(config["imageConfig"]["imageSize"], "8K")
                self.assertEqual(payload["response_format"], "url")
                self.assertNotIn("imageMetadata", json.dumps(payload))
                if mode == "direct_upscale":
                    self.assertEqual(config["imageConfig"]["task"], "UPSCALE")
                    self.assertNotIn("aspectRatio", config["imageConfig"])
                    self.assertNotIn("thinkingConfig", config)
                    self.assertTrue(all("text" not in p for p in payload["contents"][0]["parts"]))
                else:
                    self.assertNotIn("task", config["imageConfig"])
                    self.assertEqual(config["imageConfig"]["aspectRatio"], "16:9")
                    self.assertEqual(config["thinkingConfig"]["thinkingLevel"], "HIGH")
                if mode in {"transparent_png", "object_segmentation"}:
                    self.assertEqual(config["imageConfig"]["background"], "TRANSPARENT")
                if mode in {"transparent_png", "object_segmentation", "layer_decomposition", "direct_upscale"}:
                    self.assertEqual(config["imageConfig"]["imageOutputOptions"]["mimeType"], "image/png")
                self.assertEqual("tools" in payload, mode == "search_grounded")

    def test_raster_generation_and_legacy_output_slots(self):
        buf = BytesIO()
        Image.new("RGBA", (32, 24), (255, 0, 0, 128)).save(buf, format="PNG")
        raw = {"candidates": [{"content": {"parts": [{"inlineData": {
            "mimeType": "image/png", "data": base64.b64encode(buf.getvalue()).decode("ascii"),
        }}]}}]}
        response = Mock(status_code=200, json=lambda: raw)
        with patch.object(self.node, "_get_saved_or_widget_key", return_value="test-key"), \
                patch.object(N.requests, "post", return_value=response) as post:
            result = self.node.generate_nano_banana3(
                "", "poster", "透明PNG", "1:1", "2K", 1024, 1024, "medium",
                "auto", "auto", "base64", False, "网页搜索",
            )
        self.assertEqual(tuple(result[0].shape), (1, 24, 32, 4))
        self.assertEqual(result[3:], ("", "", None, {}))
        self.assertEqual(len(result), len(self.node.RETURN_TYPES))
        self.assertFalse(json.loads(result[1])["has_svg"])
        self.assertEqual(post.call_args.args[0],
                         "https://cn.llai.xin/v1beta/models/gemini-nano-banana-3:generateContent")


if __name__ == "__main__":
    unittest.main()
