const DyUserPage = {
    user: null,
    videos: [],
    loading: false,
    cursor: 0,
    hasMore: false,
    secUid: '',
    loadingMore: false,
    isSelectMode: false,
    currentTab: 'post',
    selectedAuthors: new Set(),
    favoriteAuthors: [],
    _favoritesSynced: false,

    render() {
        return `
            <div class="page-header">
                <h2 class="page-title">作者主页</h2>
                <p class="page-description">粘贴博主链接浏览作品、收藏或批量下载</p>
            </div>

            <div id="dy-user-container">
                <div id="dy-user-loading" style="display: none; text-align: center; padding: var(--spacing-xl);">
                    <div class="spinner"></div>
                    <p style="margin-top: var(--spacing-md); color: var(--text-muted);">加载中...</p>
                </div>

                <!-- 创作者选择列表区域（支持直接粘贴主页链接打开 + 收藏作者管理） -->
                <div id="dy-user-selector-section" style="display: none;">
                    <div class="card animate-fade-in" style="margin-bottom: var(--spacing-lg);">
                        <div style="display: flex; gap: 10px; flex-wrap: wrap;">
                            <input
                                type="text"
                                id="dy-user-quick-input"
                                class="form-input"
                                style="flex: 1; min-width: 240px;"
                                placeholder="粘贴博主主页链接、分享口令或 sec_uid..."
                                onkeydown="if(event.key==='Enter') DyUserPage.openByInput()"
                            />
                            <button class="btn btn-primary" id="dy-user-quick-open-btn" onclick="DyUserPage.openByInput()">
                                打开主页
                            </button>
                        </div>
                    </div>

                    <div class="card animate-fade-in" style="margin-bottom: var(--spacing-lg);">
                        <div class="card-header" style="display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid var(--border-color); padding-bottom: var(--spacing-md); margin-bottom: var(--spacing-md);">
                            <div style="display: flex; align-items: center; gap: 10px;">
                                <h3 class="card-title" style="margin: 0; font-size: 1rem; color: var(--text-primary);">
                                    已收藏作者
                                </h3>
                                <span id="dy-user-fav-count" class="badge" style="background: rgba(254, 44, 85, 0.1); color: var(--primary); border: 1px solid rgba(254, 44, 85, 0.2); font-size: 0.75rem; padding: 2px 8px; border-radius: 12px; font-weight: 500;">0 位</span>
                            </div>
                        </div>

                        <div class="dyq-toolbar dyq-between" id="dy-user-bulk-toolbar" style="display:none">
                            <label><input type="checkbox" id="dy-author-select-all" onchange="DyUserPage.selectAllAuthors(this.checked)"><span id="dy-author-selection-count">选择博主</span></label>
                            <div class="dyq-flex"><button class="dyq-clear" onclick="DyUserPage.selectAllAuthors(false)">取消选择</button><button class="btn btn-primary btn-sm" id="dy-author-bulk-download" onclick="DyUserPage.downloadSelectedAuthors()" disabled>批量下载</button></div>
                        </div>
                        <!-- 创作者网格 -->
                        <div id="dy-user-favorites-grid" style="display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); gap: var(--spacing-md);">
                            <!-- 动态加载 -->
                        </div>

                        <!-- 暂无收藏空状态 -->
                        <div id="dy-user-favorites-empty" class="empty-state" style="display: none; padding: 48px 24px; text-align: center;">
                            <div class="empty-state-title" style="font-size: 1rem; font-weight: 600; color: var(--text-primary);">暂无收藏作者</div>
                            <div class="empty-state-desc" style="color: var(--text-muted); font-size: 0.85rem; margin-top: 6px;">在上方粘贴链接打开主页后，点击「收藏作者」即可保存。</div>
                        </div>
                    </div>
                </div>

                <div id="dy-user-content" style="display: none;">
                    <!-- 用户信息卡片 -->
                    <div class="card" style="margin-bottom: var(--spacing-lg);">
                        <div style="display: flex; gap: var(--spacing-lg); align-items: flex-start;">
                            <img id="dy-user-avatar" src="" alt="用户头像" style="width: 100px; height: 100px; border-radius: 50%; object-fit: cover; border: 3px solid var(--border-color);">
                            <div style="flex: 1;">
                                <h2 id="dy-user-nickname" style="font-size: 1.5rem; margin-bottom: 8px;"></h2>
                                <p id="dy-user-signature" style="color: var(--text-muted); margin-bottom: var(--spacing-md);"></p>
                                <div style="display: flex; gap: var(--spacing-lg); margin-bottom: var(--spacing-md);">
                                    <div>
                                        <span style="font-weight: 600; font-size: 1.2rem;" id="dy-user-following">0</span>
                                        <span style="color: var(--text-muted); margin-left: 4px;">关注</span>
                                    </div>
                                    <div>
                                        <span style="font-weight: 600; font-size: 1.2rem;" id="dy-user-follower">0</span>
                                        <span style="color: var(--text-muted); margin-left: 4px;">粉丝</span>
                                    </div>
                                    <div>
                                        <span style="font-weight: 600; font-size: 1.2rem;" id="dy-user-favorited">0</span>
                                        <span style="color: var(--text-muted); margin-left: 4px;">获赞</span>
                                    </div>
                                </div>
                                <div style="display: flex; gap: 10px; flex-wrap: wrap; align-items: center;">
                                    <button class="btn btn-primary" onclick="DyUserPage.downloadAll()" id="dy-user-download-btn">
                                        下载主页作品
                                    </button>
                                    <button class="btn btn-secondary" onclick="DyUserPage.toggleFavoriteAuthor()" id="dy-user-fav-btn" style="display: flex; align-items: center; padding: 0 16px; height: 38px;">
                                        <span id="dy-user-fav-text">收藏作者</span>
                                    </button>
                                    <button class="btn btn-secondary" onclick="DyUserPage.backToFavorites()" style="display: flex; align-items: center; padding: 0 14px; height: 38px;" title="返回输入链接或选择已收藏作者">
                                        <span>返回 / 切换作者</span>
                                    </button>
                                </div>
                            </div>
                        </div>
                    </div>

                    <!-- 作品列表 -->
                    <div class="card">
                        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: var(--spacing-md); flex-wrap: wrap; gap: 12px;">
                            <div class="dy-user-tabs" id="dy-user-tabs-container">
                                <div class="tab-item active" id="tab-post" onclick="DyUserPage.switchTab('post')">作品</div>
                            </div>
                            <div id="dy-user-header-actions" style="display: flex; gap: 8px; align-items: center;"></div>
                        </div>
                        <div id="dy-user-videos" class="video-grid" style="display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: var(--spacing-md);"></div>
                        <div id="dy-user-videos-empty" style="display: none; text-align: center; padding: var(--spacing-xl); color: var(--text-muted);">
                            暂无内容
                        </div>
                        <div id="dy-user-more-container" style="text-align: center; display: none; padding: var(--spacing-md) 0; margin-top: var(--spacing-lg);">
                            <button id="dy-user-more-btn" class="btn btn-secondary" onclick="DyUserPage.loadMore()" style="min-width: 150px;">加载更多</button>
                        </div>
                    </div>
                </div>
            </div>
        `;
    },

    async init() {
        const hash = window.location.hash;
        const queryString = hash.includes('?') ? hash.split('?')[1] : '';
        const urlParams = new URLSearchParams(queryString || window.location.search);
        const secUid = urlParams.get('sec_uid');

        this.isSelectMode = false;

        if (!this._favListenerAdded) {
            this._favListenerAdded = true;
            window.addEventListener('dy-fav-changed', (e) => {
                this.loadFavoriteAuthors(false).then(() => {
                    if (this.secUid && (!e.detail || !e.detail.secUid || e.detail.secUid === this.secUid)) {
                        this.updateFavoriteAuthorButton();
                    }
                    this.renderFavoriteAuthors();
                });
            });
        }

        await this.loadFavoriteAuthors(true);

        if (secUid) {
            await this.loadUser(secUid);
        } else {
            this.showFavoritesSelector();
        }
    },

    onShow() {
        const hash = window.location.hash;
        const queryString = hash.includes('?') ? hash.split('?')[1] : '';
        const urlParams = new URLSearchParams(queryString || window.location.search);
        const secUid = urlParams.get('sec_uid');

        if (!secUid) {
            this.loadFavoriteAuthors(false).then(() => this.showFavoritesSelector());
            return;
        }

        if (secUid !== this.secUid) {
            this.loadUser(secUid);
        } else {
            this.updateFavoriteAuthorButton();
        }
        if (this.user) {
            fetch(API.url('/api/douyin/progress'))
                .then(res => res.json())
                .then(data => {
                    this.updateDownloadAllButton(data.status);
                })
                .catch(() => {});
        }
    },

    async loadUser(secUid) {
        this.loading = true;
        this.showLoading();
        this.secUid = secUid;
        this.cursor = 0;
        this.hasMore = false;
        this.videos = [];
        this.isSelectMode = false;
        this.currentTab = 'post';

        const selector = document.getElementById('dy-user-selector-section');
        if (selector) selector.style.display = 'none';
        this.currentTab = 'post';

        // Reset tab UI classes
        const postTab = document.getElementById('tab-post');
        if (postTab) {
            document.querySelectorAll('.tab-item').forEach(el => el.classList.remove('active'));
            postTab.classList.add('active');
        }

        try {
            // 获取用户详情
            const res = await fetch(API.url(`/api/douyin/user-detail?sec_uid=${secUid}`));
            const data = await res.json();

            if (data.error) {
                throw new Error(data.error);
            }

            this.user = data.user || data;
            this.renderUser();

            // 获取用户作品
            await this.loadVideos();
        } catch (err) {
            Toast.show(err.message, 'error');
            this.showEmpty();
        } finally {
            this.loading = false;
            this.hideLoading();
        }
    },

    async loadVideos() {
        if (this.loadingMore) return;
        this.loadingMore = true;

        try {
            let url = '';
            if (this.currentTab === 'post') {
                url = `/api/douyin/user-videos?sec_uid=${this.secUid}&max_cursor=${this.cursor}&count=18`;
            } else if (this.currentTab === 'like') {
                url = `/api/douyin/liked?sec_uid=${this.secUid}&max_cursor=${this.cursor}&count=18`;
            } else if (this.currentTab === 'collect') {
                url = `/api/douyin/collected?cursor=${this.cursor}&count=18`;
            } else if (this.currentTab === 'story') {
                url = `/api/douyin/user-stories?sec_uid=${this.secUid}&max_cursor=${this.cursor}&count=18`;
            } else if (this.currentTab === 'mix') {
                url = `/api/douyin/user-mixes?sec_uid=${this.secUid}&cursor=${this.cursor}&count=20`;
            }

            const res = await fetch(API.url(url));
            const data = await res.json();

            if (data.error) {
                throw new Error(data.error);
            }

            const newVideos = data.aweme_list || data.mix_infos || [];
            this.videos = this.videos.concat(newVideos);
            this.cursor = data.max_cursor || data.cursor || 0;
            this.hasMore = data.has_more || false;

            this.renderVideos();
        } catch (err) {
            console.error('加载列表失败:', err);
            Toast.show('加载列表失败: ' + err.message, 'error');
        } finally {
            this.loadingMore = false;
        }
    },

    async loadMore() {
        if (this.loadingMore || !this.hasMore) return;
        
        const btn = document.getElementById('dy-user-more-btn');
        if (btn) {
            btn.disabled = true;
            btn.textContent = '加载中...';
        }
        
        await this.loadVideos();
        
        if (btn) {
            btn.disabled = false;
            btn.textContent = '加载更多';
        }
    },

    switchTab(tab) {
        if (this.currentTab === tab || this.loadingMore) return;

        // Remove active class from all tabs
        document.querySelectorAll('.tab-item').forEach(el => el.classList.remove('active'));
        // Add active class to selected tab
        const tabEl = document.getElementById(`tab-${tab}`);
        if (tabEl) tabEl.classList.add('active');

        this.currentTab = tab;
        this.videos = [];
        this.cursor = 0;
        this.hasMore = false;

        // Reset grid container list
        const grid = document.getElementById('dy-user-videos');
        if (grid) grid.innerHTML = '';

        // 获取并检查任务状态以渲染批量下载/取消下载按钮，使按钮文字和状态跟随 tab 切换刷新
        fetch(API.url('/api/douyin/progress'))
            .then(res => res.json())
            .then(data => {
                this.updateDownloadAllButton(data.status);
            })
            .catch(() => {});

        this.loadVideos();
    },

    renderUser() {
        const selector = document.getElementById('dy-user-selector-section');
        if (selector) selector.style.display = 'none';
        const content = document.getElementById('dy-user-content');
        if (content) content.style.display = 'block';

        const avatar = this.user.avatar_thumb?.url_list?.[0] || this.user.avatar_larger?.url_list?.[0] || '';
        const nickname = this.user.nickname || '未知用户';
        const signature = this.user.signature || '这个人很懒，什么都没写';
        const following = this.formatNumber(this.user.following_count || 0);
        const follower = this.formatNumber(this.user.follower_count || 0);
        const favorited = this.formatNumber(this.user.total_favorited || 0);

        document.getElementById('dy-user-avatar').src = avatar;
        document.getElementById('dy-user-nickname').textContent = nickname;
        document.getElementById('dy-user-signature').textContent = signature;
        document.getElementById('dy-user-following').textContent = following;
        document.getElementById('dy-user-follower').textContent = follower;
        document.getElementById('dy-user-favorited').textContent = favorited;

        // 动态渲染 Tab 分类
        const tabsContainer = document.getElementById('dy-user-tabs-container');
        if (tabsContainer) {
            let tabsHtml = `<div class="tab-item ${this.currentTab === 'post' ? 'active' : ''}" id="tab-post" onclick="DyUserPage.switchTab('post')">作品</div>`;
            
            if (this.user.is_self) {
                tabsHtml += `
                    <div class="tab-item ${this.currentTab === 'like' ? 'active' : ''}" id="tab-like" onclick="DyUserPage.switchTab('like')">喜欢</div>
                    <div class="tab-item ${this.currentTab === 'collect' ? 'active' : ''}" id="tab-collect" onclick="DyUserPage.switchTab('collect')">收藏</div>
                    <div class="tab-item ${this.currentTab === 'story' ? 'active' : ''}" id="tab-story" onclick="DyUserPage.switchTab('story')">日常</div>
                `;
            } else {
                if (this.user.show_favorite_list) {
                    tabsHtml += `<div class="tab-item ${this.currentTab === 'like' ? 'active' : ''}" id="tab-like" onclick="DyUserPage.switchTab('like')">喜欢</div>`;
                }
                if (this.user.mix_count > 0 || this.user.is_mix_user) {
                    tabsHtml += `<div class="tab-item ${this.currentTab === 'mix' ? 'active' : ''}" id="tab-mix" onclick="DyUserPage.switchTab('mix')">合集</div>`;
                }
                if (this.user.story_tab_empty === false || (this.user.life_story_block && this.user.life_story_block.life_story_block === false)) {
                    tabsHtml += `<div class="tab-item ${this.currentTab === 'story' ? 'active' : ''}" id="tab-story" onclick="DyUserPage.switchTab('story')">日常</div>`;
                }
            }
            tabsContainer.innerHTML = tabsHtml;
        }

        // 获取并检查任务状态以渲染批量下载/取消下载按钮
        fetch(API.url('/api/douyin/progress'))
            .then(res => res.json())
            .then(data => {
                this.updateDownloadAllButton(data.status);
            })
            .catch(() => {});

        this.updateFavoriteAuthorButton();
    },

    renderVideos() {
        const container = document.getElementById('dy-user-videos');
        const empty = document.getElementById('dy-user-videos-empty');
        const moreContainer = document.getElementById('dy-user-more-container');

        if (this.videos.length === 0) {
            container.style.display = 'none';
            empty.style.display = 'block';
            if (moreContainer) moreContainer.style.display = 'none';
            const actions = document.getElementById('dy-user-header-actions');
            if (actions) actions.innerHTML = '';
            return;
        }

        empty.style.display = 'none';
        container.style.display = 'grid';

        if (this.currentTab === 'mix') {
            container.innerHTML = this.videos.map(mix => this.renderMixCard(mix)).join('');
        } else {
            container.innerHTML = this.videos.map(video => this.renderVideoCard(video)).join('');
        }

        if (moreContainer) {
            moreContainer.style.display = this.hasMore ? 'block' : 'none';
        }

        this.updateHeaderActions();
        this.updateDownloadButton();
    },

    renderMixCard(mix) {
        const title = mix.mix_name || '未命名合集';
        const cover = mix.cover?.url_list?.[0] || '';
        const mixId = mix.mix_id;
        const count = mix.total_aweme_count || 0;
        
        return `
            <div class="video-card" style="border-radius: 12px; overflow: hidden; background: var(--bg-secondary); transition: transform 0.3s, box-shadow 0.3s; cursor: pointer;" onmouseenter="this.style.transform='translateY(-4px)'; this.style.boxShadow='0 8px 24px rgba(0,0,0,0.15)';" onmouseleave="this.style.transform=''; this.style.boxShadow='';" onclick="DyUserPage.downloadMix('${mixId}', '${title.replace(/'/g, "\\'")}')">
                <div style="position: relative; padding-top: 56.25%; background: var(--bg-body);">
                    <img src="${cover}" alt="${title}" style="position: absolute; top: 0; left: 0; width: 100%; height: 100%; object-fit: cover;">
                    <div style="position: absolute; top: 8px; right: 8px; background: var(--primary); color: white; padding: 4px 8px; border-radius: 4px; font-size: 0.75rem; z-index: 2; font-weight: 600;">
                        合集 | 共 ${count} 个作品
                    </div>
                </div>
                <div style="padding: var(--spacing-md); display: flex; flex-direction: column; justify-content: space-between; height: 110px;">
                    <h3 style="font-size: 0.95rem; margin-bottom: 8px; overflow: hidden; text-overflow: ellipsis; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; line-height: 1.4; color: #ffffff;">${title}</h3>
                    <button class="btn btn-primary btn-sm" onclick="event.stopPropagation(); DyUserPage.downloadMix('${mixId}', '${title.replace(/'/g, "\\'")}')" style="width: 100%;">下载此合集</button>
                </div>
            </div>
        `;
    },

    async downloadMix(mixId, mixName) {
        try {
            Toast.show(`正在启动合集「${mixName}」的下载...`, 'info');
            const url = `https://www.douyin.com/collection/${mixId}`;
            const res = await fetch(API.url('/api/douyin/download-single'), {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({ url })
            });
            const data = await res.json();
            if (data.error) throw new Error(data.error);

            Toast.show('合集下载任务已成功启动，可在解析下载页查看进度！', 'success');
            Router.navigate('dy_parse');
        } catch (err) {
            Toast.show('启动下载失败: ' + err.message, 'error');
        }
    },

    renderVideoCard(video) {
        const title = video.desc || '无标题';
        const cover = video.video?.cover?.url_list?.[0] || '';
        const awemeId = video.aweme_id;
        const likes = this.formatNumber(video.statistics?.digg_count || 0);
        const comments = this.formatNumber(video.statistics?.comment_count || 0);
        const isReplay = Boolean(video.is_live_replay || video.aweme_type === 101);
        const badgeHtml = isReplay 
            ? `<div style="position: absolute; top: 8px; left: ${this.isSelectMode ? '34px' : '8px'}; background: #6366f1; color: white; padding: 2px 6px; border-radius: 4px; font-size: 0.72rem; z-index: 3; font-weight: 600;">直播回放</div>` 
            : '';

        return `
            <div class="video-card" style="border-radius: 12px; overflow: hidden; background: var(--bg-secondary); transition: transform 0.3s, box-shadow 0.3s; cursor: pointer;" onmouseenter="this.style.transform='translateY(-4px)'; this.style.boxShadow='0 8px 24px rgba(0,0,0,0.15)';" onmouseleave="this.style.transform=''; this.style.boxShadow='';" onclick="DyUserPage.handleCardClick(event, '${awemeId}')">
                <div style="position: relative; padding-top: 56.25%; background: var(--bg-body);">
                    <img src="${cover}" alt="${title}" style="position: absolute; top: 0; left: 0; width: 100%; height: 100%; object-fit: cover;">
                    <input type="checkbox" id="dy-user-check-${awemeId}" class="dy-user-checkbox" style="position: absolute; top: 8px; left: 8px; width: 18px; height: 18px; cursor: pointer; z-index: 5; display: ${this.isSelectMode ? 'block' : 'none'};" onclick="event.stopPropagation(); DyUserPage.updateDownloadButton();" />
                    ${badgeHtml}
                    <div style="position: absolute; top: 8px; right: 8px; background: rgba(0,0,0,0.6); color: white; padding: 4px 8px; border-radius: 4px; font-size: 0.75rem; z-index: 2;">
                        ${this.formatDuration(video.video?.duration || 0)}
                    </div>
                </div>
                <div style="padding: var(--spacing-md);">
                    <h3 style="font-size: 0.95rem; margin-bottom: 8px; overflow: hidden; text-overflow: ellipsis; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; line-height: 1.4; color: #ffffff;">${title}</h3>
                    <div style="display: flex; gap: var(--spacing-md); font-size: 0.85rem; color: var(--text-muted); margin-bottom: 12px;">
                        <span>赞 ${likes}</span>
                        <span>评论 ${comments}</span>
                    </div>
                    <div style="display: flex; gap: 8px; margin-top: 8px;">
                        <button class="btn btn-primary btn-sm" onclick="event.stopPropagation(); DyUserPage.downloadVideo('${awemeId}')" style="flex: 1; display: inline-flex; align-items: center; justify-content: center;">
                            <span>${isReplay ? '下载回放' : '下载视频'}</span>
                        </button>
                        <button class="btn btn-sm" onclick="event.stopPropagation(); DyUserPage.downloadComments('${awemeId}')" title="下载并导出该视频全部评论" style="padding: 0 12px; height: 32px; font-size: 0.82rem; font-weight: 600; white-space: nowrap; display: inline-flex; align-items: center; background: rgba(102, 126, 234, 0.15); color: #8ea5ff; border: 1px solid rgba(102, 126, 234, 0.4); border-radius: var(--radius-md); transition: all 0.2s;" onmouseenter="this.style.background='rgba(102, 126, 234, 0.28)'; this.style.borderColor='rgba(102, 126, 234, 0.7)';" onmouseleave="this.style.background='rgba(102, 126, 234, 0.15)'; this.style.borderColor='rgba(102, 126, 234, 0.4)';">
                            <span>下载评论</span>
                        </button>
                    </div>
                </div>
            </div>
        `;
    },



    async downloadVideo(awemeId) {
        const videoObj = this.videos.find(v => v.aweme_id === awemeId);
        if (!videoObj) {
            Toast.show('找不到该视频的数据', 'error');
            return;
        }
        try {
            Toast.show('已加入下载队列...', 'info');
            const sourceName = this.user ? `${this.user.nickname}的${this.getTabLabel(this.currentTab)}` : '';
            const res = await fetch(API.url('/api/douyin/download-batch'), {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({ items: [videoObj], source_name: sourceName })
            });
            const data = await res.json();
            if (data.error) throw new Error(data.error);
            Toast.show('下载已在后台启动！', 'success');
            Router.navigate('dy_parse');
        } catch (err) {
            Toast.show(err.message, 'error');
        }
    },

    async downloadAll() {
        if (!this.user) return;
        if (this.currentTab === 'post') {
            DyQueueUI.open([{sec_uid:this.secUid, nickname:this.user.nickname}], {single:true});
            return;
        }

        const btn = document.getElementById('dy-user-download-btn');
        btn.disabled = true;
        btn.textContent = '正在启动...';

        try {
            const res = await fetch(API.url('/api/douyin/download-user'), {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({
                    sec_uid: this.secUid,
                    types: [this.currentTab],
                    max_pages: 10
                })
            });
            const data = await res.json();
            if (data.error) throw new Error(data.error);

            Toast.show('批量下载已启动！', 'success');
            this.updateDownloadAllButton('running');
            Router.navigate('dy_parse'); // 跳转到下载进度页面
        } catch (err) {
            Toast.show(err.message, 'error');
            this.updateDownloadAllButton('failed');
        }
    },

    async cancelDownloadAll() {
        const btn = document.getElementById('dy-user-download-btn');
        if (btn) {
            btn.disabled = true;
            btn.textContent = '正在取消...';
        }
        try {
            const res = await fetch(API.url('/api/douyin/cancel-download'), {
                method: 'POST'
            });
            const data = await res.json();
            if (data.error) throw new Error(data.error);
            Toast.show(data.message, 'info');
            this.updateDownloadAllButton('cancelled');
        } catch (err) {
            Toast.show(err.message, 'error');
            if (btn) btn.disabled = false;
        }
    },

    getTabLabel(tab) {
        const labels = {
            'post': '作品',
            'like': '喜欢',
            'collect': '收藏',
            'story': '日常',
            'mix': '合集'
        };
        return labels[tab] || '作品';
    },

    updateDownloadAllButton(status) {
        const btn = document.getElementById('dy-user-download-btn');
        if (!btn) return;

        if (this.currentTab === 'post') {
            btn.className = 'btn btn-primary';
            btn.textContent = '下载主页作品';
            btn.disabled = false;
            btn.onclick = () => this.downloadAll();
            return;
        }
        const label = this.getTabLabel(this.currentTab);

        if (status === 'running') {
            btn.className = "btn btn-error";
            btn.onclick = () => DyUserPage.cancelDownloadAll();
            btn.textContent = '取消批量下载';
            btn.disabled = false;
        } else {
            btn.className = "btn btn-primary";
            btn.onclick = () => DyUserPage.downloadAll();
            btn.textContent = `批量下载全部${label}`;
            btn.disabled = false;
        }
    },

    handleCardClick(event, awemeId) {
        if (event.target.tagName === 'BUTTON' || event.target.tagName === 'INPUT') return;
        if (this.isSelectMode) {
            this.toggleSelection(awemeId);
        } else {
            window.open(`https://www.douyin.com/video/${awemeId}`, '_blank');
        }
    },

    enterSelectMode() {
        this.isSelectMode = true;
        document.querySelectorAll('.dy-user-checkbox').forEach(cb => cb.style.display = 'block');
        this.updateHeaderActions();
        this.updateDownloadButton();
    },

    exitSelectMode() {
        this.isSelectMode = false;
        document.querySelectorAll('.dy-user-checkbox').forEach(cb => {
            cb.checked = false;
            cb.style.display = 'none';
        });
        this.updateHeaderActions();
    },

    toggleSelectAll() {
        const checkboxes = document.querySelectorAll('.dy-user-checkbox');
        const selected = this.getSelectedVideos();
        const shouldSelectAll = selected.length < checkboxes.length;

        checkboxes.forEach(cb => cb.checked = shouldSelectAll);
        this.updateDownloadButton();
    },

    toggleSelection(awemeId) {
        const checkbox = document.getElementById(`dy-user-check-${awemeId}`);
        if (checkbox) {
            checkbox.checked = !checkbox.checked;
            this.updateDownloadButton();
        }
    },

    getSelectedVideos() {
        const selected = [];
        document.querySelectorAll('.dy-user-checkbox').forEach(cb => {
            if (cb.checked) {
                const awemeId = cb.id.replace('dy-user-check-', '');
                const videoObj = this.videos.find(v => v.aweme_id === awemeId);
                if (videoObj) {
                    selected.push(videoObj);
                }
            }
        });
        return selected;
    },

    updateHeaderActions() {
        const container = document.getElementById('dy-user-header-actions');
        if (!container) return;

        if (this.isSelectMode) {
            container.innerHTML = `
                <button class="btn btn-secondary btn-sm" id="dy-user-select-all-btn" onclick="DyUserPage.toggleSelectAll()" style="padding: 6px 12px; font-size: 0.85rem;">全选</button>
                <button class="btn btn-primary" onclick="DyUserPage.downloadSelected()" id="dy-user-batch-download-btn" disabled>
                    开始下载 (0)
                </button>
                <button class="btn btn-secondary" onclick="DyUserPage.exitSelectMode()">
                    取消批量下载
                </button>
            `;
        } else {
            container.innerHTML = `
                <button class="btn btn-primary" onclick="DyUserPage.enterSelectMode()">
                    批量选择下载
                </button>
            `;
        }
    },

    updateDownloadButton() {
        const downloadBtn = document.getElementById('dy-user-batch-download-btn');
        if (!downloadBtn) return;
        const selected = this.getSelectedVideos();
        downloadBtn.disabled = selected.length === 0;
        downloadBtn.textContent = `开始下载 (${selected.length})`;

        const selectAllBtn = document.getElementById('dy-user-select-all-btn');
        if (selectAllBtn) {
            const checkboxes = document.querySelectorAll('.dy-user-checkbox');
            if (checkboxes.length > 0 && selected.length === checkboxes.length) {
                selectAllBtn.textContent = '取消全选';
            } else {
                selectAllBtn.textContent = '全选';
            }
        }
    },

    async downloadSelected() {
        const selected = this.getSelectedVideos();
        if (selected.length === 0) return;

        const btn = document.getElementById('dy-user-batch-download-btn');
        let originalHTML = '';
        if (btn) {
            btn.disabled = true;
            originalHTML = btn.innerHTML;
            btn.textContent = '正在启动...';
        }

        try {
            const sourceName = this.user ? `${this.user.nickname}的${this.getTabLabel(this.currentTab)}` : '';
            const res = await fetch(API.url('/api/douyin/download-batch'), {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({ items: selected, source_name: sourceName })
            });
            const data = await res.json();
            if (data.error) throw new Error(data.error);

            Toast.show('批量下载已启动！', 'success');
            this.exitSelectMode();
            Router.navigate('dy_parse'); // 跳转到下载进度页面
        } catch (err) {
            Toast.show(err.message, 'error');
            if (btn) {
                btn.disabled = false;
                btn.innerHTML = originalHTML;
            }
        }
    },

    showLoading() {
        const loading = document.getElementById('dy-user-loading');
        const content = document.getElementById('dy-user-content');
        const selector = document.getElementById('dy-user-selector-section');
        if (loading) loading.style.display = 'block';
        if (content) content.style.display = 'none';
        if (selector) selector.style.display = 'none';
    },

    hideLoading() {
        const loading = document.getElementById('dy-user-loading');
        if (loading) loading.style.display = 'none';
    },

    showEmpty() {
        this.showFavoritesSelector();
    },

    showFavoritesSelector() {
        this.secUid = '';
        this.user = null;
        this.videos = [];
        const content = document.getElementById('dy-user-content');
        const loading = document.getElementById('dy-user-loading');
        const selector = document.getElementById('dy-user-selector-section');
        const input = document.getElementById('dy-user-quick-input');
        if (content) content.style.display = 'none';
        if (loading) loading.style.display = 'none';
        if (selector) selector.style.display = 'block';
        if (input) input.value = '';
        this.renderFavoriteAuthors();
    },

    backToFavorites() {
        if (window.location.hash !== '#dy_user') {
            window.location.hash = '#dy_user';
        }
        this.showFavoritesSelector();
    },

    async openByInput() {
        const input = document.getElementById('dy-user-quick-input');
        const btn = document.getElementById('dy-user-quick-open-btn');
        const raw = (input ? input.value : '').trim();
        if (!raw) {
            Toast.show('请先粘贴抖音博主主页链接、分享口令或 sec_uid', 'warning');
            return;
        }

        // 1. 直接输入了 sec_uid
        if (/^MS4wLjAB[A-Za-z0-9_\-]+$/.test(raw)) {
            this.selectAuthor(raw);
            return;
        }

        // 2. 链接中包含 /user/<sec_uid>
        const directMatch = raw.match(/\/user\/(MS4wLjAB[A-Za-z0-9_\-]+)/);
        if (directMatch && directMatch[1]) {
            this.selectAuthor(directMatch[1]);
            return;
        }

        // 3. 短链或分享口令 -> 调用后端 detect-url 解析出 sec_uid
        if (btn) {
            btn.disabled = true;
            btn.textContent = '解析中...';
        }
        try {
            const data = await API.post('/api/douyin/detect-url', { url: raw });
            const secUid = data.sec_uid || (data.type === 'user' ? data.id : '') || data.author_sec_uid || '';
            if (!secUid) {
                Toast.show('未能从该链接提取到作者主页 ID，请粘贴抖音用户主页链接', 'warning');
                return;
            }
            this.selectAuthor(secUid);
        } catch (err) {
            // API.post 已统一 Toast 提示错误
        } finally {
            if (btn) {
                btn.disabled = false;
                btn.textContent = '打开主页';
            }
        }
    },

    selectAuthor(secUid) {
        const targetHash = `#dy_user?sec_uid=${encodeURIComponent(secUid)}`;
        if (window.location.hash === targetHash) {
            this.loadUser(secUid);
        } else {
            window.location.hash = targetHash;
        }
    },

    formatNumber(num) {
        if (!num || isNaN(num)) return '0';
        num = Number(num);
        if (num >= 10000) {
            return (num / 10000).toFixed(1) + 'w';
        } else if (num >= 1000) {
            return (num / 1000).toFixed(1) + 'k';
        }
        return num.toString();
    },

    formatDuration(ms) {
        let seconds = Math.floor((ms || 0) / 1000);
        const hrs = Math.floor(seconds / 3600);
        seconds = seconds % 3600;
        const mins = Math.floor(seconds / 60);
        const secs = seconds % 60;

        if (hrs > 0) {
            return `${hrs}:${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`;
        }
        return `${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`;
    },

    // ── 评论下载 ──────────────────────────────────────────────
    async downloadComments(awemeId) {
        const videoObj = this.videos.find(v => v.aweme_id === awemeId);
        const title = videoObj ? (videoObj.desc || videoObj.item_title || `aweme_${awemeId}`) : `aweme_${awemeId}`;
        const sourceName = this.user ? `${this.user.nickname}的作品` : '';
        const nickname = this.user ? this.user.nickname : '';

        DyCommentDialog.open({
            title: title,
            onConfirm: async ({ max_comments, include_replies }) => {
                try {
                    Toast.show('正在抓取并导出评论...', 'info');
                    const res = await fetch(API.url('/api/douyin/comments/download'), {
                        method: 'POST',
                        headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({
                            aweme_id: awemeId,
                            title: title,
                            nickname: nickname,
                            source_name: sourceName,
                            max_comments: max_comments,
                            include_replies: include_replies
                        })
                    });
                    const data = await res.json();
                    if (data.error) throw new Error(data.error);
                    Toast.show(`成功抓取 ${data.count} 条评论并保存在作者目录下`, 'success');
                } catch (err) {
                    Toast.show(`导出评论失败: ${err.message}`, 'error');
                }
            }
        });
    },

    // ── 作者收藏管理 ──────────────────────────────────────────
    esc(str) {
        if (!str) return '';
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    },

    _readLocalFavorites() {
        try {
            const parsed = JSON.parse(localStorage.getItem('dy_favorite_authors') || '[]');
            return Array.isArray(parsed) ? parsed : [];
        } catch (e) {
            return [];
        }
    },

    _writeLocalFavorites(list) {
        try {
            localStorage.setItem('dy_favorite_authors', JSON.stringify(list || []));
        } catch (e) {}
    },

    async loadFavoriteAuthors(tryMigrateLocal = false) {
        try {
            const res = await API.douyin.authors.favorites();
            const dbEnabled = res && res.db_enabled !== false;
            let list = Array.isArray(res && res.authors) ? res.authors : [];

            if (dbEnabled && tryMigrateLocal && !this._favoritesSynced) {
                this._favoritesSynced = true;
                const localList = this._readLocalFavorites();
                if (localList.length > 0) {
                    const existingIds = new Set(list.map(a => a.sec_uid));
                    const missing = localList.filter(a => a && a.sec_uid && !existingIds.has(a.sec_uid));
                    if (missing.length > 0) {
                        const synced = await API.douyin.authors.syncFavorites(missing);
                        if (synced && Array.isArray(synced.authors)) {
                            list = synced.authors;
                        }
                    }
                }
            }

            if (dbEnabled) {
                this.favoriteAuthors = list;
                this._writeLocalFavorites(list);
                return this.favoriteAuthors;
            }
        } catch (err) {
            console.warn('从后端加载收藏作者失败，使用本地缓存:', err);
        }
        this.favoriteAuthors = this._readLocalFavorites();
        return this.favoriteAuthors;
    },

    getFavoriteAuthors() {
        if (Array.isArray(this.favoriteAuthors) && this.favoriteAuthors.length > 0) {
            return this.favoriteAuthors;
        }
        return this._readLocalFavorites();
    },

    isFavoriteAuthor(secUid) {
        if (!secUid) return false;
        const list = this.getFavoriteAuthors();
        return list.some(item => item.sec_uid === secUid);
    },

    async toggleFavoriteAuthor() {
        if (!this.user || !this.secUid) return;
        const list = this.getFavoriteAuthors().slice();
        const existingIdx = list.findIndex(item => item.sec_uid === this.secUid);
        let isFav = false;
        if (existingIdx >= 0) {
            list.splice(existingIdx, 1);
            isFav = false;
            try {
                await API.douyin.authors.removeFavorite(this.secUid);
            } catch (_) {}
            Toast.show('已取消收藏该作者', 'info');
        } else {
            const avatar = this.user.avatar_thumb?.url_list?.[0] || this.user.avatar_larger?.url_list?.[0] || '';
            const profile = {
                sec_uid: this.secUid,
                nickname: this.user.nickname || '未知作者',
                avatar: avatar,
                signature: this.user.signature || '',
                unique_id: this.user.unique_id || this.user.short_id || '',
                follower_count: this.user.follower_count || this.user.mplatform_followers_count || 0,
                following_count: this.user.following_count || 0,
                total_favorited: this.user.total_favorited || 0,
                aweme_count: this.user.aweme_count || 0,
                time: Date.now()
            };
            list.unshift(profile);
            isFav = true;
            try {
                await API.douyin.authors.addFavorite(this.secUid, profile);
            } catch (_) {}
            Toast.show('已收藏该作者，可在作者列表中快速访问', 'success');
        }
        this.favoriteAuthors = list;
        this._writeLocalFavorites(list);
        this.updateFavoriteAuthorButton();
        this.renderFavoriteAuthors();
        window.dispatchEvent(new CustomEvent('dy-fav-changed', { detail: { secUid: this.secUid, isFav } }));
    },

    renderFavoriteAuthors() {
        const grid = document.getElementById('dy-user-favorites-grid');
        const empty = document.getElementById('dy-user-favorites-empty');
        const countEl = document.getElementById('dy-user-fav-count');
        if (!grid || !empty) return;

        const list = this.getFavoriteAuthors();
        const validIds = new Set(list.map(a=>a.sec_uid));
        for (const id of this.selectedAuthors) if (!validIds.has(id)) this.selectedAuthors.delete(id);
        const toolbar = document.getElementById('dy-user-bulk-toolbar');
        if (toolbar) toolbar.style.display = list.length ? 'flex' : 'none';
        if (countEl) countEl.textContent = `已收藏 ${list.length} 位`;

        if (list.length === 0) {
            grid.style.display = 'none';
            empty.style.display = 'block';
            return;
        }

        empty.style.display = 'none';
        grid.style.display = 'grid';

        const defaultAvatar = "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='%23888'><path d='M12 12c2.21 0 4-1.79 4-4s-1.79-4-4-4-4 1.79-4 4 1.79 4 4 4zm0 2c-2.67 0-8 1.34-8 4v2h16v-2c0-2.66-5.33-4-8-4z'/></svg>";

        grid.innerHTML = list.map(author => {
            const avatar = author.avatar || defaultAvatar;
            const name = author.nickname || '未知创作者';
            const secUid = author.sec_uid || '';
            const uniqueId = author.unique_id || '';
            const escSecUid = this.esc(secUid);
            const escName = this.esc(name);
            const escAvatar = this.esc(avatar);
            const escUniqueId = this.esc(uniqueId);

            return `
                <div class="favorite-card card ${this.selectedAuthors.has(secUid) ? 'dyq-selected' : ''}" data-sec-uid="${escSecUid}"
                     style="display: flex; flex-wrap:wrap; gap: 10px; align-items: center; padding: 12px 14px; cursor: pointer; transition: transform 0.2s, border-color 0.2s, box-shadow 0.2s; border-radius: 10px; border: 1.5px solid var(--border-color); background: var(--bg-card); position: relative;"
                     onmouseenter="this.style.transform='translateY(-3px)'; this.style.borderColor='var(--primary)'; this.style.boxShadow='var(--shadow-md)';"
                     onmouseleave="this.style.transform=''; this.style.borderColor='var(--border-color)'; this.style.boxShadow='';"
                     onclick="DyUserPage.selectAuthor(this.dataset.secUid)">
                    <input type="checkbox" class="dyq-author-check" data-sec-uid="${escSecUid}" aria-label="选择 ${escName}" ${this.selectedAuthors.has(secUid)?'checked':''} onclick="event.stopPropagation()" onchange="DyUserPage.toggleAuthorSelection(this.dataset.secUid,this.checked)">
                    <img src="${escAvatar}" alt="${escName}" 
                         style="width: 44px; height: 44px; border-radius: 50%; object-fit: cover; border: 1.5px solid rgba(0,0,0,0.08); background: var(--bg-secondary); flex-shrink: 0;" 
                         onerror="this.src='${defaultAvatar}'">
                    <div style="flex: 1; min-width: 0; overflow: hidden;">
                        <h4 style="margin: 0; font-size: 0.96rem; font-weight: 600; color: var(--text-primary); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; line-height: 1.3;" title="${escName}">${escName}</h4>
                        <p style="margin: 4px 0 0 0; font-family: monospace; font-size: 0.75rem; color: var(--text-muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis;" title="${escUniqueId}">${escUniqueId ? 'ID: ' + escUniqueId : '点击进入主页'}</p>
                    </div>
                    <button data-sec-uid="${escSecUid}" onclick="event.stopPropagation(); DyUserPage.removeFavoriteAuthor(this.dataset.secUid)"
                            title="取消收藏"
                            style="border-radius: 6px; border: 1px solid var(--border-color); background: transparent; color: var(--text-muted); font-size: 0.75rem; cursor: pointer; flex-shrink: 0; transition: all 0.2s; padding: 2px 8px;"
                            onmouseenter="this.style.background='rgba(239, 68, 68, 0.12)'; this.style.color='#ef4444'; this.style.borderColor='rgba(239, 68, 68, 0.3)';"
                            onmouseleave="this.style.background='transparent'; this.style.color='var(--text-muted)'; this.style.borderColor='var(--border-color)';">移除</button>
                    <div class="dyq-author-actions" style="width:100%;justify-content:flex-end"><button class="btn btn-secondary btn-sm" data-sec-uid="${escSecUid}" onclick="event.stopPropagation(); DyUserPage.downloadAuthor(this.dataset.secUid)">下载主页</button></div>
                </div>
            `;
        }).join('');
        this.updateAuthorSelection();
    },

    updateAuthorSelection() {
        const count = this.selectedAuthors.size;
        const label = document.getElementById('dy-author-selection-count');
        const all = document.getElementById('dy-author-select-all');
        const button = document.getElementById('dy-author-bulk-download');
        if(label)label.textContent = count ? `已选 ${count} 位博主` : '选择博主';
        if(all){const total=this.getFavoriteAuthors().length;all.checked=!!total&&count===total;all.indeterminate=count>0&&count<total;}
        if(button){button.textContent=count?`批量下载（${count}）`:'批量下载';button.disabled=!count;}
    },

    toggleAuthorSelection(secUid, selected) {
        selected ? this.selectedAuthors.add(secUid) : this.selectedAuthors.delete(secUid);
        document.querySelectorAll('#dy-user-favorites-grid .favorite-card').forEach(card=>card.classList.toggle('dyq-selected',this.selectedAuthors.has(card.dataset.secUid)));
        this.updateAuthorSelection();
    },

    selectAllAuthors(selected) {
        this.selectedAuthors = new Set(selected ? this.getFavoriteAuthors().map(a=>a.sec_uid) : []);
        this.renderFavoriteAuthors();
    },

    downloadSelectedAuthors() {
        DyQueueUI.open(this.getFavoriteAuthors().filter(a=>this.selectedAuthors.has(a.sec_uid)));
    },

    downloadAuthor(secUid) {
        const author = this.getFavoriteAuthors().find(a=>a.sec_uid===secUid);
        if(author)DyQueueUI.open([author],{single:true});
    },

    async removeFavoriteAuthor(secUid) {
        const list = this.getFavoriteAuthors().filter(item => item.sec_uid !== secUid);
        this.favoriteAuthors = list;
        this._writeLocalFavorites(list);
        try {
            await API.douyin.authors.removeFavorite(secUid);
        } catch (_) {}
        this.renderFavoriteAuthors();
        if (this.secUid === secUid) {
            this.updateFavoriteAuthorButton();
        }
        window.dispatchEvent(new CustomEvent('dy-fav-changed', { detail: { secUid, isFav: false } }));
        Toast.show('已移除该收藏作者', 'info');
    },

    updateFavoriteAuthorButton() {
        const textEl = document.getElementById('dy-user-fav-text');
        const btn = document.getElementById('dy-user-fav-btn');
        if (!btn || !textEl) return;

        const isFav = this.isFavoriteAuthor(this.secUid);
        if (isFav) {
            textEl.textContent = '已收藏';
            btn.style.color = '#f59e0b';
            btn.style.borderColor = 'rgba(245, 158, 11, 0.4)';
            btn.style.background = 'rgba(245, 158, 11, 0.08)';
        } else {
            textEl.textContent = '收藏作者';
            btn.style.color = '';
            btn.style.borderColor = '';
            btn.style.background = '';
        }
    },

    destroy() {
        this.user = null;
        this.videos = [];
        this.cursor = 0;
        this.hasMore = false;
        this.secUid = '';
        this.loadingMore = false;
    }
};
