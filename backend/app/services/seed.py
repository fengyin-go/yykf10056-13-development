"""播种记录领域服务：字段、状态和动作来自业务配置；实际下种凭播种受领联确认。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class SeedService(BaseModuleService):
    MODULE = "seed"
    ENTITY = "播种记录"
    OPERATION_TERM = "确认播种"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "播种日期", "实播时刻", "种子品种", "播种量斤", "单位", "播种方式",
        "田块编号", "田块名称", "受领号", "受领联id", "领种人", "经办人",
        "登记编号", "负责人", "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["播种日期", "种子品种", "播种量斤"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认播种": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def confirm_by_claim(self, payload: dict) -> dict:
        """播种记录页“凭播种受领联确认实播”：分派到受领联服务的幂等办理。

        实播日期与用量都写入当次受领办理，并回挂原受领号与实播时刻；
        同一原联重复提交不会产生第二条播种记录。
        """
        from app.services import SERVICES

        claim_service = SERVICES.get("seedclaim")
        if claim_service is None:
            return {"ok": False, "code": "CLAIM_SERVICE_MISSING", "message": "播种受领联服务未就绪"}
        return claim_service.confirm_sowing(
            claim_id=payload.get("受领id") or payload.get("claim_id"),
            claim_no=payload.get("受领号") or payload.get("claim_no"),
            values=payload,
            idempotency_key=payload.get("idempotency_key"),
        )

    def relate_seasonplan(self, seed_id: int) -> dict:
        """种子选型播种 → 种植计划关联：从播种记录反查相关种植计划。"""
        from app.store import store
        seed = store.find(self.MODULE, seed_id)
        if not seed:
            return {"ok": False, "error": f"播种记录 {seed_id} 不存在"}
        plans = store.rows("seasonplan")
        variety = seed.get("种子品种", "")
        related = [p for p in plans if variety.casefold() in (p.get("耕种方案", "").casefold())]
        return {
            "ok": True,
            "seed_variety": variety,
            "seed_date": seed.get("播种日期"),
            "claim_no": seed.get("受领号"),
            "actual_at": seed.get("实播时刻"),
            "plan_count": len(related),
            "plans": related[:5],
        }
