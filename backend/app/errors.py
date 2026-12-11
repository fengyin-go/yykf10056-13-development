"""领域规则拒绝：路由层统一转成 {ok:false,...} 响应，业务判断仍留在 services。"""
from __future__ import annotations


class ServiceError(Exception):
    """业务校验未通过。

    status_code 沿用本仓约定：多数业务拒绝以 200 + ok:false 返回
    （见通用资源动作接口），只有明确的资源/契约问题才使用 4xx。
    """

    def __init__(self, message: str, code: str = "SERVICE_REJECTED", status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
