"""业务路由汇总：通用资源路由 + 跨模块协同路由 + 计量核对路由。"""
from __future__ import annotations

from app.routers import cross_module, measure, resource

# 固定前缀的路由必须先于通用 /api/{module} 注册，否则会被动态路径抢先匹配。
ROUTERS = [measure, cross_module, resource]