"""
下载历史业务服务层
负责：历史记录来源作者规范化、列表读取与清洗、按路径安全删除单条记录及级联清理。
"""

from __future__ import annotations

import logging
import os
import re
import shutil
from pathlib import Path

from backend.config import load_json
from backend.core.errors import AppError
from backend.services.file_service import resolve_safe_path

logger = logging.getLogger("douyin.service.history")

_FLAT_MEDIA_RE = re.compile(r"^(.+?)_\d{14}(?:_|$)")
_MEDIA_FILE_EXT_RE = re.compile(
    r"\.(?:mp4|mov|webm|mkv|flv|mp3|m4a|wav|jpg|jpeg|png|webp|txt|json)$",
    re.IGNORECASE,
)


def normalize_history_source(source: str, file_path: str = "") -> str:
    """规范化下载历史来源作者：避免平铺保存时把整条视频文件名当成独立作者。"""
    src = (source or "").strip()
    if src:
        m = _FLAT_MEDIA_RE.match(src)
        if m and m.group(1).strip():
            return m.group(1).strip()
        if not _MEDIA_FILE_EXT_RE.search(src):
            return src

    path_str = str(file_path or "").replace("\\", "/")
    marker = "douyin_downloads/"
    idx = path_str.find(marker)
    if idx >= 0:
        rest = path_str[idx + len(marker):].strip("/")
        parts = [p for p in rest.split("/") if p]
        if len(parts) > 1:
            first = parts[0]
            m = _FLAT_MEDIA_RE.match(first)
            return m.group(1).strip() if (m and m.group(1).strip()) else first
        if len(parts) == 1:
            m = _FLAT_MEDIA_RE.match(parts[0])
            if m and m.group(1).strip():
                return m.group(1).strip()

    if src:
        stem = _MEDIA_FILE_EXT_RE.sub("", src).strip()
        m = _FLAT_MEDIA_RE.match(stem)
        if m and m.group(1).strip():
            return m.group(1).strip()
    return "单条解析"


def purge_history_by_deleted_path(history_file: Path, history_lock, save_fn, deleted_target: Path) -> int:
    """删除磁盘文件后，自动移除历史记录中指向该路径或子路径的条目。"""
    resolved_target = str(deleted_target.resolve())
    removed_count = 0
    with history_lock:
        history = load_json(history_file, [])
        kept = []
        for item in history:
            p = str(item.get("path") or "") if isinstance(item, dict) else ""
            if p:
                try:
                    rp = str(Path(p).resolve())
                    if rp == resolved_target or rp.startswith(resolved_target + os.sep):
                        removed_count += 1
                        continue
                except OSError:
                    pass
            kept.append(item)
        if removed_count:
            save_fn(kept)
    return removed_count


def list_cleaned_history(history_file: Path, history_lock, save_fn) -> list[dict]:
    """读取并自动规范化历史记录，过滤失效的空批量记录。"""
    with history_lock:
        history = load_json(history_file, [])
        valid_history = []
        cleaned = False
        for item in history:
            if item.get("type") == "批量" and (
                item.get("size") in ["0.00 MB", "0.00 B", "0 MB", "0 B", "未知"]
                or not item.get("path")
                or not Path(item.get("path", "")).exists()
            ):
                cleaned = True
                continue
            if isinstance(item, dict):
                norm_src = normalize_history_source(str(item.get("source") or ""), str(item.get("path") or ""))
                if item.get("source") != norm_src:
                    item["source"] = norm_src
                    cleaned = True
            valid_history.append(item)
        if cleaned:
            save_fn(valid_history)
        return valid_history


def delete_history_entry(
    history_file: Path,
    history_lock,
    save_fn,
    allowed_roots: list[Path],
    *,
    index: int | None = None,
    req_path: str = "",
    delete_file: bool = False,
) -> dict:
    """安全删除单条历史记录（优先按 path 匹配防并发错位），可选同时删除磁盘文件。"""
    with history_lock:
        history = load_json(history_file, [])
        match_idx = None
        if req_path:
            for i, entry in enumerate(history):
                if isinstance(entry, dict) and str(entry.get("path") or "").strip() == req_path:
                    match_idx = i
                    break
        if match_idx is None and isinstance(index, int) and 0 <= index < len(history):
            match_idx = index

        if match_idx is None:
            raise AppError("记录索引无效或记录已不存在", status=400, code="INVALID_HISTORY_INDEX")

        removed = history.pop(match_idx)
        save_fn(history)

        deleted_file = False
        resolved_roots = {r.resolve() for r in allowed_roots}
        if delete_file and isinstance(removed, dict) and removed.get("path"):
            target = resolve_safe_path(str(removed["path"]), allowed_roots)
            if target is not None and target.resolve() not in resolved_roots:
                try:
                    if target.is_file():
                        target.unlink()
                        deleted_file = True
                    elif target.is_dir():
                        shutil.rmtree(target)
                        deleted_file = True
                except Exception as exc:
                    logger.warning("删除磁盘文件失败 %s: %s", target, exc)

        msg = "记录与本地文件已删除" if deleted_file else "记录已删除"
        return {"message": msg, "item": removed, "deleted_file": deleted_file}
