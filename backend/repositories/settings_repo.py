"""系统配置 Repository（对应 MongoDB `sys_settings` 集合）。"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from backend.db.mongo import get_collection

logger = logging.getLogger("douyin.repo.settings")


def load_settings_from_db() -> dict[str, Any] | None:
    """从 MongoDB 读取全部用户配置；未连接 MongoDB 时返回 None。"""
    col = get_collection("sys_settings")
    if col is None:
        return None
    try:
        result: dict[str, Any] = {}
        for doc in col.find({}):
            key = str(doc.get("_id") or "")
            if not key or key.startswith("_"):
                continue
            result[key] = doc.get("value")
        return result
    except Exception as exc:
        logger.warning("读取 MongoDB sys_settings 失败，回退 JSON: %s", exc)
        return None


def save_settings_to_db(settings: dict[str, Any]) -> bool:
    """将配置字典写入 MongoDB `sys_settings` 集合；未连接时返回 False。"""
    col = get_collection("sys_settings")
    if col is None:
        return False
    now = datetime.now()
    try:
        for key, value in settings.items():
            if not key or str(key).startswith("_"):
                continue
            col.update_one(
                {"_id": str(key)},
                {"$set": {"value": value, "updated_at": now}},
                upsert=True,
            )
        return True
    except Exception as exc:
        logger.warning("写入 MongoDB sys_settings 失败: %s", exc)
        return False
