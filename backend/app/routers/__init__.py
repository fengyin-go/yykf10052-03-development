"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。

核验路由使用固定的 ``/api/notarize-verification`` 前缀，必须先于通用资源路由注册。
"""
from __future__ import annotations

from app.routers import resource, verification

ROUTERS = [
    verification.router,
    verification.alias_router,
    verification.delivery_alias_router,
    resource.router,
]
