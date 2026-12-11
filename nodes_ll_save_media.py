"""LL Save Media：统一保存和预览 Image 2.6 的原始媒体文件。"""

from io import BytesIO
from pathlib import Path
import uuid
from xml.etree import ElementTree

import folder_paths
from PIL import Image, UnidentifiedImageError

from .nodes_ll_gpt_image26 import LLGPTImage26Generator
from .nodes_ll_play_gif import LLPlayGIF
from .svg_compat import make_illustrator_compatible_svg


class LLSaveMedia:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "media": ("LLAI_MEDIA", {"tooltip": "连接支持 LLAI_MEDIA 的节点 media；自动识别 PNG/GIF/SVG，无需切换连线。"}),
            "filename_prefix": ("STRING", {"default": "LLAI/Media/LL_Media"}),
            "loop": ("BOOLEAN", {"default": True, "tooltip": "仅控制 GIF 预览循环；保存原文件及其原始循环信息。"}),
        }}

    @classmethod
    def INPUT_LABELS(cls):
        return {"media": "媒体", "filename_prefix": "文件名前缀", "loop": "GIF循环播放"}

    RETURN_TYPES = ("LLAI_MEDIA", "STRING")
    RETURN_NAMES = ("media", "file_path")
    FUNCTION = "save"
    CATEGORY = "LLAI/Utils"
    OUTPUT_NODE = True
    DESCRIPTION = "自动保存和预览PNG、GIF、SVG。GIF支持播放/暂停、进度、倍速与下载；SVG保留矢量原文件。切换生图模式无需重新连线。"

    @classmethod
    def IS_CHANGED(cls, media, filename_prefix, loop):
        try:
            stat = Path(media["file_path"]).stat()
            return (stat.st_mtime_ns, stat.st_size)
        except (KeyError, TypeError, OSError):
            return float("nan")

    def save(self, media, filename_prefix="LLAI/Media/LL_Media", loop=True):
        if not isinstance(media, dict) or not media.get("file_path"):
            raise ValueError("请连接支持 LLAI_MEDIA 的生图节点 media 输出。")
        source = LLPlayGIF._resolve_path(media["file_path"])
        if not source.is_file():
            raise ValueError("原媒体文件不存在，请重新运行生成节点。")
        raw = source.read_bytes()
        preview_bytes = None
        # Inspect content rather than trusting a mode label or filename suffix.
        try:
            with Image.open(BytesIO(raw)) as image:
                kind = {"PNG": "png", "GIF": "gif", "JPEG": "jpg", "WEBP": "webp"}.get(image.format)
                if kind is None:
                    raise ValueError("不支持此媒体格式，请输入PNG、GIF或SVG。")
                width, height = image.size
                image.load()
        except UnidentifiedImageError:
            try:
                svg_text = raw.decode("utf-8-sig")
                root = ElementTree.fromstring(svg_text)
            except ElementTree.ParseError as exc:
                raise ValueError("无法识别媒体内容，请重新运行生成节点。") from exc
            except UnicodeDecodeError as exc:
                raise ValueError("SVG不是UTF-8文本，请重新运行生成节点。") from exc
            if root.tag.split("}")[-1] != "svg":
                raise ValueError("媒体内容不是有效SVG。")
            svg_text = make_illustrator_compatible_svg(svg_text)
            raw = svg_text.encode("utf-8")
            root = ElementTree.fromstring(raw)
            # Render only a sanitized copy; the saved vector bytes stay intact.
            for element in root.iter():
                for name, value in list(element.attrib.items()):
                    if name.split("}")[-1] == "href" and not value.startswith(("#", "data:image/")):
                        del element.attrib[name]
            preview_bytes = LLGPTImage26Generator._svg_renderer().svg_to_bytes(
                svg_string=ElementTree.tostring(root, encoding="unicode"))
            with Image.open(BytesIO(preview_bytes)) as image:
                width, height = image.size
            kind = "svg"

        output_root = Path(folder_paths.get_output_directory()).resolve()
        prefix = str(filename_prefix).strip() or "LLAI/Media/LL_Media"
        directory, filename, counter, _, _ = folder_paths.get_save_image_path(prefix, str(output_root), width, height)
        directory = Path(directory).resolve()
        if not directory.is_relative_to(output_root):
            raise ValueError("文件名前缀必须位于ComfyUI的output目录内。")
        directory.mkdir(parents=True, exist_ok=True)
        # Exclusive creation also handles simultaneous saves using the same prefix.
        while True:
            target = directory / f"{filename}_{counter:05d}_.{kind}"
            try:
                with target.open("xb") as stream:
                    stream.write(raw)
                break
            except FileExistsError:
                counter += 1

        file_record = LLPlayGIF._view_record(target, output_root, "output")
        if kind == "gif":
            result = LLPlayGIF().play(file_path=str(target), loop=loop)
            info = {**result["ui"]["llai_gif"][0], "kind": kind, "file": file_record}
            preview_record = info["frames"][0]
        else:
            preview_record = file_record
            if preview_bytes is not None:
                temp_root = Path(folder_paths.get_temp_directory()).resolve()
                preview = temp_root / "LLAI" / "Media" / f"{uuid.uuid4().hex}.png"
                preview.parent.mkdir(parents=True, exist_ok=True)
                preview.write_bytes(preview_bytes)
                preview_record = LLPlayGIF._view_record(preview, temp_root, "temp")
            info = {"kind": kind, "file": file_record, "preview": preview_record, "width": width, "height": height}
        return {"ui": {"llai_media": [info]},
                "result": ({"file_path": str(target), "preview": preview_record}, str(target))}
