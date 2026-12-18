"""
MongoDB 集合索引定义（7 个核心集合）
集合清单：
1. authors           — 抖音作者主表（sec_uid 唯一，含头像/昵称/抖音号/粉丝数/收藏状态）
2. mixes             — 合集主表（mix_id 唯一，关联作者）
3. works             — 作品元数据表（aweme_id 唯一，关联作者与合集）
4. download_records  — 真实本地下载记录表（替代 douyin_history.json）
5. download_tasks    — 下载任务记录表（单条/多链接/主页/合集/直播/评论）
6. work_comments     — 导出评论结构化表（cid 唯一，按作品与点赞排序）
7. sys_settings      — 系统配置与凭证表（_id 即配置项键名）
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("douyin.db.indexes")

ASC = 1
DESC = -1


def ensure_indexes(db: Any) -> None:
    """幂等创建全部集合索引。"""
    # 1. authors
    db["authors"].create_index([("sec_uid", ASC)], unique=True, name="uk_sec_uid")
    db["authors"].create_index([("is_favorite", DESC), ("favorite_at", DESC)], name="idx_favorite")
    db["authors"].create_index([("nickname", ASC)], name="idx_nickname")

    # 2. mixes
    db["mixes"].create_index([("mix_id", ASC)], unique=True, name="uk_mix_id")
    db["mixes"].create_index([("author_sec_uid", ASC)], name="idx_mix_author")
    db["mixes"].create_index([("mix_name", ASC)], name="idx_mix_name")

    # 3. works
    db["works"].create_index([("aweme_id", ASC)], unique=True, name="uk_aweme_id")
    db["works"].create_index([("author_sec_uid", ASC), ("published_at", DESC)], name="idx_work_author_pub")
    db["works"].create_index([("mix_id", ASC)], name="idx_work_mix")
    db["works"].create_index([("work_type", ASC)], name="idx_work_type")

    # 4. download_records
    db["download_records"].create_index([("downloaded_at", DESC)], name="idx_dl_time")
    db["download_records"].create_index([("author_sec_uid", ASC), ("downloaded_at", DESC)], name="idx_dl_author_sec")
    db["download_records"].create_index([("author_name", ASC), ("downloaded_at", DESC)], name="idx_dl_author_name")
    db["download_records"].create_index([("aweme_id", ASC), ("record_type", ASC)], name="idx_dl_aweme_type")
    db["download_records"].create_index([("mix_id", ASC)], name="idx_dl_mix")
    db["download_records"].create_index([("status", ASC)], name="idx_dl_status")
    db["download_records"].create_index([("file_path", ASC)], name="idx_dl_path")

    # 5. download_tasks
    db["download_tasks"].create_index([("task_uid", ASC)], unique=True, name="uk_task_uid")
    db["download_tasks"].create_index([("status", ASC), ("created_at", DESC)], name="idx_task_status_time")
    db["download_tasks"].create_index([("target_key", ASC)], name="idx_task_target")

    # 6. work_comments
    db["work_comments"].create_index([("cid", ASC)], unique=True, name="uk_comment_cid")
    db["work_comments"].create_index([("aweme_id", ASC), ("digg_count", DESC)], name="idx_comment_aweme_digg")
    db["work_comments"].create_index([("parent_cid", ASC)], name="idx_comment_parent")

    logger.info("MongoDB 全部集合索引已就绪")
