#!/usr/bin/env python3
"""
抖音视频下载工具 — Web 端应用
Flask 后端 + Web 前端

启动方式：
    python3 app.py              # 默认启动（自动打开浏览器）
    python3 app.py --port 5200  # 指定端口
    python3 app.py --no-browser # 仅启动服务，不自动打开浏览器
"""

import os
import sys


def ensure_virtualenv():
    """检测当前是否运行在虚拟环境 venv312 中。
    如果不是，并且检测到本地存在 venv312，则自动使用 venv312 的 python 解释器重载当前脚本。
    """
    if getattr(sys, "frozen", False):
        return
    project_root = os.path.dirname(os.path.abspath(__file__))
    if sys.platform == "win32":
        venv_python = os.path.join(project_root, "venv312", "Scripts", "python.exe")
    else:
        venv_python = os.path.join(project_root, "venv312", "bin", "python")
    if os.path.exists(venv_python):
        current_exe = os.path.abspath(sys.executable)
        target_exe = os.path.abspath(venv_python)
        if current_exe != target_exe:
            print(f"[Env Auto-Switch] 检测到虚拟环境，正在自动切换至: {venv_python}", flush=True)
            args = [venv_python] + sys.argv
            os.execv(venv_python, args)


ensure_virtualenv()

import argparse
import threading
import webbrowser
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS

from backend.runtime import configure_runtime, resource_dir

configure_runtime()

from backend.config import APP_VERSION, ensure_dirs, get_settings, init_admin_auth, save_settings
from backend.douyin import douyin_bp
from backend.douyin_login import douyin_login_bp

# ── Flask 应用 ────────────────────────────────────────────
static_folder_path = resource_dir() / "frontend"

app = Flask(
    __name__,
    static_folder=str(static_folder_path),
    static_url_path="",
)
CORS(app)
init_admin_auth(app)

# 注册抖音蓝图
app.register_blueprint(douyin_bp)
app.register_blueprint(douyin_login_bp)

# 确保必要目录就绪
ensure_dirs()


# ── 前端路由 ──────────────────────────────────────────────

@app.route("/favicon.ico")
def favicon():
    return ("", 204)


@app.route("/")
def serve_index():
    """SPA 主页面"""
    return send_from_directory(app.static_folder, "index.html")


@app.route("/<path:path>")
def serve_static(path):
    """静态文件"""
    file_path = Path(app.static_folder) / path
    if file_path.exists():
        return send_from_directory(app.static_folder, path)
    # SPA fallback
    return send_from_directory(app.static_folder, "index.html")


# ── 应用设置 API ──────────────────────────────────────────

@app.route("/api/settings", methods=["GET"])
def api_get_settings():
    return jsonify(get_settings())


@app.route("/api/settings", methods=["POST"])
def api_save_settings():
    from backend.douyin_login import invalidate_douyin_cache, normalize_douyin_cookie

    data = request.get_json() or {}
    if "douyin_cookie" in data:
        data["douyin_cookie"] = normalize_douyin_cookie(str(data.get("douyin_cookie") or ""))
        invalidate_douyin_cache()
    settings = get_settings()
    settings.update(data)
    save_settings(settings)
    return jsonify({"message": "设置已保存"})


@app.route("/healthz")
def healthz():
    """服务健康检查"""
    return jsonify({"status": "ok", "version": APP_VERSION, "mode": "douyin"})


# ── 启动 ──────────────────────────────────────────────────

def open_browser(port: int):
    """延迟 1 秒后打开浏览器"""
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

    ensure_dirs()

    print()
    print("=" * 56)
    print("  🎵 抖音视频下载工具")
    print(f"  🌐 http://{args.host}:{args.port}")
    print("=" * 56)
    print()

    if not args.no_browser:
        threading.Thread(target=open_browser, args=(args.port,), daemon=True).start()

    app.run(
        host=args.host,
        port=args.port,
        debug=args.debug,
        threaded=True,
    )


if __name__ == "__main__":
    main()
