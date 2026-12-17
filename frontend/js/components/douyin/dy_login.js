/**
 * 抖音登录页面 — 支持网页内无头扫码登录 + 手动 Cookie 配置
 */
const DyLoginComponent = {
    settings: {},
    statusTimer: null,

    render() {
        return `
            <div class="page-header">
                <h2 class="page-title">🔑 抖音账号登录</h2>
                <p style="color: var(--text-secondary); margin-top: 8px;">直接用抖音 App 扫描网页中的二维码即可自动获取登录凭证，无需手动抓包（公开单条视频不登录也可直接下载）</p>
            </div>

            <div class="card login-card" style="max-width: 540px; margin: 28px auto; text-align: center;">
                <div class="card-body">
                    <div id="dy-account-card" style="display: none; margin-bottom: 20px; padding: 16px; background: rgba(34, 197, 94, 0.08); border: 1px solid rgba(34, 197, 94, 0.25); border-radius: 12px;">
                        <div style="display: flex; align-items: center; justify-content: center; gap: 14px;">
                            <img id="dy-account-avatar" src="" alt="头像" style="width: 48px; height: 48px; border-radius: 50%; object-fit: cover; display: none; border: 2px solid var(--success);" />
                            <div style="text-align: left;">
                                <div style="font-weight: 600; color: var(--text-primary); font-size: 1rem;" id="dy-account-name">已登录</div>
                                <div style="font-size: 0.82rem; color: var(--text-muted);" id="dy-account-sub">抖音 Cookie 有效</div>
                            </div>
                        </div>
                    </div>

                    <div id="dy-login-status" style="margin: 18px 0; font-size: 1rem; color: var(--text-primary);">
                        点击下方按钮获取登录二维码
                    </div>

                    <div id="dy-qr-container" style="display: none; margin: 16px auto; max-width: 380px;">
                        <div style="background: #fff; padding: 12px; border-radius: 12px; display: inline-block; box-shadow: 0 6px 24px rgba(0,0,0,0.25);">
                            <img id="dy-qr-img" src="" alt="抖音登录二维码" style="max-width: 100%; max-height: 320px; display: block; border-radius: 6px;" />
                        </div>
                        <p id="dy-qr-caption" style="margin-top: 10px; font-size: 0.85rem; color: var(--text-secondary);">
                            打开手机 <strong>抖音 App</strong> → 扫一扫 → 在手机上确认登录
                        </p>
                    </div>

                    <div id="dy-sms-box" style="display: none; margin: 16px auto; max-width: 420px; padding: 16px; background: var(--bg-secondary); border: 1px solid var(--border-color); border-radius: 12px; text-align: left;">
                        <div style="font-weight: 600; color: var(--text-primary); margin-bottom: 6px; font-size: 0.95rem;">
                            📩 扫码后若需要短信验证（点这里操作）
                        </div>
                        <div style="font-size: 0.82rem; color: var(--text-muted); margin-bottom: 10px;">
                            手机扫码确认后，如果抖音要求短信验证：先点「发送验证码」，再输入手机收到的验证码提交。
                        </div>
                        <div style="display: flex; gap: 8px; margin-bottom: 10px;">
                            <button id="btn-dy-send-sms" class="btn btn-secondary" style="white-space: nowrap;">📩 发送验证码</button>
                            <input type="text" id="dy-sms-code-input" class="form-input" placeholder="输入手机收到的短信验证码" maxlength="8" style="flex: 1;" />
                        </div>
                        <button id="btn-dy-submit-sms" class="btn btn-primary" style="width: 100%;">✅ 提交验证码完成登录</button>
                    </div>

                    <div style="display: flex; gap: 12px; justify-content: center; flex-wrap: wrap; margin-top: 20px;">
                        <button id="btn-dy-start-login" class="btn btn-primary" style="padding: 10px 26px; font-size: 1rem; border-radius: 8px;">
                            📱 获取扫码二维码
                        </button>
                        <button id="btn-dy-cancel-login" class="btn btn-secondary" style="padding: 10px 22px; font-size: 1rem; border-radius: 8px; display: none;">
                            取消扫码
                        </button>
                        <button id="btn-dy-logout" class="btn btn-secondary" style="padding: 10px 20px; font-size: 0.95rem; border-radius: 8px; display: none; color: var(--error);">
                            退出登录
                        </button>
                    </div>
                </div>
            </div>

            <!-- 手动配置 Cookie 卡片（兜底方式） -->
            <div class="card" style="max-width: 540px; margin: 20px auto;">
                <details id="dy-manual-cookie-details">
                    <summary style="cursor: pointer; font-weight: 600; color: var(--text-primary); padding: 4px 0;">
                        ⚙️ 手动粘贴 Cookie（扫码遇到验证码时的备用方式）
                    </summary>
                    <div class="form-group" style="margin-top: 14px; text-align: left;">
                        <label class="form-label" style="color: var(--text-primary); font-weight: 500;">抖音网页版 Cookie 字符串</label>
                        <textarea id="dy-cookie-textarea" class="form-input" style="height: 96px; font-family: monospace; font-size: 0.84rem; resize: vertical; border-radius: 8px;" placeholder="在浏览器登录 douyin.com 后，按 F12 → Network 复制请求头里的 Cookie 粘贴到此处..."></textarea>
                    </div>
                    <div style="display: flex; gap: 10px; justify-content: flex-end; margin-top: 12px;">
                        <button class="btn btn-secondary" onclick="DyLoginComponent.clearCookie()" style="padding: 8px 16px; border-radius: 8px;">清空</button>
                        <button class="btn btn-primary" onclick="DyLoginComponent.saveCookie()" style="padding: 8px 20px; border-radius: 8px;">💾 保存凭证</button>
                    </div>
                </details>
            </div>
        `;
    },

    init() {
        this.stopPolling();
        document.getElementById('btn-dy-start-login')?.addEventListener('click', () => this.startLogin());
        document.getElementById('btn-dy-cancel-login')?.addEventListener('click', () => this.cancelLogin());
        document.getElementById('btn-dy-logout')?.addEventListener('click', () => this.logout());
        document.getElementById('btn-dy-send-sms')?.addEventListener('click', () => this.sendSms());
        document.getElementById('btn-dy-submit-sms')?.addEventListener('click', () => this.submitSms());
        document.getElementById('dy-sms-code-input')?.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') this.submitSms();
        });

        this.checkStatus();
        this.loadSettings();
    },

    stopPolling() {
        if (this.statusTimer) {
            clearInterval(this.statusTimer);
            this.statusTimer = null;
        }
    },

    onHide() {
        this.stopPolling();
    },

    destroy() {
        this.stopPolling();
    },

    async loadSettings() {
        try {
            const data = await API.settings.get();
            this.settings = data;
            const textarea = document.getElementById('dy-cookie-textarea');
            if (textarea) textarea.value = data.douyin_cookie || '';
        } catch (err) {
            console.error('Failed to load settings:', err);
        }
    },

    async saveCookie() {
        const textarea = document.getElementById('dy-cookie-textarea');
        const cookieVal = textarea ? textarea.value.trim() : '';
        try {
            const settings = await API.settings.get();
            settings.douyin_cookie = cookieVal;
            await API.settings.save(settings);
            Toast.success('抖音 Cookie 已保存');
            if (window.App && typeof App.checkAuthStatus === 'function') {
                await App.checkAuthStatus();
            }
            await this.checkStatus();
        } catch (err) {
            Toast.error('保存失败: ' + err.message);
        }
    },

    async clearCookie() {
        Modal.confirm('清除 Cookie 凭证', '确定要清除已保存的抖音 Cookie 凭证吗？', async () => {
            await this.logout();
        });
    },

    async logout() {
        try {
            await API.douyin.auth.logout();
            const textarea = document.getElementById('dy-cookie-textarea');
            if (textarea) textarea.value = '';
            Toast.success('已退出抖音登录');
            if (window.App && typeof App.checkAuthStatus === 'function') {
                await App.checkAuthStatus();
            }
            await this.checkStatus();
        } catch (err) {
            Toast.error('退出失败: ' + err.message);
        }
    },

    async startLogin() {
        const startBtn = document.getElementById('btn-dy-start-login');
        const cancelBtn = document.getElementById('btn-dy-cancel-login');
        const statusEl = document.getElementById('dy-login-status');
        const qrContainer = document.getElementById('dy-qr-container');

        try {
            if (startBtn) startBtn.disabled = true;
            if (cancelBtn) {
                cancelBtn.style.display = 'inline-flex';
                cancelBtn.disabled = false;
            }
            if (qrContainer) qrContainer.style.display = 'none';
            if (statusEl) {
                statusEl.textContent = '⏳ 正在后台加载抖音登录二维码，约需 3~5 秒...';
                statusEl.style.color = 'var(--text-primary)';
            }

            await API.douyin.auth.start();
            this.stopPolling();
            this.statusTimer = setInterval(() => this.checkStatus(), 1500);
            setTimeout(() => this.checkStatus(), 800);
        } catch (err) {
            Toast.error(err.message);
            if (startBtn) startBtn.disabled = false;
            if (cancelBtn) cancelBtn.style.display = 'none';
            if (statusEl) {
                statusEl.textContent = '❌ 启动失败: ' + err.message;
                statusEl.style.color = 'var(--error)';
            }
        }
    },

    async sendSms() {
        const btn = document.getElementById('btn-dy-send-sms');
        try {
            if (btn) {
                btn.disabled = true;
                btn.textContent = '发送中...';
            }
            const res = await API.douyin.auth.sendSms();
            Toast.info(res.message || '已触发发送短信验证码');
            setTimeout(() => {
                if (btn) {
                    btn.disabled = false;
                    btn.textContent = '重新发送';
                }
            }, 5000);
        } catch (err) {
            Toast.error(err.message || '发送失败');
            if (btn) {
                btn.disabled = false;
                btn.textContent = '发送验证码';
            }
        }
    },

    async submitSms() {
        const input = document.getElementById('dy-sms-code-input');
        const btn = document.getElementById('btn-dy-submit-sms');
        const code = (input ? input.value : '').trim();
        if (!/^\d{4,8}$/.test(code)) {
            Toast.warning('请输入 4~8 位数字短信验证码');
            return;
        }
        try {
            if (btn) {
                btn.disabled = true;
                btn.textContent = '提交中...';
            }
            const res = await API.douyin.auth.submitSms(code);
            Toast.info(res.message || '已提交验证码，正在校验...');
            if (input) input.value = '';
        } catch (err) {
            Toast.error(err.message || '提交失败');
        } finally {
            setTimeout(() => {
                if (btn) {
                    btn.disabled = false;
                    btn.textContent = '✅ 确认提交验证码';
                }
            }, 1500);
        }
    },

    async cancelLogin() {
        const startBtn = document.getElementById('btn-dy-start-login');
        const cancelBtn = document.getElementById('btn-dy-cancel-login');
        const qrContainer = document.getElementById('dy-qr-container');
        const statusEl = document.getElementById('dy-login-status');

        try {
            if (cancelBtn) cancelBtn.disabled = true;
            await API.douyin.auth.cancel();
            this.stopPolling();
            if (startBtn) startBtn.disabled = false;
            if (cancelBtn) {
                cancelBtn.style.display = 'none';
                cancelBtn.disabled = false;
            }
            if (qrContainer) qrContainer.style.display = 'none';
            if (statusEl) {
                statusEl.textContent = '已取消扫码登录';
                statusEl.style.color = 'var(--text-secondary)';
            }
        } catch (err) {
            Toast.error(err.message);
            if (cancelBtn) cancelBtn.disabled = false;
        }
    },

    async checkStatus() {
        const startBtn = document.getElementById('btn-dy-start-login');
        const cancelBtn = document.getElementById('btn-dy-cancel-login');
        const logoutBtn = document.getElementById('btn-dy-logout');
        const statusEl = document.getElementById('dy-login-status');
        const qrContainer = document.getElementById('dy-qr-container');
        const qrImg = document.getElementById('dy-qr-img');
        const qrCaption = document.getElementById('dy-qr-caption');
        const smsBox = document.getElementById('dy-sms-box');
        const accountCard = document.getElementById('dy-account-card');
        const accountAvatar = document.getElementById('dy-account-avatar');
        const accountName = document.getElementById('dy-account-name');
        const accountSub = document.getElementById('dy-account-sub');

        try {
            const data = await API.douyin.auth.status();

            if (data.status === 'scanning' || data.status === 'need_sms') {
                if (startBtn) startBtn.disabled = true;
                if (cancelBtn) cancelBtn.style.display = 'inline-flex';
                if (accountCard) accountCard.style.display = 'none';
                if (statusEl) {
                    statusEl.textContent = data.message || '请使用抖音 App 扫码登录';
                    statusEl.style.color = data.status === 'need_sms' ? 'var(--warning)' : 'var(--primary)';
                }
                if (data.qrcode && qrContainer && qrImg) {
                    qrImg.src = data.qrcode;
                    qrContainer.style.display = 'block';
                }
                if (qrCaption) {
                    qrCaption.innerHTML = data.status === 'need_sms'
                        ? '上方为抖音当前验证提示，请在下方完成短信验证'
                        : '打开手机 <strong>抖音 App</strong> → 扫一扫 → 在手机上确认登录';
                }
                if (smsBox) {
                    smsBox.style.display = 'block';
                }
                return;
            }

            // 非 scanning/need_sms 状态停止轮询
            this.stopPolling();
            if (startBtn) startBtn.disabled = false;
            if (cancelBtn) cancelBtn.style.display = 'none';
            if (qrContainer) qrContainer.style.display = 'none';
            if (smsBox) smsBox.style.display = 'none';

            if (data.logged_in) {
                const info = data.account_info || {};
                if (accountCard) accountCard.style.display = 'block';
                if (accountName) accountName.textContent = info.nickname || '已登录抖音';
                if (accountSub) accountSub.textContent = info.unique_id ? `抖音号: ${info.unique_id}` : 'Cookie 有效，可使用全部下载功能';
                if (accountAvatar) {
                    if (info.avatar) {
                        accountAvatar.src = info.avatar;
                        accountAvatar.style.display = 'block';
                    } else {
                        accountAvatar.style.display = 'none';
                    }
                }
                if (statusEl) {
                    statusEl.textContent = '✅ 已登录，可直接前往「解析下载」或「用户主页」';
                    statusEl.style.color = 'var(--success)';
                }
                if (logoutBtn) logoutBtn.style.display = 'inline-flex';
                if (startBtn) startBtn.textContent = '🔄 重新扫码切换账号';

                this.loadSettings();
                if (window.App && typeof App.checkAuthStatus === 'function') {
                    App.checkAuthStatus();
                }
            } else {
                if (accountCard) accountCard.style.display = 'none';
                if (logoutBtn) logoutBtn.style.display = 'none';
                if (startBtn) startBtn.textContent = '📱 获取扫码二维码';
                if (statusEl) {
                    statusEl.textContent = data.status === 'error'
                        ? ('❌ ' + (data.message || '登录失败'))
                        : (data.message || '未登录，点击下方按钮获取二维码');
                    statusEl.style.color = data.status === 'error' ? 'var(--error)' : 'var(--text-secondary)';
                }
            }
        } catch (err) {
            console.error('Check Douyin auth status error:', err);
        }
    },
};
