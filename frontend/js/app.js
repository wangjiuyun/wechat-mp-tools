/**
 * 抖音视频下载工具 — 全局应用管理器
 */
const App = {
    isDouyinLoggedIn: false,
    douyinAccountInfo: null,

    async init() {
        Toast.init();
        Modal.init();

        this.checkAuthStatus();
        Router.init();

        // 每 30 秒检查一次抖音登录状态
        setInterval(() => this.checkAuthStatus(), 30000);
    },

    async checkAuthStatus() {
        try {
            const dyRes = await fetch(API.url('/api/douyin-auth/status'));
            const dyText = await dyRes.text();
            let dyData = {};
            try {
                dyData = JSON.parse(dyText);
            } catch (e) {
                dyData = { logged_in: false };
            }

            const prevLoggedIn = this.isDouyinLoggedIn;
            this.isDouyinLoggedIn = !!dyData.logged_in;
            this.douyinAccountInfo = dyData.account_info || null;

            this.updateLoginStatus(this.isDouyinLoggedIn);

            if (this.isDouyinLoggedIn && !prevLoggedIn) {
                const promptEl = document.getElementById('dy-login-prompt-page');
                if (promptEl && promptEl.style.display === 'block') {
                    promptEl.style.display = 'none';
                    Router.refreshCurrent();
                }
            }
        } catch (err) {
            console.error('Failed to fetch Douyin auth status:', err);
            this.updateLoginStatus(false);
        }
    },

    updateLoginStatus(dyLoggedIn = false) {
        const dyIndicator = document.getElementById('dy-status-indicator');
        const dyText = document.getElementById('dy-status-text');

        if (dyLoggedIn) {
            if (dyIndicator) dyIndicator.className = 'status-dot online';
            if (dyText) dyText.textContent = 'Cookie 已配置';
        } else {
            if (dyIndicator) dyIndicator.className = 'status-dot warning';
            if (dyText) dyText.textContent = '需要登录 Cookie';
        }
    },

    openWebFileManager(res) {
        if (!res || !res.headless) return false;
        const params = {};
        if (res.rel_dir) params.dir = res.rel_dir;
        if (res.highlight) params.highlight = res.highlight;
        Router.navigate('dy_files', Object.keys(params).length ? params : undefined);
        return true;
    },

    triggerFileDownload(path) {
        if (!path) {
            Toast.error('无效的文件路径');
            return;
        }
        const url = API.douyin.fileUrl(path, true);
        const a = document.createElement('a');
        a.href = url;
        a.download = '';
        document.body.appendChild(a);
        a.click();
        a.remove();
    },

    async previewMedia(path, title = '媒体预览') {
        if (!path) {
            Toast.error('无效的文件路径');
            return;
        }
        try {
            const info = await API.douyin.fileInfo(path);
            const previewUrl = API.url(info.preview_url || '');
            const downloadUrl = API.url(info.download_url || '');
            let bodyHtml = '';
            if (info.kind === 'video') {
                bodyHtml = `
                    <div style="text-align: center; background: #000; border-radius: 10px; overflow: hidden;">
                        <video src="${previewUrl}" controls autoplay style="width: 100%; max-height: 68vh; display: block; margin: 0 auto;"></video>
                    </div>
                `;
            } else if (info.kind === 'gallery' && Array.isArray(info.images)) {
                const imgs = info.images.map(img => {
                    const imgUrl = API.url(img.url || '');
                    return `
                    <a href="${imgUrl}" target="_blank" style="display: block; border-radius: 8px; overflow: hidden; border: 1px solid var(--border-color);">
                        <img src="${imgUrl}" alt="${this.esc(img.name)}" style="width: 100%; height: 180px; object-fit: cover; display: block;" loading="lazy" />
                    </a>
                `;
                }).join('');
                const bgmHtml = info.bgm_url
                    ? `<div style="margin-bottom: 12px;"><audio src="${API.url(info.bgm_url)}" controls style="width: 100%;"></audio></div>`
                    : '';
                bodyHtml = `
                    ${bgmHtml}
                    <div style="display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 10px; max-height: 60vh; overflow-y: auto; padding-right: 4px;">
                        ${imgs}
                    </div>
                `;
            } else if (info.kind === 'image') {
                bodyHtml = `<div style="text-align: center;"><img src="${previewUrl}" style="max-width: 100%; max-height: 68vh; border-radius: 8px;" /></div>`;
            } else if (info.kind === 'audio') {
                bodyHtml = `<div style="padding: 20px 0;"><audio src="${previewUrl}" controls autoplay style="width: 100%;"></audio></div>`;
            } else if (info.kind === 'text') {
                let previewText = '';
                try {
                    const txtResp = await fetch(previewUrl);
                    const rawTxt = await txtResp.text();
                    previewText = rawTxt.length > 200000
                        ? rawTxt.slice(0, 200000) + '\n\n...（文件较大，仅预览前 200KB，请点击下方下载查看完整内容）'
                        : rawTxt;
                } catch (_) {
                    previewText = '无法读取文本内容，请点击下方按钮下载查看。';
                }
                bodyHtml = `<pre style="max-height: 62vh; overflow: auto; padding: 14px; background: var(--bg-secondary); border: 1px solid var(--border-color); border-radius: 8px; white-space: pre-wrap; word-break: break-word; font-size: 0.85rem; line-height: 1.55; color: var(--text-primary); margin: 0;">${this.esc(previewText)}</pre>`;
            } else {
                bodyHtml = `
                    <div style="padding: 24px 0; text-align: center; color: var(--text-secondary);">
                        <p>文件：<strong>${this.esc(info.name || title)}</strong></p>
                        <p style="margin-top: 8px; font-size: 0.88rem;">该文件类型不支持在线预览，请点击下方按钮直接下载到本机。</p>
                    </div>
                `;
            }

            Modal.open({
                title: '🎬 ' + this.esc(title || info.name || '媒体预览'),
                content: bodyHtml,
                footer: `
                    <a class="btn btn-primary" href="${downloadUrl}" download style="text-decoration: none;">⬇️ 下载到本机</a>
                    <button class="btn btn-secondary" onclick="Modal.close()">关闭</button>
                `,
            });
        } catch (err) {
            Toast.error('预览失败: ' + (err.message || err));
        }
    },

    showDisclaimer() {
        Modal.open({
            title: '免责声明',
            content: `
                <div style="font-size: 0.9rem; line-height: 1.6; color: var(--text-secondary);">
                    <p style="margin-bottom: 12px; font-weight: 500; color: var(--text-primary);">在使用本工具前，请仔细阅读以下免责声明：</p>
                    <p style="margin-top: 8px; margin-bottom: 8px; text-indent: -1.2em; padding-left: 1.2em;">1. 本项目所有功能仅用于个人学习、研究与本地备份，请勿用于任何商业用途或非法牟利。</p>
                    <p style="margin-top: 8px; margin-bottom: 8px; text-indent: -1.2em; padding-left: 1.2em;">2. 使用本工具下载资源时需遵守平台的用户服务协议及相关法律法规。用户因滥用本工具造成的账号风控、限制或法律纠纷，由用户本人承担，与本项目作者无关。</p>
                    <p style="margin-top: 8px; margin-bottom: 8px; text-indent: -1.2em; padding-left: 1.2em;">3. 本项目为开源软件，不提供任何形式的担保或售后承诺。</p>
                </div>
            `,
            footer: '<button class="btn btn-primary" onclick="Modal.close()" style="width: 100%;">我已阅知</button>',
        });
    },

    esc(s) {
        if (!s) return '';
        const div = document.createElement('div');
        div.textContent = s;
        return div.innerHTML;
    },
};

document.addEventListener('DOMContentLoaded', () => {
    App.init();
});
