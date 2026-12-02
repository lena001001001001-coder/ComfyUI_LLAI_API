"""GPT Image 2.6离线契约、媒体原文件与预览测试，不调用付费接口。"""
import ast
import base64
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch
from urllib3.exceptions import MaxRetryError, NewConnectionError, ProxyError as UrllibProxyError

import torch
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]

# Load the installed native value class without booting ComfyUI's server/GPU stack.
svg_spec = importlib.util.spec_from_file_location(
    "llai_native_svg_test", ROOT.parents[1] / "comfy_api/latest/_util/image_types.py")
svg_module = importlib.util.module_from_spec(svg_spec)
svg_spec.loader.exec_module(svg_module)
NativeSVG = svg_module.SVG


def load_node():
    package = "llai_image26_test"
    modules = {name: types.ModuleType(name) for name in (package, "comfy", "comfy.utils", "folder_paths")}
    modules[package].__path__ = [str(ROOT)]
    modules["comfy"].utils = modules["comfy.utils"]
    modules["folder_paths"].get_output_directory = lambda: tempfile.gettempdir()
    with patch.dict(sys.modules, modules):
        for filename in ("config", "utils", "nodes_image_generator", "nodes_ll_gpt_image26"):
            name = package + "." + filename
            spec = importlib.util.spec_from_file_location(name, ROOT / (filename + ".py"))
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)
    return module


N = load_node()
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="32" height="24"><rect width="32" height="24" fill="red"/></svg>'


def media_bytes(fmt="PNG"):
    buf = io.BytesIO()
    image = Image.new("RGBA", (32, 24), (255, 0, 0, 128))
    options = {}
    if fmt == "GIF":
        options = dict(save_all=True, append_images=[Image.new("RGBA", (32, 24), "blue")], duration=[120, 240], loop=0)
    image.save(buf, format=fmt, **options)
    return buf.getvalue()


def response(payload, status=200):
    return Mock(status_code=status, text=json.dumps(payload), json=lambda: payload)


def refused_proxy():
    refused = NewConnectionError(None, "Failed to establish a new connection: [WinError 10061] 连接被拒绝")
    return N.requests.exceptions.ProxyError(MaxRetryError(
        None, "/v1/images/generations", UrllibProxyError("Cannot connect to proxy.", refused)))


class Image26Tests(unittest.TestCase):
    def setUp(self):
        self.node = N.LLGPTImage26Generator()
        self.image = torch.zeros((1, 24, 32, 3))

    def prepare(self, **changes):
        args = dict(model=self.node.MODEL_DEFAULT, prompt="一只猫", generation_mode="原图", ratio="1:1",
                    size="1K", quality="medium", complexity="平台默认", transparent=False,
                    frame_count=9, frame_duration_ms=200, svg_model="gpt-6-luna", svg_reasoning="low", images=[])
        args.update(changes)
        return self.node._prepare(**args)

    def test_registration_and_choices(self):
        tree = ast.parse((ROOT / "__init__.py").read_text("utf-8-sig"))
        mappings = {n.targets[0].id: n.value for n in tree.body if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)}
        display = ast.literal_eval(mappings["NODE_DISPLAY_NAME_MAPPINGS"])
        self.assertEqual(display["LLGPTImage26Generator"], "LL GPT Image 2.6")
        registered = dict(zip([ast.literal_eval(k) for k in mappings["NODE_CLASS_MAPPINGS"].keys], mappings["NODE_CLASS_MAPPINGS"].values))
        self.assertEqual(registered["LLGPTImage26Generator"].id, "LLGPTImage26Generator")
        inputs = self.node.INPUT_TYPES()
        self.assertEqual(len(inputs["required"]["model"][0]), 4)
        self.assertEqual(inputs["required"]["generation_mode"][0], ["原图", "GIF", "SVG"])
        self.assertEqual(len(inputs["optional"]), 16)
        self.assertNotIn("api_base", inputs["required"])
        self.assertEqual(self.node.RETURN_TYPES, ("IMAGE", "STRING", "STRING", "STRING", "STRING", "SVG", "LLAI_MEDIA"))
        self.assertEqual(self.node.RETURN_NAMES, ("image", "response", "image_url", "file_path", "svg_text", "svg", "media"))

    def test_all_ratios_and_sizes_obey_platform_limits(self):
        for ratio in N.CN_GPT_IMAGE26_RATIOS:
            for size in N.CN_GPT_IMAGE26_SIZES:
                with self.subTest(ratio=ratio, size=size):
                    value = self.node.resolve_size(ratio, size, [])
                    if size == "auto":
                        self.assertEqual(value, "auto")
                        continue
                    w, h = map(int, value.split("x"))
                    self.assertEqual(w % 16, 0)
                    self.assertEqual(h % 16, 0)
                    self.assertLessEqual(max(w, h), 3840)
                    self.assertTrue(1/3 <= w/h <= 3)
                    self.assertTrue(655360 <= w*h <= 8294400)
                    if ratio != "auto":
                        rw, rh = map(int, ratio.split(":"))
                        self.assertLess(abs(w/h / (rw/rh) - 1), .025)
        self.assertEqual(self.node.resolve_size("1:1", "1K", []), "1024x1024")
        self.assertEqual(self.node.resolve_size("16:9", "4K", []), "3840x2160")
        self.assertEqual(self.node.resolve_size("auto", "1K", [Image.new("RGB", (30, 20))]), "1536x1024")

    def test_all_models_and_modes_payload(self):
        for model in self.node.MODEL_LIST:
            for mode in self.node.MODES:
                p = self.prepare(model=model, generation_mode=mode, quality="max", transparent=True)
                self.assertEqual(p["model"], model)
                self.assertEqual(p["n"], 1)
                self.assertNotIn("seed", p)
                self.assertNotIn("moderation", p)
                self.assertEqual("frame_count" in p, mode == "GIF")
                self.assertEqual("svg" in p, mode == "SVG")
                self.assertEqual("background" in p, mode == "原图")
        self.assertEqual(self.prepare(model="gpt-image-2.6-flare-C")["model"], "gpt-image-2.6-flare-c")
        self.assertEqual(self.prepare(generation_mode="GIF", frame_duration_ms=205)["frame_duration_ms"], 210)
        self.assertEqual(self.prepare(generation_mode="SVG")["svg"], {"model": "gpt-6-luna", "reasoning": {"effort": "low"}})

    def test_invalid_inputs_rejected_before_request(self):
        for change in (dict(model="other"), dict(prompt=""), dict(prompt="x"*32001),
                       dict(ratio="4:1"), dict(size="8K"), dict(generation_mode="GIF", frame_count=17),
                       dict(generation_mode="GIF", frame_duration_ms=19),
                       dict(generation_mode="SVG", svg_model=""),
                       dict(generation_mode="SVG", images=[Image.new("RGB", (32,24))])):
            with self.subTest(change=list(change)), patch.object(N.requests, "post") as post:
                with self.assertRaises(ValueError): self.prepare(**change)
                post.assert_not_called()
        with patch.object(N.requests, "post") as post:
            with self.assertRaises(ValueError):
                self.node.generate(model=self.node.MODEL_DEFAULT, apikey="test-key", prompt="cat", image1=self.image.repeat(17, 1, 1, 1))
            post.assert_not_called()

    def test_submit_generation_and_edit_contract(self):
        for mode in ("原图", "GIF"):
            for images in ([], [Image.new("RGB", (32,24)), Image.new("RGB", (32,24))]):
                p = self.prepare(generation_mode=mode, images=images)
                with patch.object(N.requests, "post", return_value=response({"data": []})) as post:
                    self.node._submit(p, images, "test-key", 45)
                    call = post.call_args
                    self.assertEqual(call.args[0], "https://cn.llai.xin/v1/images/" + ("edits" if images else "generations"))
                    self.assertFalse(call.kwargs["allow_redirects"])
                    if images:
                        self.assertEqual([f[0] for f in call.kwargs["files"]], ["image", "image"])
                        self.assertEqual(call.kwargs["data"]["n"], "1")
                    else: self.assertEqual(call.kwargs["json"], p)

    def test_error_no_resubmit_and_key_redacted(self):
        with patch.object(N.requests, "post", return_value=response({"error": "test-key blocked"}, 403)) as post:
            with self.assertRaises(RuntimeError) as error:
                self.node._submit(self.prepare(), [], "test-key", 30)
            self.assertNotIn("test-key", str(error.exception))
            self.assertEqual(post.call_count, 1)

    def test_refused_proxy_uses_direct_once_for_create_and_edit(self):
        for images in ([], [Image.new("RGB", (32, 24))]):
            with self.subTest(edit=bool(images)), \
                 patch.object(N.requests, "post", side_effect=refused_proxy()) as post, \
                 patch.object(N.requests, "Session") as factory:
                direct = factory.return_value.__enter__.return_value
                direct.request.return_value = response({"data": [{"url": "https://example.test/a.png"}]})
                result = self.node._submit(self.prepare(), images, "test-key", 30)
                self.assertTrue(result["data"])
                self.assertFalse(direct.trust_env)
                self.assertEqual(post.call_count, 1)
                self.assertEqual(direct.request.call_count, 1)
                self.assertEqual(direct.request.call_args.args, ("POST", post.call_args.args[0]))
                self.assertEqual(direct.request.call_args.kwargs, post.call_args.kwargs)
                self.assertNotEqual(direct.request.call_args.kwargs.get("verify"), False)
                self.assertFalse(direct.request.call_args.kwargs["allow_redirects"])

    def test_uncertain_network_failure_does_not_resubmit(self):
        errors = [N.requests.exceptions.ReadTimeout("timeout"),
                  N.requests.exceptions.ConnectionError("connection reset"),
                  N.requests.exceptions.SSLError("certificate error"),
                  N.requests.exceptions.ProxyError("Tunnel connection failed: 407"),
                  N.requests.exceptions.ProxyError("connection lost after send")]
        for error in errors:
            with self.subTest(error=type(error).__name__), \
                 patch.object(N.requests, "post", side_effect=error) as post, \
                 patch.object(N.requests, "Session") as factory:
                with self.assertRaises(RuntimeError) as raised:
                    self.node._submit(self.prepare(), [], "test-key", 30)
                self.assertIn(type(error).__name__, str(raised.exception))
                self.assertEqual(post.call_count, 1)
                factory.assert_not_called()

    def test_failed_direct_attempt_stops(self):
        with patch.object(N.requests, "post", side_effect=refused_proxy()) as post, \
             patch.object(N.requests, "Session") as factory:
            direct = factory.return_value.__enter__.return_value
            direct.request.side_effect = N.requests.exceptions.ReadTimeout("unknown outcome")
            with self.assertRaisesRegex(RuntimeError, "ReadTimeout"):
                self.node._submit(self.prepare(), [], "test-key", 30)
            self.assertEqual(post.call_count, 1)
            self.assertEqual(direct.request.call_count, 1)

    def test_media_download_refused_proxy_without_authorization(self):
        with patch.object(N.requests, "get", side_effect=refused_proxy()) as get, \
             patch.object(N.requests, "Session") as factory:
            direct = factory.return_value.__enter__.return_value
            direct.request.return_value = Mock(content=b"downloaded")
            self.assertEqual(self.node._read_media("url", "https://example.test/a.gif", 30), b"downloaded")
            self.assertFalse(direct.trust_env)
            self.assertNotIn("headers", direct.request.call_args.kwargs)
            self.assertEqual(get.call_count, 1)
            self.assertEqual(direct.request.call_count, 1)

    def test_nested_response_and_public_download(self):
        cases = [({"data": {"images": [{"b64_json": "YWJj"}]}}, ("base64", "YWJj")),
                 ({"output": [{"image_url": {"url": "https://example.test/a.svg"}}]}, ("url", "https://example.test/a.svg")),
                 ({"data": [{"svg": SVG.decode()}]}, ("svg", SVG.decode()))]
        for raw, expected in cases: self.assertEqual(self.node._media(raw), expected)
        r = Mock(content=b"file")
        with patch.object(N.requests, "get", return_value=r) as get:
            self.assertEqual(self.node._read_media("url", "https://example.test/out.gif", 30), b"file")
            self.assertNotIn("headers", get.call_args.kwargs)
        self.assertEqual(self.node._read_media("data", "data:image/svg+xml,%3Csvg/%3E", 30), b"<svg/>")
        self.assertEqual(self.node._media({"data": [{"b64_json": "preview", "svg": SVG.decode()}]}, prefer_svg=True),
                         ("svg", SVG.decode()))

    def test_examples_match_input_schema(self):
        api = json.loads((ROOT / "examples/ll_gpt_image26_api.json").read_text("utf-8"))["1"]
        self.assertEqual(api["class_type"], "LLGPTImage26Generator")
        self.assertEqual(set(api["inputs"]), set(self.node.INPUT_TYPES()["required"]))
        self.assertEqual(api["inputs"]["apikey"], "")
        workflow = json.loads((ROOT / "workflows/ll_gpt_image26.json").read_text("utf-8"))["nodes"][0]
        self.assertEqual(workflow["type"], api["class_type"])
        values = iter(workflow["widgets_values"])
        for name in self.node.INPUT_TYPES()["required"]:
            self.assertEqual(next(values), api["inputs"][name])
            if name == "seed": self.assertEqual(next(values), "randomize")
        self.assertEqual(list(values), [])

    def test_end_to_end_png_gif_svg_saved_without_conversion(self):
        for mode, raw in (("原图", media_bytes()), ("GIF", media_bytes("GIF")), ("SVG", SVG)):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory, \
                 patch.object(N.folder_paths, "get_output_directory", return_value=directory), \
                 patch.object(N.requests, "post", return_value=response({"data": [{"b64_json": base64.b64encode(raw).decode()}]})) as post, \
                 patch.object(N, "save_node_settings"), \
                 patch.object(self.node, "_svg_type", return_value=NativeSVG):
                result = self.node.generate(model=self.node.MODEL_DEFAULT, apikey="test-key", prompt="猫",
                                            generation_mode=mode, size="1K", unique_id="offline")
                tensor, info, url, path, svg_text, svg, media = result["result"]
                self.assertEqual(media["file_path"], path)
                self.assertEqual(Path(path).read_bytes(), raw)
                self.assertEqual(tuple(tensor.shape[:3]), (2 if mode=="GIF" else 1, 24, 32))
                self.assertEqual(tensor.shape[-1], 4 if mode == "原图" else 3)
                self.assertEqual(url, "")
                self.assertNotIn("test-key", info)
                self.assertEqual(post.call_count, 1)
                if mode == "GIF":
                    self.assertEqual(json.loads(info)["llai_output"]["frame_durations_ms"], [120,240])
                    self.assertTrue(result["ui"]["animated"][0])
                if mode == "SVG":
                    self.assertEqual(svg_text, SVG.decode())
                    self.assertTrue(Path(path).with_suffix(".preview.png").is_file())
                    self.assertIsInstance(svg, NativeSVG)
                    self.assertEqual(len(svg.data), 1)
                    svg.data[0].seek(0)
                    self.assertEqual(svg.data[0].read(), raw)
                else:
                    self.assertIsNone(svg)

    def test_missing_native_svg_type_fails_before_paid_request(self):
        with patch.object(self.node, "_svg_type", side_effect=RuntimeError("SVG类型不可用")), \
             patch.object(N.requests, "post") as post:
            with self.assertRaisesRegex(RuntimeError, "SVG类型不可用"):
                self.node.generate(model=self.node.MODEL_DEFAULT, apikey="test-key", prompt="猫", generation_mode="SVG")
            post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
