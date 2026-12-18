# 抖音视频下载工具 — 接口规范文档

## 1. 通用约定

- **协议与格式**：HTTP + JSON（UTF-8）；文件播放/下载为二进制流（视频支持 HTTP `Range` 分片拖动）。
- **请求追踪**：每个响应头均携带 `X-Request-Id`（客户端可自定义传入，否则后端自动生成 8 位短 ID 并记录到日志）。
- **跨域支持**：后端默认开启 CORS（通过环境变量 `CORS_ORIGINS` 控制，默认 `*`），支持前后端完全分离部署。
- **可选认证**：当配置了 `ADMIN_PASSWORD` 时，除 `/healthz` 外所有接口均需通过 HTTP Basic Auth 或 `Authorization: Bearer <password>` 认证。

### 规范响应格式

- **成功响应（HTTP 200）**
  ```json
  {
    "ok": true,
    "code": 0,
    "message": "ok",
    "data": {}
  }
  ```
  > 注：为兼顾简洁调用，字典型 `data` 的字段同时平铺在顶层；列表型历史接口直接返回数组。

- **错误响应（HTTP 4xx / 5xx）**
  ```json
  {
    "ok": false,
    "code": "FILE_NOT_FOUND",
    "error": "文件不存在或路径不可访问",
    "message": "文件不存在或路径不可访问"
  }
  ```

---

## 2. 系统与配置接口（`backend/api/system.py`）

| 方法 | 路径 | 说明 |
| :--- | :--- | :--- |
| `GET` | `/healthz` | 容器健康检查探针 |
| `GET` | `/api/system/info` | 返回版本、运行模式、是否无桌面、日志级别（供分离前端连接测试） |
| `GET` | `/api/settings` | 读取全局配置 |
| `POST` | `/api/settings` | 更新全局配置（提交 `douyin_cookie` 时自动清洗格式并刷新校验缓存） |

---

## 3. 抖音登录认证接口（`backend/douyin/login.py`）

| 方法 | 路径 | 说明 |
| :--- | :--- | :--- |
| `GET` | `/api/douyin-auth/status` | 查询登录状态、账号信息及扫码/短信验证实时截图 |
| `POST` | `/api/douyin-auth/start` | 启动无头浏览器网页扫码登录 |
| `POST` | `/api/douyin-auth/send-sms` | 触发短信二次验证发送验证码 |
| `POST` | `/api/douyin-auth/submit-sms` | 提交用户收到的短信验证码 `{"code": "123456"}` |
| `POST` | `/api/douyin-auth/cancel` | 取消当前扫码流程 |
| `POST` | `/api/douyin-auth/logout` | 退出登录并清除已保存 Cookie |

---

## 4. 文件管理与流式传输接口（`backend/api/files.py`）

| 方法 | 路径 | 说明 |
| :--- | :--- | :--- |
| `GET` | `/api/douyin/files?dir=<子目录>` | 列出下载目录或子目录的全部视频、图集与文件夹 |
| `POST` | `/api/douyin/files/delete` | 安全删除文件或子目录 `{"path": "..."}`，并同步清理关联历史 |
| `GET` | `/api/douyin/file-info?path=<路径>` | 查询单文件或图集目录的可预览信息与图片列表 |
| `GET` | `/api/douyin/file?path=<路径>&download=0\|1` | 流式播放（支持 Range）或浏览器附件下载（目录自动打包 ZIP） |
| `GET` | `/api/douyin/storage-stats` | 统计下载目录总文件数与总磁盘占用 |
| `GET` | `/api/douyin/download-source-zip?source=<作者>` | 将指定作者名下全部文件打包为 ZIP 下载 |
| `POST` | `/api/douyin/open-folder` | 桌面环境打开文件夹；Docker 环境返回 `headless: true` 与文件页定位参数 |
| `POST` | `/api/douyin/open-parent` | 桌面环境定位文件；Docker 环境返回 `headless: true` 与文件页高亮参数 |

---

## 5. 抖音解析、下载与队列接口（`backend/douyin/routes.py`）

| 方法 | 路径 | 说明 |
| :--- | :--- | :--- |
| `POST` | `/api/douyin/detect-url` | 解析单条抖音链接类型与预览信息 |
| `POST` | `/api/douyin/download-single` | 单条视频 / 图集 / 合集 / 音乐 / 直播下载 |
| `POST` | `/api/douyin/download-urls` | 多行分享口令 / 多条链接批量直下 `{"text": "..."}` |
| `POST` | `/api/douyin/download-user` | 按类型批量下载博主主页作品 |
| `POST` | `/api/douyin/download-batch` | 下载用户主页勾选的指定作品列表 |
| `POST` | `/api/douyin/cancel-download` | 取消当前普通下载任务 |
| `GET` | `/api/douyin/progress` | 轮询当前下载进度与实时日志 |
| `GET` | `/api/douyin/history` | 获取下载历史（自动规范来源作者） |
| `POST` | `/api/douyin/history/delete-item` | 删除单条历史 `{"path": "...", "index": 0, "delete_file": true}` |
| `DELETE` | `/api/douyin/history` | 清空全部历史与已下载文件 |
| `GET/POST` | `/api/douyin/queue` | 查询主页下载队列状态 / 提交新博主队列任务 |
| `POST` | `/api/douyin/queue/mode` | 切换串行/并发模式 `{"mode": "serial"\|"parallel"}` |
| `POST` | `/api/douyin/queue/<job_id>/<action>` | 控制任务 `pause` / `resume` / `cancel` / `retry` / `delete` |
| `GET` | `/api/douyin/queue/<job_id>/logs` | 获取指定队列任务日志 |
| `GET` | `/api/douyin/user-detail` | 获取博主主页资料 |
| `GET` | `/api/douyin/user-videos` | 分页获取博主作品列表 |
| `POST` | `/api/douyin/comments/download` | 导出指定作品评论为 JSON |
