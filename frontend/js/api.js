/**
 * API 调用封装
 * 统一处理请求、错误和 loading 状态
 */
const API = {
    baseUrl: '',

    async request(url, options = {}) {
        const { method = 'GET', body = null, showError = true } = options;
        if (method === 'POST' && /^\/api\/douyin\/.*(download|queue)/.test(url) && typeof LinkWorkspace !== 'undefined') {
            await LinkWorkspace.preferenceWrite;
        }

        const fetchOptions = {
            method,
            headers: { 'Content-Type': 'application/json' },
        };

        if (body) {
            fetchOptions.body = JSON.stringify(body);
        }

        try {
            const resp = await fetch(`${this.baseUrl}${url}`, fetchOptions);
            const text = await resp.text();
            let data = {};
            let isJson = true;
            try {
                data = JSON.parse(text);
            } catch (jsonErr) {
                isJson = false;
                data = { error: `服务响应解析失败 (HTTP ${resp.status})` };
            }

            if (!resp.ok || !isJson) {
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
                if (showError) Toast.error('网络连接失败，请检查服务是否运行');
            }
            throw err;
        }
    },

    get(url, opts) {
        return this.request(url, { method: 'GET', ...opts });
    },

    post(url, body, opts) {
        return this.request(url, { method: 'POST', body, ...opts });
    },

    delete(url, opts) {
        return this.request(url, { method: 'DELETE', ...opts });
    },

    // ── Settings API ─────────────────────────────────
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
        openFolder() { return API.post('/api/douyin/open-folder'); },
        openFile(path) { return API.post('/api/douyin/open-file', { path }); },
        openParent(path) { return API.post('/api/douyin/open-parent', { path }); },
        fileInfo(path) { return API.get('/api/douyin/file-info?path=' + encodeURIComponent(path)); },
        fileUrl(path, download = false) {
            return '/api/douyin/file?path=' + encodeURIComponent(path) + (download ? '&download=1' : '');
        },
        storageStats() { return API.get('/api/douyin/storage-stats', { showError: false }); },
        sourceZipUrl(source) {
            return '/api/douyin/download-source-zip?source=' + encodeURIComponent(source);
        },
    },
};
