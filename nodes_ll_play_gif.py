"""LL Play GIF：播放本地GIF或将ComfyUI图像批次保存为动图。"""

import shutil
import uuid
from pathlib import Path

import folder_paths
from PIL import Image, ImageSequence

from .utils import pil2tensor


class LLPlayGIF:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "frame_duration_ms": ("INT", {"default": 200, "min": 20, "max": 655350, "step": 10,
                    "tooltip": "图像批次每帧时长；连接file_path时使用GIF原始帧时长。"}),
                "loop": ("BOOLEAN", {"default": True, "tooltip": "播放器是否循环；图像批次导出的GIF也使用此设置。原GIF文件不改写。"}),
            },
            "optional": {
                "images": ("IMAGE",),
                "file_path": ("STRING", {"default": "", "forceInput": True,
                    "tooltip": "连接LL GPT Image 2.6的file_path，保留原GIF帧时长和原文件；优先于images。"}),
            },
        }

    @classmethod
    def INPUT_LABELS(cls):
        return {"images": "图像帧批次", "file_path": "GIF文件路径",
                "frame_duration_ms": "每帧时长(ms)", "loop": "循环播放"}

    RETURN_TYPES = ("IMAGE", "STRING")
    RETURN_NAMES = ("images", "file_path")
    FUNCTION = "play"
    CATEGORY = "LLAI/Utils"
    OUTPUT_NODE = True
    DESCRIPTION = "GIF播放器：连接图像批次或GIF文件路径，支持播放/暂停、逐帧、进度和下载。file_path优先，保留原文件时长；单张图片不会自动拆分拼接格。"

    @classmethod
    def IS_CHANGED(cls, frame_duration_ms, loop, images=None, file_path=""):
        if str(file_path or "").strip():
            try:
                stat = cls._resolve_path(file_path).stat()
                return (stat.st_mtime_ns, stat.st_size)
            except (OSError, ValueError):
                return float("nan")
        return None

    @staticmethod
    def _resolve_path(value):
        path = Path(str(value).strip().strip('"')).expanduser()
        if not path.is_absolute():
            path = Path(folder_paths.get_annotated_filepath(str(path)))
        return path.resolve()

    @staticmethod
    def _view_record(path, root, kind):
        relative = path.relative_to(root)
        return {"filename": relative.name, "subfolder": relative.parent.as_posix(), "type": kind}

    def play(self, frame_duration_ms=200, loop=True, images=None, file_path=""):
        if not isinstance(frame_duration_ms, int) or isinstance(frame_duration_ms, bool) or not 20 <= frame_duration_ms <= 655350:
            raise ValueError("每帧时长必须是20～655350毫秒的整数。")
        frames, durations = [], []
        source = None
        if str(file_path or "").strip():
            source = self._resolve_path(file_path)
            if not source.is_file():
                raise ValueError("GIF文件不存在，请检查file_path。")
            with Image.open(source) as gif:
                if gif.format != "GIF":
                    raise ValueError("file_path必须是GIF文件；PNG等静态图片请通过images输入。")
                for frame in ImageSequence.Iterator(gif):
                    frames.append(frame.convert("RGBA").copy())
                    # Zero-delay GIF frames need a finite browser display interval.
                    durations.append(max(20, int(frame.info.get("duration", 100))))
        elif images is not None:
            if len(images.shape) not in (3, 4) or images.shape[-1] not in (3, 4) or images.numel() == 0:
                raise ValueError("images需要非空RGB/RGBA图像批次。")
            # Index batches explicitly; the shared helper squeezes 1px dimensions.
            batch = images if len(images.shape) == 4 else images.unsqueeze(0)
            for item in batch:
                array = (item.detach().cpu().clamp(0, 1).numpy() * 255).round().astype("uint8")
                frames.append(Image.fromarray(array).convert("RGBA"))
            duration = min(655350, ((frame_duration_ms + 5) // 10) * 10)
            durations = [duration] * len(frames)
        else:
            raise ValueError("请连接images图像批次，或连接LL GPT Image 2.6的file_path输出。")
        if not frames:
            raise ValueError("输入中没有可播放的图像帧。")

        output_root = Path(folder_paths.get_output_directory()).resolve()
        run_id = uuid.uuid4().hex
        if source is not None and source.is_relative_to(output_root):
            target = source
        else:
            target = output_root / "LLAI" / "PlayGIF" / f"LL_Play_GIF_{run_id}.gif"
            target.parent.mkdir(parents=True, exist_ok=True)
            if source is not None:
                shutil.copyfile(source, target)
            else:
                options = {"save_all": True, "append_images": frames[1:], "duration": durations,
                           "disposal": 2, "optimize": False}
                if loop:
                    options["loop"] = 0
                frames[0].save(target, format="GIF", **options)

        temp_root = Path(folder_paths.get_temp_directory()).resolve()
        preview_dir = temp_root / "LLAI" / "PlayGIF" / run_id
        preview_dir.mkdir(parents=True, exist_ok=True)
        previews = []
        for index, (frame, duration) in enumerate(zip(frames, durations)):
            preview = frame.copy()
            preview.thumbnail((640, 640), Image.Resampling.LANCZOS)
            path = preview_dir / f"frame_{index:04d}.png"
            preview.save(path)
            previews.append({**self._view_record(path, temp_root, "temp"), "duration_ms": duration})
        info = {"gif": self._view_record(target, output_root, "output"), "frames": previews,
                "width": frames[0].width, "height": frames[0].height, "loop": bool(loop),
                "frame_count": len(frames), "duration_ms": sum(durations),
                "source": "file" if source is not None else "images"}
        # A custom UI payload avoids ComfyUI's static batch-contact-sheet preview.
        return {"ui": {"llai_gif": [info]}, "result": (pil2tensor(frames), str(target))}
