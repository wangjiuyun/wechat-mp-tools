"""
MongoDB 连接与生命周期管理模块
- 通过环境变量 MONGO_URI / MONGO_DB 连接 MongoDB（默认适配 docker-compose 内的 mongo:7）
- 启动时自动重试连通、创建全部集合索引并执行一次幂等的旧 JSON 数据迁移
- 未配置 MONGO_URI 时自动降级为本地 JSON 兼容模式，便于轻量调试与单元测试
"""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Any

logger = logging.getLogger("douyin.db.mongo")

COLLECTIONS = (
    "authors",
    "mixes",
    "works",
    "download_records",
    "download_tasks",
    "work_comments",
    "sys_settings",
)

_lock = threading.RLock()
_client: Any = None
_db: Any = None
_initialized = False
_last_error: str = ""
_last_connect_attempt: float = 0.0
_RECONNECT_COOLDOWN_SECONDS = 30.0


def _resolve_mongo_config() -> tuple[str, str]:
    uri = os.environ.get("MONGO_URI", "").strip()
    db_name = os.environ.get("MONGO_DB", "douyin_downloader").strip() or "douyin_downloader"
    return uri, db_name


def init_db(retries: int = 5, retry_delay: float = 1.5, run_migration: bool = True) -> bool:
    """初始化 MongoDB 连接、建索引并执行旧 JSON 一次性迁移。返回是否成功连接 MongoDB。"""
    global _client, _db, _initialized, _last_error, _last_connect_attempt

    with _lock:
        if _db is not None and _initialized:
            return True

        _last_connect_attempt = time.monotonic()
        uri, db_name = _resolve_mongo_config()
        if not uri:
            _initialized = True
            _last_error = ""
            logger.info("未配置 MONGO_URI，将以本地 JSON 兼容模式运行")
            return False

        try:
            from pymongo import MongoClient
        except ImportError as exc:
            _last_error = f"缺少 pymongo 依赖: {exc}"
            logger.error(_last_error)
            _initialized = True
            return False

        last_exc: Exception | None = None
        for attempt in range(1, max(1, retries) + 1):
            try:
                client = MongoClient(
                    uri,
                    serverSelectionTimeoutMS=5000,
                    connectTimeoutMS=5000,
                    socketTimeoutMS=15000,
                    maxPoolSize=50,
                    tz_aware=False,
                )
                client.admin.command("ping")
                _client = client
                _db = client[db_name]
                _last_error = ""
                _initialized = True
                logger.info("MongoDB 连接成功 (db=%s)", db_name)
                break
            except Exception as exc:
                last_exc = exc
                logger.warning("MongoDB 第 %d/%d 次连接失败: %s", attempt, retries, exc)
                if attempt < retries:
                    time.sleep(retry_delay)

        if _db is None:
            _last_error = str(last_exc or "MongoDB 连接失败")
            _initialized = True
            logger.error("MongoDB 初始化失败，将降级运行: %s", _last_error)
            return False

        try:
            from backend.db.indexes import ensure_indexes
            ensure_indexes(_db)
        except Exception as exc:
            logger.warning("MongoDB 索引初始化出现异常: %s", exc)

        if run_migration:
            try:
                from backend.db.migrate_json import migrate_from_json
                migrate_from_json(_db)
            except Exception as exc:
                logger.warning("旧 JSON 数据迁移异常（不影响服务启动）: %s", exc)

        return True


def get_db() -> Any:
    """获取当前活跃的 MongoDB Database 实例；配置了 MONGO_URI 但暂未连通时按冷却间隔自动重连。"""
    if _db is not None:
        return _db
    if not os.environ.get("MONGO_URI", "").strip():
        return None
    if not _initialized:
        init_db()
    elif (time.monotonic() - _last_connect_attempt) >= _RECONNECT_COOLDOWN_SECONDS:
        init_db(retries=1, retry_delay=0.5, run_migration=True)
    return _db


def get_collection(name: str) -> Any:
    """按集合名获取 Collection；未连接时返回 None。"""
    db = get_db()
    if db is None:
        return None
    return db[name]


def is_db_enabled() -> bool:
    """判断当前是否已连接到 MongoDB。"""
    return get_db() is not None


def get_db_status() -> dict[str, Any]:
    """返回数据库运行状态，供 /healthz 与 /api/system/info 展示。"""
    db = get_db()
    if db is None:
        return {
            "type": "json",
            "connected": False,
            "database": "",
            "error": _last_error,
        }
    try:
        if _client is not None:
            _client.admin.command("ping")
        return {
            "type": "mongodb",
            "connected": True,
            "database": getattr(db, "name", os.environ.get("MONGO_DB", "douyin_downloader")),
            "error": "",
        }
    except Exception as exc:
        return {
            "type": "mongodb",
            "connected": False,
            "database": getattr(db, "name", ""),
            "error": str(exc),
        }


def set_db_for_test(fake_db: Any) -> None:
    """仅供单元测试注入内存假数据库实例。"""
    global _db, _client, _initialized, _last_error
    with _lock:
        _client = None
        _db = fake_db
        _initialized = True
        _last_error = ""


def close_db() -> None:
    """关闭 MongoDB 连接（优雅退出或测试清理）。"""
    global _client, _db, _initialized, _last_connect_attempt
    with _lock:
        if _client is not None:
            try:
                _client.close()
            except Exception:
                pass
        _client = None
        _db = None
        _initialized = False
        _last_connect_attempt = 0.0
