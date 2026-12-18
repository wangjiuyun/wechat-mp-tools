"""
规范化 API 响应与全局异常处理模块

统一接口契约：
- 成功响应：HTTP 200，包含 {"ok": true, "code": 0, "message": "...", "data": ..., ...兼容字段}
- 失败响应：HTTP 4xx/5xx，包含 {"ok": false, "code": "<ERROR_CODE>", "error": "...", "message": "..."}
"""

from __future__ import annotations

import logging
from typing import Any

from flask import jsonify
from werkzeug.exceptions import HTTPException

from backend.core.errors import AppError

logger = logging.getLogger("douyin.api")


def ok(data: Any = None, message: str = "ok", status: int = 200, **compat_fields):
    """构造规范成功响应（同时允许附带顶层字段兼容现有前端）。"""
    payload: dict[str, Any] = {
        "ok": True,
        "code": 0,
        "message": message,
    }
    if data is not None:
        payload["data"] = data
        if isinstance(data, dict):
            for k, v in data.items():
                payload.setdefault(k, v)
    if compat_fields:
        payload.update(compat_fields)
    return jsonify(payload), status


def fail(message: str, status: int = 400, code: str = "ERROR", **extra):
    """构造规范错误响应。"""
    payload: dict[str, Any] = {
        "ok": False,
        "code": code,
        "error": message,
        "message": message,
    }
    if extra:
        payload.update(extra)
    return jsonify(payload), status


def register_error_handlers(app) -> None:
    """为 Flask 应用注册统一的 JSON 异常处理器。"""

    @app.errorhandler(AppError)
    def _handle_app_error(exc: AppError):
        return fail(exc.message, status=exc.status, code=exc.code, **exc.extra)

    @app.errorhandler(HTTPException)
    def _handle_http_error(exc: HTTPException):
        return fail(
            exc.description or exc.name,
            status=exc.code or 500,
            code=f"HTTP_{exc.code or 500}",
        )

    @app.errorhandler(Exception)
    def _handle_unexpected(exc: Exception):
        logger.exception("未捕获的服务端异常: %s", exc)
        return fail("服务器内部错误，请查看服务端日志", status=500, code="INTERNAL_ERROR")
