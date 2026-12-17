# 抖音视频下载工具

基于 Flask + Web 前端的本地抖音无水印视频与图集下载工具，保留核心下载能力：

- **解析下载**：支持抖音分享口令、短链（`v.douyin.com`）、视频/图集/合集/用户主页链接自动识别与无水印下载，支持剪贴板自动检测。
- **用户主页 & 批量队列**：支持查看作者作品、收藏作者、并发/串行主页批量下载队列、断点续传与规则筛选。
- **下载历史**：本地下载记录检索、快捷打开文件或所在目录。
- **扫码登录**：通过 Playwright 浏览器扫码登录或手动配置 Cookie，获取完整主页与高清资源访问权限。
- **系统设置**：自定义下载目录、是否按作者分文件夹、是否保存文案与图集背景音乐（BGM）、重试与请求间隔。

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
playwright install chromium
```

### 2. 启动 Web 服务

```bash
python3 app.py              # 默认监听 127.0.0.1:5200 并自动打开浏览器
python3 app.py --port 5200 --no-browser
```

启动后在浏览器访问 `http://127.0.0.1:5200`。

## 项目结构

```text
├── app.py                        # Flask Web 应用入口
├── requirements.txt              # Python 依赖清单
├── backend/
│   ├── config.py                 # 全局设置与目录管理
│   ├── runtime.py                # 运行时路径与 Chromium 启动封装
│   ├── media_output.py           # 媒体文件命名、目录布局与文案输出
│   ├── douyin.py                 # 抖音解析、视频/图集下载、历史与队列接口
│   ├── douyin_auth.py            # 抖音扫码登录（Playwright）
│   ├── douyin_login.py           # 抖音 Cookie 校验与登录态管理
│   ├── douyin_sign.py            # 抖音签名辅助
│   ├── sign.py                   # 纯 Python a_bogus 签名实现
│   ├── douyin_mstoken.py         # msToken 获取与缓存
│   ├── douyin_queue.py           # 主页批量下载队列引擎
│   ├── douyin_rules.py           # 作品类型/时间/数量筛选规则
│   └── douyin_locations.py       # 本地已下载作品定位
├── frontend/
│   ├── index.html                # 单页应用入口
│   ├── css/                      # 样式表（抖音主题与队列/工作台样式）
│   └── js/                       # 路由、API 封装、设置与抖音核心页面组件
├── docs/                         # 抖音主页队列与媒体保存说明文档
├── scripts/
│   └── run_douyin_queue_qa.py    # 抖音队列 QA 脚本
└── tests/                        # 抖音核心模块单元测试
```

## 免责声明

本项目仅供个人学习、研究与本地备份使用，请遵守抖音平台服务协议及相关法律法规。
