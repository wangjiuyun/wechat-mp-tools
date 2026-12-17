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
                    <input type="text" class="form-input" id="setting-download-dir" placeholder="例如：./data/downloads" />
                    <div class="form-hint">抖音视频与图集将保存在该目录下（留空则使用默认路径）</div>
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

                <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 16px;">
                    <div class="form-group">
                        <label class="form-label">失败最大重试次数</label>
                        <input type="number" class="form-input" id="setting-max-retries" min="0" max="10" value="3" />
                    </div>
                    <div class="form-group">
                        <label class="form-label">请求间隔（秒）</label>
                        <input type="number" class="form-input" id="setting-request-delay" min="0" max="10" step="0.1" value="0.8" />
                    </div>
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
        `;
    },

    async init() {
        document.getElementById('btn-save-settings')?.addEventListener('click', () => this.save());
        document.getElementById('btn-reset-settings')?.addEventListener('click', () => this.reset());
        await this.load();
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
            setVal('setting-request-delay', data.request_delay ?? 0.8);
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
            request_delay: parseFloat(document.getElementById('setting-request-delay')?.value || '0.8') || 0.8,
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
            request_delay: 0.8,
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
