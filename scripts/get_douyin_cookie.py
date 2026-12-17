#!/usr/bin/env python3
"""
本地抖音 Cookie 获取工具（Windows / macOS / Linux 通用）

用途：
  在你本地电脑弹出真实 Chrome / Edge 浏览器打开抖音网页版，
  完成扫码登录或人工验证后，自动提取干净的 Cookie：
    1. 自动复制到系统剪贴板，去网页「扫码登录 → 手动粘贴 Cookie」直接 Ctrl+V 即可
    2. 同时保存到当前目录 douyin_cookie.txt
    3. （可选）传入 --server http://你的服务器IP:8040，直接推送到 Docker 服务生效

首次在本地电脑使用只需安装一次：
    pip install playwright

常见用法：
    python get_douyin_cookie.py                                  # 登录并自动复制 Cookie 到剪贴板
    python get_douyin_cookie.py --verify                         # 已登录但需要过滑块验证：等你手动验证完按回车导出最新 Cookie
    python get_douyin_cookie.py --server http://1.2.3.4:8040     # 获取后直接一键推送到远程 Docker 网页
"""

import argparse
import base64
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

LOGIN_MARKER_KEYS = {"sessionid", "sessionid_ss", "sid_guard", "uid_tt"}


def has_login_cookie(cookies: list[dict]) -> bool:
    names = {c.get("name", "") for c in cookies}
    for c in cookies:
        if c.get("name") == "passport_auth_status" and c.get("value") == "1":
            return True
    return any(k in names for k in LOGIN_MARKER_KEYS)


def serialize_douyin_cookies(cookies: list[dict]) -> str:
    cookie_map: dict[str, str] = {}
    for c in cookies:
        name = str(c.get("name", "")).strip()
        value = str(c.get("value", "")).strip()
        if not name or not value:
            continue
        domain = str(c.get("domain", "")).strip().lstrip(".").lower()
        if not domain or domain == "douyin.com" or domain.endswith(".douyin.com"):
            cookie_map[name] = value
    return "; ".join(f"{k}={v}" for k, v in cookie_map.items())


def copy_to_clipboard(text: str) -> bool:
    """不依赖第三方库，将文本复制到系统剪贴板。"""
    candidates: list[list[str]] = []
    if sys.platform == "win32":
        candidates = [["clip"]]
    elif sys.platform == "darwin":
        candidates = [["pbcopy"]]
    else:
        candidates = [
            ["wl-copy"],
            ["xclip", "-selection", "clipboard"],
            ["xsel", "--clipboard", "--input"],
        ]

    for cmd in candidates:
        try:
            proc = subprocess.run(
                cmd,
                input=text.encode("utf-8"),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
            )
            if proc.returncode == 0:
                return True
        except Exception:
            continue
    return False


def launch_local_browser(chromium, profile_dir: Path):
    """优先调用本机已安装的 Chrome / Edge，最后兜底 Playwright 内置 Chromium。"""
    channels = ["msedge", "chrome", None] if sys.platform == "win32" else ["chrome", "msedge", None]
    last_err = None
    for ch in channels:
        kwargs = {
            "headless": False,
            "viewport": {"width": 1280, "height": 840},
            "args": ["--disable-blink-features=AutomationControlled"],
        }
        if ch:
            kwargs["channel"] = ch
        try:
            print(f"[*] 正在启动浏览器 ({ch or 'Playwright Chromium'})...")
            return chromium.launch_persistent_context(str(profile_dir), **kwargs)
        except Exception as exc:
            last_err = exc
    raise RuntimeError(
        f"无法启动浏览器：{last_err}\n"
        "请确认本机已安装 Chrome / Edge，或执行一次 `playwright install chromium`。"
    )


def push_cookie_to_server(server_url: str, cookie_str: str, admin_password: str = ""):
    base = server_url.rstrip("/")
    url = f"{base}/api/settings"
    payload = json.dumps({"douyin_cookie": cookie_str}).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if admin_password:
        token = base64.b64encode(f"admin:{admin_password}".encode("utf-8")).decode("ascii")
        headers["Authorization"] = f"Basic {token}"

    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=15) as resp:
        body = resp.read().decode("utf-8", errors="replace")
        return resp.status, body


def main():
    parser = argparse.ArgumentParser(description="本地浏览器获取抖音 Cookie（自动复制 / 可选一键推送服务器）")
    parser.add_argument(
        "--server",
        default="",
        help="可选：你的抖音下载工具网页地址（如 http://1.2.3.4:8040），填入后会自动推送 Cookie",
    )
    parser.add_argument(
        "--password",
        default="",
        help="可选：若网页设置了访问密码，请一并传入",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="验证模式：不自动退出，等你在浏览器里手动过完滑块/刷新视频后，回到终端按回车再导出最新 Cookie",
    )
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="清除本地旧 Cookie 重新登录（用于切换账号）",
    )
    parser.add_argument(
        "--output",
        default="douyin_cookie.txt",
        help="Cookie 保存文件路径（默认 douyin_cookie.txt）",
    )
    args = parser.parse_args()

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("错误：未安装 playwright。请先在本地电脑执行：")
        print("    pip install playwright")
        sys.exit(1)

    profile_dir = Path.home() / ".douyin_cookie_profile"
    profile_dir.mkdir(parents=True, exist_ok=True)

    cookie_str = ""
    with sync_playwright() as p:
        context = launch_local_browser(p.chromium, profile_dir)
        try:
            context.add_init_script(
                "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
            )
            if args.fresh:
                context.clear_cookies()
                print("[*] 已清除旧 Cookie，准备重新登录。")

            page = context.pages[0] if context.pages else context.new_page()
            print("[*] 正在打开抖音网页版 https://www.douyin.com/ ...")
            try:
                page.goto("https://www.douyin.com/", wait_until="domcontentloaded", timeout=30000)
            except Exception:
                pass

            if args.verify:
                print()
                print("=" * 60)
                print("  请在弹出的浏览器里完成登录或安全验证（滑块/短信），")
                print("  并随便点开一个视频确认页面正常播放。")
                print("  完成后，回到此终端按【回车键 Enter】导出最新 Cookie...")
                print("=" * 60)
                input()
                cookies = context.cookies("https://www.douyin.com")
                cookie_str = serialize_douyin_cookies(cookies)
            else:
                print()
                print("=" * 60)
                print("  请在弹出的浏览器窗口中登录抖音（扫码 / 短信均可）。")
                print("  登录成功后脚本会自动检测并提取 Cookie（最长等待 5 分钟）...")
                print("  提示：如果已经登录、只想过一下滑块验证，下次可加 --verify 参数。")
                print("=" * 60)
                deadline = time.time() + 300
                while time.time() < deadline:
                    cookies = context.cookies("https://www.douyin.com")
                    if has_login_cookie(cookies):
                        # 等待 2 秒让页面把完整 Cookie（如 ttwid / s_v_web_id）写全
                        time.sleep(2.0)
                        cookies = context.cookies("https://www.douyin.com")
                        cookie_str = serialize_douyin_cookies(cookies)
                        break
                    time.sleep(1.0)
        finally:
            try:
                context.close()
            except Exception:
                pass

    if not cookie_str:
        print("\n[!] 未获取到有效 Cookie（可能超时或尚未完成登录）。")
        sys.exit(1)

    out_path = Path(args.output).resolve()
    out_path.write_text(cookie_str, encoding="utf-8")

    copied = copy_to_clipboard(cookie_str)
    print("\n" + "=" * 60)
    print(f"  ✅ 成功获取抖音 Cookie！（长度: {len(cookie_str)} 字符）")
    print(f"  📄 已保存到文件: {out_path}")
    if copied:
        print("  📋 已自动复制到系统剪贴板，去网页「扫码登录 → 手动粘贴 Cookie」直接 Ctrl+V 即可！")
    else:
        print("  ℹ️ 未自动写入剪贴板，请直接从上方文件或下方输出中复制：")
        print()
        print(cookie_str)
    print("=" * 60)

    if args.server:
        print(f"\n[*] 正在推送 Cookie 到 {args.server} ...")
        try:
            status, body = push_cookie_to_server(args.server, cookie_str, args.password)
            print(f"  ✅ 推送成功 (HTTP {status}): {body}")
        except urllib.error.HTTPError as he:
            print(f"  ❌ 推送失败 (HTTP {he.code}): {he.read().decode('utf-8', errors='replace')}")
            print("  （Cookie 已复制到剪贴板，你仍可直接手动粘贴到网页中。）")
        except Exception as exc:
            print(f"  ❌ 推送失败: {exc}")
            print("  （Cookie 已复制到剪贴板，你仍可直接手动粘贴到网页中。）")


if __name__ == "__main__":
    main()
