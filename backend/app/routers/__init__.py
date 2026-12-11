"""业务路由汇总：更具体的 /api/business 链路必须先于 /api/{module} 动态资源路由注册，
否则 /api/business/progress-dashboard 这类两段路径会被资源路由的 {entry_id} 抢先匹配。"""
from app.routers import business, resource

ROUTERS = [business, resource]
