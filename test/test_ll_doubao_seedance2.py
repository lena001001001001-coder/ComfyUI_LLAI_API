"""离线请求契约与异步结果测试，不调用付费接口。"""
import importlib.util
import io
import base64
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import Mock, patch

import torch
from PIL import Image


ROOT = Path(__file__).resolve().parents[1]


def load_node():
    modules = {}
    for name in ("llai_seedance_test", "comfy", "comfy.model_management", "folder_paths", "comfy.comfy_types",
                 "comfy_api", "comfy_api.latest", "comfy_api.latest._input_impl",
                 "comfy_api.latest._input_impl.video_types"):
        modules[name] = types.ModuleType(name)
    modules["llai_seedance_test"].__path__ = [str(ROOT)]
    modules["comfy"].model_management = modules["comfy.model_management"]
    modules["comfy.model_management"].throw_exception_if_processing_interrupted = lambda: None
    modules["comfy.comfy_types"].IO = types.SimpleNamespace(VIDEO="VIDEO")
    modules["comfy_api.latest._input_impl.video_types"].VideoFromFile = lambda path: path
    with patch.dict(sys.modules, modules):
        for filename in ("config", "utils", "nodes_ll_veo_3_1", "nodes_ll_doubao_seedance2"):
            name = "llai_seedance_test." + filename
            spec = importlib.util.spec_from_file_location(name, ROOT / (filename + ".py"))
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)
    return module


class SeedanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load_node()

    def setUp(self):
        self.node = self.module.LLDoubaoSeedance2()
        self.models = list(self.module.CN_SEEDANCE2_PROFILES)

    def test_text_and_image_contract(self):
        for model in self.models:
            text = self.node._prepare(model, "测试", "1280x720", "10")
            self.assertEqual(text, {"model": model, "content": [{"type": "text", "text": "测试"}],
                                    "size": "1280x720", "duration": 10})
        payload = self.node._prepare(self.models[0], "测试", "960x960", "5", torch.zeros((1, 32, 48, 3)))
        reference = payload["content"][1]
        self.assertEqual(reference["role"], "first_frame")
        data = base64.b64decode(reference["image_url"]["url"].split(",", 1)[1])
        self.assertEqual(Image.open(io.BytesIO(data)).size, (48, 32))

    def test_invalid_combinations_stop_before_submit(self):
        for model in self.models[:2]:
            with self.assertRaises(RuntimeError):
                self.node._prepare(model, "测试", "1920x1080", "5")
        self.node._prepare(self.models[2], "测试", "1920x1080", "5")
        for duration in ("4", "15"):
            with self.assertRaises(RuntimeError):
                self.node._prepare(self.models[2], "测试", "1280x720", duration)
        with self.assertRaisesRegex(RuntimeError, "单张"):
            self.node._prepare(self.models[0], "测试", "960x960", "5", torch.zeros((2, 32, 32, 3)))
        with patch.object(self.node, "_submit") as submit:
            with self.assertRaisesRegex(RuntimeError, "apikey"):
                self.node.generate(self.models[0], "", "测试", "1280x720", "5")
            submit.assert_not_called()

    def test_submit_and_native_query(self):
        response = Mock(status_code=200)
        response.json.return_value = {"data": {"taskId": "task/1"}}
        payload = self.node._prepare(self.models[0], "测试", "1280x720", "5")
        with patch.object(self.module.requests, "post", return_value=response) as post:
            self.assertEqual(self.node._submit("fake-key", payload)[0], "task/1")
            self.assertEqual(post.call_args.args[0], "https://cn.llai.xin/api/v3/contents/generations/tasks")
            self.assertEqual(post.call_args.kwargs["json"], payload)
        response.json.return_value = {"data": {"status": "succeeded", "content": {"video_url": "https://cdn.example/video.mp4"}}}
        with patch.object(self.module.requests, "get", return_value=response) as get:
            self.assertEqual(self.node._poll("fake-key", "task/1", 1, 5)[0], "https://cdn.example/video.mp4")
            self.assertTrue(get.call_args.args[0].endswith("/task%2F1"))

    def test_fail_missing_url_and_retry_limit(self):
        with patch.object(self.node, "_query", return_value=("failed", "", {"error": {"message": "fake-key denied"}})):
            with self.assertRaisesRegex(RuntimeError, "已隐藏密钥"):
                self.node._poll("fake-key", "t", 0, 5)
        with patch.object(self.node, "_query", return_value=("completed", "", {})):
            with self.assertRaisesRegex(RuntimeError, "缺少视频地址"):
                self.node._poll("fake-key", "t", 0, 5)
        with patch.object(self.node, "_query", side_effect=self.module.requests.RequestException) as query:
            with self.assertRaisesRegex(RuntimeError, "连续 5 次"):
                self.node._poll("fake-key", "t", 0, 5)
            self.assertEqual(query.call_count, 5)

    def test_result_omits_image_data_and_key(self):
        with patch.object(self.node, "_submit", return_value=("t", {"message": "fake-key"})), \
             patch.object(self.node, "_poll", return_value=("https://cdn.example/v.mp4", {})), \
             patch.object(self.node, "_download", return_value="video.mp4"):
            output = self.node.generate(self.models[0], "fake-key", "测试", "1280x720", "5", torch.zeros((1, 32, 32, 3)))
            self.assertNotIn("fake-key", output[2])
            self.assertNotIn("base64", output[2])
            self.assertIn("image-to-video", output[2])


if __name__ == "__main__":
    unittest.main()
