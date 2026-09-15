"""Kling 离线契约测试，不调用付费接口。"""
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
    package = types.ModuleType("llai_kling_test")
    package.__path__ = [str(ROOT)]
    management = types.SimpleNamespace(throw_exception_if_processing_interrupted=Mock())
    comfy = types.ModuleType("comfy")
    comfy.model_management = management
    with patch.dict(sys.modules, {
        "llai_kling_test": package, "comfy": comfy, "comfy.model_management": management,
        "comfy.comfy_types": types.SimpleNamespace(IO=types.SimpleNamespace(VIDEO="VIDEO")),
        "comfy_api.latest._input_impl.video_types": types.SimpleNamespace(VideoFromFile=lambda path: ("VIDEO", path)),
        "folder_paths": types.SimpleNamespace(get_temp_directory=tempfile.gettempdir),
    }):
        for name in ("config", "utils", "nodes_ll_veo_3_1", "kling_config", "nodes_ll_kling"):
            spec = importlib.util.spec_from_file_location("llai_kling_test." + name, ROOT / (name + ".py"))
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            spec.loader.exec_module(module)
        return module


N = load_node()


def response(raw, status=200):
    return Mock(status_code=status, text=json.dumps(raw), json=Mock(return_value=raw))


class KlingTests(unittest.TestCase):
    def setUp(self):
        self.node = N.LLKling()
        self.image = torch.zeros(1, 320, 480, 3)

    def prepare(self, model="kling-video", images=None, options=None, **kwargs):
        p = N.CN_KLING_PROFILES[model]
        args = dict(model=model, model_version=p["versions"][0], prompt="A bird flies",
                    size=p["sizes"][0], resolution=p["resolutions"][0], duration=p["durations"][0],
                    mode=p["modes"][0], images=images or [None] * 4, options=options or {})
        args.update(kwargs)
        return self.node._prepare_kling(**args)

    def test_text_and_first_last_frame_routes(self):
        path, body, _ = self.prepare()
        self.assertEqual(path, "/kling/v1/videos/text2video")
        self.assertNotIn("image", body)
        path, body, images = self.prepare(images=[self.image, self.image, None, None])
        self.assertEqual(path, "/kling/v1/videos/image2video")
        self.assertTrue(body["image"])
        self.assertEqual(body["image_tail"], body["image"])
        self.assertEqual(len(images), 2)
        self.assertNotIn("model", body)

    def test_omni_four_images_and_legacy_duration(self):
        path, body, _ = self.prepare("kling-omni-video", images=[self.image] * 4)
        self.assertEqual(path, "/kling/v1/videos/omni-video")
        self.assertEqual(len(body["image_list"]), 4)
        self.assertIn("image_url", body["image_list"][0])
        with self.assertRaisesRegex(RuntimeError, "5 或 10"):
            self.prepare("kling-omni-video", model_version="kling-video-o1", duration="3")

    def test_turbo_distinct_payload_and_query_paths(self):
        path, body, _ = self.prepare("kling-3.0-turbo", duration="15")
        self.assertEqual(path, "/kling/text-to-video/kling-3.0-turbo")
        self.assertEqual(body["settings"]["duration"], 15)
        path, body, _ = self.prepare("kling-3.0-turbo", images=[self.image, None, None, None])
        self.assertEqual(path, "/kling/image-to-video/kling-3.0-turbo")
        self.assertEqual(body["contents"][0]["type"], "first_frame")
        self.assertNotIn("aspect_ratio", body["settings"])
        self.node._query_path = path
        with patch.object(N.requests, "get", return_value=response({"data": {"task_status": "processing"}})) as get:
            self.node._query("test-key", "job/a")
            self.assertTrue(get.call_args.args[0].endswith("/kling-3.0-turbo/job%2Fa"))

    def test_motion_requires_image_and_video(self):
        with self.assertRaises(RuntimeError):
            self.prepare("kling-motion-control")
        _, body, _ = self.prepare("kling-motion-control", images=[self.image, None, None, None],
                                 options={"reference_video_url": "https://example.com/motion.mp4", "character_orientation": "video", "keep_original_sound": True})
        self.assertEqual(body["keep_original_sound"], "yes")
        self.assertEqual(body["character_orientation"], "video")
        self.assertNotIn("duration", body)
        self.assertNotIn("aspect_ratio", body)

    def test_avatar_audio_exclusive(self):
        for options in ({}, {"audio_id": "id", "sound_file": "url"}):
            with self.assertRaises(RuntimeError):
                self.prepare("kling-avatar-image2video", images=[self.image, None, None, None], options=options)
        _, body, _ = self.prepare("kling-avatar-image2video", images=[self.image, None, None, None], options={"audio_id": "id"})
        self.assertEqual(body["audio_id"], "id")
        self.assertNotIn("sound_file", body)
        self.assertNotIn("model_name", body)

    def test_lip_sync_has_no_image_prompt_or_generation_size(self):
        opts = {"audio_id": "audio", "session_id": "session", "face_id": "face"}
        _, body, _ = self.prepare("kling-advanced-lip-sync", options=opts)
        self.assertEqual(body["face_choose"][0]["sound_end_time"], 5000)
        self.assertEqual(set(body), {"session_id", "face_choose"})
        with self.assertRaises(RuntimeError):
            self.prepare("kling-advanced-lip-sync", images=[self.image, None, None, None], options=opts)
        with self.assertRaises(RuntimeError):
            self.prepare("kling-advanced-lip-sync", options={**opts, "sound_end_time": 1000})

    def test_invalid_images_and_options_fail_before_network(self):
        for kwargs in ({"images": [None, self.image, None, None]}, {"images": [self.image] * 4},
                       {"images": [torch.zeros(2, 320, 320, 3), None, None, None]},
                       {"images": [torch.zeros(1, 32, 32, 3), None, None, None]},
                       {"model_version": "kling-v2-6", "duration": "5", "mode": "std", "options": {"sound": True}}):
            with self.subTest(kwargs=list(kwargs)), self.assertRaises(RuntimeError):
                self.prepare(**kwargs)

    def test_wrapped_task_id_and_video_result(self):
        with patch.object(N.requests, "post", return_value=response({"request_id": "trace", "data": {"task_id": "job"}})) as post:
            task, _ = self.node._submit_kling("test-key", "/kling/v1/videos/text2video", {"prompt": "test"})
            self.assertEqual(task, "job")
            self.assertEqual(post.call_args.args[0], "https://cn.llai.xin/kling/v1/videos/text2video")
        self.node._query_path = "/kling/v1/videos/text2video"
        raw = {"data": {"task_status": "succeed", "task_result": {"videos": [{"url": "https://example.com/out.mp4"}]}}}
        with patch.object(N.requests, "get", return_value=response(raw)):
            status, url, _ = self.node._query("test-key", "job")
            self.assertEqual((status, url), ("succeed", "https://example.com/out.mp4"))

    def test_failure_and_missing_media_do_not_download_platform_home(self):
        self.node._query_path = "/kling/v1/videos/text2video"
        for raw in ({"data": {"task_status": "failed", "task_status_msg": "bad content"}},
                    {"data": {"task_status": "succeed"}}):
            with patch.object(N.requests, "get", return_value=response(raw)), self.assertRaises(RuntimeError):
                self.node._query("test-key", "job")

    def test_generate_turbo_upload_never_sends_key_to_image_host(self):
        with patch.object(N.requests, "post", side_effect=[response({"url": "https://example.com/img.png"}), response({"data": {"id": "job"}})]) as post, \
             patch.object(self.node, "_poll", return_value=("https://example.com/out.mp4", {})), \
             patch.object(self.node, "_download", return_value="output.mp4"):
            result = self.node.generate("kling-3.0-turbo", "test-key", "bird", "kling-3.0-turbo", "16:9", "720p", "5", "自动", image1=self.image)
            self.assertNotIn("headers", post.call_args_list[0].kwargs)
            self.assertEqual(post.call_args_list[1].kwargs["json"]["contents"][0]["url"], "https://example.com/img.png")
            self.assertEqual(result[1], "job")
            self.assertNotIn("test-key", result[2])


if __name__ == "__main__":
    unittest.main()


