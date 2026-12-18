const DyDownloadsPage = {
    history: [],
    loading: false,
    expandedSource: null,  // 当前展开的来源
    filterStatus: 'all',   // 筛选状态
    searchKeyword: '',     // 搜索关键词

    render() {
        return `
            <div class="page-header">
                <div style="display: flex; justify-content: space-between; align-items: center;">
                    <div>
                        <h2 class="page-title">下载历史</h2>
                        <p class="page-description">按作者分组查看、播放与打包下载</p>
                    </div>
                    <div class="btn-group" style="display: flex; gap: 8px;">
                        <button class="btn btn-secondary" onclick="DyDownloadsPage.openFolder()">
                            文件管理
                        </button>
                        <button class="btn btn-secondary" onclick="DyDownloadsPage.refresh()">
                            刷新
                        </button>
                        <button class="btn btn-error" onclick="DyDownloadsPage.clearHistory()">
                            清空
                        </button>
                    </div>
                </div>
            </div>

            <div id="dy-downloads-container">
                <!-- 统计栏 -->
                <div class="card" style="margin-bottom: var(--spacing-lg);">
                    <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: var(--spacing-md);">
                        <div style="display: flex; gap: var(--spacing-2xl);">
                            <div>
                                <span style="color: var(--text-muted); font-size: 0.85rem; display: block; margin-bottom: 4px;">已下载项目</span>
                                <strong style="font-size: 1.8rem; color: var(--primary);" id="dy-dl-stat-count">0 个</strong>
                            </div>
                            <div style="border-left: 1px solid var(--border-color); padding-left: var(--spacing-2xl);">
                                <span style="color: var(--text-muted); font-size: 0.85rem; display: block; margin-bottom: 4px;">来源作者</span>
                                <strong style="font-size: 1.8rem; color: var(--text-primary);" id="dy-dl-stat-sources">0 个</strong>
                            </div>
                            <div style="border-left: 1px solid var(--border-color); padding-left: var(--spacing-2xl);">
                                <span style="color: var(--text-muted); font-size: 0.85rem; display: block; margin-bottom: 4px;">视频文件</span>
                                <strong style="font-size: 1.8rem; color: var(--text-primary);" id="dy-dl-stat-videos">0 个</strong>
                            </div>
                            <div style="border-left: 1px solid var(--border-color); padding-left: var(--spacing-2xl);">
                                <span style="color: var(--text-muted); font-size: 0.85rem; display: block; margin-bottom: 4px;">图集文件夹</span>
                                <strong style="font-size: 1.8rem; color: var(--text-primary);" id="dy-dl-stat-images">0 个</strong>
                            </div>
                            <div style="border-left: 1px solid var(--border-color); padding-left: var(--spacing-2xl);">
                                <span style="color: var(--text-muted); font-size: 0.85rem; display: block; margin-bottom: 4px;">磁盘占用</span>
                                <strong style="font-size: 1.8rem; color: var(--text-primary);" id="dy-dl-stat-storage">-</strong>
                            </div>
                        </div>
                        <div style="display: flex; gap: 8px; align-items: center;">
                            <input type="text" id="dy-dl-search" class="form-input" placeholder="搜索作者" oninput="DyDownloadsPage.onSearch(this.value)" style="padding-left: 12px; width: 180px; height: 36px; font-size: 0.85rem;">
                        </div>
                    </div>
                </div>

                <!-- 加载状态 -->
                <div id="dy-downloads-loading" style="text-align: center; padding: var(--spacing-2xl);">
                    <div class="spinner"></div>
                    <p style="margin-top: var(--spacing-md); color: var(--text-muted);">加载中...</p>
                </div>

                <!-- 空状态 -->
                <div id="dy-downloads-empty" style="display: none; text-align: center; padding: var(--spacing-2xl);">
                    <p style="font-size: 1.05rem; font-weight: 600; margin-bottom: 8px;">暂无下载历史记录</p>
                    <p style="color: var(--text-muted);">在「解析下载」或「作者主页」下载内容后会显示在这里</p>
                </div>

                <!-- 来源分组列表 -->
                <div id="dy-downloads-groups" style="display: none; flex-direction: column; gap: var(--spacing-md);"></div>
            </div>
        `;
    },

    async init() {
        if (!this._favListenerAdded) {
            this._favListenerAdded = true;
            window.addEventListener('dy-fav-changed', (e) => {
                const detail = e.detail || {};
                if (detail.secUid) {
                    this.history.forEach(item => {
                        if (item.sec_uid === detail.secUid) {
                            item.is_favorite = !!detail.isFav;
                        }
                    });
                    if (Router.currentKey === 'dy_downloads') {
                        this.renderHistory();
                    }
                }
            });
        }
        await this.loadHistory();
    },

    onShow() {
        this.loadHistory();
    },

    async loadHistory() {
        this.loading = true;
        this.showLoading();

        try {
            const data = await API.douyin.getHistory();
            this.history = data || [];
            this.renderHistory();
            this.loadStorageStats();
        } catch (err) {
            Toast.show('加载历史记录失败: ' + err.message, 'error');
            this.showEmpty();
        } finally {
            this.loading = false;
            this.hideLoading();
        }
    },

    /**
     * 从 path 中提取来源（兼容旧数据无 source 字段）
     */
    extractSource(item) {
        const flatRe = /^(.+?)_\d{14}(?:_|$)/;
        const extRe = /\.(?:mp4|mov|webm|mkv|flv|mp3|m4a|wav|jpg|jpeg|png|webp|txt|json)$/i;
        const rawSource = (item.source || '').trim();
        if (rawSource) {
            const m = rawSource.match(flatRe);
            if (m && m[1].trim()) return m[1].trim();
            if (!extRe.test(rawSource)) return rawSource;
        }
        const path = (item.path || '').replace(/\\/g, '/');
        const marker = 'douyin_downloads/';
        const idx = path.indexOf(marker);
        if (idx >= 0) {
            const rest = path.substring(idx + marker.length).replace(/^\/+|\/+$/g, '');
            const parts = rest.split('/').filter(Boolean);
            if (parts.length > 1) {
                const m = parts[0].match(flatRe);
                return (m && m[1].trim()) ? m[1].trim() : parts[0];
            }
            if (parts.length === 1) {
                const m = parts[0].match(flatRe);
                if (m && m[1].trim()) return m[1].trim();
            }
        }
        return '单条解析';
    },

    /**
     * 按来源分组数据
     */
    groupBySource() {
        const groups = {};
        this.history.forEach(item => {
            const source = this.extractSource(item);
            if (!groups[source]) {
                groups[source] = {
                    name: source,
                    items: [],
                    lastTime: '',
                    types: new Set(),
                    secUid: '',
                    avatar: '',
                    uniqueId: '',
                    isFavorite: false,
                    sampleAwemeId: '',
                    samplePath: '',
                };
            }
            const g = groups[source];
            g.items.push(item);
            g.types.add(item.type);
            if (!g.lastTime) g.lastTime = item.time;
            if (!g.secUid && item.sec_uid) g.secUid = item.sec_uid;
            if (!g.avatar && item.avatar) g.avatar = item.avatar;
            if (!g.uniqueId && item.unique_id) g.uniqueId = item.unique_id;
            if (item.is_favorite) g.isFavorite = true;
            if (!g.sampleAwemeId && item.aweme_id && /^\d+$/.test(String(item.aweme_id))) {
                g.sampleAwemeId = String(item.aweme_id);
            }
            if (!g.samplePath && item.path) g.samplePath = item.path;
        });
        return groups;
    },

    /**
     * 获取类型的显示标签
     */
    getTypeLabel(types) {
        const typeSet = types instanceof Set ? types : new Set(types);
        const labels = [];
        if (typeSet.has('视频')) labels.push('视频');
        if (typeSet.has('直播回放')) labels.push('直播回放');
        if (typeSet.has('直播')) labels.push('直播');
        if (typeSet.has('图文')) labels.push('图文');
        if (typeSet.has('音乐')) labels.push('音乐');
        if (typeSet.has('评论')) labels.push('评论');
        if (typeSet.has('批量')) labels.push('批量');
        if (typeSet.has('合集')) labels.push('合集');
        return labels.length > 0 ? labels.join(' · ') : '未知';
    },

    /**
     * 获取相对时间显示
     */
    getRelativeTime(timeStr) {
        if (!timeStr) return '';
        try {
            const date = new Date(timeStr.replace(/-/g, '/'));
            const now = new Date();
            const diff = now - date;
            const minutes = Math.floor(diff / 60000);
            const hours = Math.floor(diff / 3600000);
            const days = Math.floor(diff / 86400000);

            if (minutes < 1) return '刚刚';
            if (minutes < 60) return `${minutes} 分钟前`;
            if (hours < 24) return `${hours} 小时前`;
            if (days < 7) return `${days} 天前`;
            return timeStr.split(' ')[0]; // 返回日期部分
        } catch (e) {
            return timeStr;
        }
    },

    renderHistory() {
        const empty = document.getElementById('dy-downloads-empty');
        const groupsContainer = document.getElementById('dy-downloads-groups');

        // 更新统计
        const total = this.history.length;
        const videos = this.history.filter(item => item.type === '视频').length;
        const images = this.history.filter(item => item.type === '图文').length;
        const groups = this.groupBySource();
        const sourceCount = Object.keys(groups).length;

        document.getElementById('dy-dl-stat-count').textContent = total + ' 个';
        document.getElementById('dy-dl-stat-sources').textContent = sourceCount + ' 个';
        document.getElementById('dy-dl-stat-videos').textContent = videos + ' 个';
        document.getElementById('dy-dl-stat-images').textContent = images + ' 个';

        if (total === 0) {
            empty.style.display = 'block';
            groupsContainer.style.display = 'none';
            return;
        }

        empty.style.display = 'none';
        groupsContainer.style.display = 'flex';

        // 按搜索关键词过滤
        const keyword = this.searchKeyword.toLowerCase().trim();
        const filteredGroups = {};
        Object.keys(groups).forEach(key => {
            if (!keyword || key.toLowerCase().includes(keyword)) {
                filteredGroups[key] = groups[key];
            }
        });

        // 按最后下载时间排序
        const sortedKeys = Object.keys(filteredGroups).sort((a, b) => {
            const timeA = filteredGroups[a].lastTime || '';
            const timeB = filteredGroups[b].lastTime || '';
            return timeB.localeCompare(timeA);
        });

        if (sortedKeys.length === 0) {
            groupsContainer.innerHTML = `
                <div class="card" style="text-align: center; padding: var(--spacing-2xl); color: var(--text-muted);">
                    未找到匹配「${this.escapeHtml(keyword)}」的来源作者
                </div>
            `;
            return;
        }

        groupsContainer.innerHTML = sortedKeys.map(key => {
            const group = filteredGroups[key];
            const isExpanded = this.expandedSource === key;
            const itemCount = group.items.length;
            const relTime = this.getRelativeTime(group.lastTime);
            const typesLabel = this.getTypeLabel(group.types);

            // 获取成功下载的数量
            const successCount = itemCount;

            const avatarHtml = group.avatar
                ? `<img src="${this.escapeHtml(group.avatar)}" alt="${this.escapeHtml(group.name)}" style="width: 40px; height: 40px; border-radius: 50%; object-fit: cover; border: 1px solid var(--border-color); flex-shrink: 0; background: var(--bg-secondary);" onerror="this.style.display='none'">`
                : '';

            let authorActionsHtml = '';
            if (group.secUid) {
                const favBtnStyle = group.isFavorite
                    ? 'padding: 5px 12px; font-size: 0.82rem; white-space: nowrap; color: #f59e0b; border-color: rgba(245, 158, 11, 0.45); background: rgba(245, 158, 11, 0.08);'
                    : 'padding: 5px 12px; font-size: 0.82rem; white-space: nowrap;';
                authorActionsHtml = `
                    <button class="btn btn-secondary btn-sm" onclick="DyDownloadsPage.openAuthorPage(${this.jsArg(group.secUid)})" style="padding: 5px 12px; font-size: 0.82rem; white-space: nowrap;">
                        打开主页
                    </button>
                    <button class="btn btn-secondary btn-sm" onclick="DyDownloadsPage.toggleGroupFavorite(${this.jsArg(key)})" style="${favBtnStyle}">
                        ${group.isFavorite ? '已收藏' : '加入作者主页'}
                    </button>
                `;
            } else if (group.sampleAwemeId || group.samplePath) {
                authorActionsHtml = `
                    <button class="btn btn-secondary btn-sm" onclick="DyDownloadsPage.resolveAndFavoriteGroup(${this.jsArg(key)}, this)" style="padding: 5px 12px; font-size: 0.82rem; white-space: nowrap;" title="反查作者主页 ID 与头像并加入作者主页">
                        反查并加入主页
                    </button>
                `;
            }

            return `
                <div class="card dy-dl-source-card" style="overflow: hidden; transition: box-shadow 0.2s ease;" 
                     onmouseenter="this.style.boxShadow='0 4px 20px rgba(0,0,0,0.08)'" 
                     onmouseleave="this.style.boxShadow=''">
                    <div style="display: flex; align-items: center; gap: var(--spacing-md); padding: 0; flex-wrap: wrap;">
                        ${avatarHtml}
                        <!-- 来源信息 -->
                        <div style="flex: 1; min-width: 160px;">
                            <div style="display: flex; align-items: center; gap: 8px; margin-bottom: 4px; flex-wrap: wrap;">
                                <span style="font-weight: 600; font-size: 1rem; color: var(--text-primary); overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">${this.escapeHtml(group.name)}</span>
                                ${group.uniqueId ? `<span style="font-size: 0.75rem; color: var(--text-muted); font-family: monospace;">ID: ${this.escapeHtml(group.uniqueId)}</span>` : ''}
                                <span style="font-size: 0.78rem; color: var(--text-muted);">共 ${itemCount} 项</span>
                            </div>
                            <div style="display: flex; align-items: center; gap: 8px;">
                                <span style="cursor: pointer; color: var(--primary); font-size: 0.82rem; font-weight: 500;" onclick="DyDownloadsPage.toggleExpand(${this.jsArg(key)})">
                                    查看该来源下载的 ${itemCount} 件作品
                                </span>
                            </div>
                        </div>

                        <!-- 状态信息 -->
                        <div style="display: flex; align-items: center; gap: 8px; flex-shrink: 0;">
                            <span style="font-size: 0.78rem; color: var(--text-muted);">${relTime}</span>
                        </div>

                        <!-- 操作按钮 -->
                        <div style="display: flex; align-items: center; gap: 6px; flex-shrink: 0; flex-wrap: wrap;">
                            ${authorActionsHtml}
                            <button class="btn btn-primary btn-sm" onclick="DyDownloadsPage.downloadSourceZip(${this.jsArg(key)})" style="padding: 5px 12px; font-size: 0.82rem; white-space: nowrap;" title="打包下载该作者全部作品">
                                打包
                            </button>
                            <button class="btn btn-secondary btn-sm" onclick="DyDownloadsPage.openSourceFolder(${this.jsArg(key)})" style="padding: 5px 12px; font-size: 0.82rem; white-space: nowrap;">
                                目录
                            </button>
                            <button class="btn btn-secondary btn-sm" onclick="DyDownloadsPage.toggleExpand(${this.jsArg(key)})" style="padding: 5px 12px; font-size: 0.82rem; white-space: nowrap;">
                                ${isExpanded ? '收起' : '展开'}
                            </button>
                        </div>
                    </div>

                    <!-- 展开的详情列表 -->
                    ${isExpanded ? this.renderExpandedItems(group) : ''}
                </div>
            `;
        }).join('');
    },

    /**
     * 渲染展开的来源详情列表
     */
    renderExpandedItems(group) {
        return `
            <div style="margin-top: var(--spacing-md); border-top: 1px solid var(--border-color); padding-top: var(--spacing-md);">
                <div style="overflow-x: auto;">
                    <table style="width: 100%; border-collapse: collapse; text-align: left;">
                        <thead>
                            <tr style="border-bottom: 1px solid var(--border-color);">
                                <th style="padding: 10px var(--spacing-md); color: var(--text-muted); font-weight: 600; font-size: 0.82rem;">标题</th>
                                <th style="padding: 10px var(--spacing-md); color: var(--text-muted); font-weight: 600; font-size: 0.82rem; width: 70px;">类型</th>
                                <th style="padding: 10px var(--spacing-md); color: var(--text-muted); font-weight: 600; font-size: 0.82rem; width: 90px;">大小</th>
                                <th style="padding: 10px var(--spacing-md); color: var(--text-muted); font-weight: 600; font-size: 0.82rem; width: 160px;">下载时间</th>
                                <th style="padding: 10px var(--spacing-md); color: var(--text-muted); font-weight: 600; font-size: 0.82rem; width: 180px; text-align: right;">操作</th>
                            </tr>
                        </thead>
                        <tbody>
                            ${group.items.map((item, idx) => {
                                const itemIndex = this.history.indexOf(item);
                                const isComment = item.type === '评论';
                                const typeStyle = item.type === '视频' 
                                    ? 'background: rgba(254, 44, 85, 0.1); color: var(--primary); padding: 3px 7px; border-radius: 4px; font-size: 0.75rem; font-weight: 500;'
                                    : item.type === '图文'
                                    ? 'background: rgba(76, 175, 80, 0.1); color: #4caf50; padding: 3px 7px; border-radius: 4px; font-size: 0.75rem; font-weight: 500;'
                                    : item.type === '音乐'
                                    ? 'background: rgba(33, 150, 243, 0.1); color: #2196f3; padding: 3px 7px; border-radius: 4px; font-size: 0.75rem; font-weight: 500;'
                                    : isComment
                                    ? 'background: rgba(102, 126, 234, 0.15); color: #8ea5ff; padding: 3px 7px; border-radius: 4px; font-size: 0.75rem; font-weight: 500;'
                                    : 'background: rgba(255, 152, 0, 0.1); color: #ff9800; padding: 3px 7px; border-radius: 4px; font-size: 0.75rem; font-weight: 500;';

                                const isVideo = item.type !== '图文' && item.type !== '评论' && (item.type === '视频' || item.type === '短视频' || item.type === '直播' || item.type === '直播回放' || item.type === '合集' || (item.path && /\.(mp4|mov|flv|mkv|avi|webm|ts)$/i.test(item.path)));

                                return `
                                    <tr style="border-bottom: 1px solid var(--border-color); vertical-align: middle; transition: background 0.2s;" onmouseenter="this.style.background='var(--bg-glass-hover)'" onmouseleave="this.style.background='transparent'">
                                        <td style="padding: 10px var(--spacing-md); max-width: 300px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">
                                            <span style="font-weight: 500; color: var(--text-primary); font-size: 0.88rem;" title="${this.escapeHtml(item.title)}">${this.escapeHtml(item.title)}</span>
                                            ${item.mix_name ? `<span style="margin-left: 6px; font-size: 0.72rem; padding: 1px 6px; border-radius: 4px; background: rgba(16, 185, 129, 0.12); color: #10b981;">合集: ${this.escapeHtml(item.mix_name)}</span>` : ''}
                                        </td>
                                        <td style="padding: 10px var(--spacing-md);">
                                            <span style="${typeStyle}">${item.type}</span>
                                        </td>
                                        <td style="padding: 10px var(--spacing-md); color: var(--text-muted); font-size: 0.85rem;">
                                            ${item.size || '未知'}
                                        </td>
                                        <td style="padding: 10px var(--spacing-md); color: var(--text-muted); font-size: 0.85rem;">
                                            ${item.time}
                                        </td>
                                        <td style="padding: 10px var(--spacing-md); text-align: right; white-space: nowrap;">
                                            <button class="btn btn-primary btn-sm" onclick="DyDownloadsPage.previewItem('${itemIndex}')" style="padding: 3px 10px; font-size: 0.8rem; margin-right: 4px;">
                                                ${isComment ? '查看' : (isVideo ? '播放' : '预览')}
                                            </button>
                                            <button class="btn btn-secondary btn-sm" onclick="DyDownloadsPage.downloadItem('${itemIndex}')" style="padding: 3px 10px; font-size: 0.8rem; margin-right: 4px;" title="通过浏览器下载到当前电脑">
                                                下载
                                            </button>
                                            <button class="btn btn-secondary btn-sm" onclick="DyDownloadsPage.openParent('${itemIndex}')" style="padding: 3px 8px; font-size: 0.8rem; margin-right: 4px;" title="查看/打开文件所在目录">
                                                目录
                                            </button>
                                            <button class="btn btn-secondary btn-sm" onclick="DyDownloadsPage.deleteItem('${itemIndex}')" title="删除此记录" style="padding: 3px 8px; font-size: 0.8rem; color: var(--text-muted);" onmouseenter="this.style.color='#f5576c'" onmouseleave="this.style.color='var(--text-muted)'">
                                                删除
                                            </button>
                                        </td>
                                    </tr>
                                `;
                            }).join('')}
                        </tbody>
                    </table>
                </div>
            </div>
        `;
    },

    /**
     * 切换展开/折叠来源详情
     */
    toggleExpand(sourceKey) {
        if (this.expandedSource === sourceKey) {
            this.expandedSource = null;
        } else {
            this.expandedSource = sourceKey;
        }
        this.renderHistory();
    },

    /**
     * 搜索筛选
     */
    onSearch(value) {
        this.searchKeyword = value;
        this.renderHistory();
    },

    openAuthorPage(secUid) {
        if (!secUid) return;
        Router.navigate('dy_user', { sec_uid: secUid });
    },

    async toggleGroupFavorite(sourceKey) {
        const groups = this.groupBySource();
        const group = groups[sourceKey];
        if (!group || !group.secUid) return;

        try {
            const nextFav = !group.isFavorite;
            if (nextFav) {
                await API.douyin.authors.addFavorite(group.secUid, {
                    nickname: group.name,
                    avatar: group.avatar || '',
                    unique_id: group.uniqueId || '',
                });
                Toast.success(`已将「${group.name}」加入作者主页`);
            } else {
                await API.douyin.authors.removeFavorite(group.secUid);
                Toast.info(`已取消收藏「${group.name}」`);
            }
            this.history.forEach(item => {
                if (item.sec_uid === group.secUid) {
                    item.is_favorite = nextFav;
                }
            });
            this.renderHistory();
            window.dispatchEvent(new CustomEvent('dy-fav-changed', { detail: { secUid: group.secUid, isFav: nextFav } }));
        } catch (_) {}
    },

    async resolveAndFavoriteGroup(sourceKey, btn) {
        const groups = this.groupBySource();
        const group = groups[sourceKey];
        if (!group) return;

        const origText = btn ? btn.textContent : '';
        if (btn) {
            btn.disabled = true;
            btn.textContent = '反查中...';
        }
        try {
            const res = await API.douyin.authors.resolve({
                aweme_id: group.sampleAwemeId || '',
                author_name: group.name,
                path: group.samplePath || '',
                favorite: true,
            });
            const author = res.author || {};
            Toast.success(res.message || `已反查并加入「${author.nickname || group.name}」`);
            await this.loadHistory();
            if (author.sec_uid) {
                window.dispatchEvent(new CustomEvent('dy-fav-changed', { detail: { secUid: author.sec_uid, isFav: true } }));
            }
        } catch (_) {
            if (btn) {
                btn.disabled = false;
                btn.textContent = origText || '反查并加入主页';
            }
        }
    },

    /**
     * 打开来源作者的目录
     */
    async openSourceFolder(sourceName) {
        // 从该来源的第一个 item 中提取路径
        const groups = this.groupBySource();
        const group = groups[sourceName];
        if (!group || !group.items.length) {
            Toast.show('未找到该来源的下载记录', 'error');
            return;
        }

        const firstItem = group.items[0];
        const path = firstItem.path || '';
        // 提取到来源目录
        const marker = 'douyin_downloads/';
        const idx = path.indexOf(marker);
        if (idx >= 0) {
            const rest = path.substring(idx + marker.length);
            const parts = rest.split('/');
            if (parts.length > 0) {
                const sourceDir = path.substring(0, idx + marker.length + parts[0].length);
                try {
                    const res = await API.douyin.openParent(sourceDir);
                    if (!App.openWebFileManager(res)) Toast.show(res.message || '正在打开目录...', 'info');
                } catch (err) {
                    Toast.show(err.message, 'error');
                }
                return;
            }
        }

        // 回退方案：打开第一个文件的父目录
        try {
            const res = await API.douyin.openParent(path);
            if (!App.openWebFileManager(res)) Toast.show(res.message || '正在打开目录...', 'info');
        } catch (err) {
            Toast.show(err.message, 'error');
        }
    },

    async openFolder() {
        try {
            const res = await API.douyin.openFolder();
            if (!App.openWebFileManager(res)) Toast.show(res.message || '已打开下载文件夹', 'success');
        } catch (err) {
            Toast.show('打开失败: ' + err.message, 'error');
        }
    },

    previewItem(index) {
        const item = this.history[index];
        if (!item || !item.path) {
            Toast.show('无效的下载记录', 'error');
            return;
        }
        App.previewMedia(item.path, item.title || '作品预览');
    },

    downloadItem(index) {
        const item = this.history[index];
        if (!item || !item.path) {
            Toast.show('无效的下载记录', 'error');
            return;
        }
        App.triggerFileDownload(item.path);
    },

    async openFile(index) {
        this.previewItem(index);
    },

    async openParent(index) {
        const item = this.history[index];
        if (!item || !item.path) {
            Toast.show('无效的下载记录', 'error');
            return;
        }

        try {
            const res = await API.douyin.openParent(item.path);
            if (!App.openWebFileManager(res)) Toast.show(res.message || '正在打开目录...', 'info');
        } catch (err) {
            Toast.show(err.message, 'error');
        }
    },

    async loadStorageStats() {
        try {
            const stats = await API.douyin.storageStats();
            const el = document.getElementById('dy-dl-stat-storage');
            if (el && stats && stats.formatted_size) {
                el.textContent = stats.formatted_size;
                el.title = `共 ${stats.file_count || 0} 个文件 · 目录: ${stats.download_dir || ''}`;
            }
        } catch (_) {}
    },

    downloadSourceZip(sourceName) {
        if (!sourceName) return;
        Toast.show(`正在打包「${sourceName}」的文件，即将开始下载...`, 'info');
        const a = document.createElement('a');
        a.href = API.douyin.sourceZipUrl(sourceName);
        a.download = '';
        document.body.appendChild(a);
        a.click();
        a.remove();
    },

    async deleteItem(index) {
        const item = this.history[index];
        if (!item) return;
        Modal.open({
            title: '删除下载记录',
            content: `
                <div style="font-size: 0.92rem; line-height: 1.6; color: var(--text-secondary);">
                    <p style="margin-bottom: 14px;">确定要删除「<strong style="color: var(--text-primary);">${this.escapeHtml(item.title)}</strong>」吗？</p>
                    <label style="display: flex; align-items: center; gap: 8px; cursor: pointer; color: var(--text-primary); padding: 10px 12px; background: var(--bg-secondary); border-radius: 8px; border: 1px solid var(--border-color);">
                        <input type="checkbox" id="dy-del-disk-file" checked />
                        <span>同时删除服务器磁盘上的对应文件（释放硬盘空间）</span>
                    </label>
                </div>
            `,
            footer: `
                <button class="btn btn-secondary" onclick="Modal.close()">取消</button>
                <button class="btn btn-error" id="btn-confirm-del-item">确认删除</button>
            `,
            onOpen: () => {
                const btn = document.getElementById('btn-confirm-del-item');
                if (btn) {
                    btn.onclick = async () => {
                        const deleteFile = !!document.getElementById('dy-del-disk-file')?.checked;
                        btn.disabled = true;
                        try {
                            const resp = await fetch(API.url('/api/douyin/history/delete-item'), {
                                method: 'POST',
                                headers: {'Content-Type': 'application/json'},
                                body: JSON.stringify({ id: item.id || '', index: Number(index), path: item.path || '', delete_file: deleteFile })
                            });
                            const res = await resp.json();
                            if (!resp.ok || res.error) throw new Error(res.error || '删除失败');
                            Modal.close();
                            this.history.splice(index, 1);
                            this.renderHistory();
                            this.loadStorageStats();
                            Toast.show(res.message || '已删除', 'success');
                        } catch (err) {
                            btn.disabled = false;
                            Toast.show('删除失败: ' + err.message, 'error');
                        }
                    };
                }
            }
        });
    },

    async clearHistory() {
        Modal.confirm(
            '清空下载历史', 
            '确定要清空抖音下载历史记录，并删除本地所有已下载的视频和图集文件吗？此操作不可恢复！', 
            async () => {
                try {
                    await API.douyin.clearHistory();
                    Toast.show('下载历史和已下载文件已清空', 'success');
                    await DyDownloadsPage.refresh();
                } catch (err) {
                    Toast.show('清空失败: ' + err.message, 'error');
                }
            }
        );
    },

    async refresh() {
        this.expandedSource = null;
        this.searchKeyword = '';
        const searchInput = document.getElementById('dy-dl-search');
        if (searchInput) searchInput.value = '';
        await this.loadHistory();
    },

    showLoading() {
        const loading = document.getElementById('dy-downloads-loading');
        if (loading) loading.style.display = 'block';
        const groups = document.getElementById('dy-downloads-groups');
        if (groups) groups.style.display = 'none';
        const empty = document.getElementById('dy-downloads-empty');
        if (empty) empty.style.display = 'none';
    },

    hideLoading() {
        const loading = document.getElementById('dy-downloads-loading');
        if (loading) loading.style.display = 'none';
    },

    showEmpty() {
        const empty = document.getElementById('dy-downloads-empty');
        if (empty) empty.style.display = 'block';
        const groups = document.getElementById('dy-downloads-groups');
        if (groups) groups.style.display = 'none';
    },

    escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text || '';
        return div.innerHTML;
    },

    jsArg(value) {
        return JSON.stringify(String(value ?? '')).replace(/"/g, '&quot;');
    },

    destroy() {
        this.history = [];
        this.expandedSource = null;
        this.searchKeyword = '';
    }
};