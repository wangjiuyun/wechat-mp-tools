"""
抖音统一登录模块
支持：
1. 网页内无头扫码登录（Playwright headless 截取抖音登录二维码实时推送到前端，兼容 Docker / 服务器）
2. 手动配置与验证 Cookie（带 5 分钟内存缓存）
"""

import base64
import threading
import time
from flask import Blueprint, jsonify
from playwright.sync_api import sync_playwright

from backend.config import get_settings, save_settings
from backend.runtime import launch_chromium

douyin_login_bp = Blueprint("douyin_login", __name__, url_prefix="/api/douyin-auth")

LOGIN_MARKER_KEYS = {"sessionid", "sessionid_ss", "sid_guard", "uid_tt"}

_login_state = {
    "status": "idle",      # idle / scanning / success / error / cancelled
    "message": "",
    "qrcode": "",          # data:image/png;base64,...
    "updated_at": 0.0,
}
_login_lock = threading.Lock()
_cancel_event = threading.Event()

# ── 抖音凭证验证缓存 ──────────────────────────────────────────
_douyin_cache = {
    "cookie": "",
    "valid": False,
    "account_info": None,
    "last_check": 0.0,
}
_douyin_cache_lock = threading.Lock()


def invalidate_douyin_cache():
    with _douyin_cache_lock:
        _douyin_cache["cookie"] = ""
        _douyin_cache["valid"] = False
        _douyin_cache["account_info"] = None
        _douyin_cache["last_check"] = 0.0


def validate_douyin_cached(cookie_str: str) -> dict | None:
    """带 5 分钟内存缓存的抖音 Cookie 验证器"""
    if not cookie_str or "sessionid" not in cookie_str:
        return None

    now = time.time()
    with _douyin_cache_lock:
        if _douyin_cache["cookie"] == cookie_str and (now - _douyin_cache["last_check"]) < 300.0:
            return _douyin_cache["account_info"] if _douyin_cache["valid"] else None

    try:
        import requests as req

        session = req.Session()
        session.headers.update({
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Referer": "https://www.douyin.com/",
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/148.0.0.0 Safari/537.36"
            ),
            "Cookie": cookie_str,
        })
        params = {
            "device_platform": "webapp",
            "aid": "6383",
            "channel": "channel_pc_web",
            "pc_client_type": "1",
            "version_code": "190600",
            "version_name": "19.6.0",
            "cookie_enabled": "true",
            "platform": "PC",
        }
        resp = session.get("https://www.douyin.com/aweme/v1/web/user/profile/self/", params=params, timeout=8)

        if resp.status_code in (401, 403) or "login" in resp.url:
            raise ValueError("Session expired")

        if resp.status_code == 200 and len(resp.content) > 0:
            data = resp.json()
            if data.get("status_code") == 0 and "user" in data:
                user = data["user"]
                avatar = ""
                for size_key in ("avatar_thumb", "avatar_larger", "avatar_medium"):
                    size_dict = user.get(size_key, {})
                    if size_dict and size_dict.get("url_list"):
                        avatar = size_dict["url_list"][0]
                        break

                account_info = {
                    "nickname": user.get("nickname", "未知用户"),
                    "avatar": avatar,
                    "unique_id": user.get("unique_id") or user.get("short_id") or "",
                    "signature": user.get("signature", ""),
                    "sec_uid": user.get("sec_uid", ""),
                }
                with _douyin_cache_lock:
                    _douyin_cache["cookie"] = cookie_str
                    _douyin_cache["valid"] = True
                    _douyin_cache["account_info"] = account_info
                    _douyin_cache["last_check"] = now
                return account_info
            elif data.get("status_code") in (2093, 20000) or "error" in data:
                raise ValueError("Session unauthorized by API response")

    except ValueError as ve:
        print(f"Douyin Cookie verified as invalid: {ve}")
        with _douyin_cache_lock:
            _douyin_cache["cookie"] = cookie_str
            _douyin_cache["valid"] = False
            _douyin_cache["account_info"] = None
            _douyin_cache["last_check"] = now
        return None

    except Exception as e:
        print(f"Network error verifying Douyin Cookie (ignored to avoid false logout): {e}")
        with _douyin_cache_lock:
            if _douyin_cache["cookie"] == cookie_str and _douyin_cache["valid"]:
                _douyin_cache["last_check"] = now
                return _douyin_cache["account_info"]
        return {
            "nickname": "已登录 (网络检测超时)",
            "avatar": "",
            "unique_id": "network_checking",
        }

    return None


def _set_state(status: str, message: str = "", qrcode: str | None = None):
    with _login_lock:
        _login_state["status"] = status
        _login_state["message"] = message
        _login_state["updated_at"] = time.time()
        if qrcode is not None:
            _login_state["qrcode"] = qrcode


def _has_login_cookie(cookies: list) -> bool:
    cookie_names = {c.get("name", "") for c in cookies}
    for c in cookies:
        if c.get("name") == "passport_auth_status" and c.get("value") == "1":
            return True
    return any(name in cookie_names for name in LOGIN_MARKER_KEYS)


def _serialize_cookies(cookies: list) -> str:
    cookie_dict = {}
    for c in cookies:
        name = c.get("name", "").strip()
        value = c.get("value", "").strip()
        if not name or not value:
            continue
        domain = c.get("domain", "").strip().lstrip(".").lower()
        if not domain or domain == "douyin.com" or domain == "www.douyin.com":
            cookie_dict[name] = value
    return "; ".join(f"{k}={v}" for k, v in cookie_dict.items())


def _capture_qr_data_uri(page) -> tuple[str, str]:
    """在主页面及所有 iframe 中精准定位抖音登录二维码。
    返回 (qr_data_uri, hint)：
    - 成功找到二维码时返回 ("data:image/png;base64,...", "")
    - 若遇到滑块/验证码拦截，返回 ("", "captcha")
    - 未加载完成时返回 ("", "")
    """
    frames = []
    try:
        frames = [page] + [f for f in page.frames if f != page.main_frame]
    except Exception:
        frames = [page]

    # 1. 检测是否触发抖音风控验证码/滑块
    captcha_selectors = [
        'iframe[src*="verify"]',
        'div[class*="captcha"]',
        'div[id*="captcha"]',
        'text=请完成下列验证',
        'text=拖动滑块',
    ]
    for frame in frames:
        for sel in captcha_selectors:
            try:
                loc = frame.locator(sel).first
                if loc.count() > 0 and loc.is_visible(timeout=200):
                    return "", "captcha"
            except Exception:
                continue

    # 2. 精准匹配抖音登录二维码元素（要求接近正方形，避免误截整页）
    qr_selectors = [
        'img[aria-label*="二维码"]',
        'img[alt*="二维码"]',
        '[class*="qrcode"] img',
        '[class*="qrcode"] canvas',
        '[class*="scan-code"] img',
        '[class*="scan-code"] canvas',
        '[class*="login"] img[src^="data:image"]',
        'img[src*="qrcode"]',
        'img[src^="data:image/png;base64,"]',
    ]
    for frame in frames:
        for sel in qr_selectors:
            try:
                count = min(frame.locator(sel).count(), 6)
                for i in range(count):
                    loc = frame.locator(sel).nth(i)
                    if not loc.is_visible(timeout=300):
                        continue
                    box = loc.bounding_box()
                    if not box:
                        continue
                    w, h = box.get("width", 0), box.get("height", 0)
                    # 二维码一定是近似正方形，且尺寸在 100~380px 之间
                    if 100 <= w <= 380 and 100 <= h <= 380 and 0.8 <= (w / h) <= 1.25:
                        raw = loc.screenshot(type="png", timeout=3000)
                        return "data:image/png;base64," + base64.b64encode(raw).decode("ascii"), ""
            except Exception:
                continue

    return "", ""


def _try_open_login_modal(page):
    """尝试触发抖音登录弹窗并切换到扫码登录标签。"""
    frames = []
    try:
        frames = [page] + [f for f in page.frames if f != page.main_frame]
    except Exception:
        frames = [page]

    login_triggers = [
        'button:has-text("登录")',
        '[data-e2e="login-button"]',
        'div:has-text("登录"):not(:has(div))',
        'p:has-text("登录")',
    ]
    for sel in login_triggers:
        try:
            loc = page.locator(sel).first
            if loc.count() > 0 and loc.is_visible(timeout=600):
                loc.click(timeout=2000)
                time.sleep(1.0)
                break
        except Exception:
            continue

    qr_tabs = [
        'text=扫码登录',
        'div:has-text("扫码登录"):not(:has(div))',
        'span:has-text("扫码登录")',
        '[class*="scan-code-tab"]',
    ]
    for frame in frames:
        for sel in qr_tabs:
            try:
                loc = frame.locator(sel).first
                if loc.count() > 0 and loc.is_visible(timeout=600):
                    loc.click(timeout=2000)
                    time.sleep(0.8)
                    return
            except Exception:
                continue


def _do_headless_qr_login():
    _set_state("scanning", "正在启动无头浏览器加载抖音登录二维码...", qrcode="")

    try:
        with sync_playwright() as p:
            browser = launch_chromium(
                p.chromium,
                headless=True,
                args=["--disable-blink-features=AutomationControlled"],
            )
            try:
                context = browser.new_context(
                    viewport={"width": 1280, "height": 800},
                    user_agent=(
                        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/133.0.0.0 Safari/537.36"
                    ),
                )
                context.add_init_script(
                    "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
                )
                page = context.new_page()

                _set_state("scanning", "正在打开抖音登录页...")
                try:
                    # 访问个人页在未登录状态下会更直接触发登录弹窗
                    page.goto("https://www.douyin.com/user/self", wait_until="domcontentloaded", timeout=30000)
                except Exception:
                    pass

                time.sleep(2.5)
                if _cancel_event.is_set():
                    _set_state("cancelled", "登录已取消", qrcode="")
                    return

                _try_open_login_modal(page)
                time.sleep(1.5)

                qr, hint = _capture_qr_data_uri(page)
                if hint == "captcha":
                    _set_state(
                        "error",
                        "抖音在无头模式下触发了安全滑块验证，无法直接展示二维码。请展开下方「手动粘贴 Cookie」填入本地浏览器的 Cookie 登录。",
                        qrcode="",
                    )
                    return
                if qr:
                    _set_state("scanning", "请使用抖音 App 扫描下方二维码并在手机上确认登录", qrcode=qr)
                else:
                    _set_state("scanning", "正在等待二维码渲染，请稍候...", qrcode="")

                deadline = time.time() + 180
                last_capture = time.time()
                no_qr_retries = 0

                while time.time() < deadline:
                    if _cancel_event.is_set():
                        _set_state("cancelled", "登录已取消", qrcode="")
                        return

                    cookies = context.cookies()
                    if _has_login_cookie(cookies):
                        cookie_str = _serialize_cookies(cookies)
                        if cookie_str:
                            settings = get_settings()
                            settings["douyin_cookie"] = cookie_str
                            save_settings(settings)
                            invalidate_douyin_cache()
                            _set_state("success", "登录成功！Cookie 已自动保存", qrcode="")
                            return

                    if time.time() - last_capture >= 2.5:
                        try:
                            refresh_btn = page.locator('text=点击刷新').first
                            if refresh_btn.count() > 0 and refresh_btn.is_visible(timeout=300):
                                refresh_btn.click(timeout=1000)
                                time.sleep(0.8)
                        except Exception:
                            pass

                        qr, hint = _capture_qr_data_uri(page)
                        if hint == "captcha":
                            _set_state(
                                "error",
                                "抖音触发了安全验证，无法在无头容器中自动扫码。请展开下方「手动粘贴 Cookie」完成登录。",
                                qrcode="",
                            )
                            return
                        if qr:
                            no_qr_retries = 0
                            _set_state("scanning", "请使用抖音 App 扫描下方二维码并在手机上确认登录", qrcode=qr)
                        else:
                            no_qr_retries += 1
                            if no_qr_retries <= 3:
                                _try_open_login_modal(page)
                            elif no_qr_retries >= 6:
                                _set_state(
                                    "error",
                                    "未能加载出抖音扫码二维码（可能被风控拦截或页面未弹出登录框）。请展开下方「手动粘贴 Cookie」完成登录。",
                                    qrcode="",
                                )
                                return
                        last_capture = time.time()

                    time.sleep(0.8)

                _set_state("error", "扫码超时（3 分钟未确认），请重新点击开始扫码", qrcode="")
            finally:
                try:
                    browser.close()
                except Exception:
                    pass

    except Exception as e:
        _set_state("error", f"登录异常: {e}", qrcode="")


# ── API 路由 ──────────────────────────────────────────────────

@douyin_login_bp.route("/start", methods=["POST"])
def start_login():
    """启动网页内无头扫码登录"""
    with _login_lock:
        if _login_state["status"] == "scanning":
            if time.time() - _login_state.get("updated_at", 0) > 190:
                _login_state["status"] = "idle"
            else:
                return jsonify({"error": "正在等待扫码，请勿重复启动"}), 400

    _cancel_event.clear()
    threading.Thread(target=_do_headless_qr_login, daemon=True).start()
    return jsonify({"message": "正在获取抖音登录二维码..."})


@douyin_login_bp.route("/cancel", methods=["POST"])
def cancel_login():
    """取消扫码登录"""
    _cancel_event.set()
    _set_state("cancelled", "登录已取消", qrcode="")
    return jsonify({"message": "已取消登录"})


@douyin_login_bp.route("/status", methods=["GET"])
def get_status():
    """获取抖音登录状态与当前二维码"""
    with _login_lock:
        state_copy = dict(_login_state)

    if state_copy["status"] == "scanning":
        return jsonify({
            "logged_in": False,
            "status": "scanning",
            "message": state_copy["message"],
            "qrcode": state_copy["qrcode"],
        })

    settings = get_settings()
    cookie = settings.get("douyin_cookie", "").strip()
    if not cookie:
        return jsonify({
            "logged_in": False,
            "status": state_copy["status"],
            "message": state_copy["message"] or "未登录，请扫码或填入 Cookie",
            "qrcode": "",
        })

    account_info = validate_douyin_cached(cookie)
    if account_info:
        return jsonify({
            "logged_in": True,
            "status": "success",
            "message": "登录有效",
            "account_info": account_info,
            "qrcode": "",
        })

    settings["douyin_cookie"] = ""
    save_settings(settings)
    return jsonify({
        "logged_in": False,
        "status": "idle",
        "message": "凭证已失效或过期，请重新登录",
        "qrcode": "",
    })


@douyin_login_bp.route("/logout", methods=["POST"])
def logout():
    """清除抖音登录凭证"""
    settings = get_settings()
    if "douyin_cookie" in settings:
        settings["douyin_cookie"] = ""
        save_settings(settings)
    invalidate_douyin_cache()
    _set_state("idle", "已退出登录", qrcode="")
    return jsonify({"message": "已清除登录 Cookie"})
