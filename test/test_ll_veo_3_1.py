"""离线接口行为测试：不启动 ComfyUI，不调用真实生成接口。"""
import importlib.util
import io
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image
import torch


ROOT = Path(__file__).resolve().parents[1]


def load_node():
    package = types.ModuleType("llai_veo_test")
    package.__path__ = [str(ROOT)]
    comfy = types.ModuleType("comfy")
    management = types.ModuleType("comfy.model_management")
    management.throw_exception_if_processing_interrupted = Mock()
    comfy.model_management = management
    modules = {
        "llai_veo_test": package,
        "comfy": comfy,
        "comfy.model_management": management,
        "comfy.comfy_types": types.SimpleNamespace(IO=types.SimpleNamespace(VIDEO="VIDEO")),
        "comfy_api.latest._input_impl.video_types": types.SimpleNamespace(VideoFromFile=lambda path: ("VIDEO", path)),
        "folder_paths": types.SimpleNamespace(get_temp_directory=tempfile.gettempdir),
    }
    with patch.dict(sys.modules, modules):
        for name in ("config", "utils", "nodes_ll_veo_3_1"):
            spec = importlib.util.spec_from_file_location("llai_veo_test." + name, ROOT / (name + ".py"))
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            spec.loader.exec_module(module)
        return module


N = load_node()


def response(payload, status=200):
    result = Mock(status_code=status, text=json.dumps(payload))
    result.json.return_value = payload
    return result


class VeoTests(unittest.TestCase):
    def setUp(self):
        self.node = N.LLVeo31()
        self.image = torch.from_numpy(np.zeros((1, 8, 16, 3), dtype=np.float32))

    def prepare(self, model="veo_3_1-fast", images=None, **kwargs):
        args = dict(model=model, prompt="A bird flies", size="1280x720", resolution="720p",
                    duration="8", watermark=False, images=images or [None, None, None])
        args.update(kwargs)
        return self.node._prepare(**args)

    def test_text_to_video_all_models_multipart_without_reference(self):
        for model in N.CN_VEO31_PROFILES:
            with self.subTest(model=model), patch.object(N.requests, "post", return_value=response({"data": {"taskId": "job"}}, 202)) as post:
                payload, files = self.prepare(model)
                task, _ = self.node._submit("test-key", payload, files)
                self.assertEqual(task, "job")
                self.assertEqual(post.call_args.args[0], "https://cn.llai.xin/v1/videos")
                parts = dict(post.call_args.kwargs["files"])
                self.assertEqual(parts["seconds"], (None, "8"))
                self.assertEqual(parts["watermark"], (None, "false"))
                self.assertEqual(parts["model"], (None, model))
                self.assertNotIn("input_reference", parts)
                self.assertNotIn("resolution", parts)

    def test_two_frames_and_three_references_are_ordered_pngs(self):
        for model, count in (("veo_3_1-fast", 2), ("veo_3_1", 2), ("veo_3_1-components", 3)):
            with self.subTest(model=model):
                _, files = self.prepare(model, [self.image] * count + [None] * (3 - count))
                self.assertEqual([part[0] for part in files], ["input_reference"] * count)
                for index, (_, (name, data, mime)) in enumerate(files, 1):
                    self.assertEqual(name, f"image{index}.png")
                    self.assertEqual(mime, "image/png")
                    self.assertEqual(Image.open(io.BytesIO(data)).size, (16, 8))

    def test_rejects_bad_parameters_and_excess_images_before_submission(self):
        cases = [dict(size="1920x1080"), dict(duration="6"), dict(resolution="4K"),
                 dict(prompt=" "), dict(model="other"), dict(images=[self.image] * 3),
                 dict(images=[None, self.image, None]), dict(images=[self.image.repeat(2, 1, 1, 1), None, None])]
        for case in cases:
            with self.subTest(case=list(case)), patch.object(N.requests, "post") as post:
                with self.assertRaises(RuntimeError):
                    self.prepare(**case)
                post.assert_not_called()

    def test_query_nested_url_and_encoded_task_id(self):
        with patch.object(N.requests, "get", return_value=response({"data": {"state": "COMPLETED", "results": [{"output": {"video_url": "https://cdn.example/video.mp4"}}]}})) as get:
            status, url, _ = self.node._query("test-key", "veo:task/a?b")
        self.assertEqual(status, "completed")
        self.assertEqual(url, "https://cdn.example/video.mp4")
        self.assertTrue(get.call_args.args[0].endswith("veo%3Atask%2Fa%3Fb"))
        self.assertEqual(N._video_url({"input": {"url": "https://example.com/reference.png"}}), "")

    def test_success_without_url_uses_content_endpoint(self):
        with patch.object(self.node, "_query", return_value=("done", "", {})):
            url, _ = self.node._poll("test-key", "job", 0, 2)
        self.assertEqual(url, "https://cn.llai.xin/v1/videos/job/content")

    def test_failure_wins_over_present_url_and_redacts_key(self):
        with patch.object(self.node, "_query", return_value=("failed", "https://cdn.example/video.mp4", {"data": {"error": {"message": "bad test-key"}}})):
            with self.assertRaises(RuntimeError) as error:
                self.node._poll("test-key", "job", 0, 2)
        self.assertIn("bad", str(error.exception))
        self.assertNotIn("test-key", str(error.exception))

    def test_transient_query_errors_are_bounded_and_never_resubmit(self):
        with patch.object(self.node, "_query", side_effect=N.requests.RequestException("network")) as query, patch.object(N.requests, "post") as post:
            with self.assertRaisesRegex(RuntimeError, "5 次"):
                self.node._poll("test-key", "job", 0, 2)
            self.assertEqual(query.call_count, 5)
            post.assert_not_called()

    def test_pending_times_out_and_can_be_interrupted(self):
        with patch.object(self.node, "_query", return_value=("pending", "", {})):
            with self.assertRaisesRegex(RuntimeError, "超时"):
                self.node._poll("test-key", "job", 0, 0.001)
        with patch.object(N.comfy.model_management, "throw_exception_if_processing_interrupted", side_effect=InterruptedError):
            with self.assertRaises(InterruptedError):
                self.node._poll("test-key", "job", 0, 1)

    def test_http_errors_and_non_json_are_clear(self):
        for status in (401, 403):
            with self.subTest(status=status), self.assertRaisesRegex(RuntimeError, str(status)):
                self.node._response(response({"error": "bad"}, status), "test-key", "提交")
        bad = response({})
        bad.json.side_effect = ValueError()
        with self.assertRaisesRegex(RuntimeError, "JSON"):
            self.node._response(bad, "test-key", "提交")

    def test_download_auth_only_to_same_origin_and_partial_cleanup(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(N.folder_paths, "get_temp_directory", return_value=directory):
            for url, expected in (("https://cdn.example/video.mp4", {}),
                                  ("https://cn.llai.xin/v1/videos/job/content", {"Authorization": "Bearer test-key"})):
                downloaded = Mock(headers={"Content-Type": "video/mp4"})
                downloaded.iter_content.return_value = [b"video-bytes"]
                context = Mock()
                context.__enter__ = Mock(return_value=downloaded)
                context.__exit__ = Mock(return_value=False)
                with patch.object(N.requests, "get", return_value=context) as get:
                    path = self.node._download(url, "test-key", "job")
                self.assertEqual(get.call_args.kwargs["headers"], expected)
                self.assertEqual(Path(path).read_bytes(), b"video-bytes")
                Path(path).unlink()
            downloaded.iter_content.side_effect = N.requests.RequestException("broken")
            with patch.object(N.requests, "get", return_value=context), self.assertRaises(N.requests.RequestException):
                self.node._download(url, "test-key", "job")
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_end_to_end_outputs_without_network(self):
        with patch.object(self.node, "_submit", return_value=("job", {"id": "job"})), patch.object(self.node, "_poll", return_value=("https://cdn.example/video.mp4", {"status": "done"})), patch.object(self.node, "_download", return_value="test.mp4"):
            result = self.node.generate("veo_3_1-components", "test-key", "A bird", "720x1280", "720p", "8", False, image1=self.image)
        self.assertEqual(result[0], ("VIDEO", "test.mp4"))
        self.assertEqual(result[1], "job")
        self.assertEqual(json.loads(result[2])["mode"], "image-to-video")
        self.assertNotIn("test-key", result[2])


if __name__ == "__main__":
    unittest.main()
