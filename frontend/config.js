/**
 * 前端运行时配置（前后端分离部署入口）
 *
 * - 同源一体化部署（默认）：保持 DEFAULT_API_BASE 为空字符串 ''，所有请求走当前域名 /api/*
 * - 前后端分离部署（例如前端放 Nginx/CDN，后端跑在 8040 端口）：
 *   1) 直接把下面的 DEFAULT_API_BASE 改成后端地址（如 'http://192.168.1.10:8040'），或
 *   2) 在网页「系统设置 → 后端 API 地址」里动态配置（保存在浏览器 localStorage）
 */
(function () {
    const DEFAULT_API_BASE = '';
    let saved = '';
    try {
        saved = localStorage.getItem('douyin_api_base') || '';
    } catch (_) {}

    const base = (saved || DEFAULT_API_BASE || '').trim().replace(/\/+$/, '');
    window.APP_CONFIG = {
        DEFAULT_API_BASE,
        API_BASE_URL: base,
    };
})();
