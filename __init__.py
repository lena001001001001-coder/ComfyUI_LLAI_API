from .nodes_api_settings import RelayAPISettings
from .nodes_video_generator import RelayGrokVideo, RelayVideoGenerator
from .nodes_image_generator import (
    LLGeminiNanoBanana3,
    RelayBanana2ImageGenerator,
    RelayGPTImage2Generator,
    LLGPTImage2TransparentGenerator,
    LLGPTImage25Generator,
    RelayImageGenerator,
)
from .nodes_notice import RelayAPINotice
from .nodes_sound_generator import RelaySoundGenerator
from .nodes_suno_direct import RelaySunoDirectGenerator, RelaySunoDirectPlayer
from .nodes_text_generator import RelayLLMText, RelayLLMTextBatch
from .nodes_grok_imagine_video import RelayGrokImagineVideo
from .nodes_ll_veo_3_1 import LLVeo31
from .nodes_ll_kling import LLKling
from .nodes_ll_vidu_q3 import LLViduQ3
from .nodes_ll_queren_grok import LLQuerenGrok
from .nodes_ll_doubao_seedance2 import LLDoubaoSeedance2
from .nodes_ll_wan_video import LLWanVideo
from .nodes_ll_gpt_image26 import LLGPTImage26Generator
from .nodes_ll_play_gif import LLPlayGIF
from .nodes_ll_save_media import LLSaveMedia
from .nodes.GPTImage import GPTImage2CFullSize
from .nodes.Doubao import (
    LLDoubaoSeedream40,
    LLDoubaoSeedream40BatchTextToImage,
    LLDoubaoSeedream40ImageToImage,
    LLDoubaoSeedream40TextToImage,
    LLDoubaoSeedream45,
    LLDoubaoSeedream45ImageToImage,
    LLDoubaoSeedream45TextToImage,
    LLDoubaoSeedream50Pro,
    LLDoubaoSeedream50ProImageToImage,
    LLDoubaoSeedream50ProTextToImage,
    LLDoubaoSeedream50Lite,
)
from .nodes.Volcengine import LLVolcengineSeedream
from .nodes.Utils.excel_csv_lord import LLExcelCSVLord
from .nodes.Utils.read_excel import LLReadExcel
from .nodes.Utils.prompt_list import LLAIPromptList

try:
    import importlib.util
    import os

    _text_to_csv_path = os.path.join(os.path.dirname(__file__), "nodes", "Utils", "text_to_csv.py")
    _text_to_csv_spec = importlib.util.spec_from_file_location(
        "comfyui_llai_api_text_to_csv",
        _text_to_csv_path,
    )
    _text_to_csv_module = importlib.util.module_from_spec(_text_to_csv_spec)
    _text_to_csv_spec.loader.exec_module(_text_to_csv_module)
    TEXT_TO_CSV_NODE_CLASS_MAPPINGS = _text_to_csv_module.NODE_CLASS_MAPPINGS
    TEXT_TO_CSV_NODE_DISPLAY_NAME_MAPPINGS = _text_to_csv_module.NODE_DISPLAY_NAME_MAPPINGS
except Exception as exc:
    print(f"[ComfyUI_LLAI_API] Batch Text To CSV 节点加载失败: {exc}")
    TEXT_TO_CSV_NODE_CLASS_MAPPINGS = {}
    TEXT_TO_CSV_NODE_DISPLAY_NAME_MAPPINGS = {}

try:
    from .config import register_routes
    register_routes()
except Exception:
    pass

NODE_CLASS_MAPPINGS = {
    "LLKling": LLKling,
    "LLWanVideo": LLWanVideo,
    "LLViduQ3": LLViduQ3,
    "LLDoubaoSeedance2": LLDoubaoSeedance2,
    "LLVeo31": LLVeo31,
    "RelayVideoGenerator": RelayGrokVideo,
    "RelayGPTImage2Generator": RelayGPTImage2Generator,
    "LLGPTImage2TransparentGenerator": LLGPTImage2TransparentGenerator,
    "RelayBanana2ImageGenerator": RelayBanana2ImageGenerator,
    "LLGeminiNanoBanana3": LLGeminiNanoBanana3,
    "RelayAPINotice": RelayAPINotice,
    "RelaySunoDirectPlayer": RelaySunoDirectPlayer,
    "RelayLLMText": RelayLLMText,
    "RelayLLMTextBatch": RelayLLMTextBatch,
    "RelayGrokImagineVideo": RelayGrokImagineVideo,
    "LLQuerenGrok": LLQuerenGrok,
    "GPTImage2CFullSize": GPTImage2CFullSize,
    "LLGPTImage25Generator": LLGPTImage25Generator,
    "LLGPTImage26Generator": LLGPTImage26Generator,
    "LLPlayGIF": LLPlayGIF,
    "LLSaveMedia": LLSaveMedia,
    "LLDoubaoSeedream40": LLDoubaoSeedream40,
    "LLDoubaoSeedream45": LLDoubaoSeedream45,
    "LLDoubaoSeedream50Pro": LLDoubaoSeedream50Pro,
    "LLDoubaoSeedream50Lite": LLDoubaoSeedream50Lite,
    "LLVolcengineSeedream": LLVolcengineSeedream,
    "LL-Excel-CSV-Lord": LLExcelCSVLord,
    "LL-Read-Excel": LLReadExcel,
    "LLAIPromptList": LLAIPromptList,
}
NODE_CLASS_MAPPINGS.update(TEXT_TO_CSV_NODE_CLASS_MAPPINGS)

NODE_DISPLAY_NAME_MAPPINGS = {
    "LLKling": "LL-kling-video",
    "LLWanVideo": "LL-wan-video",
    "LLViduQ3": "LL-vidu-q3-video",
    "LLDoubaoSeedance2": "LL-doubao-seedance2-video",
    "LLVeo31": "LL-veo-3-1-video",
    "RelayVideoGenerator": "LL-Grok Video",
    "RelayGPTImage2Generator": "LL-GPT-Image2 Generator",
    "LLGPTImage2TransparentGenerator": "image2-transparent",
    "RelayBanana2ImageGenerator": "LL-Banana-image",
    "LLGeminiNanoBanana3": "LL-gemini-nano-banana-3",
    "RelayAPINotice": "LL-API Notice",
    "RelaySunoDirectPlayer": "LL-Suno Direct Player",
    "RelayLLMText": "LL-LLM Text",
    "RelayLLMTextBatch": "LL-LLM Text Batch",
    "RelayGrokImagineVideo": "LL-grok-imagine-video",
    "LLQuerenGrok": "LL-q-grok-video",
    "GPTImage2CFullSize": "LL-gpt-image-2-c低价",
    "LLGPTImage25Generator": "LL GPT Image 2.5 Generator",
    "LLGPTImage26Generator": "LL GPT Image 2.6",
    "LLPlayGIF": "LL Play GIF",
    "LLSaveMedia": "LL Save Media",
    "LLDoubaoSeedream40": "LL-doubao-seedream-4.0",
    "LLDoubaoSeedream45": "LL-doubao-seedream-4.5",
    "LLDoubaoSeedream50Pro": "LL-doubao-seedream-5.0pro",
    "LLDoubaoSeedream50Lite": "LL-doubao-seedream-5.0lite",
    "LLVolcengineSeedream": "LL-火山方舟",
    "LL-Excel-CSV-Lord": "LL-Excel-CSV-Lord",
    "LL-Read-Excel": "LL-Read-Excel",
    "LLAIPromptList": "LL-提示词列表",
}
NODE_DISPLAY_NAME_MAPPINGS.update(TEXT_TO_CSV_NODE_DISPLAY_NAME_MAPPINGS)

WEB_DIRECTORY = "./js"

__all__ = ['NODE_CLASS_MAPPINGS', 'NODE_DISPLAY_NAME_MAPPINGS', 'WEB_DIRECTORY']








