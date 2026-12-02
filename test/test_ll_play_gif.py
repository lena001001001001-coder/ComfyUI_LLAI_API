"""Offline GIF playback, frame timing and original-file preservation checks."""
import ast
import importlib.util
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import torch
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


def load_node():
    package = types.ModuleType("llai_play_gif_test")
    package.__path__ = [str(ROOT)]
    paths = types.ModuleType("folder_paths")
    paths.get_output_directory = lambda: "output"
    paths.get_temp_directory = lambda: "temp"
    paths.get_annotated_filepath = lambda value: value
    with patch.dict(sys.modules, {package.__name__: package, "folder_paths": paths}):
        name = package.__name__ + ".nodes_ll_play_gif"
        spec = importlib.util.spec_from_file_location(name, ROOT / "nodes_ll_play_gif.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return module


N = load_node()


class PlayGIFTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.output = self.root / "output"
        self.output.mkdir()
        self.preview = self.root / "temp"
        for name, value in (("get_output_directory", self.output), ("get_temp_directory", self.preview)):
            p = patch.object(N.folder_paths, name, return_value=str(value))
            p.start()
            self.addCleanup(p.stop)
        self.node = N.LLPlayGIF()
        self.images = torch.zeros((3, 24, 32, 3))
        for index in range(3): self.images[index, :, :, index] = 1

    def make_gif(self, path):
        frames = [Image.new("RGBA", (32, 24), color) for color in ("red", "green", "blue")]
        frames[0].save(path, save_all=True, append_images=frames[1:], duration=[120, 240, 360], loop=2, disposal=2)
        return path.read_bytes()

    def test_registration(self):
        tree = ast.parse((ROOT / "__init__.py").read_text("utf-8-sig"))
        assignments = {n.targets[0].id: n.value for n in tree.body if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)}
        display = ast.literal_eval(assignments["NODE_DISPLAY_NAME_MAPPINGS"])
        self.assertEqual(display["LLPlayGIF"], "LL Play GIF")
        keys = [ast.literal_eval(k) for k in assignments["NODE_CLASS_MAPPINGS"].keys]
        self.assertIn("LLPlayGIF", keys)
        self.assertTrue(N.LLPlayGIF.OUTPUT_NODE)
        self.assertEqual(N.LLPlayGIF.INPUT_TYPES()["optional"]["images"][0], "IMAGE")

    def test_frames_export_animated_gif_and_custom_player(self):
        result = self.node.play(images=self.images, frame_duration_ms=205)
        batch, file_path = result["result"]
        self.assertEqual(tuple(batch.shape), (3, 24, 32, 3))
        with Image.open(file_path) as gif:
            self.assertEqual(gif.n_frames, 3)
            self.assertEqual(gif.info["loop"], 0)
            for i in range(3):
                gif.seek(i)
                self.assertEqual(gif.info["duration"], 210)
        self.assertNotIn("images", result["ui"])
        ui = result["ui"]["llai_gif"][0]
        self.assertEqual(ui["frame_count"], 3)
        self.assertEqual(ui["duration_ms"], 630)
        for frame in ui["frames"]:
            self.assertEqual(frame["type"], "temp")
            self.assertTrue((self.preview / frame["subfolder"] / frame["filename"]).is_file())

    def test_original_gif_priority_and_timing_unchanged(self):
        source = self.output / "original.gif"
        raw = self.make_gif(source)
        result = self.node.play(file_path=str(source), images=self.images[:1], frame_duration_ms=500)
        self.assertEqual(result["result"][1], str(source))
        self.assertEqual(source.read_bytes(), raw)
        ui = result["ui"]["llai_gif"][0]
        self.assertEqual([f["duration_ms"] for f in ui["frames"]], [120, 240, 360])
        self.assertEqual(ui["source"], "file")
        self.assertEqual(tuple(result["result"][0].shape), (3,24,32,3))

    def test_external_gif_copied_byte_for_byte(self):
        source = self.root / "outside.gif"
        raw = self.make_gif(source)
        result = self.node.play(file_path=str(source), loop=False)
        self.assertNotEqual(result["result"][1], str(source))
        self.assertEqual(Path(result["result"][1]).read_bytes(), raw)
        self.assertFalse(result["ui"]["llai_gif"][0]["loop"])
        with Image.open(result["result"][1]) as gif: self.assertEqual(gif.info["loop"], 2)

    def test_non_loop_batch_and_single_frame(self):
        result = self.node.play(images=self.images, loop=False)
        with Image.open(result["result"][1]) as gif: self.assertNotIn("loop", gif.info)
        result = self.node.play(images=torch.zeros((1, 1, 3, 4)))
        self.assertEqual(result["ui"]["llai_gif"][0]["frame_count"], 1)
        self.assertEqual(tuple(result["result"][0].shape), (1,1,3,3))

    def test_invalid_inputs(self):
        for kwargs in ({}, {"frame_duration_ms": 5, "images": self.images},
                       {"file_path": str(self.root / "absent.gif")}, {"images": torch.empty((0,24,32,3))}):
            with self.subTest(kwargs=list(kwargs)), self.assertRaises(ValueError): self.node.play(**kwargs)
        source = self.root / "still.png"
        Image.new("RGB", (32,24)).save(source)
        with self.assertRaisesRegex(ValueError, "必须是GIF"): self.node.play(file_path=str(source))

    def test_file_cache_token_changes_when_replaced(self):
        source = self.root / "changing.gif"
        self.make_gif(source)
        before = self.node.IS_CHANGED(200, True, file_path=str(source))
        source.write_bytes(source.read_bytes() + b"\n")
        self.assertNotEqual(self.node.IS_CHANGED(200, True, file_path=str(source)), before)


if __name__ == "__main__":
    unittest.main()
