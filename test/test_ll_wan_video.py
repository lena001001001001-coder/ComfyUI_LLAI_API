"""离线请求契约与异步结果测试，不调用付费接口。"""
import importlib.util
import io
import json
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
    for name in ("llai_wan_test", "comfy", "comfy.model_management", "folder_paths", "comfy.comfy_types",
                 "comfy_api", "comfy_api.latest", "comfy_api.latest._input_impl",
                 "comfy_api.latest._input_impl.video_types"):
        modules[name] = types.ModuleType(name)
    modules["llai_wan_test"].__path__ = [str(ROOT)]
    modules["comfy"].model_management = modules["comfy.model_management"]
    modules["comfy.model_management"].throw_exception_if_processing_interrupted = lambda: None
    modules["comfy.comfy_types"].IO = types.SimpleNamespace(VIDEO="VIDEO")
    modules["comfy_api.latest._input_impl.video_types"].VideoFromFile = lambda path: path
    with patch.dict(sys.modules, modules):
        for filename in ("config", "utils", "nodes_ll_veo_3_1", "nodes_ll_wan_video"):
            name = "llai_wan_test." + filename
            spec = importlib.util.spec_from_file_location(name, ROOT / (filename + ".py"))
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)
    return module


N = load_node()


def response(raw, status=200):
    return Mock(status_code=status, text=json.dumps(raw), json=lambda: raw)


class WanTests(unittest.TestCase):
    def setUp(self):
        self.node = N.LLWanVideo()
        self.image = torch.zeros((1, 64, 96, 3))

    def prepare(self, model="wan3.0-video", count=0, **kwargs):
        profile = N.CN_WAN_VIDEO_PROFILES[model]
        args = dict(model=model, prompt="测试", size="720P", ratio=profile["ratios"][0], duration="5",
                    image_mode=profile["image_modes"][0], watermark=False, audio=True, prompt_extend=True,
                    negative_prompt="模糊", images=[self.image] * count + [None] * (9-count))
        args.update(kwargs)
        return self.node._prepare(**args)

    def test_model_capabilities_and_roles(self):
        for model, count, role in (("wan3.0-video", 0, None), ("wan3.0-video", 1, "first_frame"),
                ("wan3.0-video", 3, "reference_image"), ("happyhorse-1.1-r2v", 9, "reference_image"),
                ("wan2.6-i2v", 1, "first_frame"), ("happyhorse-1.1-i2v", 1, "first_frame")):
            payload, files, roles = self.prepare(model, count)
            self.assertEqual(len(files), count)
            self.assertEqual(roles, [role] * count)
            self.assertEqual(payload["parameters"]["resolution"], "720P")
            self.assertEqual("ratio" in payload["parameters"], not model.endswith("i2v"))
            self.assertEqual("audio" in payload["parameters"], model == "wan3.0-video")
        self.assertEqual(self.prepare(count=2, image_mode="firstlast")[2], ["first_frame", "last_frame"])
        self.assertEqual(self.prepare(count=1, image_mode="reference")[2], ["reference_image"])
        self.assertEqual(self.prepare(duration="30")[0]["parameters"]["duration"], 30)

    def test_invalid_inputs_never_upload_or_submit(self):
        cases = [("wan2.6-i2v", 0, {}), ("happyhorse-1.1-i2v", 0, {}), ("happyhorse-1.1-r2v", 0, {}),
                 ("wan2.6-i2v", 2, {}), ("wan3.0-video", 4, {}), ("wan2.6-i2v", 1, {"duration": "15"}),
                 ("happyhorse-1.1-i2v", 1, {"size": "480P"}), ("wan3.0-video", 1, {"image_mode": "firstlast"}),
                 ("wan3.0-video", 0, {"images": [None, self.image]+[None]*7}),
                 ("wan3.0-video", 1, {"images": [self.image.repeat(2,1,1,1)]+[None]*8})]
        for model, count, kwargs in cases:
            with self.subTest(model=model, kwargs=kwargs), patch.object(N.requests, "post") as post:
                with self.assertRaises(RuntimeError):
                    self.prepare(model, count, **kwargs)
                post.assert_not_called()

    def test_end_to_end_offline_payload_and_outputs(self):
        for model in N.CN_WAN_VIDEO_PROFILES:
            for count in ([0,1,3] if model == "wan3.0-video" else [9] if model.endswith("r2v") else [1]):
                profile = N.CN_WAN_VIDEO_PROFILES[model]
                images = {f"image{i}": self.image for i in range(1,count+1)}
                raw = {"request_id": "trace", "output": {"task_id": "job", "task_status": "PENDING"}}
                with patch.object(N.requests, "post", return_value=response(raw)) as post, \
                     patch.object(self.node, "_upload_image", return_value="https://cdn.example/ref.png") as upload, \
                     patch.object(self.node, "_poll", return_value=("https://cdn.example/video.mp4", {})), \
                     patch.object(self.node, "_download", return_value="video.mp4"):
                    result = self.node.generate(model,"test-key","提示词","720P",profile["ratios"][0],"5",
                                                image_mode=profile["image_modes"][0], **images)
                self.assertEqual(result[1], "job")
                self.assertNotIn("test-key", result[2])
                self.assertEqual(upload.call_count,count)
                self.assertEqual(post.call_args.args[0], "https://cn.llai.xin/alibailian/api/v1/services/aigc/video-generation/video-synthesis")
                payload = post.call_args.kwargs["json"]
                if model == "wan2.6-i2v":
                    self.assertIn("img_url",payload["input"])
                    self.assertNotIn("media",payload["input"])
                elif count:
                    self.assertEqual(len(payload["input"]["media"]),count)
                else:
                    self.assertEqual(payload["input"],{"prompt":"提示词"})

    def test_task_query_success_failure_and_trace_id(self):
        for raw in ({"output":{"task_status":"SUCCEEDED","video_url":"https://cdn.example/v.mp4"}},
                    {"data":{"output":{"task_status":"SUCCEEDED","results":[{"url":"https://cdn.example/v.mp4"}]}}}):
            with patch.object(N.requests,"get",return_value=response(raw)) as get:
                status,url,_ = self.node._query("key","job/a")
            self.assertEqual((status,url),("succeeded","https://cdn.example/v.mp4"))
            self.assertTrue(get.call_args.args[0].endswith("/job%2Fa"))
        with patch.object(N.requests,"post",return_value=response({"request_id":"trace"})):
            with self.assertRaisesRegex(RuntimeError,"缺少任务 ID"):
                self.node._submit("key",{})
        with patch.object(N.requests,"get",return_value=response({"output":{"task_status":"FAILED","message":"bad image"}})):
            with self.assertRaisesRegex(RuntimeError,"bad image"):
                self.node._poll("key","job",1,5)
        with patch.object(N.requests,"get",return_value=response({"output":{"task_status":"SUCCEEDED"}})):
            with self.assertRaisesRegex(RuntimeError,"未返回视频地址"):
                self.node._query("key","job")

    def test_upload_uses_platform_image_host_without_key(self):
        file = self.prepare(count=1)[1][0]
        self.assertEqual(Image.open(io.BytesIO(file[1])).size,(96,64))
        with patch.object(N.requests,"post",return_value=response({"url":"https://cdn.example/ref.png"})) as post:
            self.assertEqual(self.node._upload_image(file),"https://cdn.example/ref.png")
        self.assertEqual(post.call_args.args[0], N.CN_WAN_IMAGE_UPLOAD)
        self.assertNotIn("headers",post.call_args.kwargs)


if __name__ == "__main__":
    unittest.main()


