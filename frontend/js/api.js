/**
 * 统一 API 网关与调用封装
 * - 支持前后端同源部署（baseUrl=''）与前后端分离部署（baseUrl='http://host:8040'）
 * - 统一处理规范响应、错误提示、文件流 URL 拼接与偏好写入屏障
 */
const API = {
    get baseUrl() {
        return ((window.APP_CONFIG && window.APP_CONFIG.API_BASE_URL) || '').replace(/\/+$/, '');
    },

    setBaseUrl(url) {
        const cleaned = String(url || '').trim().replace(/\/+$/, '');
        if (!window.APP_CONFIG) window.APP_CONFIG = {};
        window.APP_CONFIG.API_BASE_URL = cleaned;
        try {
            if (cleaned) localStorage.setItem('douyin_api_base', cleaned);
            else localStorage.removeItem('douyin_api_base');
        } catch (_) {}
    },

    /** 将相对 /api/... 路径解析为完整请求地址（供 fetch、video/img src、下载链接统一使用） */
    url(path) {
        if (!path) return '';
        if (/^https?:\/\//i.test(path)) return path;
        const normalized = path.startsWith('/') ? path : '/' + path;
        return `${this.baseUrl}${normalized}`;
    },

    async request(path, options = {}) {
        const { method = 'GET', body = null, showError = true } = options;
        if (method === 'POST' && /^\/api\/douyin\/.*(download|queue)/.test(path) && typeof LinkWorkspace !== 'undefined') {
            await LinkWorkspace.preferenceWrite;
        }

        const fetchOptions = {
            method,
            headers: { 'Content-Type': 'application/json' },
            credentials: 'same-origin',
        };

        if (body) {
            fetchOptions.body = JSON.stringify(body);
        }

        try {
            const resp = await fetch(this.url(path), fetchOptions);
            const text = await resp.text();
            let data = {};
            let isJson = true;
            try {
                data = JSON.parse(text);
            } catch (jsonErr) {
                isJson = false;
                data = { error: `服务响应解析失败 (HTTP ${resp.status})` };
            }

            if (!resp.ok || !isJson || data.ok === false) {
                const errMsg = data.error || data.message || `HTTP ${resp.status}`;
                if (showError) Toast.error(errMsg);
                const error = new Error(errMsg);
                error.code = data.code || '';
                error.status = resp.status;
                error.data = data;
                throw error;
            }

            return data;
        } catch (err) {
            if (err.name === 'TypeError' && err.message.includes('fetch')) {
                if (showError) Toast.error('网络连接失败，请检查后端服务地址是否可达');
            }
            throw err;
        }
    },

    get(path, opts) {
        return this.request(path, { method: 'GET', ...opts });
    },

    post(path, body, opts) {
        return this.request(path, { method: 'POST', body, ...opts });
    },

    delete(path, opts) {
        return this.request(path, { method: 'DELETE', ...opts });
    },

    // ── System & Settings API ────────────────────────
    system: {
        health() { return API.get('/healthz', { showError: false }); },
        info() { return API.get('/api/system/info', { showError: false }); },
    },

    settings: {
        get() { return API.get('/api/settings'); },
        save(settings) { return API.post('/api/settings', settings); },
    },

    // ── Douyin Downloader API ────────────────────────
    douyin: {
        auth: {
            start: () => API.post('/api/douyin-auth/start'),
            cancel: () => API.post('/api/douyin-auth/cancel'),
            status: () => API.get('/api/douyin-auth/status', { showError: false }),
            sendSms: () => API.post('/api/douyin-auth/send-sms'),
            submitSms: (code) => API.post('/api/douyin-auth/submit-sms', { code }),
            logout: () => API.post('/api/douyin-auth/logout'),
        },
        downloadSingle(url) { return API.post('/api/douyin/download-single', { url }); },
        downloadUrls(text) { return API.post('/api/douyin/download-urls', { text }); },
        downloadProfile(url, scroll_depth) { return API.post('/api/douyin/download-profile', { url, scroll_depth }); },
        cancelDownload() { return API.post('/api/douyin/cancel-download'); },
        progress() { return API.get('/api/douyin/progress', { showError: false }); },
        getHistory() { return API.get('/api/douyin/history'); },
        clearHistory() { return API.delete('/api/douyin/history'); },
        openFolder(path = '') { return API.post('/api/douyin/open-folder', path ? { path } : {}); },
        openFile(path) { return API.post('/api/douyin/open-file', { path }); },
        openParent(path) { return API.post('/api/douyin/open-parent', { path }); },
        fileInfo(path) { return API.get('/api/douyin/file-info?path=' + encodeURIComponent(path)); },
        fileUrl(path, download = false) {
            return API.url('/api/douyin/file?path=' + encodeURIComponent(path) + (download ? '&download=1' : ''));
        },
        storageStats() { return API.get('/api/douyin/storage-stats', { showError: false }); },
        sourceZipUrl(source) {
            return API.url('/api/douyin/download-source-zip?source=' + encodeURIComponent(source));
        },
        listFiles(dir = '') {
            return API.get('/api/douyin/files' + (dir ? '?dir=' + encodeURIComponent(dir) : ''));
        },
        deleteFile(path) {
            return API.post('/api/douyin/files/delete', { path });
        },
        authors: {
            list: (q = '') => API.get('/api/douyin/authors' + (q ? '?q=' + encodeURIComponent(q) : '')),
            favorites: () => API.get('/api/douyin/authors/favorites', { showError: false }),
            addFavorite: (secUid, profile = {}) => API.post(`/api/douyin/authors/${encodeURIComponent(secUid)}/favorite`, profile),
            removeFavorite: (secUid) => API.delete(`/api/douyin/authors/${encodeURIComponent(secUid)}/favorite`),
            syncFavorites: (authors) => API.post('/api/douyin/authors/favorites/sync', { authors }, { showError: false }),
            resolve: (payload) => API.post('/api/douyin/authors/resolve', payload),
        },
    },
};
