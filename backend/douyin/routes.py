"""
抖音解析、下载与主页队列 REST 接口层（douyin_bp）
职责：参数校验、并发互斥保护、调用 client / downloader / queue 并返回 JSON。
"""

import json
import os
import re
import subprocess
import threading
import time
import urllib.parse
from pathlib import Path

import requests as http_requests
from flask import Blueprint, g, jsonify, request

from backend.config import DATA_DIR, get_proxies_dict, get_settings, load_json
from backend.douyin.client import DouyinClient
from backend.douyin.downloader import (
    _run_batch_items_download_task,
    _run_liked_download_task,
    _run_live_download_task,
    _run_mix_download_task,
    _run_multi_urls_download_task,
    _run_profile_download_task,
    _run_user_download_task,
    download_media,
    download_music_file,
)
from backend.douyin.state import (
    DOUYIN_DIR,
    HISTORY_FILE,
    REFERER,
    USER_AGENT,
    _add_log,
    _download_activity_lock,
    _download_locations,
    _history_lock,
    _reset_task_state,
    _save_douyin_history,
    _set_task_state,
    _task_cancel_event,
    _task_local,
    _task_lock,
    _task_state,
    add_history_item,
    clean_filename,
    ensure_douyin_dirs,
    get_douyin_dir,
)
from backend.media_output import media_folders_enabled, media_text_enabled

douyin_bp = Blueprint("douyin", __name__, url_prefix="/api/douyin")
_queue_instance = None
_queue_init_lock = threading.Lock()

def get_download_queue():
    global _queue_instance
    from backend.douyin.queue import DownloadQueue, ProfileRunner, stream_transfer
    with _queue_init_lock:
        if _queue_instance is None:
            def transfer(url, path, context):
                return stream_transfer(url, path, context, get=http_requests.get,
                                       proxies=get_proxies_dict(), headers={"User-Agent": USER_AGENT, "Referer": REFERER})
            def bind_logger(logger):
                _task_local.logger = logger
            runner = ProfileRunner(get_douyin_dir(), DouyinClient, DouyinClient.parse_media_info,
                                   clean_filename, transfer, history=add_history_item, bind_logger=bind_logger,
                                   text_enabled=media_text_enabled, folders_enabled=media_folders_enabled,
                                   bgm_enabled=lambda: get_settings().get("save_douyin_bgm", True) is not False)
            _queue_instance = DownloadQueue(DATA_DIR / "douyin_queue", runner,
                                           activity_lock=_download_activity_lock,
                                           external_busy=lambda: _task_state["status"] == "running")
        return _queue_instance


@douyin_bp.before_request
def _guard_legacy_download():
    # Hold a reservation until the handler has either completed its synchronous
    # transfer or published its legacy running state. Queue scheduling uses this
    # same lock, eliminating the check/start race.
    legacy = {
        "douyin.download_single",
        "douyin.download_urls",
        "douyin.download_user",
        "douyin.download_liked",
        "douyin.download_batch",
        "douyin.clear_history",
    }
    if request.endpoint not in legacy:
        return None
    if request.endpoint == "douyin.download_user":
        data = request.get_json(silent=True)
        if isinstance(data, dict) and data.get("types") == ["post"]:
            return None
    _download_activity_lock.acquire()
    if request.endpoint == "douyin.clear_history" and _task_state["status"] == "running":
        _download_activity_lock.release()
        return jsonify({"error": "下载任务进行中，请停止后再清空下载目录"}), 409
    if _queue_instance is not None and _queue_instance.has_active():
        _download_activity_lock.release()
        return jsonify({"error": "主页队列正在下载。可继续添加博主；使用单条、合集或直播功能前请暂停主页队列"}), 409
    g.douyin_legacy_reserved = True


@douyin_bp.teardown_request
def _release_legacy_download(_error=None):
    if getattr(g, "douyin_legacy_reserved", False):
        g.douyin_legacy_reserved = False
        _download_activity_lock.release()


def _enqueue_profiles(authors, rules=None, mode=None):
    from backend.douyin.rules import RuleError
    try:
        result = get_download_queue().enqueue(authors, rules, mode)
        return jsonify({**result, "task_started": True, "queued": True, "message": "已加入主页下载队列"})
    except RuleError as exc:
        return jsonify({"error": str(exc)}), 400


@douyin_bp.route("/queue", methods=["GET", "POST"])
def profile_queue():
    if request.method == "POST":
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "请求格式错误"}), 400
        return _enqueue_profiles(data.get("authors"), data.get("rules"), data.get("mode"))
    try:
        since = max(0, int(request.args.get("since", "0")))
    except ValueError:
        return jsonify({"error": "进度游标格式错误"}), 400
    return jsonify(get_download_queue().snapshot(since))


@douyin_bp.route("/queue/mode", methods=["POST"])
def profile_queue_mode():
    from backend.douyin.rules import RuleError
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "请求格式错误"}), 400
    try:
        get_download_queue().set_mode(data.get("mode"))
        return jsonify({"ok": True})
    except RuleError as exc:
        return jsonify({"error": str(exc)}), 400


@douyin_bp.route("/queue/<job_id>/<action>", methods=["POST"])
def profile_queue_control(job_id, action):
    from backend.douyin.rules import RuleError
    try:
        get_download_queue().control(job_id, action)
        return jsonify({"ok": True})
    except KeyError:
        return jsonify({"error": "任务不存在"}), 404
    except RuleError as exc:
        return jsonify({"error": str(exc)}), 400


@douyin_bp.route("/queue/<job_id>/logs", methods=["GET"])
def profile_queue_logs(job_id):
    try:
        since = max(0, int(request.args.get("since", "0")))
        return jsonify(get_download_queue().logs(job_id, since))
    except KeyError:
        return jsonify({"error": "任务不存在"}), 404
    except ValueError:
        return jsonify({"error": "日志游标格式错误"}), 400


@douyin_bp.route("/download-single", methods=["POST"])
def download_single():
    """解析并下载单条抖音视频/图文/直播回放/实时直播"""
    data = request.get_json() or {}
    raw_url = data.get("url", "").strip()
    quality = data.get("quality", "").strip()

    if not raw_url:
        return jsonify({"error": "请输入有效的链接"}), 400

    ensure_douyin_dirs()

    try:
        client = DouyinClient()

        # 1. 链接预解析
        final_url = client.resolve_share_url(raw_url)
        _add_log(f"链接解析完成: {final_url}")

        # Check if it is a mix/collection
        mix_match = re.search(r"(?:collection|mix)/(\d+)", final_url)
        if not mix_match:
            mix_match = re.search(r"mix_id=(\d+)", final_url)

        # Check if it is a music track
        music_match = re.search(r"music/(\d+)", final_url)
        if not music_match:
            music_match = re.search(r"music_id=(\d+)", final_url)

        # Check if it is a live replay (vsdetail / reflow episode)
        replay_match = re.search(r"vsdetail/(\d+)", final_url)
        if not replay_match:
            replay_match = re.search(r"(?:reflow/)?episode/(\d+)", final_url)
        if not replay_match:
            replay_match = re.search(r"episode_id=(\d+)", final_url)

        # Check if it is a live room
        live_match = re.search(r"live\.douyin\.com/(\d+)", final_url)
        if not live_match:
            live_match = re.search(r"/follow/live/(\d+)", final_url)
        if not live_match:
            live_match = re.search(r"webcast/reflow/(\d+)", final_url)

        if mix_match:
            mix_id = mix_match.group(1)
            # Check if there is already a running task
            if _task_state["status"] == "running":
                return jsonify({"error": "当前已有正在运行的批量下载任务，请等待完成"}), 400

            global _task_cancel_event
            _task_cancel_event.clear()
            _reset_task_state(total=0, task_type="batch")
            _set_task_state(status="running", current_title=f"正在获取合集 {mix_id} 作品列表...")

            # Asynchronously start background task
            thread = threading.Thread(
                target=_run_mix_download_task,
                args=(mix_id, get_douyin_dir())
            )
            thread.daemon = True
            thread.start()

            return jsonify({
                "message": "已启动合集批量下载",
                "task_started": True
            })

        elif music_match:
            music_id = music_match.group(1)
            # Fetch music details
            music_info = client.get_music_detail(music_id)
            # Download music
            result = download_music_file(music_info, get_douyin_dir())
            return jsonify({
                "message": "下载成功",
                "data": result,
                "title": result["title"]
            })

        elif replay_match:
            replay_id = replay_match.group(1)
            _add_log(f"提取到直播回放 ID: {replay_id}")
            detail = client.get_replay_detail(replay_id)
            _add_log("成功获取直播回放详情")
            media_info = DouyinClient.parse_media_info(detail)
            media_info["is_replay"] = True
            if not media_info["urls"]:
                return jsonify({"error": "无法获取回放视频下载链接，可能需要有效 Cookie 或回放已过期/删除"}), 400
            result = download_media(media_info, get_douyin_dir())
            return jsonify({
                "message": "回放下载成功",
                "data": result,
                "title": media_info["title"]
            })

        elif live_match:
            room_id = live_match.group(1)
            sec_user_match = re.search(r"sec_user_id=([A-Za-z0-9_\-]+)", final_url)
            sec_uid = sec_user_match.group(1) if sec_user_match else ""
            _add_log(f"提取到直播间 ID: {room_id}")
            room_info = client.get_live_room_info(room_id, sec_uid)
            if not room_info:
                return jsonify({"error": f"无法获取直播间 {room_id} 的信息，可能主播尚未开播或链接已失效"}), 400

            room = room_info.get("room") or room_info
            user = room_info.get("user") or room.get("owner") or room.get("ownerUser") or {}
            live_title = room.get("title") or f"直播_{room_id}"
            anchor_name = user.get("nickname") or "未知主播"

            if _task_state["status"] == "running":
                return jsonify({"error": "当前已有正在运行的任务，请等待完成或先取消"}), 400

            _task_cancel_event.clear()
            _reset_task_state(total=1, task_type="live")
            _set_task_state(
                status="running",
                task_type="live",
                current_title=f"正在录制直播: {anchor_name} - {live_title}",
                duration_seconds=0,
                recorded_size=0
            )

            thread = threading.Thread(
                target=_run_live_download_task,
                args=(room_info, get_douyin_dir(), quality)
            )
            thread.daemon = True
            thread.start()

            return jsonify({
                "message": f"已启动直播间「{anchor_name}」的实时录制，可在下方实时查看并随时停止",
                "task_started": True,
                "title": live_title
            })

        # 2. 提取 aweme_id
        aweme_id = DouyinClient.extract_aweme_id(final_url)
        if not aweme_id:
            return jsonify({"error": "无法从链接中提取作品 ID"}), 400
        _add_log(f"提取到作品 ID: {aweme_id}")

        # 3. 调用 API 获取详情
        detail = client.get_video_detail(aweme_id, share_url=final_url)
        _add_log("成功获取作品详情")

        # 4. 解析资源信息
        media_info = DouyinClient.parse_media_info(detail)
        if not media_info["urls"]:
            return jsonify({"error": "无法获取资源下载链接，可能需要有效的 Cookie"}), 400

        # 5. 下载
        result = download_media(media_info, get_douyin_dir())

        return jsonify({
            "message": "下载成功",
            "data": result,
            "title": media_info["title"]
        })

    except Exception as e:
        return jsonify({"error": f"下载失败: {str(e)}"}), 500


@douyin_bp.route("/detect-url", methods=["POST"])
def detect_url():
    """检测并解析抖音链接类型"""
    data = request.get_json() or {}
    raw_url = data.get("url", "").strip()

    if not raw_url:
        return jsonify({"error": "请输入有效的链接"}), 400

    ensure_douyin_dirs()

    try:
        client = DouyinClient()

        # 1. 链接预解析
        final_url = client.resolve_share_url(raw_url)

        # 2. 类型识别
        # Check Live Replay (https://www.douyin.com/vsdetail/{id} or /reflow/episode/{id})
        replay_match = re.search(r"vsdetail/(\d+)", final_url)
        if not replay_match:
            replay_match = re.search(r"(?:reflow/)?episode/(\d+)", final_url)
        if not replay_match:
            replay_match = re.search(r"episode_id=(\d+)", final_url)

        if replay_match:
            replay_id = replay_match.group(1)
            replay_title = ""
            author_name = "未知主播"
            cover = ""
            try:
                detail = client.get_replay_detail(replay_id)
                media_info = DouyinClient.parse_media_info(detail)
                replay_title = media_info.get("title", "")
                author_name = media_info.get("nickname", "未知主播")
                cover = media_info.get("cover", "")
            except Exception:
                pass
            name_str = f"「{replay_title}」" if replay_title else ""
            return jsonify({
                "type": "replay",
                "id": replay_id,
                "title": replay_title,
                "nickname": author_name,
                "cover": cover,
                "item_type": "video",
                "resolved_url": final_url,
                "message": f"直播回放 {name_str}"
            })

        # Check Live Room (https://live.douyin.com/{room_id} or webcast/reflow/{room_id})
        live_match = re.search(r"live\.douyin\.com/(\d+)", final_url)
        if not live_match:
            live_match = re.search(r"/follow/live/(\d+)", final_url)
        if not live_match:
            live_match = re.search(r"webcast/reflow/(\d+)", final_url)

        if live_match:
            room_id = live_match.group(1)
            sec_user_match = re.search(r"sec_user_id=([A-Za-z0-9_\-]+)", final_url)
            sec_uid = sec_user_match.group(1) if sec_user_match else ""
            room_title = ""
            anchor_name = "未知主播"
            is_live = False
            avatar = ""
            cover = ""
            signature = ""
            unique_id = ""
            follower_count = 0
            total_favorited = 0
            aweme_count = 0

            # 1. 尝试获取博主完整主页信息
            if sec_uid:
                try:
                    user_res = client.get_user_detail(sec_uid)
                    if user_res and user_res.get("user"):
                        u = user_res["user"]
                        anchor_name = u.get("nickname", "未知主播")
                        signature = u.get("signature", "")
                        unique_id = u.get("unique_id") or u.get("short_id") or ""
                        follower_count = u.get("follower_count") or u.get("mplatform_followers_count") or 0
                        total_favorited = u.get("total_favorited", 0)
                        aweme_count = u.get("aweme_count", 0)
                        avatar_thumb = u.get("avatar_thumb", {})
                        avatar_urls = avatar_thumb.get("url_list", []) if isinstance(avatar_thumb, dict) else []
                        if avatar_urls:
                            avatar = avatar_urls[0]
                except Exception:
                    pass

            # 2. 获取直播间状态和流信息
            live_qualities = []
            try:
                room_info = client.get_live_room_info(room_id, sec_uid)
                room = room_info.get("room") or room_info
                user = room_info.get("user") or room.get("owner") or room.get("ownerUser") or {}
                room_title = room.get("title", "")
                if not anchor_name or anchor_name == "未知主播":
                    anchor_name = user.get("nickname", "未知主播")
                status = room.get("status")
                is_live = (status == 2)
                if not avatar:
                    avatar_thumb = user.get("avatar_thumb") or user.get("avatarThumb") or {}
                    avatar_urls = avatar_thumb.get("url_list") or avatar_thumb.get("urlList") or []
                    avatar = avatar_urls[0] if avatar_urls else ""
                cover_dict = room.get("cover") or {}
                cover_urls = cover_dict.get("url_list") or cover_dict.get("urlList") or []
                cover = cover_urls[0] if cover_urls else ""

                # 解析多码率清晰度
                stream_dict = room.get("stream_url") or room.get("streamUrl") or {}
                flv_map = stream_dict.get("flv_pull_url") or stream_dict.get("flvPullUrl") or {}
                hls_map = stream_dict.get("hls_pull_url_map") or stream_dict.get("hlsPullUrlMap") or {}
                avail_keys = list(flv_map.keys()) if flv_map else list(hls_map.keys())

                quality_labels = {
                    "FULL_HD1": "1080P 蓝光 / 原画 (最高画质 / 文件较大)",
                    "FULL_HD": "1080P 超清 (最高画质 / 文件较大)",
                    "ORIGIN": "1080P 原画 (最高画质 / 占用极大)",
                    "HD1": "720P 超清 60帧 (中高画质)",
                    "HD": "720P 高清 (推荐 / 体积画质平衡)",
                    "SD2": "720P 高清 30帧 (推荐 / 节省内存与磁盘空间)",
                    "SD1": "540P 标清 (极小体积 / 最省内存与磁盘)",
                    "SD": "480P 标清 (极小体积 / 最省空间)",
                    "LD": "360P 流畅 (极低码率)"
                }
                for qk in ["SD2", "HD", "SD1", "HD1", "FULL_HD1", "FULL_HD", "ORIGIN", "SD", "LD"]:
                    if qk in avail_keys:
                        live_qualities.append({
                            "key": qk,
                            "name": quality_labels.get(qk, qk),
                            "is_default": (qk in ["SD2", "HD", "SD1"])
                        })
            except Exception:
                pass

            if not live_qualities:
                live_qualities = [
                    {"key": "SD2", "name": "720P 高清 (推荐 / 节省内存与体积)", "is_default": True},
                    {"key": "FULL_HD1", "name": "1080P 蓝光 / 原画 (最高画质 / 文件较大)", "is_default": False},
                    {"key": "SD1", "name": "540P 标清 (极小体积 / 最省空间)", "is_default": False},
                    {"key": "auto", "name": "自动选择最高清晰度", "is_default": False}
                ]

            name_str = f"「{anchor_name}」- {room_title}" if room_title else f"「{anchor_name}」"
            live_status = "(正在直播)" if is_live else "(已下播/待开播)"
            has_replays = False
            if sec_uid:
                try:
                    sample_replays, _, _ = client.get_user_replays(sec_uid, count=18)
                    has_replays = bool(sample_replays)
                except Exception:
                    has_replays = False

            return jsonify({
                "type": "live",
                "id": room_id,
                "sec_uid": sec_uid,
                "title": room_title,
                "nickname": anchor_name,
                "signature": signature,
                "unique_id": unique_id,
                "follower_count": follower_count,
                "total_favorited": total_favorited,
                "aweme_count": aweme_count,
                "avatar": avatar,
                "cover": cover,
                "is_live": is_live,
                "has_replays": has_replays,
                "live_qualities": live_qualities,
                "resolved_url": final_url,
                "message": f"抖音直播间 {name_str} {live_status}"
            })

        # Check Mix/Collection
        mix_match = re.search(r"(?:collection|mix)/(\d+)", final_url)
        if not mix_match:
            mix_match = re.search(r"mix_id=(\d+)", final_url)

        if mix_match:
            mix_id = mix_match.group(1)
            mix_name = ""
            try:
                aweme_list, _, _ = client.get_mix_videos(mix_id, cursor=0, count=1)
                if aweme_list and aweme_list[0].get("mix_info"):
                    mix_name = aweme_list[0]["mix_info"].get("mix_name", "")
            except Exception:
                pass
            name_str = f"「{mix_name}」" if mix_name else ""
            return jsonify({
                "type": "mix",
                "id": mix_id,
                "title": mix_name,
                "resolved_url": final_url,
                "message": f"视频合集 {name_str}"
            })

        # Check Music
        music_match = re.search(r"music/(\d+)", final_url)
        if not music_match:
            music_match = re.search(r"music_id=(\d+)", final_url)

        if music_match:
            music_id = music_match.group(1)
            music_title = ""
            try:
                music_info = client.get_music_detail(music_id)
                music_title = music_info.get("title", "")
            except Exception:
                pass
            name_str = f"「{music_title}」" if music_title else ""
            return jsonify({
                "type": "music",
                "id": music_id,
                "title": music_title,
                "resolved_url": final_url,
                "message": f"音乐原声 {name_str}"
            })

        # Check Single Video/Note
        aweme_id = DouyinClient.extract_aweme_id(final_url)
        if aweme_id:
            title = ""
            item_type = "video"
            nickname = "未知作者"
            cover = ""
            sec_uid = ""
            try:
                detail = client.get_video_detail(aweme_id, share_url=final_url)
                media_info = DouyinClient.parse_media_info(detail)
                title = media_info.get("title", "")
                item_type = media_info.get("type", "video")
                nickname = media_info.get("nickname", "未知作者")
                cover = media_info.get("cover", "")
                sec_uid = media_info.get("sec_uid", "")
            except Exception:
                pass
            type_name = "图文" if item_type == "image" else "视频"
            name_str = f"「{title}」" if title else ""
            return jsonify({
                "type": "single",
                "id": aweme_id,
                "aweme_id": aweme_id,
                "sec_uid": sec_uid,
                "author_sec_uid": sec_uid,
                "title": title,
                "nickname": nickname,
                "cover": cover,
                "item_type": item_type,
                "resolved_url": final_url,
                "message": f"单个{type_name} {name_str}"
            })

        # Check User Profile
        user_match = re.search(r"(?:/user/|/share/user/)([A-Za-z0-9_\-]+)", final_url)
        if not user_match:
            user_match = re.search(r"sec_user_id=([A-Za-z0-9_\-]+)", final_url)

        if user_match:
            sec_uid = user_match.group(1)
            nickname = "未知用户"
            avatar = ""
            signature = ""
            unique_id = ""
            follower_count = 0
            total_favorited = 0
            aweme_count = 0
            try:
                user_res = client.get_user_detail(sec_uid)
                if user_res and user_res.get("user"):
                    u = user_res["user"]
                    nickname = u.get("nickname", "未知用户")
                    signature = u.get("signature", "")
                    unique_id = u.get("unique_id") or u.get("short_id") or ""
                    follower_count = u.get("follower_count") or u.get("mplatform_followers_count") or 0
                    total_favorited = u.get("total_favorited", 0)
                    aweme_count = u.get("aweme_count", 0)
                    avatar_thumb = u.get("avatar_thumb", {})
                    avatar_urls = avatar_thumb.get("url_list", []) if isinstance(avatar_thumb, dict) else []
                    avatar = avatar_urls[0] if avatar_urls else ""
            except Exception:
                pass
            has_replays = False
            try:
                sample_replays, _, _ = client.get_user_replays(sec_uid, count=18)
                has_replays = bool(sample_replays)
            except Exception:
                has_replays = False

            return jsonify({
                "type": "user",
                "id": sec_uid,
                "nickname": nickname,
                "signature": signature,
                "unique_id": unique_id,
                "follower_count": follower_count,
                "total_favorited": total_favorited,
                "aweme_count": aweme_count,
                "avatar": avatar,
                "has_replays": has_replays,
                "resolved_url": final_url,
                "message": f"博主 「{nickname}」 的主页"
            })

        return jsonify({"error": "无法识别此链接类型，请检查输入"}), 400

    except Exception as e:
        return jsonify({"error": f"链接检测失败: {str(e)}"}), 500


@douyin_bp.route("/download-user", methods=["POST"])
def download_user():
    """解析并批量下载博主的主页内容 (作品/喜欢/合集)"""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "请求格式错误"}), 400
    if data.get("types") == ["post"]:
        return _enqueue_profiles([{"sec_uid": data.get("sec_uid", ""), "nickname": data.get("nickname", "")}], data.get("rules"), data.get("mode"))
    if _task_state["status"] == "running":
        return jsonify({"error": "当前已有正在运行的批量下载任务，请等待完成"}), 400

    sec_uid = data.get("sec_uid", "").strip()
    types = data.get("types", []) # ["post", "like", "mix"]
    max_pages = int(data.get("max_pages", 10))

    if not sec_uid:
        return jsonify({"error": "参数错误，缺失博主 ID"}), 400
    if not types:
        return jsonify({"error": "请至少选择一项要下载的内容"}), 400

    ensure_douyin_dirs()

    global _task_cancel_event
    _task_cancel_event.clear()
    _set_task_state(status="running")

    # Asynchronously start background task
    thread = threading.Thread(
        target=_run_user_download_task,
        args=(sec_uid, types, max_pages, get_douyin_dir())
    )
    thread.daemon = True
    thread.start()

    return jsonify({
        "message": "已启动博主主页批量下载任务",
        "task_started": True
    })


@douyin_bp.route("/download-profile", methods=["POST"])
def download_profile():
    """Resolve a homepage and enqueue it without blocking other authors."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "请求格式错误"}), 400
    profile_url = str(data.get("url", "")).strip()
    if not profile_url:
        return jsonify({"error": "请输入有效的主页链接"}), 400
    try:
        client = DouyinClient()
        try:
            resolved = client.resolve_share_url(profile_url)
        finally:
            client.session.close()
        match = re.search(r"/user/([A-Za-z0-9_-]+)", resolved)
        if not match:
            return jsonify({"error": "未能识别博主主页"}), 400
        return _enqueue_profiles([{"sec_uid": match.group(1)}], data.get("rules"), data.get("mode"))
    except Exception:
        return jsonify({"error": "主页链接解析失败，请检查链接与网络"}), 400


@douyin_bp.route("/download-liked", methods=["POST"])
def download_liked():
    """批量下载抖音点赞视频"""
    if _task_state["status"] == "running":
        return jsonify({"error": "当前已有正在运行的批量下载任务，请等待完成"}), 400

    data = request.get_json() or {}
    sec_uid = data.get("sec_uid", "").strip()
    max_pages = int(data.get("max_pages", 10))

    ensure_douyin_dirs()

    # 启动异步后台批量下载任务
    _set_task_state(status="running")
    _task_cancel_event.clear()  # 清除取消标志
    thread = threading.Thread(
        target=_run_liked_download_task,
        args=(sec_uid, max_pages, get_douyin_dir()),
        daemon=True
    )
    thread.start()

    return jsonify({
        "message": "已在后台启动点赞视频批量解析下载任务",
        "sec_uid": sec_uid
    })


@douyin_bp.route("/download-batch", methods=["POST"])
def download_batch():
    """批量下载选中的抖音视频"""
    if _task_state["status"] == "running":
        return jsonify({"error": "当前已有正在运行的批量下载任务，请等待完成"}), 400

    data = request.get_json() or {}
    items = data.get("items", [])
    source_name = data.get("source_name", "")

    if not items:
        return jsonify({"error": "没有选中任何视频"}), 400

    ensure_douyin_dirs()

    _set_task_state(status="running")
    _task_cancel_event.clear()
    thread = threading.Thread(
        target=_run_batch_items_download_task,
        args=(items, get_douyin_dir(), source_name),
        daemon=True
    )
    thread.start()

    return jsonify({
        "message": "已在后台启动批量下载任务",
        "count": len(items)
    })


@douyin_bp.route("/cancel-download", methods=["POST"])
def cancel_download():
    """取消正在进行的批量下载任务"""
    if _task_state["status"] != "running":
        return jsonify({"error": "当前没有正在运行的下载任务"}), 400

    _task_cancel_event.set()  # 设置取消标志
    _add_log("⚠️ 收到取消请求，正在停止任务...")

    return jsonify({"message": "已发送取消信号，任务将在当前项完成后停止"})


@douyin_bp.route("/progress", methods=["GET"])
def get_progress():
    """获取当前批量下载的实时进度和日志"""
    with _task_lock:
        return jsonify(_task_state)


@douyin_bp.route("/history", methods=["GET"])
def get_history():
    """获取抖音下载历史记录（支持按作者/合集/类型/关键词筛选，联表返回作者头像与收藏状态）"""
    from backend.services.history_service import list_cleaned_history

    return jsonify(
        list_cleaned_history(
            HISTORY_FILE,
            _history_lock,
            _save_douyin_history,
            author_sec_uid=request.args.get("author_sec_uid", "").strip(),
            author_name=request.args.get("author_name", "").strip(),
            mix_id=request.args.get("mix_id", "").strip(),
            record_type=request.args.get("type", "").strip(),
            status=request.args.get("status", "").strip(),
            keyword=request.args.get("q", "").strip(),
        )
    )


@douyin_bp.route("/download-locations", methods=["POST"])
def get_download_locations():
    from backend.douyin.locations import valid_post_id
    data = request.get_json(silent=True)
    ids = data.get("aweme_ids") if isinstance(data, dict) else None
    if not isinstance(ids, list) or len(ids) > 100 or not all(valid_post_id(value) for value in ids):
        return jsonify({"error": "作品 ID 列表格式错误"}), 400
    locations, _ = _download_locations(list(dict.fromkeys(ids)))
    return jsonify({"locations": locations})


@douyin_bp.route("/reveal-download", methods=["POST"])
def reveal_download():
    from backend.douyin.locations import safe_download_path, show_in_file_manager, valid_post_id
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or set(data) != {"aweme_id"} or not valid_post_id(data.get("aweme_id")):
        return jsonify({"error": "请选择已下载的作品"}), 400
    post_id = data["aweme_id"]
    locations, paths = _download_locations([post_id])
    path = paths.get(post_id)
    if path is None or not path.exists():
        return jsonify({"error": "本地文件不存在或已移动，请重新下载", "location": locations[post_id]}), 404
    # Recheck the resolved path immediately before invoking the file manager.
    base_dir = get_douyin_dir()
    if safe_download_path(str(path), base_dir) != path:
        return jsonify({"error": "下载位置不可用"}), 400
    from backend.runtime import desktop_available, host_path_hint
    if not desktop_available():
        from backend.services.file_service import rel_location_for_ui
        rel_dir, highlight = rel_location_for_ui(path, base_dir)
        return jsonify({
            "message": f"当前为无桌面/Docker 环境，文件位于：{host_path_hint(path)}",
            "location": locations[post_id],
            "headless": True,
            "rel_dir": rel_dir,
            "highlight": highlight,
        })
    try:
        show_in_file_manager(path)
        return jsonify({"message": "已打开图集文件夹" if path.is_dir() else "已在文件管理器中显示", "location": locations[post_id]})
    except (OSError, subprocess.SubprocessError) as exc:
        return jsonify({"error": "无法打开文件管理器，请确认本机桌面环境可用"}), 500


@douyin_bp.route("/history", methods=["DELETE"])
def clear_history():
    with _history_lock:
        """清除抖音下载历史记录及下载的文件"""
        import shutil
        from backend.repositories import douyin_repo

        douyin_repo.clear_all_download_records()
        _save_douyin_history([])
        base_dir = get_douyin_dir()
        if base_dir.exists():
            for item in base_dir.iterdir():
                try:
                    if item.is_file():
                        item.unlink()
                    elif item.is_dir():
                        shutil.rmtree(item)
                except Exception as e:
                    _add_log(f"⚠️ 清理文件 {item.name} 失败: {e}")
        return jsonify({"message": "历史记录和已下载的文件已清空"})

@douyin_bp.route("/history/delete-item", methods=["POST"])
def delete_history_item():
    """从下载历史中安全删除单条记录（优先 record_id -> path -> index，可选同时删除磁盘文件）"""
    from backend.services.history_service import delete_history_entry

    data = request.get_json(silent=True) or {}
    roots = [get_douyin_dir()]
    if DOUYIN_DIR not in roots:
        roots.append(DOUYIN_DIR)
    res = delete_history_entry(
        HISTORY_FILE,
        _history_lock,
        _save_douyin_history,
        roots,
        index=data.get("index"),
        record_id=str(data.get("id") or "").strip(),
        req_path=str(data.get("path") or "").strip(),
        delete_file=bool(data.get("delete_file", False)),
    )
    return jsonify(res)


@douyin_bp.route("/download-urls", methods=["POST"])
def download_urls():
    """批量下载多条抖音视频/图集链接（支持直接传多行分享文案）。"""
    data = request.get_json() or {}
    raw_urls = data.get("urls")
    raw_text = data.get("text", "")

    extracted: list[str] = []
    seen: set[str] = set()

    def _collect(text: str):
        for m in re.findall(r"https?://[^\s<>\"'，。；！？【】（）\u4e00-\u9fff]+", text or ""):
            cleaned = m.rstrip(").,;!?]}>:、…")
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                extracted.append(cleaned)

    if isinstance(raw_urls, list):
        for item in raw_urls:
            if isinstance(item, str):
                _collect(item)
    if isinstance(raw_text, str) and raw_text.strip():
        _collect(raw_text)

    if not extracted:
        return jsonify({"error": "未在输入中找到有效的抖音链接"}), 400

    with _task_lock:
        if _task_state["status"] == "running":
            return jsonify({"error": "当前已有正在进行的下载任务，请等待完成或先取消"}), 400

    _task_cancel_event.clear()
    _reset_task_state(total=len(extracted), task_type="batch")
    _set_task_state(status="running", current_title=f"准备下载 {len(extracted)} 条链接...")

    thread = threading.Thread(
        target=_run_multi_urls_download_task,
        args=(extracted, get_douyin_dir()),
        daemon=True,
    )
    thread.start()
    return jsonify({
        "message": f"已启动 {len(extracted)} 条链接的批量下载",
        "task_started": True,
        "total": len(extracted),
    })


@douyin_bp.route("/user-detail", methods=["GET"])
def api_user_detail():
    sec_uid = request.args.get("sec_uid", "")
    if not sec_uid:
        return jsonify({"error": "sec_uid不能为空"}), 400
    try:
        from backend.api.authors import _extract_author_from_detail
        from backend.repositories import douyin_repo

        api = DouyinClient()
        res = api.get_user_detail(sec_uid)
        if isinstance(res, dict) and "user" in res:
            self_sec_uid = api.get_self_sec_uid()
            res["user"]["is_self"] = (sec_uid == self_sec_uid)
            profile = _extract_author_from_detail(res)
            if profile.get("sec_uid") or sec_uid:
                douyin_repo.upsert_author(
                    profile.get("sec_uid") or sec_uid,
                    nickname=profile.get("nickname") or "",
                    avatar_url=profile.get("avatar_url") or "",
                    unique_id=profile.get("unique_id") or "",
                    short_id=profile.get("short_id") or "",
                    uid=profile.get("uid") or "",
                    signature=profile.get("signature") or "",
                    follower_count=profile.get("follower_count"),
                    following_count=profile.get("following_count"),
                    total_favorited=profile.get("total_favorited"),
                    aweme_count=profile.get("aweme_count"),
                )
        return jsonify(res)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@douyin_bp.route("/liked", methods=["GET"])
def api_liked():
    sec_uid = request.args.get("sec_uid", "").strip()
    max_cursor = int(request.args.get("max_cursor", 0))
    count = int(request.args.get("count", 18))
    try:
        api = DouyinClient()
        res = api.get_liked_videos(sec_uid, max_cursor, count)
        if isinstance(res, dict):
            if res.get("aweme_list") is None:
                res["aweme_list"] = []
            if res.get("has_more") is not None:
                res["has_more"] = res["has_more"] if isinstance(res["has_more"], bool) else int(res["has_more"]) == 1
            else:
                res["has_more"] = False
            if res.get("max_cursor") is None:
                res["max_cursor"] = res.get("cursor") or 0
        return jsonify(res)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@douyin_bp.route("/user-videos", methods=["GET"])
def api_user_videos():
    sec_uid = request.args.get("sec_uid", "")
    max_cursor = int(request.args.get("max_cursor", 0))
    count = int(request.args.get("count", 18))
    if not sec_uid:
        return jsonify({"error": "sec_uid不能为空"}), 400
    try:
        api = DouyinClient()
        aweme_list, next_cursor, has_more = api.get_user_videos(sec_uid, max_cursor, count)
        return jsonify({
            "aweme_list": aweme_list,
            "max_cursor": next_cursor,
            "has_more": has_more
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@douyin_bp.route("/user-stories", methods=["GET"])
def api_user_stories():
    sec_uid = request.args.get("sec_uid", "")
    max_cursor = int(request.args.get("max_cursor", 0))
    count = int(request.args.get("count", 18))
    if not sec_uid:
        return jsonify({"error": "sec_uid不能为空"}), 400
    try:
        api = DouyinClient()
        aweme_list, next_cursor, has_more = api.get_user_stories(sec_uid, max_cursor, count)
        return jsonify({
            "aweme_list": aweme_list,
            "max_cursor": next_cursor,
            "has_more": has_more
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500



@douyin_bp.route("/user-mixes", methods=["GET"])
def api_user_mixes():
    sec_uid = request.args.get("sec_uid", "")
    cursor = int(request.args.get("cursor", 0))
    count = int(request.args.get("count", 20))
    if not sec_uid:
        return jsonify({"error": "sec_uid不能为空"}), 400
    try:
        api = DouyinClient()
        mix_infos, next_cursor, has_more = api.get_user_mixes(sec_uid, cursor, count)
        return jsonify({
            "mix_infos": mix_infos,
            "max_cursor": next_cursor,
            "has_more": has_more
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@douyin_bp.route("/collected", methods=["GET"])
def api_collected():
    cursor = int(request.args.get("cursor", 0))
    count = int(request.args.get("count", 18))
    try:
        api = DouyinClient()
        res = api.get_collected_videos(cursor, count)
        if isinstance(res, dict):
            # 兼容前端的 max_cursor 字段
            next_cursor = res.get("cursor") if res.get("cursor") is not None else res.get("max_cursor", 0)
            res["max_cursor"] = next_cursor
            if res.get("has_more") is not None:
                res["has_more"] = res["has_more"] if isinstance(res["has_more"], bool) else int(res["has_more"]) == 1
            else:
                res["has_more"] = False
        return jsonify(res)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@douyin_bp.route("/comments", methods=["GET"])
def api_comments():
    """获取视频评论列表（单页）"""
    aweme_id = request.args.get("aweme_id", "").strip()
    if not aweme_id:
        return jsonify({"error": "aweme_id 不能为空"}), 400
    cursor = int(request.args.get("cursor", 0))
    count = int(request.args.get("count", 20))
    include_replies = request.args.get("include_replies", "false").lower() in ("true", "1")

    try:
        client = DouyinClient()
        data = client.get_aweme_comments(aweme_id, cursor=cursor, count=count, include_replies=include_replies)
        return jsonify(data)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@douyin_bp.route("/comments/download", methods=["POST"])
def api_download_comments():
    """下载并导出作品的全部评论为 JSON 文件（与视频保存在同一作者目录下）"""
    data = request.get_json() or {}
    aweme_id = str(data.get("aweme_id", "")).strip()
    if not aweme_id:
        return jsonify({"error": "aweme_id 不能为空"}), 400

    title = data.get("title", f"aweme_{aweme_id}")
    nickname = str(data.get("nickname", "")).strip()
    source_name = str(data.get("source_name", "")).strip()
    max_comments = int(data.get("max_comments", 0))
    include_replies = bool(data.get("include_replies", False))
    save_dir_str = data.get("save_dir", "").strip()

    try:
        from backend.api.authors import _extract_author_from_detail
        from backend.repositories import douyin_repo

        client = DouyinClient()
        sec_uid = str(data.get("sec_uid", "")).strip()
        avatar = str(data.get("avatar", "")).strip()
        if not nickname and not source_name:
            try:
                detail = client.get_video_detail(aweme_id)
                if detail and detail.get("author"):
                    prof = _extract_author_from_detail(detail)
                    nickname = prof.get("nickname") or detail["author"].get("nickname", "")
                    sec_uid = sec_uid or prof.get("sec_uid", "")
                    avatar = avatar or prof.get("avatar_url", "")
            except Exception:
                pass

        comments = client.get_all_comments(aweme_id, max_comments=max_comments, include_replies=include_replies)
        douyin_repo.upsert_comments(aweme_id, comments)

        # 确定保存目录：与视频保存在同一作者目录下
        base_dir = get_douyin_dir()
        if save_dir_str:
            target_dir = Path(save_dir_str)
        elif source_name:
            target_dir = base_dir / clean_filename(source_name)
        elif nickname:
            target_dir = base_dir / clean_filename(nickname)
        else:
            # 尝试在已有下载目录中寻找此 aweme_id 的视频文件所在目录
            found_dir = None
            if base_dir.exists():
                for sub in base_dir.iterdir():
                    if sub.is_dir() and sub.name != "comments":
                        for f in sub.iterdir():
                            if aweme_id in f.name:
                                found_dir = sub
                                break
                    if found_dir:
                        break
            target_dir = found_dir if found_dir else (base_dir / clean_filename(title))

        target_dir.mkdir(parents=True, exist_ok=True)

        clean_stem = clean_filename(title)
        title_with_id = f"{aweme_id}_{clean_stem}"
        file_path = target_dir / f"{title_with_id}_comments.json"

        output_payload = {
            "aweme_id": aweme_id,
            "title": title,
            "count": len(comments),
            "include_replies": include_replies,
            "collected_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "comments": comments,
        }

        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(output_payload, f, ensure_ascii=False, indent=2)

        _add_log(f"✅ 评论抓取完成！共抓取 {len(comments)} 条评论，已保存至: {file_path.name}")
        record_source = source_name or nickname or (target_dir.name if target_dir != base_dir else "单条解析")
        add_history_item(
            f"{title} (评论)",
            "评论",
            file_path,
            file_path.stat().st_size,
            source=record_source,
            aweme_id=aweme_id,
            sec_uid=sec_uid,
            avatar=avatar,
        )

        return jsonify({
            "message": "评论导出成功",
            "file_path": str(file_path),
            "count": len(comments),
        })
    except Exception as e:
        return jsonify({"error": f"导出评论失败: {str(e)}"}), 500

