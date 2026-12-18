"""MongoDB 数据库基础设施层（连接管理、集合索引、老数据迁移）。"""

from backend.db.mongo import (
    COLLECTIONS,
    close_db,
    get_collection,
    get_db,
    get_db_status,
    init_db,
    is_db_enabled,
    set_db_for_test,
)

__all__ = [
    "COLLECTIONS",
    "close_db",
    "get_collection",
    "get_db",
    "get_db_status",
    "init_db",
    "is_db_enabled",
    "set_db_for_test",
]
