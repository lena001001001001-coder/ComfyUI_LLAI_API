"""Vidu 离线契约测试，不调用付费接口。"""
import importlib.util
import io
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import torch
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


def load_node():
    package = types.ModuleType("llai_vidu_test")
    package.__path__ = [str(ROOT)]
    management = types.SimpleNamespace(throw_exception_if_processing_interrupted=Mock())
    comfy = types.ModuleType("comfy")
    comfy.model_management = management
    with patch.dict(sys.modules, {
        "llai_vidu_test": package, "comfy": comfy, "comfy.model_management": management,
        "comfy.comfy_types": types.SimpleNamespace(IO=types.SimpleNamespace(VIDEO="VIDEO")),
        "comfy_api.latest._input_impl.video_types": types.SimpleNamespace(VideoFromFile=lambda path: ("VIDEO", path)),
        "folder_paths": types.SimpleNamespace(get_temp_directory=tempfile.gettempdir),
    }):
        for name in ("config", "utils", "nodes_ll_veo_3_1", "nodes_ll_vidu_q3"):
            spec = importlib.util.spec_from_file_location("llai_vidu_test." + name, ROOT / (name + ".py"))
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            spec.loader.exec_module(module)
        return module


N = load_node()


def response(raw, status=200):
    return Mock(status_code=status, text=json.dumps(raw), json=Mock(return_value=raw))


class ViduTests(unittest.TestCase):
    def setUp(self):
        self.node = N.LLViduQ3()
        self.image = torch.zeros(1, 128, 256, 3)

    def prepare(self, model="viduq3-mix", **kwargs):
        args = dict(model=model, prompt="A bird flies", size="16:9", resolution="720p", duration="5",
                    seed=0, audio="平台默认", bgm="关闭", watermark=False, images=[self.image] + [None] * 6)
        args.update(kwargs)
        return self.node._prepare(**args)

    def test_all_models_have_correct_image_contract(self):
        for model in N.CN_VIDU_PROFILES:
            count = 7
            with self.subTest(model=model):
                mode, payload = self.prepare(model, size="4:3", images=[self.image] * count + [None] * (7 - count))
                expected_path = "/ent/v2/reference2video"
                with patch.object(N.requests, "post", return_value=response({"data": {"taskId": "job"}}, 202)) as post:
                    self.assertEqual(self.node._submit("test-key", mode, payload)[0], "job")
                self.assertEqual(post.call_args.args[0], "https://cn.llai.xin" + expected_path)
                sent = post.call_args.kwargs["json"]
                self.assertEqual(sent["model"], model)
                self.assertEqual(sent["duration"], 5)
                self.assertNotIn("seconds", sent)
                self.assertNotIn("size", sent)
                self.assertEqual(len(sent["images"]), count)
                self.assertEqual(sent["aspect_ratio"], "4:3")
                import base64
                data = base64.b64decode(sent["images"][0].split(",", 1)[1])
                self.assertEqual(Image.open(io.BytesIO(data)).size, (256, 128))

    def test_all_retained_models_require_reference_images(self):
        for model in N.CN_VIDU_PROFILES:
            with self.subTest(model=model), self.assertRaisesRegex(RuntimeError, "文生视频"):
                self.prepare(model, images=[None] * 7)

    def test_removed_models_are_rejected(self):
        for model in ("viduq3-turbo", "viduq3-pro", "viduq2-turbo", "viduq2"):
            with self.subTest(model=model), self.assertRaisesRegex(RuntimeError, "重新选择"):
                self.prepare(model)

    def test_single_and_sparse_reference(self):
        mode, _ = self.prepare(images=[self.image] + [None] * 6, size="auto")
        self.assertEqual(mode, "reference2video")
        mode, payload = self.prepare("viduq3", images=[None] * 6 + [self.image])
        self.assertEqual(mode, "reference2video")
        self.assertEqual(len(payload["images"]), 1)

    def test_model_specific_boundaries(self):
        cases = [("viduq3-mix", 1, 16), ("viduq2-pro", 1, 10), ("viduq3", 3, 16)]
        for model, minimum, maximum in cases:
            args = dict(images=[self.image] + [None] * 6, size="auto")
            for value in (minimum, maximum):
                with self.subTest(model=model, value=value):
                    self.prepare(model, duration=str(value), **args)
            for value in (minimum - 1, maximum + 1):
                with self.subTest(model=model, value=value), self.assertRaisesRegex(RuntimeError, "时长"):
                    self.prepare(model, duration=str(value), **args)
        with self.assertRaisesRegex(RuntimeError, "分辨率"):
            self.prepare("viduq3-mix", resolution="540p", images=[self.image] + [None] * 6)

    def test_reject_invalid_images_and_parameters(self):
        for args in [dict(prompt=" "), dict(prompt="x" * 5001), dict(size="2:1"), dict(seed=-1),
                     dict(images=[self.image] * 8),
                     dict(size="auto", images=[self.image.repeat(2, 1, 1, 1)] + [None] * 6),
                     dict(size="auto", images=[torch.zeros(1, 64, 64, 3)] + [None] * 6),
                     dict(size="auto", images=[torch.zeros(1, 128, 512, 3)] + [None] * 6)]:
            with self.subTest(args=list(args)), self.assertRaises(RuntimeError):
                self.prepare(**args)
        with patch.object(self.node, "MAX_BODY_BYTES", 20), self.assertRaisesRegex(RuntimeError, "20 MB"):
            self.prepare(size="auto", images=[self.image] + [None] * 6)

    def test_audio_and_bgm_constraints(self):
        _, payload = self.prepare(size="auto", images=[self.image] + [None] * 6, audio="关闭")
        self.assertIs(payload["audio"], False)
        with self.assertRaisesRegex(RuntimeError, "音画同步"):
            self.prepare("viduq2-pro", audio="开启")
        _, payload = self.prepare("viduq2-pro", duration="8", bgm="开启")
        self.assertIs(payload["bgm"], True)
        with self.assertRaisesRegex(RuntimeError, "背景音乐"):
            self.prepare("viduq2-pro", duration="9", bgm="开启")

    def test_query_creations_and_watermarked_output(self):
        raw = {"data": {"state": "SUCCESS", "creations": [{"url": "https://cdn.test/v.mp4", "watermarked_url": "https://cdn.test/w.mp4"}]}}
        with patch.object(N.requests, "get", return_value=response(raw)) as get:
            status, url, _ = self.node._query("test-key", "id/a?b", watermark=True)
        self.assertEqual(status, "success")
        self.assertEqual(url, "https://cdn.test/w.mp4")
        self.assertEqual(get.call_args.args[0], "https://cn.llai.xin/ent/v2/tasks/id%2Fa%3Fb/creations")
        self.assertEqual(N.vidu_url({"input": {"images": ["https://cdn.test/input.png"]}}), "")
        self.assertEqual(N.vidu_url({"data": {"results": [{"output": {"video_url": "https://cdn.test/v.mp4"}}]}}), "https://cdn.test/v.mp4")

    def test_poll_success_without_url_waits_and_failure_wins(self):
        with patch.object(self.node, "_query", side_effect=[("success", "", {}), ("success", "https://cdn.test/v.mp4", {})]):
            self.assertEqual(self.node._poll("test-key", "id", 0, 1)[0], "https://cdn.test/v.mp4")
        with patch.object(self.node, "_query", return_value=("failed", "https://cdn.test/v.mp4", {"error": {"message": "bad test-key"}})):
            with self.assertRaisesRegex(RuntimeError, "bad") as error:
                self.node._poll("test-key", "id", 0, 1)
            self.assertNotIn("test-key", str(error.exception))

    def test_poll_bounds_retry_timeout_and_interrupt(self):
        with patch.object(self.node, "_query", side_effect=N.requests.RequestException) as query, patch.object(N.requests, "post") as post:
            with self.assertRaisesRegex(RuntimeError, "5 次"):
                self.node._poll("test-key", "id", 0, 1)
            self.assertEqual(query.call_count, 5)
            post.assert_not_called()
        with patch.object(self.node, "_query", return_value=("success", "", {})), self.assertRaisesRegex(RuntimeError, "超时"):
            self.node._poll("test-key", "id", 0, 0.001)
        with patch.object(N.comfy.model_management, "throw_exception_if_processing_interrupted", side_effect=InterruptedError), self.assertRaises(InterruptedError):
            self.node._poll("test-key", "id", 0, 1)

    def test_submit_does_not_retry_on_ambiguous_failure(self):
        for raw in ({"task_id": "id"}, {"data": "id"}, {"data": {"request_id": "id"}}):
            with patch.object(N.requests, "post", return_value=response(raw)):
                self.assertEqual(self.node._submit("test-key", "reference2video", {})[0], "id")
        with patch.object(N.requests, "post", side_effect=N.requests.RequestException) as post, self.assertRaisesRegex(RuntimeError, "重复提交"):
            self.node._submit("test-key", "reference2video", {})
        self.assertEqual(post.call_count, 1)

    def test_end_to_end_result_and_no_address_widget(self):
        with patch.object(self.node, "_submit", return_value=("id", {})), patch.object(self.node, "_poll", return_value=("https://cdn.test/v.mp4", {"state": "success"})), patch.object(self.node, "_download", return_value="video.mp4"):
            result = self.node.generate("viduq3", "test-key", "A bird", "16:9", "720p", "5", image7=self.image)
        self.assertEqual(result[0], ("VIDEO", "video.mp4"))
        self.assertEqual(json.loads(result[2])["mode"], "reference2video")
        self.assertNotIn("base64", result[2])
        self.assertNotIn("test-key", result[2])
        self.assertNotIn("https://cn.llai.xin", json.dumps(self.node.INPUT_TYPES(), ensure_ascii=False))
        self.assertEqual(self.node.INPUT_TYPES()["required"]["model"][0], ["viduq3-mix", "viduq2-pro", "viduq3"])
        self.assertEqual(self.node.INPUT_TYPES()["required"]["model"][1]["default"], "viduq3-mix")

    def test_gateway_failure_is_clear_and_never_resubmits(self):
        for status in (502, 503, 504):
            bad = Mock(status_code=status, text="<html>502 Bad Gateway nginx</html>")
            bad.json.side_effect = ValueError("HTML")
            with self.subTest(status=status), patch.object(N.requests, "post", return_value=bad) as post:
                with self.assertRaises(RuntimeError) as error:
                    self.node._submit("test-key", "reference2video", {"model": "viduq3"})
                message = str(error.exception)
                self.assertIn(f"HTTP {status}", message)
                self.assertIn("/ent/v2/reference2video", message)
                self.assertIn("尚未进入轮询或下载", message)
                self.assertNotIn("<html>", message)
                self.assertEqual(post.call_count, 1)
        with patch.object(N.requests, "post", return_value=response({"error": {"message": "upstream test-key unavailable"}}, 503)):
            with self.assertRaises(RuntimeError) as error:
                self.node._submit("test-key", "reference2video", {"model": "viduq3"})
            self.assertIn("upstream", str(error.exception))
            self.assertNotIn("test-key", str(error.exception))


if __name__ == "__main__":
    if "--profiles" in sys.argv:
        print(json.dumps(N.CN_VIDU_PROFILES, ensure_ascii=True))
    else:
        unittest.main()
