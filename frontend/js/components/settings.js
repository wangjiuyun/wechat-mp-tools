/**
 * 系统设置页面（抖音视频下载工具）
 */
const SettingsPage = {
    render() {
        return `
            <div class="page-header">
                <h2>⚙️ 系统设置</h2>
                <p>配置抖音视频/图集下载目录、保存选项及请求参数</p>
            </div>

            <div class="card">
                <div class="card-header">
                    <span class="card-title">下载与保存配置</span>
                </div>

                <div class="form-group">
                    <label class="form-label">下载根目录</label>
                    <input type="text" class="form-input" id="setting-download-dir" placeholder="例如：./data/douyin_downloads" />
                    <div class="form-hint">抖音视频与图集将直接保存在该目录下（留空则使用默认路径 data/douyin_downloads）</div>
                </div>

                <div class="form-group">
                    <label class="form-label">媒体文件保存选项</label>
                    <div style="display: flex; flex-direction: column; gap: 10px; margin-top: 6px;">
                        <label class="form-checkbox-label" style="display: flex; align-items: center; gap: 8px;">
                            <input type="checkbox" id="setting-media-folders">
                            <span>按作者分文件夹保存（默认直接保存到下载根目录，图集始终保留独立图片包）</span>
                        </label>
                        <label class="form-checkbox-label" style="display: flex; align-items: center; gap: 8px;">
                            <input type="checkbox" id="setting-media-text">
                            <span>同时保存作品文案（.txt）</span>
                        </label>
                        <label class="form-checkbox-label" style="display: flex; align-items: center; gap: 8px;">
                            <input type="checkbox" id="setting-douyin-bgm">
                            <span>抖音图集同时下载背景音乐（bgm.mp3）</span>
                        </label>
                    </div>
                </div>

                <div class="form-group">
                    <label class="form-label">下载失败最大重试次数</label>
                    <input type="number" class="form-input" id="setting-max-retries" min="1" max="10" value="3" style="max-width: 200px;" />
                </div>

                <div class="form-group" style="margin-top: 8px;">
                    <label class="form-label">Web 访问密码（可选）</label>
                    <input type="password" class="form-input" id="setting-admin-password" placeholder="留空表示免密访问" />
                    <div class="form-hint">若部署在局域网或服务器，可设置访问密码以启用基础认证保护</div>
                </div>

                <div style="display: flex; gap: 12px; margin-top: 20px;">
                    <button class="btn btn-primary" id="btn-save-settings">💾 保存设置</button>
                    <button class="btn btn-secondary" id="btn-reset-settings">↺ 恢复默认</button>
                </div>
            </div>

            <div class="card" style="margin-top: var(--spacing-lg);">
                <div class="card-header">
                    <span class="card-title">🌐 前后端分离连接配置（可选）</span>
                </div>
                <div class="form-group">
                    <label class="form-label">后端 API 地址</label>
                    <div style="display: flex; gap: 8px;">
                        <input type="url" class="form-input" id="setting-api-base" placeholder="同源部署留空；分离部署如 http://192.168.1.10:8040" style="flex: 1;" />
                        <button class="btn btn-secondary" id="btn-test-api-base">🔌 测试连接</button>
                        <button class="btn btn-primary" id="btn-save-api-base">应用地址</button>
                    </div>
                    <div class="form-hint" id="setting-api-base-hint">保存在当前浏览器本地，清空并应用即恢复为同源模式。</div>
                </div>
            </div>
        `;
    },

    async init() {
        document.getElementById('btn-save-settings')?.addEventListener('click', () => this.save());
        document.getElementById('btn-reset-settings')?.addEventListener('click', () => this.reset());
        document.getElementById('btn-save-api-base')?.addEventListener('click', () => this.saveApiBase());
        document.getElementById('btn-test-api-base')?.addEventListener('click', () => this.testApiBase());
        const baseInput = document.getElementById('setting-api-base');
        if (baseInput) baseInput.value = API.baseUrl || '';
        await this.load();
    },

    async testApiBase() {
        const val = (document.getElementById('setting-api-base')?.value || '').trim().replace(/\/+$/, '');
        const hint = document.getElementById('setting-api-base-hint');
        try {
            const target = (val || '') + '/api/system/info';
            const resp = await fetch(target);
            const data = await resp.json();
            if (!resp.ok || data.ok === false) throw new Error(data.error || `HTTP ${resp.status}`);
            const msg = `✅ 连接成功：${data.name || 'douyin-downloader'} v${data.version || '-'}（日志级别: ${data.log_level || 'INFO'}）`;
            if (hint) hint.textContent = msg;
            Toast.success(msg);
        } catch (err) {
            const msg = '❌ 连接失败：' + (err.message || err);
            if (hint) hint.textContent = msg;
            Toast.error(msg);
        }
    },

    async saveApiBase() {
        const val = (document.getElementById('setting-api-base')?.value || '').trim().replace(/\/+$/, '');
        API.setBaseUrl(val);
        Toast.success(val ? `已切换后端地址为 ${val}` : '已恢复为同源后端模式');
        await this.load();
        if (window.App && typeof App.checkAuthStatus === 'function') {
            App.checkAuthStatus();
        }
    },

    async load() {
        try {
            const data = await API.settings.get();
            const setVal = (id, v) => {
                const el = document.getElementById(id);
                if (el) el.value = v ?? '';
            };
            const setChecked = (id, v) => {
                const el = document.getElementById(id);
                if (el) el.checked = !!v;
            };

            setVal('setting-download-dir', data.download_dir || '');
            setChecked('setting-media-folders', data.media_use_folders);
            setChecked('setting-media-text', data.save_media_text);
            setChecked('setting-douyin-bgm', data.save_douyin_bgm !== false);
            setVal('setting-max-retries', data.max_retries ?? 3);
            setVal('setting-admin-password', data.admin_password || '');
        } catch (err) {
            console.error('Failed to load settings:', err);
        }
    },

    async save() {
        const payload = {
            download_dir: (document.getElementById('setting-download-dir')?.value || '').trim(),
            media_use_folders: !!document.getElementById('setting-media-folders')?.checked,
            save_media_text: !!document.getElementById('setting-media-text')?.checked,
            save_douyin_bgm: document.getElementById('setting-douyin-bgm')?.checked !== false,
            max_retries: parseInt(document.getElementById('setting-max-retries')?.value || '3', 10) || 3,
            admin_password: (document.getElementById('setting-admin-password')?.value || '').trim(),
        };

        try {
            await API.settings.save(payload);
            if (typeof LinkWorkspace !== 'undefined') {
                LinkWorkspace.preferencesChanged(payload);
            }
            Toast.success('设置已保存');
        } catch (err) {
            Toast.error('保存失败: ' + (err.message || err));
        }
    },

    async reset() {
        const defaults = {
            media_use_folders: false,
            save_media_text: false,
            save_douyin_bgm: true,
            max_retries: 3,
        };
        try {
            await API.settings.save(defaults);
            if (typeof LinkWorkspace !== 'undefined') {
                LinkWorkspace.preferencesChanged(defaults);
            }
            await this.load();
            Toast.success('已恢复默认设置');
        } catch (err) {
            Toast.error('恢复默认失败: ' + (err.message || err));
        }
    },
};
