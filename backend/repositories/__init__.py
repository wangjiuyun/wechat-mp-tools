"""数据访问层（Repository）：统一封装 MongoDB 7 个核心集合的读写操作。"""

from backend.repositories import douyin_repo, settings_repo

__all__ = ["douyin_repo", "settings_repo"]
