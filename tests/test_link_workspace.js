// Browser-free regression tests for Douyin LinkWorkspace & DownloadLinks.
const assert = require('node:assert/strict'), fs = require('node:fs'), vm = require('node:vm');
const links = require('../frontend/js/utils/download_links.js');

assert.equal(links.platform('https://v.douyin.com/iRNBho6/'), 'douyin');
assert.equal(links.platform('https://www.douyin.com/video/7300000000000000000'), 'douyin');
assert.equal(links.platform('https://www.douyin.com/user/MS4wLjABAAAA123'), 'douyin');
assert.equal(links.platform('https://example.com/video/123'), null);
assert.deepEqual(
    links.extract('复制打开抖音，看看这个作品 https://v.douyin.com/iRNBho6/ 太好看了'),
    [{ platform: 'douyin', url: 'https://v.douyin.com/iRNBho6/' }]
);

const deferred = () => { let resolve; const promise = new Promise(r => resolve = r); return { promise, resolve }; };
const fake = () => ({ value: '', checked: false, disabled: false, textContent: '', innerHTML: '', style: {}, replaceChildren() {}, append() {}, querySelector() { return fake(); } });

function environment() {
    const nodes = new Map(), storage = new Map(), controls = [fake(), fake(), fake()], folderControls = [fake(), fake(), fake()];
    const document = {
        visibilityState: 'visible',
        hasFocus: () => true,
        getElementById: id => nodes.get(id),
        querySelectorAll: selector => selector.includes('lw-use-folders') ? folderControls : controls,
        createElement: fake,
    };
    const context = vm.createContext({
        console, URL, Map, Set, Promise, Date, Number, String, JSON, Math,
        document, window: {}, navigator: {},
        localStorage: { getItem: k => storage.get(k) || null, setItem: (k, v) => storage.set(k, v), removeItem: k => storage.delete(k) },
        setTimeout, clearTimeout,
        DownloadLinks: links,
        Toast: { info() {}, error() {}, success() {}, show() {} },
        API: { settings: {}, douyin: {} },
        Router: { currentKey: 'dy_parse' },
        Modal: {}, App: {},
    });
    vm.runInContext(fs.readFileSync('frontend/js/components/link_workspace.js', 'utf8'), context);
    return { context, nodes, storage, controls, folderControls, work: vm.runInContext('LinkWorkspace', context) };
}

async function clipboardLifecycle() {
    const { context, work } = environment();
    let parses = 0;
    let snapshot = { available: true, active: true, links: [{ platform: 'douyin', url: 'https://v.douyin.com/a/' }] };
    context.window.pywebview = { api: { read_download_links: async () => snapshot } };
    const st = {
        key: 'dy_parse',
        cfg: { platform: 'douyin', name: '抖音', parse: async () => { parses++; return true; } },
        input: fake(), root: { querySelector: () => fake() }, seen: '', autoText: '', notice: fake(),
    };
    work.active = st; work.states.dy_parse = st;
    work.notice = (s, text, choices) => { s.message = text; s.choices = choices; };

    await work.readClipboard(st, false); await Promise.resolve();
    assert.equal(st.input.value, 'https://v.douyin.com/a/'); assert.equal(parses, 1);

    await work.readClipboard(st, false);
    assert.equal(parses, 1, 'same clipboard does not parse twice');

    st.input.value = '正在编辑的草稿';
    snapshot = { ...snapshot, links: [{ platform: 'douyin', url: 'https://v.douyin.com/b/' }] };
    await work.readClipboard(st, false);
    assert.equal(st.input.value, '正在编辑的草稿'); assert.equal(parses, 1);
}

async function mediaPreferenceSynchronization() {
    const { work, context, controls, folderControls } = environment();
    const saved = { save_media_text: false, media_use_folders: false }, writes = [];
    context.API.settings.get = async () => ({ ...saved });
    context.API.settings.save = async patch => { writes.push({ ...patch }); Object.assign(saved, patch); return { ...saved }; };

    await work.refreshPreferences();
    await Promise.all([
        work.saveTextPreference(true, controls[0]),
        work.savePreference('media_use_folders', true, folderControls[0]),
    ]);
    assert.equal(writes.length, 2);
    assert.ok(saved.save_media_text && saved.media_use_folders);
    assert.ok(controls.every(c => c.checked) && folderControls.every(c => c.checked));
}

async function saveBarrier() {
    const { context, work } = environment();
    const gate = deferred(), requests = [];
    work.preferenceWrite = gate.promise;
    context.fetch = async (url, options) => {
        requests.push({ url, body: JSON.parse(options.body) });
        return { ok: true, status: 200, text: async () => '{"success":true}' };
    };
    vm.runInContext(fs.readFileSync('frontend/js/api.js', 'utf8'), context);
    const api = vm.runInContext('API', context);
    const req = api.douyin.downloadSingle('https://v.douyin.com/a/');
    await Promise.resolve();
    assert.equal(requests.length, 0, 'download waits for persisted preference');
    gate.resolve();
    await req;
    assert.equal(requests[0].url, '/api/douyin/download-single');
}

function workspaceConfigs() {
    const { work } = environment();
    const cfgs = work.configs();
    assert.deepEqual(Object.keys(cfgs), ['dy_parse']);
    assert.equal(cfgs.dy_parse.history, '/api/douyin/history');
    assert.equal(work.mediaPreferencePages.has('dy_parse'), true);
    assert.equal(work.mediaPreferencePages.has('dy_user'), true);
    assert.equal(work.mediaPreferencePages.has('settings'), false);
}

(async () => {
    await clipboardLifecycle();
    await mediaPreferenceSynchronization();
    await saveBarrier();
    workspaceConfigs();
    console.log('PASS: Douyin link extraction, clipboard lifecycle, preferences sync, save barrier, workspace configs');
})().catch(e => { console.error(e); process.exitCode = 1; });
