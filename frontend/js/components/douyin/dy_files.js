/**
 * 抖音下载目录 Web 文件管理页面（适配 Docker / 远程服务器无桌面环境）
 */
const DyFilesPage = {
    currentDir: '',
    parentDir: null,
    highlightName: '',
    items: [],
    breadcrumbs: [],
    hostPath: '',
    filterKind: 'all',
    searchKeyword: '',
    viewMode: 'grid', // 'grid' | 'list'

    render() {
        return `
            <div class="page-header">
                <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px;">
                    <div>
                        <h2 class="page-title">📁 文件管理</h2>
                        <p class="page-description" id="dy-files-host-path">浏览、在线播放、下载或清理已保存的全部抖音视频与图集文件</p>
                    </div>
                    <div style="display: flex; gap: 8px; flex-wrap: wrap;">
                        <button class="btn btn-secondary" id="dy-files-up-btn" onclick="DyFilesPage.goParent()" style="display: none;">
                            ⬆️ 返回上级
                        </button>
                        <button class="btn btn-secondary" id="dy-files-view-btn" onclick="DyFilesPage.toggleViewMode()">
                            ☰ 列表视图
                        </button>
                        <button class="btn btn-secondary" onclick="DyFilesPage.loadDir(DyFilesPage.currentDir)">
                            🔄 刷新
                        </button>
                    </div>
                </div>
            </div>

            <!-- 面包屑 + 筛选工具栏 -->
            <div class="card" style="margin-bottom: var(--spacing-lg);">
                <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; margin-bottom: 14px;">
                    <div id="dy-files-breadcrumbs" style="display: flex; align-items: center; flex-wrap: wrap; gap: 6px; font-size: 0.9rem;"></div>
                    <div id="dy-files-summary" style="font-size: 0.85rem; color: var(--text-muted);">正在加载...</div>
                </div>

                <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px;">
                    <div style="display: flex; gap: 6px; flex-wrap: wrap;" id="dy-files-filter-tabs">
                        <button class="btn btn-primary btn-sm" data-kind="all" onclick="DyFilesPage.setFilter('all')">全部</button>
                        <button class="btn btn-secondary btn-sm" data-kind="video" onclick="DyFilesPage.setFilter('video')">🎬 视频</button>
                        <button class="btn btn-secondary btn-sm" data-kind="image" onclick="DyFilesPage.setFilter('image')">🖼️ 图片</button>
                        <button class="btn btn-secondary btn-sm" data-kind="folder" onclick="DyFilesPage.setFilter('folder')">📁 文件夹</button>
                    </div>
                    <input
                        type="text"
                        id="dy-files-search"
                        class="form-input"
                        placeholder="搜索当前目录文件名..."
                        style="max-width: 280px; padding: 7px 12px; font-size: 0.88rem;"
                        oninput="DyFilesPage.onSearch(this.value)"
                    />
                </div>
            </div>

            <!-- 加载态 -->
            <div id="dy-files-loading" style="display: none; text-align: center; padding: 60px 20px; color: var(--text-muted);">
                <div class="spinner" style="margin: 0 auto 14px;"></div>
                <p>正在读取文件列表...</p>
            </div>

            <!-- 空态 -->
            <div id="dy-files-empty" class="card" style="display: none; text-align: center; padding: 60px 24px;">
                <div style="font-size: 2.6rem; margin-bottom: 12px;">📂</div>
                <h3 style="margin-bottom: 8px; color: var(--text-primary);">当前目录暂无文件</h3>
                <p style="color: var(--text-muted); margin-bottom: 20px;">前往「解析下载」下载抖音视频或图集后，文件会实时展示在这里。</p>
                <button class="btn btn-primary" onclick="Router.navigate('dy_parse')">🔗 前往解析下载</button>
            </div>

            <!-- 文件列表容器 -->
            <div id="dy-files-content"></div>
        `;
    },

    async init(params = {}) {
        this.currentDir = params.dir || '';
        this.highlightName = params.highlight || '';
        this.filterKind = 'all';
        this.searchKeyword = '';
        await this.loadDir(this.currentDir);
    },

    onShow() {
        if (!window.location.hash.includes('?')) {
            this.highlightName = '';
        }
        this.loadDir(this.currentDir);
    },

    async loadDir(relDir = '') {
        this.currentDir = relDir || '';
        const loadingEl = document.getElementById('dy-files-loading');
        const emptyEl = document.getElementById('dy-files-empty');
        const contentEl = document.getElementById('dy-files-content');

        if (loadingEl) loadingEl.style.display = 'block';
        if (emptyEl) emptyEl.style.display = 'none';
        if (contentEl) contentEl.innerHTML = '';

        try {
            const data = await API.douyin.listFiles(this.currentDir);
            this.parentDir = data.parent_dir;
            this.breadcrumbs = data.breadcrumbs || [];
            this.hostPath = data.host_path || '';
            this.items = data.items || [];

            const hostEl = document.getElementById('dy-files-host-path');
            if (hostEl && this.hostPath) {
                hostEl.textContent = `当前路径：${this.hostPath}`;
            }

            const upBtn = document.getElementById('dy-files-up-btn');
            if (upBtn) {
                upBtn.style.display = this.parentDir !== null && this.parentDir !== undefined ? 'inline-flex' : 'none';
            }

            const summaryEl = document.getElementById('dy-files-summary');
            if (summaryEl) {
                summaryEl.textContent = `共 ${data.total_items || 0} 项（${data.total_files || 0} 个文件 · ${data.formatted_total_size || '0 B'}）`;
            }

            this.renderBreadcrumbs();
            this.renderItems();
        } catch (err) {
            Toast.error('读取文件目录失败: ' + (err.message || err));
            if (emptyEl) emptyEl.style.display = 'block';
        } finally {
            if (loadingEl) loadingEl.style.display = 'none';
        }
    },

    renderBreadcrumbs() {
        const el = document.getElementById('dy-files-breadcrumbs');
        if (!el) return;
        el.innerHTML = this.breadcrumbs.map((bc, idx) => {
            const isLast = idx === this.breadcrumbs.length - 1;
            const sep = idx > 0 ? '<span style="color: var(--text-muted);">/</span>' : '';
            if (isLast) {
                return `${sep}<span style="font-weight: 600; color: var(--text-primary);">${this.esc(bc.name)}</span>`;
            }
            return `${sep}<button class="btn btn-secondary btn-sm" style="padding: 3px 9px; font-size: 0.82rem;" onclick="DyFilesPage.enterDir(${this.jsArg(bc.rel)})">${this.esc(bc.name)}</button>`;
        }).join('');
    },

    setFilter(kind) {
        this.filterKind = kind;
        document.querySelectorAll('#dy-files-filter-tabs button').forEach(btn => {
            const active = btn.dataset.kind === kind;
            btn.className = active ? 'btn btn-primary btn-sm' : 'btn btn-secondary btn-sm';
        });
        this.renderItems();
    },

    onSearch(val) {
        this.searchKeyword = (val || '').trim().toLowerCase();
        this.renderItems();
    },

    toggleViewMode() {
        this.viewMode = this.viewMode === 'grid' ? 'list' : 'grid';
        const btn = document.getElementById('dy-files-view-btn');
        if (btn) btn.textContent = this.viewMode === 'grid' ? '☰ 列表视图' : '⊞ 网格视图';
        this.renderItems();
    },

    enterDir(relDir) {
        this.highlightName = '';
        this.searchKeyword = '';
        const input = document.getElementById('dy-files-search');
        if (input) input.value = '';
        this.loadDir(relDir);
    },

    goParent() {
        if (this.parentDir !== null && this.parentDir !== undefined) {
            this.enterDir(this.parentDir);
        }
    },

    getFilteredItems() {
        return this.items.filter(item => {
            if (this.filterKind !== 'all' && item.kind !== this.filterKind) return false;
            if (this.searchKeyword && !item.name.toLowerCase().includes(this.searchKeyword)) return false;
            return true;
        });
    },

    iconForKind(kind) {
        const map = { folder: '📁', video: '🎬', image: '🖼️', audio: '🎵', text: '📄', other: '📦' };
        return map[kind] || '📄';
    },

    badgeLabel(item) {
        if (item.is_dir) return `文件夹 · ${item.child_count || 0} 项`;
        const map = { video: '视频', image: '图片', audio: '音频', text: '文案/文本', other: '文件' };
        return map[item.kind] || '文件';
    },

    renderItems() {
        const emptyEl = document.getElementById('dy-files-empty');
        const contentEl = document.getElementById('dy-files-content');
        if (!contentEl) return;

        const filtered = this.getFilteredItems();
        if (!filtered.length) {
            contentEl.innerHTML = '';
            if (emptyEl) emptyEl.style.display = 'block';
            return;
        }
        if (emptyEl) emptyEl.style.display = 'none';

        if (this.viewMode === 'grid') {
            contentEl.innerHTML = `
                <div style="display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr)); gap: 16px;">
                    ${filtered.map(item => this.renderCard(item)).join('')}
                </div>
            `;
        } else {
            contentEl.innerHTML = `
                <div class="card" style="padding: 0; overflow-x: auto;">
                    <table style="width: 100%; border-collapse: collapse; font-size: 0.88rem;">
                        <thead>
                            <tr style="border-bottom: 1px solid var(--border-color); color: var(--text-muted); text-align: left;">
                                <th style="padding: 12px 16px;">名称</th>
                                <th style="padding: 12px 12px; width: 120px;">类型</th>
                                <th style="padding: 12px 12px; width: 100px;">大小</th>
                                <th style="padding: 12px 12px; width: 165px;">修改时间</th>
                                <th style="padding: 12px 16px; width: 220px; text-align: right;">操作</th>
                            </tr>
                        </thead>
                        <tbody>
                            ${filtered.map(item => this.renderRow(item)).join('')}
                        </tbody>
                    </table>
                </div>
            `;
        }

        if (this.highlightName) {
            const highlighted = contentEl.querySelector('[data-highlighted="1"]');
            if (highlighted) {
                highlighted.scrollIntoView({ behavior: 'smooth', block: 'center' });
            }
        }
    },

    renderCard(item) {
        const isHl = this.highlightName && item.name === this.highlightName;
        const borderStyle = isHl
            ? 'border: 2px solid var(--primary); box-shadow: 0 0 18px rgba(254, 44, 85, 0.28);'
            : 'border: 1px solid var(--border-color);';

        let thumbHtml = '';
        if (item.cover_url) {
            thumbHtml = `<img src="${API.url(item.cover_url)}" alt="${this.esc(item.name)}" loading="lazy" style="width: 100%; height: 100%; object-fit: cover; display: block;" />`;
        } else if (item.kind === 'video') {
            thumbHtml = `
                <video src="${API.url(item.preview_url)}#t=0.5" preload="metadata" muted style="width: 100%; height: 100%; object-fit: cover; display: block; pointer-events: none;"></video>
                <div style="position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; background: rgba(0,0,0,0.25);">
                    <span style="width: 44px; height: 44px; border-radius: 50%; background: rgba(254,44,85,0.88); color: #fff; display: inline-flex; align-items: center; justify-content: center; font-size: 1.1rem; padding-left: 3px;">▶</span>
                </div>
            `;
        } else {
            thumbHtml = `
                <div style="width: 100%; height: 100%; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 6px; color: var(--text-secondary);">
                    <span style="font-size: 2.6rem;">${this.iconForKind(item.kind)}</span>
                    <span style="font-size: 0.78rem; color: var(--text-muted);">${this.esc(this.badgeLabel(item))}</span>
                </div>
            `;
        }

        const primaryClick = item.is_dir
            ? `DyFilesPage.enterDir(${this.jsArg(item.rel_path)})`
            : `App.previewMedia(${this.jsArg(item.abs_path)}, ${this.jsArg(item.name)})`;

        return `
            <div class="card" data-highlighted="${isHl ? '1' : '0'}" style="padding: 0; overflow: hidden; display: flex; flex-direction: column; ${borderStyle}">
                <div onclick="${primaryClick}" style="position: relative; height: 156px; background: var(--bg-secondary); cursor: pointer; overflow: hidden;">
                    ${thumbHtml}
                    <span style="position: absolute; top: 8px; right: 8px; background: rgba(0,0,0,0.65); color: #fff; padding: 2px 8px; border-radius: 12px; font-size: 0.75rem;">
                        ${this.esc(item.formatted_size)}
                    </span>
                </div>
                <div style="padding: 12px; display: flex; flex-direction: column; gap: 8px; flex: 1;">
                    <div title="${this.esc(item.name)}" style="font-weight: 600; font-size: 0.9rem; color: var(--text-primary); overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">
                        ${this.iconForKind(item.kind)} ${this.esc(item.name)}
                    </div>
                    <div style="font-size: 0.78rem; color: var(--text-muted); display: flex; justify-content: space-between;">
                        <span>${this.esc(this.badgeLabel(item))}</span>
                        <span>${this.esc(item.mtime_text.slice(0, 16))}</span>
                    </div>
                    <div style="display: flex; gap: 6px; margin-top: auto; padding-top: 6px;">
                        ${item.is_dir
                            ? `<button class="btn btn-primary btn-sm" style="flex: 1;" onclick="DyFilesPage.enterDir(${this.jsArg(item.rel_path)})">📂 打开</button>
                               <button class="btn btn-secondary btn-sm" onclick="App.triggerFileDownload(${this.jsArg(item.abs_path)})" title="打包下载 ZIP">📦</button>`
                            : `<button class="btn btn-primary btn-sm" style="flex: 1;" onclick="App.previewMedia(${this.jsArg(item.abs_path)}, ${this.jsArg(item.name)})">${item.kind === 'video' ? '▶️ 播放' : '👁️ 预览'}</button>
                               <button class="btn btn-secondary btn-sm" onclick="App.triggerFileDownload(${this.jsArg(item.abs_path)})" title="下载到本机">⬇️</button>`
                        }
                        <button class="btn btn-secondary btn-sm" onclick="DyFilesPage.deleteEntry(${this.jsArg(item.abs_path)}, ${this.jsArg(item.name)}, ${item.is_dir ? 'true' : 'false'})" title="删除" style="color: var(--error);">🗑️</button>
                    </div>
                </div>
            </div>
        `;
    },

    renderRow(item) {
        const isHl = this.highlightName && item.name === this.highlightName;
        const rowBg = isHl ? 'background: rgba(254, 44, 85, 0.12);' : '';
        const nameClick = item.is_dir
            ? `DyFilesPage.enterDir(${this.jsArg(item.rel_path)})`
            : `App.previewMedia(${this.jsArg(item.abs_path)}, ${this.jsArg(item.name)})`;

        return `
            <tr data-highlighted="${isHl ? '1' : '0'}" style="border-bottom: 1px solid var(--border-color); ${rowBg}">
                <td style="padding: 11px 16px; max-width: 360px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">
                    <a href="javascript:void(0)" onclick="${nameClick}" style="color: var(--text-primary); text-decoration: none; font-weight: 500;" title="${this.esc(item.name)}">
                        ${this.iconForKind(item.kind)} ${this.esc(item.name)}
                    </a>
                </td>
                <td style="padding: 11px 12px; color: var(--text-secondary);">${this.esc(this.badgeLabel(item))}</td>
                <td style="padding: 11px 12px; color: var(--text-muted);">${this.esc(item.formatted_size)}</td>
                <td style="padding: 11px 12px; color: var(--text-muted);">${this.esc(item.mtime_text)}</td>
                <td style="padding: 11px 16px; text-align: right; white-space: nowrap;">
                    ${item.is_dir
                        ? `<button class="btn btn-primary btn-sm" style="padding: 3px 10px; margin-right: 4px;" onclick="DyFilesPage.enterDir(${this.jsArg(item.rel_path)})">打开</button>
                           <button class="btn btn-secondary btn-sm" style="padding: 3px 10px; margin-right: 4px;" onclick="App.triggerFileDownload(${this.jsArg(item.abs_path)})">📦 ZIP</button>`
                        : `<button class="btn btn-primary btn-sm" style="padding: 3px 10px; margin-right: 4px;" onclick="App.previewMedia(${this.jsArg(item.abs_path)}, ${this.jsArg(item.name)})">${item.kind === 'video' ? '▶️ 播放' : '预览'}</button>
                           <button class="btn btn-secondary btn-sm" style="padding: 3px 10px; margin-right: 4px;" onclick="App.triggerFileDownload(${this.jsArg(item.abs_path)})">⬇️ 下载</button>`
                    }
                    <button class="btn btn-secondary btn-sm" style="padding: 3px 8px; color: var(--error);" onclick="DyFilesPage.deleteEntry(${this.jsArg(item.abs_path)}, ${this.jsArg(item.name)}, ${item.is_dir ? 'true' : 'false'})" title="删除">🗑️</button>
                </td>
            </tr>
        `;
    },

    deleteEntry(absPath, name, isDir) {
        const label = isDir ? `文件夹「${name}」及其内部全部文件` : `文件「${name}」`;
        Modal.confirm(
            '确认删除磁盘文件',
            `确定要永久删除 ${this.esc(label)} 吗？此操作不可恢复。`,
            async () => {
                try {
                    const res = await API.douyin.deleteFile(absPath);
                    Toast.success(res.message || '已删除');
                    await this.loadDir(this.currentDir);
                } catch (err) {
                    Toast.error('删除失败: ' + (err.message || err));
                }
            }
        );
    },

    esc(v) {
        return String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    },

    jsArg(v) {
        return JSON.stringify(String(v ?? '')).replace(/"/g, '&quot;');
    },
};
