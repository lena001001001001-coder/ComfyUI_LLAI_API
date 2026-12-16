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
        self.assertEqual(len([name for name in inputs["optional"] if name.startswith("image")]), 14)
        self.assertEqual(list(inputs["optional"])[-1], "layer_count")
        self.assertEqual(inputs["optional"]["layer_count"][1]["default"], 4)
        self.assertEqual(inputs["optional"]["layer_count"][1]["min"], 3)
        self.assertEqual(inputs["optional"]["layer_count"][1]["max"], 6)
        self.assertEqual(inputs["required"]["api_base"][0], ["https://cn.llai.xin"])
        self.assertEqual(inputs["required"]["api_base"][1]["default"], "https://cn.llai.xin")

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

    def test_layer_payload_matches_ps_plugin_contract(self):
        for count in (3, 4, 5, 6):
            with self.subTest(count=count):
                options = self.node._normalize_nano_banana3_options(
                    "图像分层", "auto", "2K", "medium", "transparent", "jpeg", "base64", True, 900,
                    [self.image], layer_count=count,
                )
                self.assertEqual(options["layer_count"], count)
                self.assertEqual(options["background"], "auto")
                self.assertEqual(options["output_format"], "png")
                self.assertFalse(options["use_search"])
                payload = self.node._nano_banana3_payload(
                    "把海报分六层，保留文字", options["ratio"], options["size"], [self.image],
                    options["feature_mode"], options["thinking_level"], options["background"],
                    options["output_format"], options["response_format"], options["use_search"],
                    layer_count=options["layer_count"],
                )
                parts = payload["contents"][0]["parts"]
                self.assertTrue(parts[0]["text"].startswith(
                    f"Decompose the provided image into {count} separate full-canvas registered PNG layers"))
                self.assertIn("inpainted background as the first image", parts[0]["text"])
                self.assertIn("transparent RGBA foreground", parts[0]["text"])
                self.assertIn("把海报分六层，保留文字", parts[0]["text"])
                self.assertIn(f"exactly {count} separate image parts", parts[0]["text"])
                self.assertIn("inline_data", parts[1])
                config = payload["generationConfig"]
                self.assertEqual(config["responseModalities"], ["IMAGE"])
                self.assertEqual(config["thinkingConfig"], {"thinkingLevel": "MEDIUM"})
                self.assertEqual(config["imageConfig"], {
                    "imageSize": "2K", "background": "AUTO", "imageOutputOptions": {"mimeType": "image/png"},
                })
                self.assertNotIn("tools", payload)
                self.assertNotIn("layer_count", config["imageConfig"])
                self.assertNotIn("num_layers", config["imageConfig"])

    def test_layer_inputs_rejected_before_billable_post(self):
        for count in (0, 2, 7, -1, 4.5, True, "invalid"):
            with self.subTest(count=count), patch.object(N.requests, "post") as post:
                with self.assertRaisesRegex(RuntimeError, "分层数量"):
                    self.node._nano_banana3_generate(
                        self.node.FIXED_API_BASE, "test-key", "poster", "auto", "2K",
                        [self.image], Mock(), feature_mode="图像分层", layer_count=count,
                    )
                post.assert_not_called()
        with patch.object(N.requests, "post") as post:
            with self.assertRaisesRegex(RuntimeError, "参考图"):
                self.node._nano_banana3_generate(
                    self.node.FIXED_API_BASE, "test-key", "poster", "auto", "2K",
                    [], Mock(), feature_mode="图像分层", layer_count=6,
                )
            post.assert_not_called()

    def test_layer_count_checks_preserve_all_images_and_order(self):
        for actual in (5, 6, 7):
            with self.subTest(actual=actual):
                parts = []
                for index in range(actual):
                    buf = BytesIO()
                    Image.new("RGBA", (32, 24), (index * 30, 0, 0, 255 if index == 0 else 128)).save(buf, format="PNG")
                    parts.append({"inlineData": {"mimeType": "image/png", "data": base64.b64encode(buf.getvalue()).decode("ascii")}})
                response = Mock(status_code=200, json=lambda: {"candidates": [{"content": {"parts": parts}}]})
                with patch.object(self.node, "_get_saved_or_widget_key", return_value="test-key"), \
                        patch.object(N.requests, "post", return_value=response) as post:
                    result = self.node.generate_nano_banana3(
                        "", "分六层", "图像分层", "auto", "2K", 1024, 1024, "medium",
                        "transparent", "jpeg", "base64", True, "网页搜索", layer_count=6, image1=self.image,
                    )
                post.assert_called_once()
                outputs = result["result"]
                self.assertEqual(tuple(outputs[0].shape), (actual, 24, 32, 4))
                self.assertTrue(torch.allclose(outputs[0][:, 0, 0, 0], torch.tensor([i * 30 / 255 for i in range(actual)])))
                self.assertEqual(outputs[3:], ("", "", None, {}))
                check = result["ui"]["llai_layer_count"][0]
                self.assertEqual(check["requested"], 6)
                self.assertEqual(check["actual"], actual)
                self.assertEqual(check["matched"], actual == 6)
                metadata = json.loads(outputs[1])
                self.assertEqual(metadata["code"], "success" if actual == 6 else "layer_count_mismatch")
                self.assertEqual(metadata["layer_count_check"], check)
                self.assertIn("6 separate full-canvas", post.call_args.kwargs["json"]["contents"][0]["parts"][0]["text"])

    def test_non_layer_modes_ignore_count(self):
        for mode in ("生图", "抠图", "联网生成", "图像放大"):
            options = self.node._normalize_nano_banana3_options(
                mode, "auto", "2K", "medium", "auto", "auto", "base64", False, 900,
                [self.image], layer_count=6,
            )
            self.assertNotIn("layer_count", options)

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
