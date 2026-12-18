"""
抖音作者管理、收藏同步、老记录反查与任务查询 API 路由层
"""

from __future__ import annotations

import logging
import re

from flask import Blueprint, request

from backend.core.errors import AppError
from backend.core.response import ok
from backend.db import is_db_enabled
from backend.repositories import douyin_repo

logger = logging.getLogger("douyin.api.authors")
douyin_authors_bp = Blueprint("douyin_authors", __name__, url_prefix="/api/douyin")


def _extract_author_from_detail(detail: dict) -> dict:
    """从抖音作品详情或用户详情字典中统一提取作者资料。"""
    author = detail.get("author") or detail.get("authorInfo") or detail.get("user") or {}
    if not isinstance(author, dict):
        return {}
    avatar = ""
    for key in ("avatar_thumb", "avatar_larger", "avatar_medium", "avatarThumb", "avatarLarger"):
        val = author.get(key)
        if isinstance(val, dict):
            urls = val.get("url_list") or val.get("urlList") or []
            if urls:
                avatar = str(urls[0])
                break
        elif isinstance(val, str) and val.startswith("http"):
            avatar = val
            break
    return {
        "sec_uid": str(author.get("sec_uid") or author.get("secUid") or "").strip(),
        "uid": str(author.get("uid") or "").strip(),
        "nickname": str(author.get("nickname") or "").strip(),
        "avatar_url": avatar,
        "unique_id": str(author.get("unique_id") or author.get("uniqueId") or "").strip(),
        "short_id": str(author.get("short_id") or author.get("shortId") or "").strip(),
        "signature": str(author.get("signature") or "").strip(),
        "follower_count": author.get("follower_count") or author.get("mplatform_followers_count"),
        "following_count": author.get("following_count"),
        "total_favorited": author.get("total_favorited"),
        "aweme_count": author.get("aweme_count"),
    }


@douyin_authors_bp.route("/authors", methods=["GET"])
def api_list_authors():
    """查询作者列表（支持 ?favorite=1&q=关键词）。"""
    fav_only = request.args.get("favorite", "").strip().lower() in ("1", "true", "yes")
    keyword = request.args.get("q", "").strip()
    authors = douyin_repo.list_authors(favorite_only=fav_only, keyword=keyword)
    return ok({"authors": authors, "total": len(authors)})


@douyin_authors_bp.route("/authors/favorites", methods=["GET"])
def api_list_favorite_authors():
    """获取已收藏作者列表（按收藏时间倒序）。"""
    authors = douyin_repo.list_authors(favorite_only=True)
    return ok({"authors": authors, "total": len(authors), "db_enabled": is_db_enabled()})


@douyin_authors_bp.route("/authors/<sec_uid>/favorite", methods=["POST"])
def api_add_favorite_author(sec_uid: str):
    """收藏指定作者到「作者主页」（若尚未建档则自动入库）。"""
    sec_uid = (sec_uid or "").strip()
    if not sec_uid:
        raise AppError("sec_uid 不能为空", status=400, code="MISSING_SEC_UID")
    payload = request.get_json(silent=True) or {}
    author = douyin_repo.set_author_favorite(sec_uid, True, profile=payload)
    if author is None:
        # MongoDB 未连接时的轻量回退响应
        author = {
            "sec_uid": sec_uid,
            "nickname": str(payload.get("nickname") or "未知作者"),
            "avatar": str(payload.get("avatar") or payload.get("avatar_url") or ""),
            "unique_id": str(payload.get("unique_id") or ""),
            "signature": str(payload.get("signature") or ""),
            "is_favorite": True,
        }
    logger.info("已收藏作者: sec_uid=%s, nickname=%s", sec_uid[:20], author.get("nickname"))
    return ok({"author": author}, message="已加入作者主页收藏")


@douyin_authors_bp.route("/authors/<sec_uid>/favorite", methods=["DELETE"])
def api_remove_favorite_author(sec_uid: str):
    """取消收藏指定作者。"""
    sec_uid = (sec_uid or "").strip()
    if not sec_uid:
        raise AppError("sec_uid 不能为空", status=400, code="MISSING_SEC_UID")
    author = douyin_repo.set_author_favorite(sec_uid, False)
    logger.info("已取消收藏作者: sec_uid=%s", sec_uid[:20])
    return ok({"author": author, "sec_uid": sec_uid}, message="已取消收藏")


@douyin_authors_bp.route("/authors/favorites/sync", methods=["POST"])
def api_sync_favorite_authors():
    """批量同步旧浏览器 localStorage 收藏列表到 MongoDB。"""
    payload = request.get_json(silent=True) or {}
    items = payload.get("authors") if isinstance(payload, dict) else []
    if not isinstance(items, list):
        raise AppError("authors 参数必须为数组", status=400, code="INVALID_AUTHORS")
    authors = douyin_repo.sync_favorite_authors(items)
    logger.info("已同步收藏作者: incoming=%d, total=%d", len(items), len(authors))
    return ok({"authors": authors, "total": len(authors)}, message="收藏列表已同步")


@douyin_authors_bp.route("/authors/resolve", methods=["POST"])
def api_resolve_author():
    """
    反查作者信息并回填历史记录：
    支持传入 aweme_id、author_name 或 sec_uid，按需向抖音接口查出完整作者档案，
    写入 MongoDB authors 集合、回填 download_records 关联，并可选直接加入收藏。
    """
    from backend.douyin.client import DouyinClient

    payload = request.get_json(silent=True) or {}
    aweme_id = str(payload.get("aweme_id") or "").strip()
    author_name = str(payload.get("author_name") or "").strip()
    sec_uid = str(payload.get("sec_uid") or "").strip()
    favorite = bool(payload.get("favorite", False))

    if not sec_uid and not aweme_id and author_name:
        aweme_id = douyin_repo.find_sample_aweme_id_for_author(author_name)
    if not aweme_id and payload.get("path"):
        m = re.search(r"(?:^|[/\\_])(\d{18,20})(?:_|\.)", str(payload.get("path")))
        if m:
            aweme_id = m.group(1)

    if not sec_uid and not aweme_id:
        raise AppError(
            "该分组下的老记录缺少作品 ID（aweme_id），无法自动反查，请直接在「作者主页」粘贴博主链接打开",
            status=400,
            code="MISSING_RESOLVE_KEY",
        )

    client = DouyinClient()
    profile: dict = {}

    if aweme_id and not sec_uid:
        try:
            detail = client.get_video_detail(aweme_id)
            profile = _extract_author_from_detail(detail or {})
            sec_uid = profile.get("sec_uid", "")
        except Exception as exc:
            logger.warning("按 aweme_id=%s 反查作者失败: %s", aweme_id, exc)
            raise AppError(f"反查作品作者失败: {exc}", status=502, code="RESOLVE_FAILED") from exc

    if not sec_uid:
        raise AppError("作品详情中未包含作者 sec_uid，可能作品已被删除或受限", status=404, code="AUTHOR_NOT_FOUND")

    # 补充拉取完整主页资料（头像、粉丝、签名、抖音号）
    try:
        user_res = client.get_user_detail(sec_uid)
        if isinstance(user_res, dict) and user_res.get("user"):
            detail_profile = _extract_author_from_detail(user_res)
            for k, v in detail_profile.items():
                if v not in (None, "", 0):
                    profile[k] = v
    except Exception as exc:
        logger.debug("补充拉取作者详情跳过 (sec_uid=%s): %s", sec_uid[:20], exc)

    author = douyin_repo.upsert_author(
        sec_uid,
        nickname=profile.get("nickname") or author_name,
        avatar_url=profile.get("avatar_url") or "",
        unique_id=profile.get("unique_id") or "",
        short_id=profile.get("short_id") or "",
        uid=profile.get("uid") or "",
        signature=profile.get("signature") or "",
        follower_count=profile.get("follower_count"),
        following_count=profile.get("following_count"),
        total_favorited=profile.get("total_favorited"),
        aweme_count=profile.get("aweme_count"),
        is_favorite=True if favorite else None,
    )
    if author is None:
        author = {
            "sec_uid": sec_uid,
            "nickname": profile.get("nickname") or author_name or "未知作者",
            "avatar": profile.get("avatar_url") or "",
            "unique_id": profile.get("unique_id") or "",
            "signature": profile.get("signature") or "",
            "is_favorite": favorite,
        }

    backfilled = douyin_repo.backfill_author_for_records(
        sec_uid=sec_uid,
        nickname=author.get("nickname") or author_name,
        old_author_name=author_name,
        aweme_id=aweme_id,
    )
    # 若运行在本地 JSON 降级模式，同步回填 douyin_history.json
    if not is_db_enabled():
        from backend.config import load_json
        from backend.douyin.state import HISTORY_FILE, _history_lock, _save_douyin_history

        with _history_lock:
            hist = load_json(HISTORY_FILE, [])
            changed = 0
            for item in hist:
                if not isinstance(item, dict):
                    continue
                matched_id = aweme_id and str(item.get("aweme_id") or "") == aweme_id
                matched_name = (
                    author_name
                    and author_name not in ("单条解析", "未知用户", "未知作者")
                    and str(item.get("source") or "") == author_name
                    and not item.get("sec_uid")
                )
                if matched_id or matched_name:
                    item["sec_uid"] = sec_uid
                    if author.get("avatar"):
                        item["avatar"] = author["avatar"]
                    if author.get("unique_id"):
                        item["unique_id"] = author["unique_id"]
                    if matched_id and author.get("nickname"):
                        item["source"] = author["nickname"]
                    changed += 1
            if changed:
                _save_douyin_history(hist)
                backfilled = changed
    logger.info(
        "反查作者成功: sec_uid=%s, nickname=%s, backfilled=%d, favorite=%s",
        sec_uid[:20],
        author.get("nickname"),
        backfilled,
        favorite,
    )
    msg = (
        f"已反查并收藏「{author.get('nickname')}」（已关联 {backfilled} 条历史记录）"
        if favorite
        else f"已反查到作者「{author.get('nickname')}」"
    )
    return ok({"author": author, "backfilled_count": backfilled}, message=msg)


@douyin_authors_bp.route("/tasks", methods=["GET"])
def api_list_tasks():
    """查询 MongoDB 中记录的下载任务历史。"""
    try:
        raw_limit = int(request.args.get("limit", 50))
    except (TypeError, ValueError) as exc:
        raise AppError("limit 必须为整数", status=400, code="INVALID_LIMIT") from exc
    limit = min(200, max(1, raw_limit))
    tasks = douyin_repo.list_tasks(limit=limit)
    return ok({"tasks": tasks, "total": len(tasks)})
