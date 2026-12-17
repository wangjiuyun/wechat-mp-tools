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
            const dyRes = await fetch('/api/douyin-auth/status');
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
