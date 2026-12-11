"""Offline generation-to-save integration, original bytes and mode switching."""
import ast
import base64
import importlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

from PIL import Image
from test_ll_gpt_image26 import N, NativeSVG, SVG, media_bytes, ROOT

# Use ComfyUI's real filename allocator, without initializing its GPU/server stack.
sys.path.insert(0, str(ROOT.parents[1]))
spec = importlib.util.spec_from_file_location("llai_folder_paths_test", ROOT.parents[1] / "folder_paths.py")
paths = importlib.util.module_from_spec(spec)
spec.loader.exec_module(paths)
package = types.ModuleType("llai_image26_test")
package.__path__ = [str(ROOT)]
with patch.dict(sys.modules, {"folder_paths": paths, "llai_image26_test": package,
                             "llai_image26_test.nodes_ll_gpt_image26": N}):
    M = importlib.import_module("llai_image26_test.nodes_ll_save_media")


class SaveMediaTests(unittest.TestCase):
    def test_all_modes_same_connection_preserve_originals(self):
        with tempfile.TemporaryDirectory() as temp:
            output, preview = Path(temp) / "output", Path(temp) / "temp"
            output.mkdir()
            node = M.LLSaveMedia()
            generated = N.LLGPTImage26Generator()
            with patch.object(paths, "get_output_directory", return_value=str(output)), \
                 patch.object(paths, "get_temp_directory", return_value=str(preview)), \
                 patch.object(N.folder_paths, "get_output_directory", return_value=str(output)), \
                 patch.object(generated, "_svg_type", return_value=NativeSVG):
                for mode in ("原图", "GIF", "SVG", "GIF", "原图"):
                    with self.subTest(mode=mode):
                        raw = SVG if mode == "SVG" else media_bytes("GIF" if mode == "GIF" else "PNG")
                        with patch.object(generated, "_submit", return_value={"data": [{"b64_json": base64.b64encode(raw).decode()}]}):
                            result = generated.generate(model=generated.MODEL_DEFAULT, apikey="test", prompt="test", generation_mode=mode, size="1K")
                        saved = node.save(result["result"][6], filename_prefix="Test/media_%width%", loop=False)
                        media, path = saved["result"]
                        self.assertEqual(Path(path).read_bytes(), raw)
                        self.assertEqual(media["file_path"], path)
                        info = saved["ui"]["llai_media"][0]
                        kind = {"原图": "png", "GIF": "gif", "SVG": "svg"}[mode]
                        self.assertEqual(info["kind"], kind)
                        self.assertEqual(Path(path).suffix, "." + kind)
                        self.assertEqual(info["file"]["type"], "output")
                        if mode == "GIF":
                            self.assertEqual([f["duration_ms"] for f in info["frames"]], [120, 240])
                            self.assertFalse(info["loop"])
                        else:
                            record = info["preview"]
                            root = output if record["type"] == "output" else preview
                            with Image.open(root / record["subfolder"] / record["filename"]) as image:
                                self.assertEqual(image.size, (32, 24))
                        again = node.save(media, filename_prefix="Test/media_%width%")
                        self.assertNotEqual(path, again["result"][1])
                        self.assertEqual(Path(again["result"][1]).read_bytes(), raw)

    def test_detect_content_not_suffix_and_invalid_inputs(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "wrong.svg"
            source.write_bytes(media_bytes())
            with patch.object(paths, "get_output_directory", return_value=temp):
                result = M.LLSaveMedia().save({"file_path": str(source)})
                self.assertEqual(result["ui"]["llai_media"][0]["kind"], "png")
                before = M.LLSaveMedia.IS_CHANGED({"file_path": str(source)}, "x", True)
                source.write_bytes(b"not an image")
                self.assertNotEqual(before, M.LLSaveMedia.IS_CHANGED({"file_path": str(source)}, "x", True))
                for media in (None, {}, {"file_path": str(root / "missing")}, {"file_path": str(source)}):
                    with self.assertRaises(ValueError):
                        M.LLSaveMedia().save(media)

    def test_svg_saved_with_illustrator_xlink_compatibility(self):
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="32" height="24">'
            '<defs><g id="shape"><rect width="32" height="24" fill="red"/></g></defs>'
            '<use href="#shape"/></svg>'
        ).encode()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output, preview = root / "output", root / "temp"
            output.mkdir()
            source = root / "linked.svg"
            source.write_bytes(svg)
            with patch.object(paths, "get_output_directory", return_value=str(output)), \
                 patch.object(paths, "get_temp_directory", return_value=str(preview)):
                saved = M.LLSaveMedia().save({"file_path": str(source)})
            fixed = Path(saved["result"][1]).read_text("utf-8")
            self.assertIn('xmlns:xlink="http://www.w3.org/1999/xlink"', fixed)
            self.assertIn('xlink:href="#shape"', fixed)
            self.assertNotIn('<use href=', fixed)

    def test_registration_and_example_connection(self):
        tree = ast.parse((ROOT / "__init__.py").read_text("utf-8-sig"))
        assignments = {n.targets[0].id: n.value for n in tree.body if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)}
        self.assertEqual(ast.literal_eval(assignments["NODE_DISPLAY_NAME_MAPPINGS"])["LLSaveMedia"], "LL Save Media")
        self.assertIn("LLSaveMedia", [ast.literal_eval(k) for k in assignments["NODE_CLASS_MAPPINGS"].keys])
        self.assertEqual(M.LLSaveMedia.INPUT_TYPES()["required"]["media"][0], N.LLGPTImage26Generator.RETURN_TYPES[6])
        workflow = json.loads((ROOT / "workflows/ll_gpt_image26_save_media.json").read_text("utf-8"))
        self.assertEqual(workflow["links"], [[1, 1, 6, 2, 0, "LLAI_MEDIA"]])


if __name__ == "__main__":
    unittest.main()
