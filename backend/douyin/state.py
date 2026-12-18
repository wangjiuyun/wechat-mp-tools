"""
抖音模块共享状态、常量与持久化辅助层（零 Flask 依赖）
包含：下载目录管理、API 常量、任务进度/日志状态、历史记录与断点续传进度。
"""

import json
import os
import random
import re
import string
import threading
import time
from pathlib import Path

from backend.config import DATA_DIR, get_settings, load_json, save_json
from backend.services.history_service import normalize_history_source as _normalize_history_source

# 抖音下载保存的主目录
_DEFAULT_DOUYIN_DIR = DATA_DIR / "douyin_downloads"
DOUYIN_DIR = _DEFAULT_DOUYIN_DIR


def get_douyin_dir() -> Path:
    """获取当前生效的抖音下载目录（支持系统设置自定义，同时兼容测试 monkeypatch DOUYIN_DIR）。"""
    if DOUYIN_DIR != _DEFAULT_DOUYIN_DIR:
        return DOUYIN_DIR
    custom = str(get_settings().get("download_dir") or "").strip()
    if custom:
        return Path(custom)
    return DOUYIN_DIR
HISTORY_FILE = DATA_DIR / "douyin_history.json"
# 批量下载断点续传进度记录（按任务键持久化已下载的作品 ID）
PROGRESS_FILE = DATA_DIR / "douyin_progress.json"
_progress_lock = threading.Lock()

# ── 常量 ──────────────────────────────────────────────────

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/133.0.0.0 Safari/537.36"
)

REFERER = "https://www.douyin.com/"

# 抖音 API 端点
API_VIDEO_DETAIL = "https://www.douyin.com/aweme/v1/web/aweme/detail/"
API_MULTI_DETAIL = "https://www.douyin.com/aweme/v1/web/multi/aweme/detail/"
API_USER_POST = "https://www.douyin.com/aweme/v1/web/aweme/post/"
API_MIX_AWEME = "https://www.douyin.com/aweme/v1/web/mix/aweme/"
API_MUSIC_DETAIL = "https://www.douyin.com/aweme/v1/web/music/detail/"
API_WEBCAST_ROOM = "https://live.douyin.com/webcast/room/web/enter/"
API_REFLOW_EPISODE = "https://webcast.amemv.com/webcast/reflow/episode/info/"

# ── 全局任务状态管理 ──────────────────────────────────────

_task_state = {
    "status": "idle",          # idle / running / completed / failed / cancelled
    "task_type": "batch",      # batch / single / live
    "total": 0,
    "current_index": 0,
    "current_title": "",
    "logs": [],
    "downloaded_count": 0,
    "failed_count": 0,
    "start_time": 0,
    "duration_seconds": 0,
    "recorded_size": 0,
    "last_saved_path": "",
}
_task_lock = threading.Lock()
_task_cancel_event = threading.Event()  # 取消标志
_task_local = threading.local()
_download_activity_lock = threading.RLock()
_history_lock = threading.RLock()
_browser_api_lock = threading.Lock()


def _add_log(message: str):
    local_logger = getattr(_task_local, "logger", None)
    if local_logger:
        local_logger(message)
        return
    with _task_lock:
        timestamp = time.strftime("%H:%M:%S")
        _task_state["logs"].append(f"[{timestamp}] {message}")
        if len(_task_state["logs"]) > 300:
            _task_state["logs"] = _task_state["logs"][-300:]


def _set_task_state(status: str = None, total: int = None, current_index: int = None,
                     current_title: str = None, downloaded_count: int = None, failed_count: int = None,
                     task_type: str = None, duration_seconds: int = None, recorded_size: int = None,
                     last_saved_path: str = None):
    with _task_lock:
        if status is not None:
            _task_state["status"] = status
        if total is not None:
            _task_state["total"] = total
        if current_index is not None:
            _task_state["current_index"] = current_index
        if current_title is not None:
            _task_state["current_title"] = current_title
        if downloaded_count is not None:
            _task_state["downloaded_count"] = downloaded_count
        if failed_count is not None:
            _task_state["failed_count"] = failed_count
        if task_type is not None:
            _task_state["task_type"] = task_type
        if duration_seconds is not None:
            _task_state["duration_seconds"] = duration_seconds
        if recorded_size is not None:
            _task_state["recorded_size"] = recorded_size
        if last_saved_path is not None:
            _task_state["last_saved_path"] = last_saved_path


def _reset_task_state(total: int = 0, task_type: str = "batch"):
    with _task_lock:
        _task_state["status"] = "running"
        _task_state["task_type"] = task_type
        _task_state["total"] = total
        _task_state["current_index"] = 0
        _task_state["current_title"] = ""
        _task_state["logs"] = []
        _task_state["downloaded_count"] = 0
        _task_state["failed_count"] = 0
        _task_state["start_time"] = time.time()
        _task_state["duration_seconds"] = 0
        _task_state["recorded_size"] = 0
        _task_state["last_saved_path"] = ""
    _add_log(f"任务启动，共计需要处理 {total} 项内容" if task_type != "live" else "🔴 直播录制任务已启动")


def ensure_douyin_dirs():
    """确保抖音下载目录存在"""
    get_douyin_dir().mkdir(parents=True, exist_ok=True)


from backend.douyin.mstoken import get_real_ms_token

# Windows 禁用字符与控制字符; POSIX 只禁 / 与 NUL
_ILLEGAL_FILENAME_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_EDGE_STRIP_CHARS = ". "


def clean_filename(filename: str, max_length: int = 80) -> str:
    """清理文件名：只处理底层真正不能落盘的非法字符与控制字符，保留 #话题、连续空格等合法内容"""
    if not filename:
        return "untitled"
    filename = filename.replace("\n", " ").replace("\r", " ").replace("\t", " ")
    filename = _ILLEGAL_FILENAME_CHARS_RE.sub("_", filename)
    filename = filename.strip(_EDGE_STRIP_CHARS)
    if len(filename) > max_length:
        filename = filename[:max_length].rstrip(_EDGE_STRIP_CHARS)
    return filename if filename else "untitled"


def generate_ms_token(size: int = 107) -> str:
    """生成有效 msToken（优先请求真实 Token 并自动降级）"""
    return get_real_ms_token(USER_AGENT)


def generate_verify_fp() -> str:
    """生成 verify_fp"""
    chars = string.ascii_lowercase + string.digits
    random_str = ''.join(random.choice(chars) for _ in range(16))
    return f"verify_0{random_str}"


def _save_douyin_history(history):
    from backend.douyin.queue import atomic_json
    atomic_json(HISTORY_FILE, history)


def add_history_item(
    title: str,
    item_type: str,
    file_path: str,
    size_bytes: int,
    source: str = "",
    aweme_id: str = "",
    *,
    sec_uid: str = "",
    avatar: str = "",
    unique_id: str = "",
    mix_id: str = "",
    mix_name: str = "",
    task_uid: str = "",
    status: str = "completed",
    error_message: str = "",
    media_info: dict | None = None,
):
    """保存下载记录到 MongoDB（并兼容 JSON 降级模式），过滤空壳批量/合集/主页队列目录记录。"""
    if item_type in ("批量", "合集", "主页队列"):
        return

    path_str = str(file_path)
    source = _normalize_history_source(source, path_str)
    info = media_info or {}
    resolved_sec_uid = (sec_uid or info.get("sec_uid") or "").strip()
    resolved_avatar = (avatar or info.get("author_avatar") or "").strip()
    resolved_unique_id = (unique_id or info.get("unique_id") or "").strip()
    resolved_mix_id = str(mix_id or info.get("mix_id") or "").strip()
    resolved_mix_name = (mix_name or info.get("mix_name") or "").strip()

    from backend.douyin.locations import history_post_id, remember_location
    from backend.db import is_db_enabled
    from backend.repositories import douyin_repo

    record = {
        "title": title,
        "type": item_type,
        "path": path_str,
        "source": source,
        "size": f"{size_bytes / (1024 * 1024):.2f} MB" if size_bytes else "未知",
        "size_bytes": max(0, int(size_bytes or 0)),
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "sec_uid": resolved_sec_uid,
        "avatar": resolved_avatar,
        "unique_id": resolved_unique_id,
        "mix_id": resolved_mix_id,
        "mix_name": resolved_mix_name,
        "status": status or "completed",
    }
    record["aweme_id"] = aweme_id or str(info.get("aweme_id") or "") or history_post_id(record) or ""

    if is_db_enabled():
        douyin_repo.insert_download_record(
            title=title,
            item_type=item_type,
            file_path=path_str,
            size_bytes=size_bytes,
            source=source,
            aweme_id=record["aweme_id"],
            sec_uid=resolved_sec_uid,
            avatar=resolved_avatar,
            unique_id=resolved_unique_id,
            mix_id=resolved_mix_id,
            mix_name=resolved_mix_name,
            task_uid=task_uid,
            status=status,
            error_message=error_message,
            media_info=media_info,
        )
        with _history_lock:
            remember_location(HISTORY_FILE.with_name("douyin_download_locations.json"), get_douyin_dir(), record)
        return

    with _history_lock:
        history = load_json(HISTORY_FILE, [])
        remember_location(HISTORY_FILE.with_name("douyin_download_locations.json"), get_douyin_dir(), record)
        history.insert(0, record)
        _save_douyin_history(history[:1000])


def _download_locations(post_ids):
    from backend.douyin.locations import lookup_locations
    with _history_lock:
        history = load_json(HISTORY_FILE, [])
        return lookup_locations(post_ids, history if isinstance(history, list) else [], get_douyin_dir(),
                                HISTORY_FILE.with_name("douyin_download_locations.json"))


# ── 断点续传进度记录 ──────────────────────────────────────

def _progress_downloaded_ids(key: str) -> list:
    """读取某个任务键下已下载的作品 ID 列表（如 post:<sec_uid> / mix:<mix_id>）"""
    if not key:
        return []
    with _progress_lock:
        entry = load_json(PROGRESS_FILE, {}).get(key) or {}
        ids = entry.get("downloaded") or []
        return list(ids) if isinstance(ids, list) else []


def _progress_mark(key: str, aweme_id: str):
    """将一个作品标记为已下载并立即持久化（断点续传依据之一，磁盘文件存在性检查兜底）"""
    if not key or not aweme_id or aweme_id == "unknown":
        return
    with _progress_lock:
        data = load_json(PROGRESS_FILE, {})
        if not isinstance(data, dict):
            data = {}
        entry = data.get(key)
        if not isinstance(entry, dict):
            entry = {}
        ids = entry.get("downloaded")
        if not isinstance(ids, list):
            ids = []
        if aweme_id not in ids:
            ids.append(aweme_id)
            entry["downloaded"] = ids
            entry["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
            data[key] = entry
            save_json(PROGRESS_FILE, data)


def _log_resume_status(task_label: str, all_items: list, progress_key: str):
    """批量任务收集完列表后，提示检测到的历史下载进度"""
    if not progress_key:
        return
    existing_ids = _progress_downloaded_ids(progress_key)
    if not existing_ids:
        return
    id_set = set(existing_ids)
    matched = 0
    for item in all_items:
        mid = str(item.get("aweme_id") or item.get("awemeId") or "")
        if mid and mid in id_set:
            matched += 1
    if matched > 0:
        _add_log(f"📂 {task_label}检测到历史下载进度：{matched} 个作品已下载过，将自动跳过并从上次进度继续")


# ── 抖音 API 客户端 ──────────────────────────────────────

