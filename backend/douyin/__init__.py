"""
抖音核心领域包（backend.douyin）

模块分层：
- state.py      共享下载路径、任务状态、历史与断点续传（零 Flask 依赖）
- client.py     DouyinClient 协议请求、签名调用、HTML 提取与无头浏览器兜底
- downloader.py 媒体流式下载与全部后台批量下载任务
- routes.py     douyin_bp REST 接口路由与主页队列调度
- login.py      无头网页扫码登录、短信二次验证与 Cookie 校验
- queue.py      主页批量下载队列引擎（含风控自动暂停保护）
- rules.py      作品类型、时间与热度筛选规则
- locations.py  已下载作品本地路径定位与安全校验
- sign.py       抖音请求参数签名入口
- abogus.py     纯 Python a_bogus 签名算法实现
- mstoken.py    msToken 获取与缓存
- engine.py     向下兼容导出入口
"""
