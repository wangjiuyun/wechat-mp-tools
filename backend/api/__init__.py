"""API 路由层统一注册入口。"""

from __future__ import annotations


def register_blueprints(app) -> None:
    """按模块注册全部 API 蓝图。"""
    from backend.api.authors import douyin_authors_bp
    from backend.api.files import douyin_files_bp
    from backend.api.system import system_bp
    from backend.douyin.login import douyin_login_bp
    from backend.douyin.routes import douyin_bp

    app.register_blueprint(system_bp)
    app.register_blueprint(douyin_files_bp)
    app.register_blueprint(douyin_authors_bp)
    app.register_blueprint(douyin_bp)
    app.register_blueprint(douyin_login_bp)
