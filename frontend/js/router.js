/**
 * 前端 Hash 路由管理器（抖音视频下载工具）
 */
const Router = {
    routes: {},
    currentPage: null,
    currentKey: null,
    pageCache: {},

    init() {
        this.routes = {
            'dy_parse': typeof DyParsePage !== 'undefined' ? DyParsePage : null,
            'dy_user': typeof DyUserPage !== 'undefined' ? DyUserPage : null,
            'dy_downloads': typeof DyDownloadsPage !== 'undefined' ? DyDownloadsPage : null,
            'dy_files': typeof DyFilesPage !== 'undefined' ? DyFilesPage : null,
            'dy_login': typeof DyLoginComponent !== 'undefined' ? DyLoginComponent : null,
            'settings': typeof SettingsPage !== 'undefined' ? SettingsPage : null,
        };

        window.addEventListener('hashchange', () => this.handleRouting());
        document.querySelectorAll('.nav-item').forEach(item => {
            item.addEventListener('click', (event) => {
                const page = item.getAttribute('data-page');
                if (page && page === this.currentKey) {
                    event.preventDefault();
                    this.refreshCurrent();
                }
            });
        });

        this.handleRouting();
    },

    async handleRouting() {
        if (typeof LinkWorkspace !== 'undefined') LinkWorkspace.leave();
        const hash = window.location.hash.slice(1) || 'dy_parse';
        const pageKey = hash.split('?')[0];
        const page = this.routes[pageKey];

        if (this.currentPage && this.currentKey !== pageKey && typeof this.currentPage.onHide === 'function') {
            this.currentPage.onHide();
        }

        if (!page) {
            window.location.hash = '#dy_parse';
            return;
        }

        document.body.classList.add('dy-theme');

        // 用户主页需要登录态
        const requiresDyLogin = pageKey === 'dy_user';
        if (requiresDyLogin) {
            try {
                await App.checkAuthStatus();
            } catch (err) {
                console.error('Failed to sync auth status before routing:', err);
            }
        }

        const promptEl = document.getElementById('dy-login-prompt-page');
        const hasParams = hash.includes('?');
        const routeParams = {};
        if (hasParams) {
            const qs = hash.split('?')[1];
            new URLSearchParams(qs).forEach((v, k) => { routeParams[k] = decodeURIComponent(v); });
        }

        if (hasParams && this.pageCache[pageKey]) {
            if (this.pageCache[pageKey].el) {
                this.pageCache[pageKey].el.remove();
            }
            delete this.pageCache[pageKey];
        }

        if (requiresDyLogin && !App.isDouyinLoggedIn) {
            this.currentPage = null;
            this.currentKey = pageKey;
            this.updateNavUI(pageKey);

            const container = document.getElementById('page-container');
            if (container) {
                Array.from(container.children).forEach(child => {
                    if (!child.classList.contains('route-page')) child.remove();
                });

                Object.values(this.pageCache).forEach(entry => {
                    if (entry.el) entry.el.style.display = 'none';
                });

                if (promptEl) {
                    promptEl.style.display = 'block';
                    container.prepend(promptEl);
                } else {
                    const newPromptEl = document.createElement('div');
                    newPromptEl.id = 'dy-login-prompt-page';
                    newPromptEl.className = 'route-page';
                    newPromptEl.innerHTML = `
                        <div class="empty-state animate-fade-in" style="padding: 80px 24px; text-align: center; max-width: 520px; margin: 60px auto; background: var(--bg-card); border-radius: 16px; border: 1px solid var(--border-color); box-shadow: var(--shadow-lg);">
                            <div class="empty-state-icon" style="color: var(--warning); margin-bottom: 24px;">
                                <svg viewBox="0 0 24 24" fill="none" width="80" height="80" style="display: inline-block;">
                                    <path d="M12 2C6.48 2 2 6.48 2 12C2 17.52 6.48 22 12 22C17.52 22 22 17.52 22 12C22 6.48 17.52 2 12 2ZM12 5C13.66 5 15 6.34 15 8C15 9.66 13.66 11 12 11C10.34 11 9 9.66 9 8C9 6.34 10.34 5 12 5ZM12 19.2C9.5 19.2 7.29 17.92 6 15.98C6.03 13.99 10 12.9 12 12.9C13.99 12.9 17.97 13.99 18 15.98C16.71 17.92 14.5 19.2 12 19.2Z" fill="currentColor"/>
                                </svg>
                            </div>
                            <h3 class="empty-state-title" style="font-size: 1.5rem; font-weight: 700; margin-bottom: 12px; color: var(--text-primary);">该页面需要登录抖音账号</h3>
                            <p class="empty-state-desc" style="color: var(--text-secondary); margin-bottom: 32px; font-size: 0.95rem; line-height: 1.6;">
                                查看用户主页与批量下载作品需要有效登录凭证。<br>请先前往“扫码登录”配置 Cookie，或直接使用“解析下载”。
                            </p>
                            <div style="display: flex; gap: 12px; justify-content: center;">
                                <button class="btn btn-primary" onclick="Router.navigate('dy_login')" style="padding: 10px 24px; border-radius: 8px; font-weight: 500;">
                                    🔑 扫码登录
                                </button>
                                <button class="btn btn-secondary" onclick="Router.navigate('dy_parse')" style="padding: 10px 24px; border-radius: 8px; font-weight: 500;">
                                    🔗 解析下载
                                </button>
                            </div>
                        </div>
                    `;
                    container.prepend(newPromptEl);
                }
            }
            return;
        } else if (promptEl) {
            promptEl.style.display = 'none';
        }

        this.currentPage = page;
        this.currentKey = pageKey;
        this.updateNavUI(pageKey);

        const container = document.getElementById('page-container');
        if (!container) return;

        Array.from(container.children).forEach(child => {
            if (!child.classList.contains('route-page')) child.remove();
        });

        Object.values(this.pageCache).forEach(entry => {
            if (entry.el) entry.el.style.display = 'none';
        });

        if (this.pageCache[pageKey]) {
            this.pageCache[pageKey].el.style.display = 'block';
            container.prepend(this.pageCache[pageKey].el);
            const cachedPage = this.pageCache[pageKey].page;
            if (cachedPage && typeof cachedPage.onShow === 'function') {
                try {
                    cachedPage.onShow();
                } catch (err) {
                    console.error('onShow hook error:', err);
                }
            }
            if (this.currentKey === pageKey && typeof LinkWorkspace !== 'undefined') {
                LinkWorkspace.mount(pageKey, this.pageCache[pageKey].el);
            }
            return;
        }

        const pageEl = document.createElement('div');
        pageEl.className = 'route-page';
        pageEl.dataset.page = pageKey;
        pageEl.innerHTML = `
            <div class="loading-screen">
                <div class="spinner"></div>
                <p>加载中...</p>
            </div>
        `;
        container.prepend(pageEl);

        try {
            pageEl.innerHTML = page.render();
            this.pageCache[pageKey] = { page, el: pageEl };

            if (typeof page.init === 'function') {
                await page.init(routeParams);
            }
            if (this.currentKey === pageKey && typeof LinkWorkspace !== 'undefined') {
                LinkWorkspace.mount(pageKey, pageEl);
            }
        } catch (err) {
            console.error('Routing load error:', err);
            pageEl.innerHTML = `
                <div style="text-align: center; padding: 40px; color: var(--error);">
                    <h3>❌ 页面加载失败</h3>
                    <p style="margin-top: var(--spacing-sm); color: var(--text-muted);">${err.message || err}</p>
                    <button class="btn btn-primary" onclick="Router.handleRouting()" style="margin-top: var(--spacing-md);">重新加载</button>
                </div>
            `;
        }
    },

    async refreshCurrent() {
        if (!this.currentKey) return;
        const cached = this.pageCache[this.currentKey];
        if (!cached) {
            await this.handleRouting();
            return;
        }
        if (cached.page && typeof cached.page.destroy === 'function') {
            try {
                cached.page.destroy();
            } catch (err) {
                console.error('Destroying page error:', err);
            }
        }
        delete this.pageCache[this.currentKey];
        cached.el.remove();
        await this.handleRouting();
    },

    updateNavUI(activeKey) {
        const navItems = document.querySelectorAll('.nav-item');
        navItems.forEach(item => {
            const page = item.getAttribute('data-page');
            if (page === activeKey) {
                item.classList.add('active');
            } else {
                item.classList.remove('active');
            }
        });
    },

    navigate(path, params) {
        let hash = '#' + path;
        if (params) {
            const qs = new URLSearchParams(params).toString();
            if (qs) hash += '?' + qs;
        }
        window.location.hash = hash;
    },
};
