"""收获安排领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class HarvestService(BaseModuleService):
    MODULE = "harvest"
    ENTITY = "收获安排"
    OPERATION_TERM = "确认收获"
    ACTION_HOLD = None
    LIST_FIELDS = ["收获日期", "田块编号", "预计产量", "收割方式", "运输车辆", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["收获日期", "预计产量", "收割方式"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认收获": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def to_storage_entry(self, harvest_id: int) -> dict:
        """收割完成 → 仓储入库建议：生成入库建议信息。"""
        from app.store import store
        harvest = store.find(self.MODULE, harvest_id)
        if not harvest:
            return {"ok": False, "error": f"收获安排 {harvest_id} 不存在"}
        storages = store.rows("storage")
        running = [s for s in storages if s.get("status") == "待确认"]
        return {
            "ok": True,
            "harvest_date": harvest.get("收获日期"),
            "expected_yield": harvest.get("预计产量"),
            "method": harvest.get("收割方式"),
            "storage_pending": len(running),
            "suggest_entry": {
                "入库日期": harvest.get("收获日期"),
                "入库重量": harvest.get("预计产量"),
                "品质等级": "待检测",
            },
        }
