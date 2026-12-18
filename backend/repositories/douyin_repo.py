"""
抖音业务核心 Repository（操作 MongoDB 6 个业务集合）
- authors          作者主表（含头像、资料与收藏状态）
- mixes            合集主表
- works            作品元数据表
- download_records 下载落盘历史表
- download_tasks   下载任务表
- work_comments    导出评论表
"""

from __future__ import annotations

import logging
import os
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from backend.db.mongo import get_collection
from backend.services.history_service import normalize_history_source

logger = logging.getLogger("douyin.repo.douyin")

TYPE_ZH_TO_CODE = {
    "视频": "video",
    "短视频": "video",
    "图文": "image",
    "图集": "image",
    "直播回放": "replay",
    "直播": "live",
    "音乐": "music",
    "评论": "comment",
}

TYPE_CODE_TO_ZH = {
    "video": "视频",
    "image": "图文",
    "replay": "直播回放",
    "live": "直播",
    "music": "音乐",
    "comment": "评论",
}

_GENERIC_SOURCES = {"", "单条解析", "未知用户", "未知作者", "未知主播"}


def _to_object_id(raw_id: Any) -> Any:
    if not raw_id:
        return None
    try:
        from bson import ObjectId
        if isinstance(raw_id, ObjectId):
            return raw_id
        s = str(raw_id).strip()
        if ObjectId.is_valid(s):
            return ObjectId(s)
    except Exception:
        pass
    return str(raw_id).strip()


def _format_size(size_bytes: int) -> str:
    if not size_bytes or size_bytes <= 0:
        return "未知"
    if size_bytes >= 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.2f} MB"
    if size_bytes >= 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes} B"


def _format_dt(value: Any) -> str:
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return str(value or "")


def _parse_published_dt(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if isinstance(value, (int, float)) and value > 0:
        ts = float(value) / 1000.0 if value > 1e11 else float(value)
        try:
            return datetime.fromtimestamp(ts)
        except (OSError, OverflowError, ValueError):
            return None
    return None


# ── 1. Authors（作者主表与收藏） ────────────────────────────


def upsert_author(
    sec_uid: str,
    *,
    nickname: str = "",
    avatar_url: str = "",
    unique_id: str = "",
    short_id: str = "",
    uid: str = "",
    signature: str = "",
    follower_count: int | None = None,
    following_count: int | None = None,
    total_favorited: int | None = None,
    aweme_count: int | None = None,
    is_favorite: bool | None = None,
) -> dict[str, Any] | None:
    """新建或更新作者档案；非空字段覆盖更新，不误清空已有头像/签名。"""
    sec_uid = (sec_uid or "").strip()
    if not sec_uid:
        return None
    col = get_collection("authors")
    if col is None:
        return None

    now = datetime.now()
    updates: dict[str, Any] = {"updated_at": now, "last_synced_at": now}
    if nickname and nickname.strip() not in _GENERIC_SOURCES:
        updates["nickname"] = nickname.strip()
    if avatar_url and avatar_url.strip():
        updates["avatar_url"] = avatar_url.strip()
    if unique_id and unique_id.strip():
        updates["unique_id"] = unique_id.strip()
    if short_id and short_id.strip():
        updates["short_id"] = short_id.strip()
    if uid and str(uid).strip():
        updates["uid"] = str(uid).strip()
    if signature is not None and str(signature).strip():
        updates["signature"] = str(signature).strip()
    if follower_count is not None:
        updates["follower_count"] = max(0, int(follower_count))
    if following_count is not None:
        updates["following_count"] = max(0, int(following_count))
    if total_favorited is not None:
        updates["total_favorited"] = max(0, int(total_favorited))
    if aweme_count is not None:
        updates["aweme_count"] = max(0, int(aweme_count))

    on_insert: dict[str, Any] = {
        "sec_uid": sec_uid,
        "uid": "",
        "unique_id": "",
        "short_id": "",
        "nickname": nickname.strip() or "未知作者",
        "avatar_url": avatar_url.strip(),
        "signature": "",
        "follower_count": 0,
        "following_count": 0,
        "total_favorited": 0,
        "aweme_count": 0,
        "is_favorite": False,
        "favorite_at": None,
        "note": "",
        "created_at": now,
    }
    # 避免 $set 与 $setOnInsert 对同一字段冲突
    for k in list(on_insert.keys()):
        if k in updates:
            on_insert.pop(k, None)

    if is_favorite is not None:
        updates["is_favorite"] = bool(is_favorite)
        updates["favorite_at"] = now if is_favorite else None
        on_insert.pop("is_favorite", None)
        on_insert.pop("favorite_at", None)

    col.update_one(
        {"sec_uid": sec_uid},
        {"$set": updates, "$setOnInsert": on_insert},
        upsert=True,
    )
    return format_author_doc(col.find_one({"sec_uid": sec_uid}))


def format_author_doc(doc: dict[str, Any] | None) -> dict[str, Any] | None:
    if not doc:
        return None
    fav_at = doc.get("favorite_at")
    fav_ts = int(fav_at.timestamp() * 1000) if isinstance(fav_at, datetime) else 0
    return {
        "sec_uid": doc.get("sec_uid", ""),
        "uid": doc.get("uid", ""),
        "nickname": doc.get("nickname", "") or "未知作者",
        "avatar": doc.get("avatar_url", ""),
        "avatar_url": doc.get("avatar_url", ""),
        "signature": doc.get("signature", ""),
        "unique_id": doc.get("unique_id", "") or doc.get("short_id", ""),
        "short_id": doc.get("short_id", ""),
        "follower_count": int(doc.get("follower_count") or 0),
        "following_count": int(doc.get("following_count") or 0),
        "total_favorited": int(doc.get("total_favorited") or 0),
        "aweme_count": int(doc.get("aweme_count") or 0),
        "is_favorite": bool(doc.get("is_favorite", False)),
        "favorite_at": _format_dt(fav_at),
        "time": fav_ts,
        "note": doc.get("note", ""),
    }


def get_author(sec_uid: str) -> dict[str, Any] | None:
    col = get_collection("authors")
    if col is None or not sec_uid:
        return None
    return format_author_doc(col.find_one({"sec_uid": sec_uid.strip()}))


def list_authors(favorite_only: bool = False, keyword: str = "", limit: int = 500) -> list[dict[str, Any]]:
    col = get_collection("authors")
    if col is None:
        return []
    query: dict[str, Any] = {}
    if favorite_only:
        query["is_favorite"] = True
    kw = (keyword or "").strip()
    if kw:
        escaped = re.escape(kw)
        query["$or"] = [
            {"nickname": {"$regex": escaped, "$options": "i"}},
            {"unique_id": {"$regex": escaped, "$options": "i"}},
            {"sec_uid": {"$regex": escaped, "$options": "i"}},
        ]
    sort_spec = [("favorite_at", -1), ("updated_at", -1)] if favorite_only else [("updated_at", -1)]
    cursor = col.find(query).sort(sort_spec).limit(limit)
    return [a for a in (format_author_doc(doc) for doc in cursor) if a]


def set_author_favorite(sec_uid: str, is_favorite: bool, profile: dict[str, Any] | None = None) -> dict[str, Any] | None:
    profile = profile or {}
    return upsert_author(
        sec_uid,
        nickname=str(profile.get("nickname") or ""),
        avatar_url=str(profile.get("avatar") or profile.get("avatar_url") or ""),
        unique_id=str(profile.get("unique_id") or ""),
        short_id=str(profile.get("short_id") or ""),
        signature=str(profile.get("signature") or ""),
        follower_count=profile.get("follower_count"),
        following_count=profile.get("following_count"),
        total_favorited=profile.get("total_favorited"),
        aweme_count=profile.get("aweme_count"),
        is_favorite=is_favorite,
    )


def sync_favorite_authors(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """批量同步旧浏览器 localStorage 中的收藏作者到 MongoDB（幂等合并）。"""
    col = get_collection("authors")
    if col is None:
        return []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        sec_uid = str(item.get("sec_uid") or "").strip()
        if not sec_uid:
            continue
        existing = col.find_one({"sec_uid": sec_uid})
        # 若库中已有该作者且头像/昵称非空，则仅确保 is_favorite=True，不覆盖较新资料
        if existing:
            now = datetime.now()
            patch: dict[str, Any] = {"updated_at": now}
            if not existing.get("is_favorite"):
                patch["is_favorite"] = True
                patch["favorite_at"] = now
            if not existing.get("avatar_url") and item.get("avatar"):
                patch["avatar_url"] = str(item["avatar"]).strip()
            if (not existing.get("nickname") or existing.get("nickname") in _GENERIC_SOURCES) and item.get("nickname"):
                patch["nickname"] = str(item["nickname"]).strip()
            if not existing.get("unique_id") and item.get("unique_id"):
                patch["unique_id"] = str(item["unique_id"]).strip()
            col.update_one({"sec_uid": sec_uid}, {"$set": patch})
        else:
            upsert_author(
                sec_uid,
                nickname=str(item.get("nickname") or ""),
                avatar_url=str(item.get("avatar") or item.get("avatar_url") or ""),
                unique_id=str(item.get("unique_id") or ""),
                signature=str(item.get("signature") or ""),
                is_favorite=True,
            )
    return list_authors(favorite_only=True)


# ── 2. Mixes（合集表） ──────────────────────────────────────


def upsert_mix(
    mix_id: str,
    *,
    mix_name: str = "",
    author_sec_uid: str = "",
    author_name: str = "",
    cover_url: str = "",
    desc_text: str = "",
    total_count: int | None = None,
) -> dict[str, Any] | None:
    mix_id = str(mix_id or "").strip()
    if not mix_id:
        return None
    col = get_collection("mixes")
    if col is None:
        return None
    now = datetime.now()
    updates: dict[str, Any] = {"updated_at": now}
    if mix_name:
        updates["mix_name"] = mix_name.strip()
    if author_sec_uid:
        updates["author_sec_uid"] = author_sec_uid.strip()
    if author_name and author_name.strip() not in _GENERIC_SOURCES:
        updates["author_name"] = author_name.strip()
    if cover_url:
        updates["cover_url"] = cover_url.strip()
    if desc_text:
        updates["desc_text"] = desc_text.strip()
    if total_count is not None:
        updates["total_count"] = max(0, int(total_count))

    on_insert = {
        "mix_id": mix_id,
        "mix_name": mix_name.strip() or f"合集_{mix_id}",
        "author_sec_uid": author_sec_uid.strip(),
        "author_name": author_name.strip(),
        "cover_url": cover_url.strip(),
        "desc_text": desc_text.strip(),
        "total_count": int(total_count or 0),
        "created_at": now,
    }
    for k in list(on_insert.keys()):
        if k in updates:
            on_insert.pop(k, None)

    col.update_one(
        {"mix_id": mix_id},
        {"$set": updates, "$setOnInsert": on_insert},
        upsert=True,
    )
    return col.find_one({"mix_id": mix_id})


# ── 3. Works（作品元数据表） ────────────────────────────────


def upsert_work(
    aweme_id: str,
    *,
    author_sec_uid: str = "",
    author_name: str = "",
    mix_id: str = "",
    mix_name: str = "",
    work_type: str = "video",
    title: str = "",
    desc_text: str = "",
    cover_url: str = "",
    music_url: str = "",
    duration_ms: int = 0,
    digg_count: int = 0,
    comment_count: int = 0,
    share_count: int = 0,
    published_at: Any = None,
    source_url: str = "",
    extra: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    aweme_id = str(aweme_id or "").strip()
    if not aweme_id or aweme_id == "unknown":
        return None
    col = get_collection("works")
    if col is None:
        return None
    now = datetime.now()
    pub_dt = _parse_published_dt(published_at)
    updates: dict[str, Any] = {"updated_at": now}
    if author_sec_uid:
        updates["author_sec_uid"] = author_sec_uid.strip()
    if author_name and author_name.strip() not in _GENERIC_SOURCES:
        updates["author_name"] = author_name.strip()
    if mix_id:
        updates["mix_id"] = str(mix_id).strip()
    if mix_name:
        updates["mix_name"] = mix_name.strip()
    if work_type:
        updates["work_type"] = work_type
    if title:
        updates["title"] = title
    if desc_text:
        updates["desc_text"] = desc_text
    if cover_url:
        updates["cover_url"] = cover_url
    if music_url:
        updates["music_url"] = music_url
    if duration_ms:
        updates["duration_ms"] = int(duration_ms)
    if digg_count:
        updates["digg_count"] = int(digg_count)
    if comment_count:
        updates["comment_count"] = int(comment_count)
    if share_count:
        updates["share_count"] = int(share_count)
    if pub_dt is not None:
        updates["published_at"] = pub_dt
    if source_url:
        updates["source_url"] = source_url
    if extra:
        updates["extra"] = extra

    on_insert = {
        "aweme_id": aweme_id,
        "author_sec_uid": author_sec_uid.strip(),
        "author_name": author_name.strip(),
        "mix_id": str(mix_id or "").strip(),
        "mix_name": mix_name.strip(),
        "work_type": work_type or "video",
        "title": title or f"抖音作品_{aweme_id}",
        "desc_text": desc_text,
        "cover_url": cover_url,
        "music_url": music_url,
        "duration_ms": int(duration_ms or 0),
        "digg_count": int(digg_count or 0),
        "comment_count": int(comment_count or 0),
        "share_count": int(share_count or 0),
        "published_at": pub_dt,
        "source_url": source_url,
        "extra": extra or {},
        "created_at": now,
    }
    for k in list(on_insert.keys()):
        if k in updates:
            on_insert.pop(k, None)

    col.update_one(
        {"aweme_id": aweme_id},
        {"$set": updates, "$setOnInsert": on_insert},
        upsert=True,
    )
    return col.find_one({"aweme_id": aweme_id})


# ── 4. Download Records（下载历史表） ───────────────────────


def insert_download_record(
    *,
    title: str,
    item_type: str,
    file_path: str,
    size_bytes: int,
    source: str = "",
    aweme_id: str = "",
    sec_uid: str = "",
    avatar: str = "",
    unique_id: str = "",
    mix_id: str = "",
    mix_name: str = "",
    task_uid: str = "",
    status: str = "completed",
    error_message: str = "",
    media_info: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """写入真实落盘下载记录，并同步维护 authors / mixes / works 集合。"""
    # 彻底禁止写入无实体文件的「批量」「合集」「主页队列」空壳目录记录
    if item_type in ("批量", "合集", "主页队列"):
        logger.debug("已忽略空壳汇总记录写入: type=%s, title=%s", item_type, title)
        return None

    col = get_collection("download_records")
    if col is None:
        return None

    now = datetime.now()
    path_str = str(file_path or "").strip()
    norm_source = normalize_history_source(source, path_str)
    record_type = TYPE_ZH_TO_CODE.get(item_type, item_type if item_type in TYPE_CODE_TO_ZH else "video")
    type_label = TYPE_CODE_TO_ZH.get(record_type, item_type or "视频")

    info = media_info or {}
    sec_uid = (sec_uid or info.get("sec_uid") or "").strip()
    avatar = (avatar or info.get("author_avatar") or "").strip()
    unique_id = (unique_id or info.get("unique_id") or "").strip()
    mix_id = str(mix_id or info.get("mix_id") or "").strip()
    mix_name = (mix_name or info.get("mix_name") or "").strip()
    aweme_id = str(aweme_id or info.get("aweme_id") or "").strip()

    if sec_uid:
        upsert_author(
            sec_uid,
            nickname=norm_source if norm_source not in _GENERIC_SOURCES else str(info.get("nickname") or ""),
            avatar_url=avatar,
            unique_id=unique_id,
            short_id=str(info.get("short_id") or ""),
            uid=str(info.get("author_uid") or ""),
            signature=str(info.get("author_signature") or ""),
        )
    if mix_id:
        upsert_mix(
            mix_id,
            mix_name=mix_name,
            author_sec_uid=sec_uid,
            author_name=norm_source if norm_source not in _GENERIC_SOURCES else "",
        )
    if aweme_id and aweme_id != "unknown":
        upsert_work(
            aweme_id,
            author_sec_uid=sec_uid,
            author_name=norm_source if norm_source not in _GENERIC_SOURCES else "",
            mix_id=mix_id,
            mix_name=mix_name,
            work_type=record_type,
            title=title,
            desc_text=str(info.get("description") or info.get("desc") or ""),
            cover_url=str(info.get("cover") or ""),
            music_url=str(info.get("music_url") or ""),
            duration_ms=int(info.get("duration_ms") or 0),
            digg_count=int(info.get("digg_count") or 0),
            comment_count=int(info.get("comment_count") or 0),
            share_count=int(info.get("share_count") or 0),
            published_at=info.get("published"),
        )

    doc = {
        "aweme_id": aweme_id,
        "author_sec_uid": sec_uid,
        "author_name": norm_source,
        "mix_id": mix_id,
        "mix_name": mix_name,
        "task_uid": task_uid,
        "record_type": record_type,
        "type_label": type_label,
        "title": title or "未命名作品",
        "file_path": path_str,
        "file_size": max(0, int(size_bytes or 0)),
        "status": status or "completed",
        "error_message": error_message or "",
        "downloaded_at": now,
        "updated_at": now,
    }
    # 同一路径同类型重复覆盖下载时，更新原记录避免产生指向同一文件的重复幽灵记录
    if path_str:
        existing = col.find_one({"file_path": path_str, "record_type": record_type, "status": {"$ne": "deleted"}})
        if existing is not None:
            col.update_one({"_id": existing["_id"]}, {"$set": doc})
            doc["_id"] = existing["_id"]
            return doc

    doc["created_at"] = now
    res = col.insert_one(doc)
    doc["_id"] = res.inserted_id
    return doc


def list_download_records(
    *,
    author_sec_uid: str = "",
    author_name: str = "",
    mix_id: str = "",
    record_type: str = "",
    status: str = "",
    keyword: str = "",
    limit: int = 1000,
) -> list[dict[str, Any]] | None:
    """查询下载历史，并自动联表补充作者头像、sec_uid、是否已收藏与合集名称。"""
    col = get_collection("download_records")
    if col is None:
        return None

    query: dict[str, Any] = {"status": {"$ne": "deleted"}}
    if author_sec_uid:
        query["author_sec_uid"] = author_sec_uid.strip()
    if author_name:
        query["author_name"] = author_name.strip()
    if mix_id:
        query["mix_id"] = str(mix_id).strip()
    if record_type:
        code = TYPE_ZH_TO_CODE.get(record_type.strip(), record_type.strip())
        query["record_type"] = code
    if status:
        query["status"] = status.strip()
    kw = (keyword or "").strip()
    if kw:
        escaped = re.escape(kw)
        query["$or"] = [
            {"title": {"$regex": escaped, "$options": "i"}},
            {"author_name": {"$regex": escaped, "$options": "i"}},
            {"mix_name": {"$regex": escaped, "$options": "i"}},
            {"aweme_id": {"$regex": escaped, "$options": "i"}},
        ]

    docs = list(col.find(query).sort([("downloaded_at", -1)]).limit(limit))
    if not docs:
        return []

    # 批量查 authors 与 mixes，避免 N+1 查询
    sec_uids = {d.get("author_sec_uid") for d in docs if d.get("author_sec_uid")}
    names_without_sec = {
        d.get("author_name")
        for d in docs
        if not d.get("author_sec_uid") and d.get("author_name") and d.get("author_name") not in _GENERIC_SOURCES
    }
    mix_ids = {d.get("mix_id") for d in docs if d.get("mix_id")}

    authors_by_sec: dict[str, dict[str, Any]] = {}
    authors_by_name: dict[str, dict[str, Any]] = {}
    authors_col = get_collection("authors")
    if authors_col is not None:
        if sec_uids:
            for a in authors_col.find({"sec_uid": {"$in": list(sec_uids)}}):
                formatted = format_author_doc(a)
                if formatted:
                    authors_by_sec[formatted["sec_uid"]] = formatted
        if names_without_sec:
            for a in authors_col.find({"nickname": {"$in": list(names_without_sec)}}):
                formatted = format_author_doc(a)
                if formatted and formatted["nickname"] not in authors_by_name:
                    authors_by_name[formatted["nickname"]] = formatted

    mixes_by_id: dict[str, dict[str, Any]] = {}
    mixes_col = get_collection("mixes")
    if mixes_col is not None and mix_ids:
        for m in mixes_col.find({"mix_id": {"$in": list(mix_ids)}}):
            mixes_by_id[str(m.get("mix_id") or "")] = m

    results: list[dict[str, Any]] = []
    for doc in docs:
        sec_uid = str(doc.get("author_sec_uid") or "").strip()
        raw_name = normalize_history_source(str(doc.get("author_name") or ""), str(doc.get("file_path") or ""))
        author = authors_by_sec.get(sec_uid) if sec_uid else authors_by_name.get(raw_name)
        if author and not sec_uid:
            sec_uid = author["sec_uid"]

        mix_id_val = str(doc.get("mix_id") or "").strip()
        mix_doc = mixes_by_id.get(mix_id_val) if mix_id_val else None
        mix_name_val = str(doc.get("mix_name") or (mix_doc.get("mix_name") if mix_doc else "") or "").strip()

        size_bytes = int(doc.get("file_size") or 0)
        rec_type = str(doc.get("record_type") or "video")
        type_label = str(doc.get("type_label") or TYPE_CODE_TO_ZH.get(rec_type, "视频"))
        display_source = (author["nickname"] if author and author.get("nickname") not in _GENERIC_SOURCES else "") or raw_name

        results.append({
            "id": str(doc.get("_id") or ""),
            "title": str(doc.get("title") or "未命名作品"),
            "type": type_label,
            "record_type": rec_type,
            "path": str(doc.get("file_path") or ""),
            "source": display_source,
            "size": _format_size(size_bytes),
            "size_bytes": size_bytes,
            "time": _format_dt(doc.get("downloaded_at")),
            "aweme_id": str(doc.get("aweme_id") or ""),
            "sec_uid": sec_uid,
            "avatar": author["avatar"] if author else "",
            "unique_id": author["unique_id"] if author else "",
            "is_favorite": bool(author["is_favorite"]) if author else False,
            "mix_id": mix_id_val,
            "mix_name": mix_name_val,
            "status": str(doc.get("status") or "completed"),
            "error": str(doc.get("error_message") or ""),
        })
    return results


def find_sample_aweme_id_for_author(author_name: str) -> str:
    """在下载记录中查找某个作者名下最近一条带有有效 aweme_id 的记录，供反查作者使用。"""
    col = get_collection("download_records")
    if col is None or not author_name:
        return ""
    cursor = col.find({
        "author_name": author_name.strip(),
        "aweme_id": {"$nin": ["", "unknown", None]},
    }).sort([("downloaded_at", -1)]).limit(5)
    for doc in cursor:
        aid = str(doc.get("aweme_id") or "").strip()
        if aid.isdigit():
            return aid
    return ""


def backfill_author_for_records(
    *,
    sec_uid: str,
    nickname: str,
    old_author_name: str = "",
    aweme_id: str = "",
) -> int:
    """反查出作者后，回填关联的下载记录与作品记录的 author_sec_uid（不污染「单条解析」下的其他作者）。"""
    col = get_collection("download_records")
    if col is None or not sec_uid:
        return 0

    now = datetime.now()
    updated = 0
    clean_nick = (nickname or "").strip()
    old_name = (old_author_name or "").strip()

    # 1. 按 aweme_id 精确回填（即使原先在「单条解析」下也能精准归位）
    if aweme_id and aweme_id != "unknown":
        patch: dict[str, Any] = {"author_sec_uid": sec_uid, "updated_at": now}
        if clean_nick and clean_nick not in _GENERIC_SOURCES:
            patch["author_name"] = clean_nick
        res = col.update_many({"aweme_id": aweme_id}, {"$set": patch})
        updated += int(getattr(res, "modified_count", 0) or 0)

        works_col = get_collection("works")
        if works_col is not None:
            works_col.update_many(
                {"aweme_id": aweme_id},
                {"$set": {"author_sec_uid": sec_uid, "author_name": clean_nick or old_name, "updated_at": now}},
            )

    # 2. 若旧作者名是具体昵称（非「单条解析」等泛称），将该作者名下未绑定的老记录一并回填
    if old_name and old_name not in _GENERIC_SOURCES:
        res2 = col.update_many(
            {
                "author_name": old_name,
                "$or": [{"author_sec_uid": ""}, {"author_sec_uid": None}, {"author_sec_uid": {"$exists": False}}],
            },
            {"$set": {"author_sec_uid": sec_uid, "updated_at": now}},
        )
        updated += int(getattr(res2, "modified_count", 0) or 0)

    return updated


def delete_download_record(
    *,
    record_id: str = "",
    file_path: str = "",
    index: int | None = None,
) -> dict[str, Any] | None:
    """删除单条下载记录（优先 record_id -> file_path -> index），返回被删记录字典。"""
    col = get_collection("download_records")
    if col is None:
        return None

    target_doc = None
    if record_id:
        oid = _to_object_id(record_id)
        target_doc = col.find_one({"_id": oid})
    if target_doc is None and file_path:
        target_doc = col.find_one({"file_path": file_path.strip()})
    if target_doc is None and isinstance(index, int) and index >= 0:
        docs = list(col.find({"status": {"$ne": "deleted"}}).sort([("downloaded_at", -1)]).skip(index).limit(1))
        if docs:
            target_doc = docs[0]

    if target_doc is None:
        return None

    col.delete_one({"_id": target_doc["_id"]})
    return {
        "id": str(target_doc.get("_id") or ""),
        "title": str(target_doc.get("title") or ""),
        "path": str(target_doc.get("file_path") or ""),
        "source": str(target_doc.get("author_name") or ""),
    }


def purge_records_by_deleted_path(deleted_target: Path) -> int:
    """磁盘文件/目录被删除后，级联清理 MongoDB 中指向该路径或其子路径的记录。"""
    col = get_collection("download_records")
    if col is None:
        return 0
    resolved_target = str(deleted_target.resolve())
    ids_to_delete = []
    for doc in col.find({}, {"_id": 1, "file_path": 1}):
        raw_p = str(doc.get("file_path") or "").strip()
        if not raw_p:
            continue
        try:
            rp = str(Path(raw_p).resolve())
            if rp == resolved_target or rp.startswith(resolved_target + os.sep):
                ids_to_delete.append(doc["_id"])
        except OSError:
            continue
    if not ids_to_delete:
        return 0
    res = col.delete_many({"_id": {"$in": ids_to_delete}})
    return int(getattr(res, "deleted_count", len(ids_to_delete)) or 0)


def clear_all_download_records() -> int:
    col = get_collection("download_records")
    if col is None:
        return 0
    res = col.delete_many({})
    return int(getattr(res, "deleted_count", 0) or 0)


# ── 5. Download Tasks（任务表） ─────────────────────────────


def create_task(
    *,
    task_type: str,
    target_key: str = "",
    author_sec_uid: str = "",
    mix_id: str = "",
    rules: dict[str, Any] | None = None,
    total_count: int = 0,
    status: str = "downloading",
) -> str:
    """创建下载任务记录并返回 task_uid；未启用 MongoDB 时仍返回有效 UUID。"""
    task_uid = uuid.uuid4().hex
    col = get_collection("download_tasks")
    if col is None:
        return task_uid
    now = datetime.now()
    try:
        col.insert_one({
            "task_uid": task_uid,
            "task_type": task_type,
            "author_sec_uid": author_sec_uid.strip(),
            "mix_id": str(mix_id or "").strip(),
            "target_key": target_key,
            "rules": rules or {},
            "status": status,
            "total_count": int(total_count or 0),
            "success_count": 0,
            "skipped_count": 0,
            "failed_count": 0,
            "error_message": "",
            "started_at": now,
            "finished_at": None,
            "created_at": now,
            "updated_at": now,
        })
    except Exception as exc:
        logger.warning("写入 download_tasks 失败: %s", exc)
    return task_uid


def update_task(
    task_uid: str,
    *,
    status: str | None = None,
    total_count: int | None = None,
    success_count: int | None = None,
    skipped_count: int | None = None,
    failed_count: int | None = None,
    error_message: str | None = None,
    author_sec_uid: str | None = None,
    mix_id: str | None = None,
    finished: bool = False,
) -> None:
    if not task_uid:
        return
    col = get_collection("download_tasks")
    if col is None:
        return
    now = datetime.now()
    patch: dict[str, Any] = {"updated_at": now}
    if status is not None:
        patch["status"] = status
    if total_count is not None:
        patch["total_count"] = int(total_count)
    if success_count is not None:
        patch["success_count"] = int(success_count)
    if skipped_count is not None:
        patch["skipped_count"] = int(skipped_count)
    if failed_count is not None:
        patch["failed_count"] = int(failed_count)
    if error_message is not None:
        patch["error_message"] = str(error_message)[:500]
    if author_sec_uid is not None:
        patch["author_sec_uid"] = author_sec_uid.strip()
    if mix_id is not None:
        patch["mix_id"] = str(mix_id).strip()
    if finished:
        patch["finished_at"] = now
    try:
        col.update_one({"task_uid": task_uid}, {"$set": patch})
    except Exception as exc:
        logger.warning("更新 download_tasks 失败 (%s): %s", task_uid, exc)


def list_tasks(limit: int = 50) -> list[dict[str, Any]]:
    col = get_collection("download_tasks")
    if col is None:
        return []
    docs = col.find({}).sort([("created_at", -1)]).limit(limit)
    out = []
    for d in docs:
        out.append({
            "task_uid": d.get("task_uid", ""),
            "task_type": d.get("task_type", ""),
            "author_sec_uid": d.get("author_sec_uid", ""),
            "mix_id": d.get("mix_id", ""),
            "target_key": d.get("target_key", ""),
            "status": d.get("status", ""),
            "total_count": int(d.get("total_count") or 0),
            "success_count": int(d.get("success_count") or 0),
            "skipped_count": int(d.get("skipped_count") or 0),
            "failed_count": int(d.get("failed_count") or 0),
            "error_message": d.get("error_message", ""),
            "started_at": _format_dt(d.get("started_at")),
            "finished_at": _format_dt(d.get("finished_at")),
        })
    return out


# ── 6. Work Comments（评论表） ──────────────────────────────


def upsert_comments(aweme_id: str, comments: list[dict[str, Any]]) -> int:
    """将导出的作品评论拆解写入 work_comments 集合，返回写入条数。"""
    aweme_id = str(aweme_id or "").strip()
    col = get_collection("work_comments")
    if col is None or not aweme_id or not comments:
        return 0
    now = datetime.now()
    saved = 0
    for c in comments:
        if not isinstance(c, dict):
            continue
        cid = str(c.get("cid") or c.get("comment_id") or "").strip()
        if not cid:
            continue
        user = c.get("user") if isinstance(c.get("user"), dict) else {}
        avatar_thumb = user.get("avatar_thumb") if isinstance(user.get("avatar_thumb"), dict) else {}
        avatar_list = avatar_thumb.get("url_list") or []
        avatar = avatar_list[0] if avatar_list else str(c.get("user_avatar") or "")
        comment_dt = _parse_published_dt(c.get("create_time"))
        doc = {
            "aweme_id": aweme_id,
            "cid": cid,
            "parent_cid": str(c.get("reply_id") or c.get("parent_cid") or "").strip(),
            "user_sec_uid": str(user.get("sec_uid") or c.get("user_sec_uid") or "").strip(),
            "user_nickname": str(user.get("nickname") or c.get("nickname") or c.get("user_nickname") or "").strip(),
            "user_avatar": avatar,
            "content": str(c.get("text") or c.get("content") or ""),
            "digg_count": int(c.get("digg_count") or 0),
            "reply_count": int(c.get("reply_comment_total") or c.get("reply_count") or 0),
            "ip_label": str(c.get("ip_label") or ""),
            "comment_time": comment_dt,
            "updated_at": now,
        }
        try:
            col.update_one(
                {"cid": cid},
                {"$set": doc, "$setOnInsert": {"created_at": now}},
                upsert=True,
            )
            saved += 1
        except Exception:
            continue
    return saved
