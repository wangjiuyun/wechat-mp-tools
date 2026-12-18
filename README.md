# 抖音视频下载工具

基于 Flask + Web 前端的本地抖音无水印视频与图集下载工具，保留核心下载能力：

- **解析下载**：支持抖音分享口令、短链（`v.douyin.com`）、视频/图集/合集/用户主页链接自动识别与无水印下载，支持剪贴板自动检测。
- **用户主页 & 批量队列**：支持查看作者作品、收藏作者、并发/串行主页批量下载队列、断点续传与规则筛选。
- **下载历史**：本地下载记录检索、快捷打开文件或所在目录。
- **扫码登录**：通过 Playwright 浏览器扫码登录或手动配置 Cookie，获取完整主页与高清资源访问权限。
- **系统设置**：自定义下载目录、是否按作者分文件夹、是否保存文案与图集背景音乐（BGM）、重试与请求间隔。

## 快速开始

### 方式一：Docker Compose（推荐）

```bash
docker compose up -d --build
```

启动后在浏览器访问 `http://<服务器IP>:8040`（下载的视频保存在 `./data/douyin_downloads`，支持通过 `PUID`/`PGID` 自动匹配宿主机文件权限）。

### 方式二：本地直接运行

```bash
pip install -r requirements.txt
playwright install chromium
python3 app.py              # 默认监听 127.0.0.1:5200 并自动打开浏览器
python3 app.py --port 5200 --no-browser
```

### 获取 / 刷新抖音 Cookie（推荐本地电脑运行）

把单个脚本 [scripts/get_douyin_cookie.py](scripts/get_douyin_cookie.py) 复制到你本地电脑运行，可自动拉起本机 Chrome / Edge 完成登录或人工验证，并一键推送到远程服务：

```bash
pip install playwright
python get_douyin_cookie.py --server http://<服务器IP>:8040          # 首次登录并直推
python get_douyin_cookie.py --verify --server http://<服务器IP>:8040 # 遇到风控时过验证并刷新
```

## 项目结构（分层架构）

```text
├── app.py                        # Flask 应用工厂（日志、CORS、认证、异常与蓝图注册）
├── requirements.txt              # Python 依赖清单
├── Dockerfile / docker-compose.yml
├── backend/
│   ├── core/                     # 基础设施层
│   │   ├── logging_config.py     # 统一控制台 + 轮转文件日志与请求耗时追踪
│   │   └── response.py           # 规范化 API 响应封装与全局异常处理
│   ├── services/                 # 业务服务层（纯逻辑，无 Flask 耦合）
│   │   ├── file_service.py       # 目录浏览、安全路径校验、空间统计、ZIP 打包与删除
│   │   └── history_service.py    # 历史记录规范化、按路径安全删除与级联清理
│   ├── api/                      # 规范化 REST 接口层
│   │   ├── __init__.py           # 统一蓝图注册
│   │   ├── system.py             # /healthz、/api/system/info、/api/settings
│   │   └── files.py              # 文件管理、流式播放、下载与作者打包 ZIP 接口
│   ├── douyin/                   # 抖音核心领域包（按职责分层）
│   │   ├── state.py              # 共享路径、任务状态、历史与断点续传
│   │   ├── client.py             # DouyinClient 协议请求、签名与 HTML/浏览器兜底解析
│   │   ├── downloader.py         # 媒体流式下载与后台批量下载任务
│   │   ├── routes.py             # /api/douyin/* 解析、下载与队列 REST 接口
│   │   ├── login.py              # 无头扫码/短信二次验证与 Cookie 校验
│   │   ├── queue.py              # 主页批量下载队列引擎（含风控自动暂停保护）
│   │   ├── rules.py              # 作品类型、时间与热度筛选规则
│   │   ├── locations.py          # 本地已下载作品定位
│   │   ├── sign.py / abogus.py   # 纯 Python a_bogus 签名实现
│   │   └── mstoken.py            # msToken 获取与缓存
│   ├── config.py                 # 全局设置与目录管理
│   ├── runtime.py                # 运行时路径与 Chromium 启动封装
│   └── media_output.py           # 媒体文件命名、目录布局与文案输出
├── frontend/                     # 可独立分离部署的纯静态前端
│   ├── config.js                 # 运行时后端 API 地址配置（支持前后端分离）
│   ├── nginx.conf.example        # 前端独立部署 Nginx 示例配置
│   ├── index.html                # 单页应用入口
│   ├── css/                      # 样式表
│   └── js/                       # API 网关、路由、设置、文件管理与抖音页面组件
├── docs/
│   ├── API.md                    # 规范化接口文档
│   ├── 抖音主页队列开发说明.md
│   └── 链接下载与媒体保存说明.md
├── scripts/
│   ├── get_douyin_cookie.py      # 本地电脑一键获取/推送抖音 Cookie 独立脚本
│   ├── docker_entrypoint.py      # Docker PUID/PGID 自动权限修正启动入口
│   └── run_douyin_queue_qa.py    # 抖音队列 QA 脚本
└── tests/                        # 单元测试
```

### 前后端分离部署说明

- 后端通过环境变量 `SERVE_FRONTEND=0` 与 `CORS_ORIGINS=http://你的前端域名` 即可作为纯 API 服务运行；
- 前端目录 `frontend/` 可直接放进 Nginx / 任意静态托管服务，修改 [frontend/config.js](file:///home/yun/wechat-mp-tools/frontend/config.js) 中的 `DEFAULT_API_BASE`（或在网页「系统设置 → 后端 API 地址」在线配置并测试连接），完整接口见 [docs/API.md](file:///home/yun/wechat-mp-tools/docs/API.md)。

## 免责声明

本项目仅供个人学习、研究与本地备份使用，请遵守抖音平台服务协议及相关法律法规。
