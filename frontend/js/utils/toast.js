/**
 * Toast 通知组件 (升级版：支持标题、富文本、SVG图标、倒计时进度条与悬停暂停)
 */
const Toast = {
    container: null,

    init() {
        this.container = document.getElementById('toast-container');
        if (!this.container) {
            this.container = document.createElement('div');
            this.container.id = 'toast-container';
            this.container.className = 'toast-container';
            document.body.appendChild(this.container);
        }
    },

    show(message, type = 'info', duration = 4500, title = '') {
        if (!this.container) this.init();

        const toast = document.createElement('div');
        toast.className = `toast toast-${type}`;
        
        const titleHtml = title ? `<div class="toast-title">${title}</div>` : '';
        const progressHtml = duration > 0 ? `<div class="toast-progress toast-progress-${type}" style="animation-duration: ${duration}ms;"></div>` : '';

        toast.innerHTML = `
            <div class="toast-content">
                ${titleHtml}
                <div class="toast-message">${message}</div>
            </div>
            <button class="toast-close" title="关闭">&times;</button>
            ${progressHtml}
        `;

        const closeBtn = toast.querySelector('.toast-close');
        if (closeBtn) {
            closeBtn.onclick = () => this.dismiss(toast);
        }

        this.container.appendChild(toast);

        if (duration > 0) {
            let timer = null;
            let startTime = Date.now();
            let remaining = duration;

            const startTimer = () => {
                startTime = Date.now();
                timer = setTimeout(() => this.dismiss(toast), remaining);
            };

            const pauseTimer = () => {
                if (timer) {
                    clearTimeout(timer);
                    timer = null;
                    remaining -= (Date.now() - startTime);
                    if (remaining < 500) remaining = 500;
                }
            };

            toast.addEventListener('mouseenter', pauseTimer);
            toast.addEventListener('mouseleave', startTimer);

            startTimer();
        }

        return toast;
    },

    dismiss(toast) {
        if (!toast || !toast.parentElement) return;
        toast.classList.add('toast-exit');
        setTimeout(() => toast.remove(), 250);
    },

    success(msg, dur, title) { return this.show(msg, 'success', dur, title); },
    error(msg, dur, title)   { return this.show(msg, 'error', dur, title); },
    warning(msg, dur, title) { return this.show(msg, 'warning', dur, title); },
    info(msg, dur, title)    { return this.show(msg, 'info', dur, title); },
};
