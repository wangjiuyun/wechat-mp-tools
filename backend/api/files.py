"""
抖音本地文件管理与流式传输 API 路由层
职责纯粹：参数解析 -> 调用 file_service / history_service -> 返回规范 JSON 或文件流。
"""

from __future__ import annotations

import logging
import urllib.parse
from pathlib import Path

from flask import Blueprint, after_this_request, request, send_file

from backend.config import load_json
from backend.core.response import AppError, ok
from backend.services import file_service, history_service

logger = logging.getLogger("douyin.api.files")
douyin_files_bp = Blueprint("douyin_files", __name__, url_prefix="/api/douyin")


def _allowed_roots() -> list[Path]:
    from backend.douyin.state import DOUYIN_DIR, get_douyin_dir

    roots = [get_douyin_dir()]
    if DOUYIN_DIR not in roots:
        roots.append(DOUYIN_DIR)
    return roots


@douyin_files_bp.route("/storage-stats", methods=["GET"])
def api_storage_stats():
    """统计下载目录的文件数与磁盘总占用。"""
    from backend.douyin.state import get_douyin_dir

    return ok(file_service.get_storage_stats(get_douyin_dir()))


@douyin_files_bp.route("/files", methods=["GET"])
def api_list_files():
    """浏览下载目录或指定子目录的全部文件与文件夹。"""
    from backend.douyin.state import get_douyin_dir

    raw_dir = request.args.get("dir", "")
    return ok(file_service.list_directory(get_douyin_dir(), raw_dir))


@douyin_files_bp.route("/files/delete", methods=["POST"])
def api_delete_file_entry():
    """安全删除指定文件或子目录，并级联清理历史记录。"""
    from backend.douyin.state import HISTORY_FILE, _history_lock, _save_douyin_history

    data = request.get_json(silent=True) or {}
    raw_path = str(data.get("path") or "").strip()
    deleted = file_service.delete_path_safely(raw_path, _allowed_roots())
    purged = history_service.purge_history_by_deleted_path(
        HISTORY_FILE, _history_lock, _save_douyin_history, deleted
    )
    logger.info("文件删除成功: %s (同步清理历史 %d 条)", deleted.name, purged)
    return ok({"deleted": deleted.name, "purged_history": purged}, message=f"已删除：{deleted.name}")


@douyin_files_bp.route("/file-info", methods=["GET"])
def api_file_info():
    """获取文件或图集目录的可预览/下载信息。"""
    raw_path = request.args.get("path", "").strip()
    return ok(file_service.inspect_file_info(raw_path, _allowed_roots()))


@douyin_files_bp.route("/file", methods=["GET"])
def api_serve_file():
    """浏览器内流式播放（支持 Range 拖动）或附件下载（目录自动实时打包为 ZIP）。"""
    raw_path = request.args.get("path", "").strip()
    as_attachment = request.args.get("download", "0").strip() in ("1", "true", "yes")
    target = file_service.resolve_safe_path(raw_path, _allowed_roots())
    if target is None:
        raise AppError("文件不存在或路径不可访问", status=404, code="FILE_NOT_FOUND")

    if target.is_file():
        return send_file(
            target,
            as_attachment=as_attachment,
            download_name=target.name,
            conditional=True,
        )

    files = sorted([p for p in target.rglob("*") if p.is_file() and not p.name.endswith(".tmp")])
    videos = [p for p in files if p.suffix.lower() in file_service.VIDEO_EXTS]
    images = [p for p in files if p.suffix.lower() in file_service.IMAGE_EXTS]
    if len(videos) == 1 and not images:
        return send_file(
            videos[0],
            as_attachment=as_attachment,
            download_name=videos[0].name,
            conditional=True,
        )

    tmp_zip = file_service.build_zip_archive([target])

    @after_this_request
    def _cleanup(response):
        tmp_zip.unlink(missing_ok=True)
        return response

    return send_file(
        tmp_zip,
        mimetype="application/zip",
        as_attachment=True,
        download_name=f"{file_service.clean_zip_name(target.name)}.zip",
    )


@douyin_files_bp.route("/download-source-zip", methods=["GET"])
def api_download_source_zip():
    """将指定来源/作者名下的全部已下载文件高速打包为 ZIP 下载。"""
    from backend.douyin.state import HISTORY_FILE, _history_lock, _save_douyin_history, get_douyin_dir

    source = request.args.get("source", "").strip()
    if not source:
        raise AppError("source 参数不能为空", status=400, code="MISSING_SOURCE")

    history = history_service.list_cleaned_history(HISTORY_FILE, _history_lock, _save_douyin_history)

    roots = _allowed_roots()
    matched_targets: list[Path] = []
    seen: set[Path] = set()
    for item in history:
        if not isinstance(item, dict):
            continue
        item_source = history_service.normalize_history_source(
            str(item.get("source") or ""), str(item.get("path") or "")
        )
        if item_source != source:
            continue
        target = file_service.resolve_safe_path(str(item.get("path") or ""), roots)
        if target is not None and target not in seen:
            seen.add(target)
            matched_targets.append(target)

    # 若磁盘上存在同名作者目录，一并纳入确保不漏文件
    author_dir = get_douyin_dir() / source
    if author_dir.is_dir():
        resolved_dir = file_service.resolve_safe_path(str(author_dir), roots)
        if resolved_dir is not None and resolved_dir not in seen:
            matched_targets.append(resolved_dir)

    if not matched_targets:
        raise AppError(f"未找到「{source}」对应的可下载本地文件", status=404, code="SOURCE_NOT_FOUND")

    tmp_zip = file_service.build_zip_archive(matched_targets)

    @after_this_request
    def _cleanup(response):
        tmp_zip.unlink(missing_ok=True)
        return response

    logger.info("打包下载作者合集: source=%s, items=%d", source, len(matched_targets))
    return send_file(
        tmp_zip,
        mimetype="application/zip",
        as_attachment=True,
        download_name=f"{file_service.clean_zip_name(source)}.zip",
    )


@douyin_files_bp.route("/open-folder", methods=["POST"])
def api_open_folder():
    """打开下载目录；无桌面/Docker 环境返回前端文件管理页定位参数。"""
    from backend.douyin.state import get_douyin_dir

    data = request.get_json(silent=True) or {}
    custom_path = str(data.get("path") or "").strip()

    base_dir = get_douyin_dir()
    base_dir.mkdir(parents=True, exist_ok=True)
    target = Path(custom_path) if custom_path else base_dir
    if not target.exists():
        target = target.parent if target.parent.exists() else base_dir

    res = file_service.open_in_desktop_or_hint(target, base_dir, reveal_file=True)
    return ok(res, message=res.get("message", "已打开"))


@douyin_files_bp.route("/open-parent", methods=["POST"])
def api_open_parent():
    """定位文件所在父目录；无桌面/Docker 环境返回前端文件管理页定位参数。"""
    from backend.douyin.state import get_douyin_dir

    data = request.get_json(silent=True) or {}
    path_str = str(data.get("path") or "").strip()
    if not path_str:
        raise AppError("路径不能为空", status=400, code="MISSING_PATH")

    path = Path(path_str)
    if not path.exists():
        raise AppError("文件或文件夹不存在", status=404, code="FILE_NOT_FOUND")

    res = file_service.open_in_desktop_or_hint(path, get_douyin_dir(), reveal_file=True)
    return ok(res, message=res.get("message", "已打开"))


@douyin_files_bp.route("/open-file", methods=["POST"])
def api_open_file():
    """在系统默认程序打开文件；无桌面环境返回网页播放与下载链接。"""
    from backend.douyin.state import get_douyin_dir
    from backend.runtime import desktop_available

    data = request.get_json(silent=True) or {}
    path_str = str(data.get("path") or "").strip()
    if not path_str:
        raise AppError("路径不能为空", status=400, code="MISSING_PATH")

    path = Path(path_str)
    if not path.exists():
        raise AppError("文件或文件夹不存在", status=404, code="FILE_NOT_FOUND")

    if not desktop_available():
        encoded = urllib.parse.quote(str(path), safe="")
        res = file_service.open_in_desktop_or_hint(path, get_douyin_dir(), reveal_file=True)
        res["preview_url"] = f"/api/douyin/file?path={encoded}"
        res["download_url"] = f"/api/douyin/file?path={encoded}&download=1"
        return ok(res, message=res["message"])

    res = file_service.open_in_desktop_or_hint(path, get_douyin_dir(), reveal_file=False)
    return ok(res, message=res.get("message", "已打开"))
