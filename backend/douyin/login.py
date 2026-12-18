"""
抖音统一登录模块
支持：
1. 网页内无头扫码登录（Playwright headless + 持久化设备目录，兼容 Docker / 服务器）
2. 扫码触发短信二次验证时，支持在网页内点击发送短信并提交手机收到的验证码
3. 手动配置与验证 Cookie（带 5 分钟内存缓存）
"""

import base64
import json
import logging
import queue
import re
import threading
import time
from flask import Blueprint, jsonify, request
from playwright.sync_api import sync_playwright

from backend.config import DATA_DIR, get_settings, save_settings
from backend.runtime import launch_persistent_context

logger = logging.getLogger("douyin.auth")
douyin_login_bp = Blueprint("douyin_login", __name__, url_prefix="/api/douyin-auth")

LOGIN_MARKER_KEYS = {"sessionid", "sessionid_ss", "sid_guard", "uid_tt"}
BROWSER_PROFILE_DIR = DATA_DIR / "douyin_browser_profile"

_login_state = {
    "status": "idle",      # idle / scanning / need_sms / success / error / cancelled
    "message": "",
    "qrcode": "",          # data:image/png;base64,... (二维码或短信验证提示图)
    "updated_at": 0.0,
}
_login_lock = threading.Lock()
_cancel_event = threading.Event()
_action_queue: queue.Queue = queue.Queue()

# ── 抖音凭证验证缓存 ──────────────────────────────────────────
_douyin_cache = {
    "cookie": "",
    "valid": False,
    "account_info": None,
    "last_check": 0.0,
}
_douyin_cache_lock = threading.Lock()


def normalize_douyin_cookie(raw: str) -> str:
    """清洗用户手动粘贴的 Cookie：自动去 Cookie: 前缀、去换行，并兼容 Cookie-Editor 导出的 JSON 数组。"""
    text = (raw or "").strip()
    if not text:
        return ""

    # 1. 兼容 Cookie-Editor 等插件导出的 JSON 格式
    if text.startswith("[") and text.endswith("]"):
        try:
            items = json.loads(text)
            if isinstance(items, list):
                pairs = []
                for item in items:
                    if isinstance(item, dict) and item.get("name") and item.get("value") is not None:
                        domain = str(item.get("domain", "")).lstrip(".").lower()
                        if not domain or "douyin.com" in domain:
                            pairs.append(f"{str(item['name']).strip()}={str(item['value']).strip()}")
                if pairs:
                    return "; ".join(pairs)
        except Exception:
            pass

    # 2. 去掉首尾不小心多复制的引号、请求头前缀（如 "Cookie: xxx"）与换行符
    text = re.sub(r"[\r\n]+", " ", text).strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
        text = text[1:-1].strip()
    text = re.sub(r"^(?:cookie\s*:\s*)", "", text, flags=re.IGNORECASE).strip()
    return text


def invalidate_douyin_cache():
    with _douyin_cache_lock:
        _douyin_cache["cookie"] = ""
        _douyin_cache["valid"] = False
        _douyin_cache["account_info"] = None
        _douyin_cache["last_check"] = 0.0


def validate_douyin_cached(cookie_str: str) -> dict | None:
    """带 5 分钟内存缓存的抖音 Cookie 验证器"""
    cookie_str = normalize_douyin_cookie(cookie_str)
    if not cookie_str or not any(k in cookie_str for k in LOGIN_MARKER_KEYS):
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
            elif data.get("status_code") in (8, 2093, 20000) or "error" in data:
                raise ValueError("Session unauthorized by API response")

        # 抖音服务器 IP 访问未签名 /profile/self/ 时常返回 200 空包，不应误删有效 Cookie
        fallback_info = {
            "nickname": "已配置抖音 Cookie",
            "avatar": "",
            "unique_id": "",
        }
        with _douyin_cache_lock:
            _douyin_cache["cookie"] = cookie_str
            _douyin_cache["valid"] = True
            _douyin_cache["account_info"] = fallback_info
            _douyin_cache["last_check"] = now
        return fallback_info

    except ValueError as ve:
        logger.warning("Douyin Cookie verified as invalid: %s", ve)
        with _douyin_cache_lock:
            _douyin_cache["cookie"] = cookie_str
            _douyin_cache["valid"] = False
            _douyin_cache["account_info"] = None
            _douyin_cache["last_check"] = now
        return None

    except Exception as e:
        logger.warning("Network error verifying Douyin Cookie (ignored to avoid false logout): %s", e)
        with _douyin_cache_lock:
            if _douyin_cache["cookie"] == cookie_str and _douyin_cache["valid"]:
                _douyin_cache["last_check"] = now
                return _douyin_cache["account_info"]
        return {
            "nickname": "已配置抖音 Cookie",
            "avatar": "",
            "unique_id": "",
        }


def _set_state(status: str, message: str = "", qrcode: str | None = None):
    with _login_lock:
        _login_state["status"] = status
        _login_state["message"] = message
        _login_state["updated_at"] = time.time()
        if qrcode is not None:
            _login_state["qrcode"] = qrcode


def _clear_action_queue():
    while True:
        try:
            _action_queue.get_nowait()
        except queue.Empty:
            break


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


def _all_frames(page) -> list:
    try:
        return [page] + [f for f in page.frames if f != page.main_frame]
    except Exception:
        return [page]


def _capture_sms_panel_screenshot(page) -> str:
    """截取短信验证弹窗区域，方便用户看到当前提示（如手机号尾号、倒计时或错误提示）。"""
    panel_selectors = [
        'div[class*="verify"]',
        'div[class*="second-verify"]',
        'div[class*="login-panel"]',
        'div[id*="login-full-panel"]',
        'div[role="dialog"]',
    ]
    for frame in _all_frames(page):
        for sel in panel_selectors:
            try:
                loc = frame.locator(sel).first
                if loc.count() > 0 and loc.is_visible(timeout=300):
                    box = loc.bounding_box()
                    if box and 220 <= box.get("width", 0) <= 900 and 160 <= box.get("height", 0) <= 750:
                        raw = loc.screenshot(type="png", timeout=3000)
                        return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")
            except Exception:
                continue
    try:
        raw = page.screenshot(type="png", clip={"x": 340, "y": 140, "width": 600, "height": 500}, timeout=3000)
        return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")
    except Exception:
        return ""


def _detect_page_state(page) -> tuple[str, str]:
    """检测当前抖音登录页状态。
    返回 (state_kind, image_data_uri):
    - ("qr", qr_png): 精准找到登录二维码（优先判断，避免未扫码前误判登录框里的“验证码登录”标签）
    - ("sms", panel_png): 扫码后出现短信二次验证界面
    - ("captcha", ""): 明确出现图形滑块验证拦截（且非短信验证）
    - ("none", ""): 尚未加载完成
    """
    frames = _all_frames(page)

    # 1. 优先精准匹配抖音登录二维码（近似正方形 100~380px）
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
                    if 100 <= w <= 380 and 100 <= h <= 380 and 0.8 <= (w / h) <= 1.25:
                        raw = loc.screenshot(type="png", timeout=3000)
                        return "qr", "data:image/png;base64," + base64.b64encode(raw).decode("ascii")
            except Exception:
                continue

    # 2. 二维码消失后，检测是否进入短信二次验证界面（含 verifycenter 等 iframe）
    sms_indicators = [
        'input[placeholder*="验证码"]',
        'text=获取验证码',
        'text=获取短信验证码',
        'text=发送验证码',
        'text=发送短信',
        'text=重新发送',
        'text=重新获取',
        'text=接收短信',
        'text=短信验证',
        'text=手机验证',
        'text=身份验证',
        'text=安全验证',
    ]
    for frame in frames:
        for sel in sms_indicators:
            try:
                loc = frame.locator(sel).first
                if loc.count() > 0 and loc.is_visible(timeout=200):
                    return "sms", _capture_sms_panel_screenshot(page)
            except Exception:
                continue

    # 3. 仅当明确出现图形滑块/点选验证码文案时才判定为 captcha（不再误杀 verify 短信 iframe）
    captcha_selectors = [
        'text=拖动滑块',
        'text=请完成下列验证',
        'text=向右滑动',
        'text=点击图中',
    ]
    for frame in frames:
        for sel in captcha_selectors:
            try:
                loc = frame.locator(sel).first
                if loc.count() > 0 and loc.is_visible(timeout=200):
                    return "captcha", ""
            except Exception:
                continue

    return "none", ""


def _try_open_login_modal(page):
    """尝试触发抖音登录弹窗并切换到扫码登录标签。"""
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
    for frame in _all_frames(page):
        for sel in qr_tabs:
            try:
                loc = frame.locator(sel).first
                if loc.count() > 0 and loc.is_visible(timeout=600):
                    loc.click(timeout=2000)
                    time.sleep(0.8)
                    return
            except Exception:
                continue


def _handle_send_sms(page) -> bool:
    """在页面/iframe 中触发短信验证：若先出现验证方式选择页，先点选短信验证，再点击发送验证码按钮。"""
    # 1. 若弹出的是“选择验证方式”页面，先点击“短信验证 / 手机号验证”
    mode_selectors = [
        'text=短信验证',
        'text=手机号验证',
        'text=手机短信验证',
        'text=接收短信验证',
    ]
    for frame in _all_frames(page):
        for sel in mode_selectors:
            try:
                loc = frame.locator(sel).first
                if loc.count() > 0 and loc.is_visible(timeout=300):
                    # 避免误点标题文本，优先点击可交互元素或直接尝试点击
                    loc.click(timeout=1500)
                    time.sleep(0.8)
                    break
            except Exception:
                continue

    # 2. 点击发送/获取短信验证码按钮
    selectors = [
        'button:has-text("获取验证码")',
        'button:has-text("获取短信验证码")',
        'button:has-text("发送验证码")',
        'button:has-text("发送短信")',
        'button:has-text("重新获取")',
        'button:has-text("重新发送")',
        'span:has-text("获取验证码")',
        'span:has-text("获取短信验证码")',
        'span:has-text("发送验证码")',
        'span:has-text("重新获取")',
        'div:has-text("获取验证码"):not(:has(div))',
        'div:has-text("发送验证码"):not(:has(div))',
        '[class*="send-code"]',
        '[class*="get-code"]',
        '[class*="sendCode"]',
        '[class*="getCode"]',
        'text=获取验证码',
        'text=获取短信验证码',
        'text=发送验证码',
        'text=重新获取',
        'text=重新发送',
    ]
    for frame in _all_frames(page):
        for sel in selectors:
            try:
                loc = frame.locator(sel).first
                if loc.count() > 0 and loc.is_visible(timeout=350):
                    loc.click(timeout=2500)
                    time.sleep(1.0)
                    return True
            except Exception:
                continue
    return False


def _handle_submit_sms(page, code: str) -> bool:
    """将用户输入的短信验证码填入页面并点击确认按钮（兼容遮挡层、透明 6 格框与 verify iframe）。"""
    filled = False
    target_frame = None
    input_box_rect = None

    frames = _all_frames(page)
    ordered_frames = [f for f in frames if f != page] + [page]
    print(f"[Douyin SMS] Submit code len={len(code)}, frames={len(ordered_frames)}", flush=True)

    input_selectors = [
        'input[placeholder*="验证码"]',
        'input[aria-label*="验证码"]',
        'input[name*="code" i]',
        'input[maxlength="6"]',
        'input[maxlength="4"]',
        'input[type="tel"]',
        'input[type="number"]',
        'div[class*="verify"] input',
        'div[class*="login"] input',
        'div[role="dialog"] input',
        'input[type="text"]',
        'input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"])',
    ]

    def _try_fill_locator(loc, frame, sel_label) -> bool:
        try:
            ph = (
                (loc.get_attribute("placeholder") or "")
                + (loc.get_attribute("aria-label") or "")
                + (loc.get_attribute("name") or "")
                + (loc.get_attribute("type") or "")
            )
            if any(k in ph for k in ("搜索", "search", "Search", "checkbox", "radio", "hidden")):
                return False
            if "手机" in ph and "验证码" not in ph:
                return False

            # 先尝试 force=True 点击聚焦（穿透 6 格验证码样式遮挡层）
            try:
                loc.click(force=True, timeout=1500)
            except Exception:
                try:
                    loc.focus(timeout=1000)
                except Exception:
                    pass

            # 清空旧内容
            try:
                loc.fill("", force=True, timeout=1000)
            except Exception:
                pass

            # 方式 1：逐字键盘输入（触发 React/Vue 键盘与受控事件）
            try:
                loc.press_sequentially(code, delay=70, timeout=3000)
            except Exception:
                page.keyboard.type(code, delay=70)

            # 校验值是否真正写入，若仍为空则用 React 原生 setter 兜底
            try:
                val = loc.input_value(timeout=500)
            except Exception:
                val = ""
            if code not in (val or ""):
                loc.evaluate(
                    """(el, value) => {
                        el.focus();
                        const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set;
                        if (setter) setter.call(el, value);
                        else el.value = value;
                        el.dispatchEvent(new Event('input', { bubbles: true }));
                        el.dispatchEvent(new Event('change', { bubbles: true }));
                    }""",
                    code,
                )

            print(f"[Douyin SMS] Filled code via {sel_label} (frame={getattr(frame, 'url', 'main')[:60]})", flush=True)
            return True
        except Exception as exc:
            print(f"[Douyin SMS] Fill attempt failed on {sel_label}: {exc}", flush=True)
            return False

    # 第一轮：优先匹配可见输入框（倒序遍历，优先命中 DOM 最后/最顶层弹出的二次验证弹窗）
    for frame in ordered_frames:
        for sel in input_selectors:
            try:
                count = min(frame.locator(sel).count(), 8)
                for i in range(count - 1, -1, -1):
                    loc = frame.locator(sel).nth(i)
                    if not loc.is_visible(timeout=250):
                        continue
                    if _try_fill_locator(loc, frame, f"{sel}[{i}/{count}]"):
                        filled = True
                        target_frame = frame
                        try:
                            input_box_rect = loc.bounding_box()
                        except Exception:
                            input_box_rect = None
                        break
                if filled:
                    break
            except Exception:
                continue
        if filled:
            break

    # 第二轮：兼容 6 格独立单字符验证码框
    if not filled and len(code) >= 4:
        for frame in ordered_frames:
            try:
                boxes = frame.locator('input[maxlength="1"]')
                if boxes.count() >= len(code):
                    for idx, ch in enumerate(code):
                        box = boxes.nth(idx)
                        box.click(force=True, timeout=1000)
                        box.press_sequentially(ch, delay=50, timeout=1000)
                    filled = True
                    target_frame = frame
                    print("[Douyin SMS] Filled code via split digit boxes", flush=True)
                    break
            except Exception:
                continue

    # 第三轮：兼容隐藏/透明(opacity:0)的 6 格底层输入框（不要求 is_visible）
    if not filled:
        for frame in ordered_frames:
            for sel in ('input[maxlength="6"]', 'input[type="tel"]', 'input[type="number"]', 'input[type="text"]'):
                try:
                    count = min(frame.locator(sel).count(), 4)
                    for i in range(count):
                        loc = frame.locator(sel).nth(i)
                        if _try_fill_locator(loc, frame, f"hidden:{sel}"):
                            filled = True
                            target_frame = frame
                            break
                    if filled:
                        break
                except Exception:
                    continue
            if filled:
                break

    if not filled:
        print("[Douyin SMS] FAILED: no SMS input box matched in any frame", flush=True)
        return False

    time.sleep(0.7)

    # 优先在填入验证码的同一个 frame 中寻找提交按钮
    submit_frames = [target_frame] + [f for f in ordered_frames if f != target_frame] if target_frame else ordered_frames
    submit_selectors = [
        'button:has-text("验证")',
        'button:has-text("确认")',
        'button:has-text("确定")',
        'button:has-text("下一步")',
        'button:has-text("提交")',
        'button:has-text("完成")',
        'button[type="submit"]',
        '[class*="submit"]:not(input)',
        '[class*="confirm"]:not(input)',
        '[class*="verify-btn"]',
        '[class*="next-btn"]',
        'div:has-text("确认"):not(:has(div))',
        'div:has-text("确定"):not(:has(div))',
        'div:has-text("验证"):not(:has(div))',
        'div:has-text("下一步"):not(:has(div))',
        'div:has-text("提交"):not(:has(div))',
        'div:has-text("完成"):not(:has(div))',
        'span:has-text("确认")',
        'span:has-text("确定")',
        'span:has-text("验证")',
        'span:has-text("下一步")',
        'button:has-text("登录")',
    ]
    for frame in submit_frames:
        candidates = []
        for sel in submit_selectors:
            try:
                count = min(frame.locator(sel).count(), 6)
                for i in range(count - 1, -1, -1):
                    loc = frame.locator(sel).nth(i)
                    if not loc.is_visible(timeout=250):
                        continue
                    txt = re.sub(r"\s+", "", (loc.inner_text(timeout=300) or ""))
                    # 必须精确匹配提交按钮文案，绝不误点「选择其他验证方式」「发送验证码」等链接
                    if txt not in ("验证", "立即验证", "确认", "确定", "下一步", "提交", "完成", "登录", "确认验证"):
                        continue
                    box = loc.bounding_box() or {}
                    y = box.get("y", 0)
                    candidates.append((y, sel, txt, loc))
            except Exception:
                continue
        if candidates:
            print(
                "[Douyin SMS] Submit candidates:",
                [(c[2], int(c[0]), c[1]) for c in candidates],
                flush=True,
            )
            # 若已知验证码输入框坐标，优先选择位于输入框正下方最近的同弹窗按钮
            in_modal = []
            if input_box_rect:
                iy = input_box_rect.get("y", 0)
                ix = input_box_rect.get("x", 0)
                for item in candidates:
                    y, sel, txt, loc = item
                    b = loc.bounding_box() or {}
                    bx = b.get("x", ix)
                    if (iy - 10) <= y <= (iy + 260) and abs(bx - ix) < 350:
                        in_modal.append(item)
            if in_modal:
                iy = input_box_rect.get("y", 0)
                # 选紧挨输入框下方的确认按钮（距离输入框最近）
                in_modal.sort(key=lambda item: abs(item[0] - (iy + 60)))
                pool = in_modal
            else:
                candidates.sort(key=lambda item: item[0], reverse=True)
                pool = candidates
            y, sel, txt, loc = pool[0]
            try:
                loc.click(force=True, timeout=2000)
                print(f"[Douyin SMS] Clicked submit button: {sel} ({txt}) y={int(y)} (matched {len(pool)}/{len(candidates)})", flush=True)
                time.sleep(1.5)
                return True
            except Exception as exc:
                print(f"[Douyin SMS] Click submit failed on {sel}: {exc}", flush=True)

    try:
        page.keyboard.press("Enter")
        print("[Douyin SMS] Pressed Enter as fallback", flush=True)
    except Exception:
        pass
    time.sleep(1.5)
    return True


def _do_headless_qr_login():
    _set_state("scanning", "正在启动无头浏览器加载抖音登录二维码...", qrcode="")
    BROWSER_PROFILE_DIR.mkdir(parents=True, exist_ok=True)

    try:
        with sync_playwright() as p:
            context = launch_persistent_context(
                p.chromium,
                BROWSER_PROFILE_DIR,
                headless=True,
                args=["--disable-blink-features=AutomationControlled"],
                viewport={"width": 1280, "height": 800},
                user_agent=(
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/133.0.0.0 Safari/537.36"
                ),
            )
            try:
                context.add_init_script(
                    "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
                )
                page = context.pages[0] if context.pages else context.new_page()

                # 清除旧 Cookie 以便重新扫码切换账号，同时保留持久化目录中的设备指纹与缓存
                try:
                    context.clear_cookies()
                except Exception:
                    pass
                _set_state("scanning", "正在打开抖音登录页...")
                try:
                    page.goto("https://www.douyin.com/user/self", wait_until="domcontentloaded", timeout=30000)
                except Exception:
                    pass

                time.sleep(2.5)
                if _cancel_event.is_set():
                    _set_state("cancelled", "登录已取消", qrcode="")
                    return

                _try_open_login_modal(page)
                time.sleep(1.5)

                deadline = time.time() + 240  # 留足时间给扫码 + 短信验证
                last_capture = 0.0
                no_qr_retries = 0
                sms_auto_sent = False

                while time.time() < deadline:
                    if _cancel_event.is_set():
                        _set_state("cancelled", "登录已取消", qrcode="")
                        return

                    # 1. 处理前端发来的短信交互指令（必须在 Playwright 同线程执行）
                    while True:
                        try:
                            action, payload = _action_queue.get_nowait()
                        except queue.Empty:
                            break
                        if action == "send_sms":
                            sms_auto_sent = True
                            ok = _handle_send_sms(page)
                            snap = _capture_sms_panel_screenshot(page)
                            _set_state(
                                "need_sms",
                                "已点击发送短信验证码，请查收手机短信并在下方输入验证码" if ok else "未找到发送按钮（可能已自动发送），请直接输入收到的短信验证码",
                                qrcode=snap,
                            )
                            last_capture = time.time()
                        elif action == "submit_sms":
                            ok = _handle_submit_sms(page, payload)
                            snap = _capture_sms_panel_screenshot(page)
                            _set_state(
                                "need_sms",
                                "已提交验证码，正在校验登录状态..." if ok else "未找到验证码输入框，请查看上方弹窗或重新扫码",
                                qrcode=snap,
                            )
                            last_capture = time.time()

                    # 2. 检查是否已经拿到登录 Cookie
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

                    # 3. 定期检测页面状态并刷新截图
                    if time.time() - last_capture >= 2.2:
                        try:
                            refresh_btn = page.locator('text=点击刷新').first
                            if refresh_btn.count() > 0 and refresh_btn.is_visible(timeout=250):
                                refresh_btn.click(timeout=1000)
                                time.sleep(0.8)
                        except Exception:
                            pass

                        kind, img = _detect_page_state(page)
                        if kind == "sms":
                            no_qr_retries = 0
                            if not sms_auto_sent:
                                sms_auto_sent = True
                                sent = _handle_send_sms(page)
                                img = _capture_sms_panel_screenshot(page) or img
                                msg = (
                                    "已自动发送短信验证码，请查收手机短信并在下方输入验证码提交"
                                    if sent
                                    else "抖音要求短信二次验证，请在下方输入手机收到的验证码（如未收到可点「重新发送」）"
                                )
                                _set_state("need_sms", msg, qrcode=img)
                            else:
                                _set_state(
                                    "need_sms",
                                    "请输入手机收到的短信验证码并提交（如未收到可点「重新发送」）",
                                    qrcode=img,
                                )
                        elif kind == "captcha":
                            _set_state(
                                "error",
                                "抖音触发了图形滑块安全验证，无法在无头容器中自动完成。请展开下方「手动粘贴 Cookie」完成登录。",
                                qrcode="",
                            )
                            return
                        elif kind == "qr":
                            no_qr_retries = 0
                            _set_state("scanning", "请使用抖音 App 扫描下方二维码并在手机上确认登录", qrcode=img)
                        else:
                            no_qr_retries += 1
                            if no_qr_retries <= 3:
                                _try_open_login_modal(page)
                            elif no_qr_retries >= 8:
                                _set_state(
                                    "error",
                                    "未能加载出抖音扫码二维码（可能被风控拦截或页面未弹出登录框）。请展开下方「手动粘贴 Cookie」完成登录。",
                                    qrcode="",
                                )
                                return
                        last_capture = time.time()

                    time.sleep(0.5)

                _set_state("error", "登录超时（4 分钟未完成），请重新点击开始扫码", qrcode="")
            finally:
                try:
                    context.close()
                except Exception:
                    pass

    except Exception as e:
        _set_state("error", f"登录异常: {e}", qrcode="")


# ── API 路由 ──────────────────────────────────────────────────

@douyin_login_bp.route("/start", methods=["POST"])
def start_login():
    """启动网页内无头扫码登录"""
    with _login_lock:
        if _login_state["status"] in ("scanning", "need_sms"):
            if time.time() - _login_state.get("updated_at", 0) > 250:
                _login_state["status"] = "idle"
            else:
                return jsonify({"error": "正在登录中，请先完成当前流程或点击取消"}), 400

    _cancel_event.clear()
    _clear_action_queue()
    threading.Thread(target=_do_headless_qr_login, daemon=True).start()
    return jsonify({"message": "正在获取抖音登录二维码..."})


@douyin_login_bp.route("/send-sms", methods=["POST"])
def send_sms():
    """在二次验证弹窗中点击发送短信验证码"""
    with _login_lock:
        if _login_state["status"] not in ("scanning", "need_sms"):
            return jsonify({"error": "当前不在扫码/验证流程中"}), 400
    _action_queue.put(("send_sms", ""))
    return jsonify({"message": "正在触发发送短信验证码..."})


@douyin_login_bp.route("/submit-sms", methods=["POST"])
def submit_sms():
    """提交用户收到的手机短信验证码"""
    data = request.get_json() or {}
    code = str(data.get("code", "")).strip()
    if not code or not code.isdigit() or len(code) < 4 or len(code) > 8:
        return jsonify({"error": "请输入 4~8 位数字短信验证码"}), 400
    with _login_lock:
        if _login_state["status"] not in ("scanning", "need_sms"):
            return jsonify({"error": "当前不在验证流程中，请重新扫码"}), 400
    _action_queue.put(("submit_sms", code))
    return jsonify({"message": "已提交验证码，正在校验..."})


@douyin_login_bp.route("/cancel", methods=["POST"])
def cancel_login():
    """取消扫码登录"""
    _cancel_event.set()
    _clear_action_queue()
    _set_state("cancelled", "登录已取消", qrcode="")
    return jsonify({"message": "已取消登录"})


@douyin_login_bp.route("/status", methods=["GET"])
def get_status():
    """获取抖音登录状态与当前二维码/短信验证状态"""
    with _login_lock:
        state_copy = dict(_login_state)

    if state_copy["status"] in ("scanning", "need_sms"):
        return jsonify({
            "logged_in": False,
            "status": state_copy["status"],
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
