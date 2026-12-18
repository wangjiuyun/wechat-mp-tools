#!/usr/bin/env python3
"""
抖音视频下载工具 — 应用工厂与服务启动入口

架构分层：
- backend/core/      基础设施（统一日志、规范化响应、全局异常）
- backend/services/  业务服务层（文件管理、下载历史、登录服务）
- backend/api/       规范化 REST 接口层（系统、文件、认证、下载）
- frontend/          可独立分离部署的纯静态前端（通过 SERVE_FRONTEND=0 可关闭内置托管）

启动方式：
    python3 app.py                         # 一体化模式（内置前端 + 后端 API）
    SERVE_FRONTEND=0 python3 app.py        # 纯 API 后端模式（配合独立部署的 Nginx 前端）
    LOG_LEVEL=DEBUG python3 app.py         # 开启调试日志
"""

import argparse
import os
import sys
import threading
import webbrowser
from pathlib import Path

from flask import Flask, send_from_directory
from flask_cors import CORS

from backend.runtime import configure_runtime, resource_dir


def _ensure_virtualenv():
    """若项目目录存在本地 venv312，则自动切换解释器。"""
    if getattr(sys, "frozen", False):
        return
    project_root = os.path.dirname(os.path.abspath(__file__))
    venv_python = (
        os.path.join(project_root, "venv312", "Scripts", "python.exe")
        if sys.platform == "win32"
        else os.path.join(project_root, "venv312", "bin", "python")
    )
    if os.path.exists(venv_python) and os.path.abspath(sys.executable) != os.path.abspath(venv_python):
        os.execv(venv_python, [venv_python] + sys.argv)


_ensure_virtualenv()
configure_runtime()

from backend.api import register_blueprints
from backend.config import APP_VERSION, DATA_DIR, ensure_dirs, init_admin_auth
from backend.core.logging_config import register_request_logging, setup_logging
from backend.core.response import fail, register_error_handlers
from backend.db import init_db


def create_app() -> Flask:
    """Flask 应用工厂：统一初始化目录、日志、数据库、CORS、认证、异常与蓝图。"""
    ensure_dirs()
    logger = setup_logging(DATA_DIR / "logs")
    init_db()

    serve_frontend = os.environ.get("SERVE_FRONTEND", "1").strip().lower() not in ("0", "false", "no")
    static_folder = str(resource_dir() / "frontend") if serve_frontend else None

    flask_app = Flask(
        __name__,
        static_folder=static_folder,
        static_url_path="" if serve_frontend else None,
    )

    # 支持前后端分离跨域调用（可通过 CORS_ORIGINS=http://a.com,http://b.com 精确白名单）
    raw_origins = os.environ.get("CORS_ORIGINS", "*").strip()
    origins = "*" if raw_origins == "*" else [o.strip() for o in raw_origins.split(",") if o.strip()]
    CORS(
        flask_app,
        resources={r"/api/*": {"origins": origins}, r"/healthz": {"origins": origins}},
        supports_credentials=True,
        expose_headers=["Content-Disposition", "X-Request-Id"],
    )

    register_request_logging(flask_app)
    register_error_handlers(flask_app)
    init_admin_auth(flask_app)
    register_blueprints(flask_app)

    if serve_frontend:
        @flask_app.route("/favicon.ico")
        def favicon():
            return ("", 204)

        @flask_app.route("/")
        def serve_index():
            return send_from_directory(flask_app.static_folder, "index.html")

        @flask_app.route("/<path:path>")
        def serve_static(path):
            if path.startswith("api/"):
                return fail("接口不存在", status=404, code="NOT_FOUND")
            file_path = Path(flask_app.static_folder) / path
            if file_path.exists() and file_path.is_file():
                return send_from_directory(flask_app.static_folder, path)
            return send_from_directory(flask_app.static_folder, "index.html")

    logger.info(
        "应用就绪 (version=%s, serve_frontend=%s, cors_origins=%s)",
        APP_VERSION,
        serve_frontend,
        origins,
    )
    return flask_app


app = create_app()


def _open_browser(port: int):
    import time
    time.sleep(1)
    webbrowser.open(f"http://localhost:{port}")


def main():
    parser = argparse.ArgumentParser(description="抖音视频下载工具")
    parser.add_argument("--port", type=int, default=5200, help="服务端口 (默认 5200)")
    parser.add_argument("--host", type=str, default="127.0.0.1", help="监听地址")
    parser.add_argument("--no-browser", action="store_true", help="不自动打开浏览器")
    parser.add_argument("--debug", action="store_true", help="调试模式")
    args = parser.parse_args()

    logger = setup_logging(DATA_DIR / "logs")
    logger.info("抖音视频下载工具启动: http://%s:%d", args.host, args.port)

    if not args.no_browser:
        threading.Thread(target=_open_browser, args=(args.port,), daemon=True).start()

    app.run(
        host=args.host,
        port=args.port,
        debug=args.debug,
        threaded=True,
    )


if __name__ == "__main__":
    main()
