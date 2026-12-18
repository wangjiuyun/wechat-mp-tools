"""
统一日志配置模块

支持：
- 控制台输出（供 docker logs / 终端查看）
- 按大小自动轮转的本地日志文件（data/logs/app.log，单文件 10MB，保留 5 份）
- 通过环境变量 LOG_LEVEL（默认 INFO）控制日志级别
- Flask 请求链路日志中间件（自动注入 X-Request-Id 并记录接口耗时）
"""

from __future__ import annotations

import logging
import os
import time
import uuid
from logging.handlers import RotatingFileHandler
from pathlib import Path

from flask import g, request

LOG_FORMAT = "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

_configured = False


def get_logger(name: str) -> logging.Logger:
    """获取模块专用 Logger。"""
    return logging.getLogger(name)


def setup_logging(log_dir: Path | None = None, level_name: str | None = None) -> logging.Logger:
    """初始化全局日志（幂等，多次调用安全）。"""
    global _configured
    if _configured:
        return logging.getLogger("douyin")

    level_str = (level_name or os.environ.get("LOG_LEVEL", "INFO")).strip().upper()
    level = getattr(logging, level_str, logging.INFO)

    formatter = logging.Formatter(LOG_FORMAT, datefmt=DATE_FORMAT)
    root = logging.getLogger()
    root.setLevel(level)
    root.handlers.clear()

    # 1. 标准输出 Handler（Docker / 终端实时可见）
    stream_handler = logging.StreamHandler()
    stream_handler.setLevel(level)
    stream_handler.setFormatter(formatter)
    root.addHandler(stream_handler)

    # 2. 文件轮转 Handler（持久化到 data/logs/app.log）
    if log_dir is not None:
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
            file_handler = RotatingFileHandler(
                log_dir / "app.log",
                maxBytes=10 * 1024 * 1024,
                backupCount=5,
                encoding="utf-8",
            )
            file_handler.setLevel(level)
            file_handler.setFormatter(formatter)
            root.addHandler(file_handler)
        except OSError as exc:
            root.warning("无法初始化文件日志目录 %s: %s", log_dir, exc)

    # 降低第三方库噪音
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("werkzeug").setLevel(logging.WARNING)

    _configured = True
    logger = logging.getLogger("douyin")
    logger.info("日志系统初始化完成 (level=%s, dir=%s)", level_str, log_dir or "stdout-only")
    return logger


def register_request_logging(app) -> None:
    """为 Flask 应用注册请求追踪 ID 与访问耗时日志。"""
    access_log = logging.getLogger("douyin.access")

    @app.before_request
    def _start_timer():
        g.request_id = request.headers.get("X-Request-Id") or uuid.uuid4().hex[:8]
        g.request_start = time.monotonic()

    @app.after_request
    def _log_response(response):
        req_id = getattr(g, "request_id", "-")
        response.headers["X-Request-Id"] = req_id

        # 静态资源与高频轮询进度接口降级到 DEBUG，避免刷屏
        path = request.path
        is_quiet = (
            path == "/healthz"
            or path.startswith(("/css/", "/js/", "/img/"))
            or path in ("/api/douyin/progress", "/api/douyin/queue", "/api/douyin-auth/status")
        )
        cost_ms = int((time.monotonic() - getattr(g, "request_start", time.monotonic())) * 1000)
        msg = "[%s] %s %s -> %s (%dms)"
        args = (req_id, request.method, path, response.status_code, cost_ms)

        if response.status_code >= 500:
            access_log.error(msg, *args)
        elif response.status_code >= 400:
            access_log.warning(msg, *args)
        elif is_quiet:
            access_log.debug(msg, *args)
        else:
            access_log.info(msg, *args)
        return response
