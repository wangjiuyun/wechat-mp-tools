"""
旧 JSON 数据一次性幂等迁移到 MongoDB
- 迁移 data/app_settings.json -> sys_settings
- 迁移 data/douyin_history.json -> download_records（自动过滤失效的「批量」「合集」空壳目录记录）
- 原 JSON 文件完整保留作为只读备份
"""

from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from backend.config import APP_SETTINGS_FILE, DATA_DIR, load_json
from backend.services.history_service import normalize_history_source

logger = logging.getLogger("douyin.db.migrate")

_MIGRATION_FLAG_KEY = "_migration_json_v1"

_TYPE_ZH_TO_CODE = {
    "视频": "video",
    "短视频": "video",
    "图文": "image",
    "图集": "image",
    "直播回放": "replay",
    "直播": "live",
    "音乐": "music",
    "评论": "comment",
}

_SIZE_RE = re.compile(r"([\d.]+)\s*(B|KB|MB|GB)", re.IGNORECASE)


def _parse_size_bytes(size_str: Any, file_path: str) -> int:
    if isinstance(size_str, (int, float)) and size_str > 0:
        return int(size_str)
    try:
        p = Path(file_path)
        if p.is_file():
            return p.stat().st_size
    except OSError:
        pass
    m = _SIZE_RE.search(str(size_str or ""))
    if not m:
        return 0
    val = float(m.group(1))
    unit = m.group(2).upper()
    scale = {"B": 1, "KB": 1024, "MB": 1024 ** 2, "GB": 1024 ** 3}.get(unit, 1)
    return int(val * scale)


def _parse_datetime(raw: Any) -> datetime:
    text = str(raw or "").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return datetime.now()


def _is_invalid_shell_record(item: dict, download_root: Path | None) -> bool:
    """过滤历史遗留的「批量」「合集」「主页队列」空壳目录假记录。"""
    item_type = str(item.get("type") or "").strip()
    if item_type not in ("批量", "合集", "主页队列"):
        return False

    raw_path = str(item.get("path") or "").strip()
    size_str = str(item.get("size") or "").strip()
    if not raw_path or size_str in ("", "0", "0 B", "0.00 B", "0 MB", "0.00 MB", "未知"):
        return True

    try:
        target = Path(raw_path).resolve()
        if download_root is not None and target == download_root.resolve():
            return True
        if not target.exists():
            return True
    except OSError:
        return True
    return False


def migrate_from_json(db: Any) -> dict[str, int]:
    """幂等执行一次旧 JSON 数据导入，返回导入计数。"""
    settings_col = db["sys_settings"]
    if settings_col.find_one({"_id": _MIGRATION_FLAG_KEY}):
        return {"settings": 0, "records": 0, "skipped_shells": 0}

    migrated_settings = 0
    migrated_records = 0
    skipped_shells = 0
    now = datetime.now()

    # 1. 迁移 app_settings.json
    custom_download_dir = ""
    if APP_SETTINGS_FILE.exists():
        raw_settings = load_json(APP_SETTINGS_FILE, {})
        if isinstance(raw_settings, dict):
            custom_download_dir = str(raw_settings.get("download_dir") or "").strip()
            for key, val in raw_settings.items():
                if not key or str(key).startswith("_"):
                    continue
                settings_col.update_one(
                    {"_id": str(key)},
                    {"$setOnInsert": {"value": val, "updated_at": now}},
                    upsert=True,
                )
                migrated_settings += 1

    # 2. 迁移 douyin_history.json
    history_file = DATA_DIR / "douyin_history.json"
    download_root = Path(custom_download_dir) if custom_download_dir else (DATA_DIR / "douyin_downloads")
    if history_file.exists():
        raw_history = load_json(history_file, [])
        records_col = db["download_records"]
        authors_col = db["authors"]
        if isinstance(raw_history, list) and records_col.count_documents({}) == 0:
            docs = []
            seen_authors: set[str] = set()
            for item in raw_history:
                if not isinstance(item, dict):
                    continue
                if _is_invalid_shell_record(item, download_root):
                    skipped_shells += 1
                    continue

                raw_type = str(item.get("type") or "视频").strip()
                record_type = _TYPE_ZH_TO_CODE.get(raw_type, "video")
                file_path = str(item.get("path") or "").strip()
                source_name = normalize_history_source(str(item.get("source") or ""), file_path)
                sec_uid = str(item.get("sec_uid") or "").strip()
                avatar = str(item.get("avatar") or "").strip()
                if sec_uid and sec_uid not in seen_authors:
                    seen_authors.add(sec_uid)
                    authors_col.update_one(
                        {"sec_uid": sec_uid},
                        {
                            "$setOnInsert": {
                                "sec_uid": sec_uid,
                                "uid": "",
                                "unique_id": str(item.get("unique_id") or "").strip(),
                                "short_id": "",
                                "nickname": source_name or "未知作者",
                                "avatar_url": avatar,
                                "signature": "",
                                "follower_count": 0,
                                "following_count": 0,
                                "total_favorited": 0,
                                "aweme_count": 0,
                                "is_favorite": False,
                                "favorite_at": None,
                                "note": "",
                                "created_at": now,
                                "updated_at": now,
                                "last_synced_at": now,
                            }
                        },
                        upsert=True,
                    )
                aweme_id = str(item.get("aweme_id") or "").strip()
                if not aweme_id:
                    m = re.search(r"(?:^|[/\\_])(\d{18,20})(?:_|\.)", file_path)
                    if m:
                        aweme_id = m.group(1)

                dt = _parse_datetime(item.get("time"))
                size_bytes = _parse_size_bytes(item.get("size"), file_path)
                docs.append({
                    "aweme_id": aweme_id,
                    "author_sec_uid": sec_uid,
                    "author_name": source_name,
                    "mix_id": str(item.get("mix_id") or "").strip(),
                    "mix_name": str(item.get("mix_name") or "").strip(),
                    "task_uid": "",
                    "record_type": record_type,
                    "type_label": raw_type,
                    "title": str(item.get("title") or "未命名作品"),
                    "file_path": file_path,
                    "file_size": size_bytes,
                    "status": "completed",
                    "error_message": "",
                    "downloaded_at": dt,
                    "created_at": dt,
                    "updated_at": now,
                })

            if docs:
                records_col.insert_many(docs)
                migrated_records = len(docs)

    settings_col.update_one(
        {"_id": _MIGRATION_FLAG_KEY},
        {
            "$set": {
                "value": {
                    "migrated_at": now.strftime("%Y-%m-%d %H:%M:%S"),
                    "settings": migrated_settings,
                    "records": migrated_records,
                    "skipped_shells": skipped_shells,
                },
                "updated_at": now,
            }
        },
        upsert=True,
    )
    logger.info(
        "旧 JSON 数据迁移完成: settings=%d, records=%d, skipped_shells=%d",
        migrated_settings,
        migrated_records,
        skipped_shells,
    )
    return {
        "settings": migrated_settings,
        "records": migrated_records,
        "skipped_shells": skipped_shells,
    }
