/* Shared, side-effect-free Douyin share text link extraction. */
const DownloadLinks = {
    platform(value) {
        let u;
        try { u = new URL(value); } catch (_) { return null; }
        if (!['http:', 'https:'].includes(u.protocol) || u.username || u.password || (u.port && !['80', '443'].includes(u.port))) return null;
        const h = u.hostname.toLowerCase(), p = u.pathname;
        if ((['v.douyin.com', 'live.douyin.com'].includes(h) && p.replace(/\//g, '')) ||
            (['douyin.com', 'www.douyin.com', 'www.iesdouyin.com', 'iesdouyin.com'].includes(h) &&
             /^\/(video|note|user|mix|music|vsdetail|episode|share)\//.test(p))) {
            return 'douyin';
        }
        return null;
    },
    extract(text) {
        if (typeof text !== 'string' || text.length > 65536) return [];
        const links = [], seen = new Set();
        for (const raw of text.match(/https?:\/\/[^\s<>"'，。；！？【】（）\u4e00-\u9fff]+/gi) || []) {
            const url = raw.replace(/[).,;!?\]}>:、…]+$/, '');
            const platform = this.platform(url);
            if (platform && !seen.has(url)) {
                links.push({ platform, url });
                seen.add(url);
            }
        }
        return links.slice(0, 100);
    },
};
if (typeof module !== 'undefined') module.exports = DownloadLinks;
