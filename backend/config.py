"""
全局配置管理模块
管理应用设置、数据目录路径与抖音下载参数
"""

import hmac
import json
import os
import re
import tempfile
from pathlib import Path

from backend.runtime import app_dir

# ── 版本号 ────────────────────────────────────────────────
APP_VERSION = "2.4.0"

# ── 路径配置 ──────────────────────────────────────────────
SCRIPT_DIR = app_dir()
DATA_DIR = SCRIPT_DIR / "data"
OUTPUT_DIR = DATA_DIR / "douyin_downloads"
APP_SETTINGS_FILE = DATA_DIR / "app_settings.json"

# ── 默认应用设置 ──────────────────────────────────────────
DEFAULT_SETTINGS = {
    "download_dir": str(OUTPUT_DIR),
    "save_media_text": False,
    "media_use_folders": False,
    "save_douyin_bgm": True,
    "max_retries": 3,
    "admin_password": os.environ.get("ADMIN_PASSWORD", ""),
}


def ensure_dirs():
    """确保必要的数据与下载目录存在"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def load_json(filepath: Path, default=None):
    """安全地加载 JSON 文件（兼容 Windows BOM 头部与非法字符）"""
    if default is None:
        default = {}
    try:
        if filepath.exists():
            content = filepath.read_bytes().decode("utf-8-sig", errors="replace")
            return json.loads(content)
    except Exception:
        pass
    return default


def save_json(filepath: Path, data):
    """安全地原子保存 JSON 文件（防止并发读写损坏或断电截断）"""
    filepath.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(data, ensure_ascii=False, indent=2)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            errors="replace",
            dir=str(filepath.parent),
            prefix=f".{filepath.name}.",
            suffix=".tmp",
            delete=False,
        ) as f:
            tmp_path = f.name
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, filepath)
    except Exception:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        raise


def get_settings() -> dict:
    """获取应用设置（优先从 MongoDB sys_settings 读取，未连接数据库时回退 JSON）。"""
    from backend.repositories.settings_repo import load_settings_from_db

    db_settings = load_settings_from_db()
    if db_settings is not None:
        settings = DEFAULT_SETTINGS.copy()
        settings.update(db_settings)
    else:
        settings = load_json(APP_SETTINGS_FILE, DEFAULT_SETTINGS.copy())
        for key, val in DEFAULT_SETTINGS.items():
            if key not in settings:
                settings[key] = val

    if not settings.get("admin_password") and os.environ.get("ADMIN_PASSWORD"):
        settings["admin_password"] = os.environ.get("ADMIN_PASSWORD", "").strip()

    env_dir = os.environ.get("DOWNLOAD_DIR", "").strip()
    in_docker = os.path.exists("/.dockerenv")
    if env_dir or in_docker:
        current = str(settings.get("download_dir") or "")
        is_windows_drive = os.name != "nt" and bool(
            re.match(r"^[A-Za-z]:[\\/]", current)
        )
        try:
            current_ok = (
                bool(current) and not is_windows_drive and Path(current).exists()
            )
        except OSError:
            current_ok = False
        if not current_ok:
            settings["download_dir"] = env_dir or str(OUTPUT_DIR)
    return settings


def save_settings(settings: dict):
    """保存应用设置（写入 MongoDB，同时保留本地 JSON 兜底副本）。"""
    from backend.repositories.settings_repo import save_settings_to_db

    save_settings_to_db(settings)
    try:
        save_json(APP_SETTINGS_FILE, settings)
    except Exception:
        pass


# ── 代理兼容接口（已精简移除代理池，保留空实现以兼容抖音模块调用） ──


def get_proxy_config() -> dict:
    return {"enabled": False}


def get_proxy_url(config: dict | None = None) -> str | None:
    return None


def get_proxies_dict(config: dict | None = None) -> dict | None:
    return None


def report_proxy_status(proxy_url: str | None, success: bool):
    return None


def init_admin_auth(app):
    """可选的 Web 访问密码保护中间件（配置 ADMIN_PASSWORD 时生效）。"""
    from flask import Response, request

    @app.before_request
    def _check_admin_auth():
        settings = get_settings()
        admin_pass = str(
            settings.get("admin_password") or os.environ.get("ADMIN_PASSWORD", "")
        ).strip()
        if not admin_pass:
            return None

        if request.method == "OPTIONS" or request.path == "/healthz":
            return None

        auth = request.authorization
        if auth and auth.password and hmac.compare_digest(auth.password, admin_pass):
            return None

        supplied = ""
        auth_hdr = request.headers.get("Authorization", "")
        if auth_hdr.lower().startswith("bearer "):
            supplied = auth_hdr[7:].strip()
        elif request.args.get("auth"):
            supplied = request.args.get("auth", "").strip()
        elif request.cookies.get("admin_auth"):
            supplied = request.cookies.get("admin_auth", "").strip()

        if supplied and hmac.compare_digest(supplied, admin_pass):
            return None

        return Response(
            "需要管理员权限，请输入管理密码",
            status=401,
            headers={
                "WWW-Authenticate": 'Basic realm="Douyin Downloader Admin", charset="UTF-8"'
            },
            mimetype="text/plain; charset=utf-8",
        )
