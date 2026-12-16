"""LLAI Kling：2026-12-16 公开接口及网页参数配置。"""
CN_KLING_API_BASE = "https://cn.llai.xin"
FOLLOW = "跟随素材"
RATIOS = ["16:9", "9:16", "1:1"]
SECONDS = [str(n) for n in range(3, 16)]
CN_KLING_PROFILES = {
    "kling-video": dict(max_images=2, versions=["kling-v3", "kling-v2-6", "kling-v2-5-turbo", "kling-v2-1-master", "kling-v2-master", "kling-v1-6", "kling-v1"], sizes=RATIOS, resolutions=["由生成模式决定"], durations=SECONDS, modes=["std", "pro", "4k"]),
    "kling-omni-video": dict(max_images=4, versions=["kling-v3-omni", "kling-video-o1"], sizes=RATIOS, resolutions=["由生成模式决定"], durations=SECONDS, modes=["std", "pro", "4k"]),
    "kling-3.0-turbo": dict(max_images=1, versions=["kling-3.0-turbo"], sizes=RATIOS, resolutions=["720p", "1080p"], durations=SECONDS, modes=["自动"]),
    "kling-video-v4": dict(max_images=2, versions=["kling-video-v4"], sizes=RATIOS + ["21:9"], resolutions=["720p", "1080p", "4k"], durations=[str(n) for n in range(3, 31)], modes=["std", "pro", "4k"]),
    "kling-video-v4-flash": dict(max_images=10, versions=["kling-video-v4-flash"], sizes=["21:9", "16:9", "1:1", "9:16", "adaptive"], resolutions=["720p"], durations=[str(n) for n in range(3, 21)], modes=["std"]),
    "kling-motion-control": dict(max_images=1, versions=["kling-v2-6", "kling-v3"], sizes=[FOLLOW], resolutions=["由生成模式决定"], durations=[FOLLOW], modes=["std", "pro"]),
    "kling-avatar-image2video": dict(max_images=1, versions=["自动"], sizes=[FOLLOW], resolutions=["由生成模式决定"], durations=[FOLLOW], modes=["std", "pro"]),
    "kling-advanced-lip-sync": dict(max_images=0, versions=["自动"], sizes=[FOLLOW], resolutions=[FOLLOW], durations=[FOLLOW], modes=["自动"]),
}
CN_KLING_PATHS = {
    "text": "/kling/v1/videos/text2video",
    "image": "/kling/v1/videos/image2video",
    "kling-omni-video": "/kling/v1/videos/omni-video",
    "turbo_text": "/kling/text-to-video/kling-3.0-turbo",
    "turbo_image": "/kling/image-to-video/kling-3.0-turbo",
    "kling-motion-control": "/kling/v1/videos/motion-control",
    "kling-avatar-image2video": "/kling/v1/videos/avatar/image2video",
    "kling-advanced-lip-sync": "/kling/v1/videos/advanced-lip-sync",
}
