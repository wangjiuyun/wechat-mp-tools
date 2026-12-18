"""
抖音核心模块兼容导出入口（已拆分为 state / client / downloader / routes）
新代码请直接按职责导入对应子模块：
- backend.douyin.state       共享路径、任务状态、历史与断点续传
- backend.douyin.client      DouyinClient 协议请求与页面解析
- backend.douyin.downloader  媒体下载与后台批量任务
- backend.douyin.routes      douyin_bp 接口路由与主页队列管理
"""

from backend.douyin.client import DouyinClient
from backend.douyin.downloader import (
    download_file,
    download_live_stream,
    download_media,
    download_music_file,
)
from backend.douyin.routes import douyin_bp, get_download_queue
from backend.douyin.state import (
    DOUYIN_DIR,
    HISTORY_FILE,
    PROGRESS_FILE,
    REFERER,
    USER_AGENT,
    _history_lock,
    _save_douyin_history,
    add_history_item,
    clean_filename,
    ensure_douyin_dirs,
    get_douyin_dir,
)

__all__ = [
    "DOUYIN_DIR",
    "HISTORY_FILE",
    "PROGRESS_FILE",
    "REFERER",
    "USER_AGENT",
    "DouyinClient",
    "douyin_bp",
    "get_download_queue",
    "get_douyin_dir",
    "ensure_douyin_dirs",
    "clean_filename",
    "add_history_item",
    "download_file",
    "download_media",
    "download_live_stream",
    "download_music_file",
]
