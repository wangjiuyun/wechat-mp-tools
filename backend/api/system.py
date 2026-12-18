"""
系统与配置 API 路由层
提供健康检查、系统信息与全局设置读写接口。
"""

from __future__ import annotations

import logging
import os

from flask import Blueprint, jsonify, request

from backend.config import APP_VERSION, get_settings, save_settings
from backend.core.response import ok
from backend.db import get_db_status
from backend.runtime import desktop_available

logger = logging.getLogger("douyin.api.system")
system_bp = Blueprint("system", __name__)


@system_bp.route("/healthz", methods=["GET"])
def healthz():
    """容器与负载均衡健康检查探针。"""
    db_status = get_db_status()
    return ok(
        {"status": "ok", "version": APP_VERSION, "mode": "douyin", "db": db_status},
        message="healthy",
    )


@system_bp.route("/api/system/info", methods=["GET"])
def api_system_info():
    """返回后端能力、运行模式与版本信息，便于分离部署的前端自动探测。"""
    serve_frontend = os.environ.get("SERVE_FRONTEND", "1").strip().lower() not in ("0", "false", "no")
    return ok({
        "name": "douyin-downloader",
        "version": APP_VERSION,
        "mode": "douyin",
        "headless": not desktop_available(),
        "serve_frontend": serve_frontend,
        "log_level": os.environ.get("LOG_LEVEL", "INFO").upper(),
        "db": get_db_status(),
    })


@system_bp.route("/api/settings", methods=["GET"])
def api_get_settings():
    """读取全局设置（保持扁平 JSON 字段兼容前端直接读取）。"""
    return jsonify(get_settings())


@system_bp.route("/api/settings", methods=["POST"])
def api_save_settings():
    """保存全局设置；若更新了 douyin_cookie 则自动清洗并失效校验缓存。"""
    from backend.douyin.login import invalidate_douyin_cache, normalize_douyin_cookie

    data = request.get_json(silent=True) or {}
    if "douyin_cookie" in data:
        data["douyin_cookie"] = normalize_douyin_cookie(str(data.get("douyin_cookie") or ""))
        invalidate_douyin_cache()
        logger.info("已更新抖音 Cookie 配置 (len=%d)", len(data["douyin_cookie"]))

    settings = get_settings()
    settings.update(data)
    save_settings(settings)
    logger.info("全局设置已保存: keys=%s", sorted(data.keys()))
    return ok(message="设置已保存")
