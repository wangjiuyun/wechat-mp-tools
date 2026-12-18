"""
文件管理业务服务层
负责：目录安全浏览、文件类型识别、磁盘统计、安全删除、ZIP 打包与系统文件管理器适配。
本层不直接依赖 Flask request/response，方便阅读和独立单元测试。
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import zipfile
from datetime import datetime
from pathlib import Path

from backend.core.errors import AppError
from backend.douyin.locations import safe_download_path
from backend.runtime import desktop_available, host_path_hint

logger = logging.getLogger("douyin.service.file")

VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
AUDIO_EXTS = {".mp3", ".m4a", ".wav", ".aac"}
TEXT_EXTS = {".txt", ".json", ".md", ".csv"}


def format_bytes(size: int) -> str:
    if size >= 1024 ** 3:
        return f"{size / (1024 ** 3):.2f} GB"
    if size >= 1024 ** 2:
        return f"{size / (1024 ** 2):.2f} MB"
    if size >= 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size} B"


def clean_zip_name(name: str, fallback: str = "douyin_files") -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", (name or "").strip()).strip(". ")
    return cleaned[:50] or fallback


def file_kind(path: Path) -> str:
    if path.is_dir():
        return "folder"
    suffix = path.suffix.lower()
    if suffix in VIDEO_EXTS:
        return "video"
    if suffix in IMAGE_EXTS:
        return "image"
    if suffix in AUDIO_EXTS:
        return "audio"
    if suffix in TEXT_EXTS:
        return "text"
    return "other"


def resolve_safe_path(raw_path: str, allowed_roots: list[Path]) -> Path | None:
    """校验路径必须位于允许的下载根目录内且实际存在，彻底防止路径穿越。"""
    if not raw_path or not isinstance(raw_path, str):
        return None
    for root in allowed_roots:
        resolved = safe_download_path(raw_path, root)
        if resolved is not None and resolved.exists():
            return resolved
    return None


def rel_location_for_ui(target: Path, base_dir: Path) -> tuple[str, str]:
    """计算目标相对于根目录的 (子目录相对路径, 高亮文件名)，供前端文件页定位。"""
    try:
        resolved_base = base_dir.resolve()
        resolved_target = target.resolve()
        rel = resolved_target.relative_to(resolved_base)
    except Exception:
        return "", ""

    if str(rel) in ("", "."):
        return "", ""
    if resolved_target.is_file():
        parent_rel = "" if str(rel.parent) == "." else rel.parent.as_posix()
        return parent_rel, resolved_target.name
    return rel.as_posix(), ""


def get_storage_stats(base_dir: Path) -> dict:
    """统计下载目录总文件数与总磁盘占用。"""
    total_bytes = 0
    file_count = 0
    if base_dir.exists():
        for p in base_dir.rglob("*"):
            if p.is_file() and not p.name.endswith(".tmp"):
                try:
                    total_bytes += p.stat().st_size
                    file_count += 1
                except OSError:
                    pass
    return {
        "file_count": file_count,
        "total_bytes": total_bytes,
        "formatted_size": format_bytes(total_bytes),
        "download_dir": host_path_hint(base_dir),
    }


def list_directory(base_dir: Path, raw_dir: str = "") -> dict:
    """列出下载目录或指定子目录的文件和文件夹。"""
    base_dir.mkdir(parents=True, exist_ok=True)
    resolved_base = base_dir.resolve()

    clean_rel = (raw_dir or "").strip().strip("/")
    if clean_rel:
        candidate = (resolved_base / clean_rel).resolve()
        try:
            candidate.relative_to(resolved_base)
        except ValueError as exc:
            raise AppError("目录路径不合法", status=400, code="INVALID_PATH") from exc
        if not candidate.exists() or not candidate.is_dir():
            raise AppError("目录不存在", status=404, code="DIR_NOT_FOUND")
        current = candidate
    else:
        current = resolved_base

    rel_current = "" if current == resolved_base else current.relative_to(resolved_base).as_posix()
    breadcrumbs = [{"name": "下载根目录", "rel": ""}]
    if rel_current:
        acc: list[str] = []
        for part in rel_current.split("/"):
            acc.append(part)
            breadcrumbs.append({"name": part, "rel": "/".join(acc)})

    parent_dir = None
    if rel_current:
        parent_rel = current.parent.relative_to(resolved_base).as_posix()
        parent_dir = "" if parent_rel == "." else parent_rel

    entries = []
    dir_total_size = 0
    dir_file_count = 0

    for entry in current.iterdir():
        if entry.name.startswith(".") or entry.name.endswith(".tmp"):
            continue
        try:
            st = entry.stat()
        except OSError:
            continue

        rel_path = entry.relative_to(resolved_base).as_posix()
        encoded_abs = urllib.parse.quote(str(entry), safe="")
        is_dir = entry.is_dir()
        kind = file_kind(entry)

        if is_dir:
            sub_size = 0
            sub_files = 0
            cover_url = ""
            for sub in sorted(entry.rglob("*")):
                if sub.is_file() and not sub.name.startswith(".") and not sub.name.endswith(".tmp"):
                    try:
                        sub_size += sub.stat().st_size
                        sub_files += 1
                    except OSError:
                        pass
                    if not cover_url and sub.suffix.lower() in IMAGE_EXTS:
                        cover_url = f"/api/douyin/file?path={urllib.parse.quote(str(sub), safe='')}"
            size = sub_size
            dir_total_size += sub_size
            dir_file_count += sub_files
        else:
            size = st.st_size
            sub_files = 0
            cover_url = f"/api/douyin/file?path={encoded_abs}" if kind == "image" else ""
            dir_total_size += size
            dir_file_count += 1

        entries.append({
            "name": entry.name,
            "is_dir": is_dir,
            "kind": kind,
            "rel_path": rel_path,
            "abs_path": str(entry),
            "size": size,
            "formatted_size": format_bytes(size),
            "child_count": sub_files,
            "mtime": st.st_mtime,
            "mtime_text": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
            "preview_url": f"/api/douyin/file?path={encoded_abs}",
            "download_url": f"/api/douyin/file?path={encoded_abs}&download=1",
            "cover_url": cover_url,
        })

    entries.sort(key=lambda item: (0 if item["is_dir"] else 1, -item["mtime"], item["name"]))

    return {
        "current_dir": rel_current,
        "parent_dir": parent_dir,
        "breadcrumbs": breadcrumbs,
        "host_path": host_path_hint(current),
        "total_items": len(entries),
        "total_files": dir_file_count,
        "total_bytes": dir_total_size,
        "formatted_total_size": format_bytes(dir_total_size),
        "items": entries,
    }


def inspect_file_info(raw_path: str, allowed_roots: list[Path]) -> dict:
    """获取单个文件或图集目录的可预览信息。"""
    target = resolve_safe_path(raw_path, allowed_roots)
    if target is None:
        raise AppError("文件不存在或路径无效", status=404, code="FILE_NOT_FOUND")

    encoded = urllib.parse.quote(str(target), safe="")
    if target.is_file():
        return {
            "kind": file_kind(target),
            "name": target.name,
            "preview_url": f"/api/douyin/file?path={encoded}",
            "download_url": f"/api/douyin/file?path={encoded}&download=1",
        }

    videos = sorted([p for p in target.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTS])
    images = sorted([p for p in target.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTS])
    audios = sorted([p for p in target.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXTS])

    if images:
        return {
            "kind": "gallery",
            "name": target.name,
            "images": [
                {"name": img.name, "url": f"/api/douyin/file?path={urllib.parse.quote(str(img), safe='')}"}
                for img in images
            ],
            "bgm_url": f"/api/douyin/file?path={urllib.parse.quote(str(audios[0]), safe='')}" if audios else "",
            "download_url": f"/api/douyin/file?path={encoded}&download=1",
        }
    if videos:
        vid_enc = urllib.parse.quote(str(videos[0]), safe="")
        return {
            "kind": "video",
            "name": videos[0].name,
            "preview_url": f"/api/douyin/file?path={vid_enc}",
            "download_url": f"/api/douyin/file?path={vid_enc}&download=1",
        }

    return {
        "kind": "folder",
        "name": target.name,
        "download_url": f"/api/douyin/file?path={encoded}&download=1",
    }


def build_zip_archive(targets: list[Path]) -> Path:
    """将多个文件/目录以 ZIP_STORED 高速写入临时 ZIP 文件并返回路径（调用方负责发完后删除）。"""
    tmp = tempfile.NamedTemporaryFile(prefix="dy_pack_", suffix=".zip", delete=False)
    tmp_path = Path(tmp.name)
    tmp.close()

    try:
        added = 0
        used_arcnames: set[str] = set()

        def _unique(name: str) -> str:
            if name not in used_arcnames:
                used_arcnames.add(name)
                return name
            stem, dot, ext = name.rpartition(".")
            if not dot:
                stem, ext = name, ""
            i = 2
            while True:
                cand = f"{stem}_{i}.{ext}" if ext else f"{stem}_{i}"
                if cand not in used_arcnames:
                    used_arcnames.add(cand)
                    return cand
                i += 1

        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_STORED) as zf:
            for target in targets:
                if target.is_file():
                    zf.write(target, arcname=_unique(target.name))
                    added += 1
                elif target.is_dir():
                    for sub in sorted(target.rglob("*")):
                        if sub.is_file() and not sub.name.endswith(".tmp"):
                            rel = f"{target.name}/{sub.relative_to(target)}"
                            zf.write(sub, arcname=_unique(rel))
                            added += 1

        if added == 0:
            tmp_path.unlink(missing_ok=True)
            raise AppError("目录为空，没有可打包的有效文件", status=404, code="EMPTY_ARCHIVE")
        return tmp_path
    except AppError:
        raise
    except Exception as exc:
        tmp_path.unlink(missing_ok=True)
        logger.exception("打包 ZIP 失败: %s", exc)
        raise AppError(f"打包失败: {exc}", status=500, code="ZIP_ERROR") from exc


def delete_path_safely(raw_path: str, allowed_roots: list[Path]) -> Path:
    """安全删除允许根目录下的文件或子目录（禁止删除根目录本身）。"""
    target = resolve_safe_path(raw_path, allowed_roots)
    resolved_roots = {r.resolve() for r in allowed_roots}
    if target is None or target.resolve() in resolved_roots:
        raise AppError("文件不存在或不允许删除该路径", status=400, code="INVALID_DELETE_TARGET")

    try:
        if target.is_file():
            target.unlink()
        elif target.is_dir():
            shutil.rmtree(target)
        else:
            raise AppError("目标类型不支持删除", status=400, code="UNSUPPORTED_TARGET")
    except AppError:
        raise
    except Exception as exc:
        logger.error("删除路径 %s 失败: %s", target, exc)
        raise AppError(f"删除失败: {exc}", status=500, code="DELETE_FAILED") from exc

    logger.info("已删除本地路径: %s", target)
    return target


def open_in_desktop_or_hint(target: Path, base_dir: Path, reveal_file: bool = False) -> dict:
    """有桌面环境时调用系统文件管理器；无桌面/Docker 环境时返回前端文件页定位参数。"""
    if not desktop_available():
        rel_dir, highlight = rel_location_for_ui(target, base_dir)
        return {
            "message": f"当前为无桌面/Docker 环境，文件位于：{host_path_hint(target)}",
            "path": host_path_hint(target),
            "headless": True,
            "rel_dir": rel_dir,
            "highlight": highlight,
        }

    path_str = str(target)
    try:
        if sys.platform == "darwin":
            cmd = ["open", "-R", path_str] if (reveal_file and target.is_file()) else ["open", path_str]
            subprocess.run(cmd)
        elif sys.platform == "win32":
            if reveal_file and target.is_file():
                subprocess.run(["explorer", f"/select,{target.resolve()}"])
            else:
                subprocess.run(["explorer", str(target.resolve())])
        else:
            open_target = str(target.parent) if (reveal_file and target.is_file()) else path_str
            subprocess.run(["xdg-open", open_target])
        return {"message": "已打开对应目录", "headless": False}
    except Exception as exc:
        raise AppError(f"打开失败: {exc}", status=500, code="OPEN_FAILED") from exc
