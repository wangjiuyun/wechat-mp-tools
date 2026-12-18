"""框架无关的业务异常定义（供服务层使用，不依赖 Flask）。"""

from __future__ import annotations


class AppError(Exception):
    """可预期的业务异常，接口层统一转化为规范 JSON 错误响应。"""

    def __init__(self, message: str, status: int = 400, code: str = "BAD_REQUEST", extra: dict | None = None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code
        self.extra = extra or {}
