"""跨模块业务链路 API：串联多个农事领域服务。

可播农时视图、播种受领联出具/查询/实播确认/改期/归还，以及农时窗期缩短
都在本路由层分派到 app.services 中的领域服务；路由层不写业务判断。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, HTTPException, Query

from app.services import SERVICES

router = APIRouter(prefix="/api/business", tags=["跨模块业务"])


def _service(key: str):
    svc = SERVICES.get(key)
    if not svc:
        raise HTTPException(500, f"{key} 服务未就绪")
    return svc


def _unpack_body(payload: dict[str, Any] | None) -> tuple[dict[str, Any], str | None]:
    """同时接受扁平字段与 {"values": {...}} 两种请求体。"""
    payload = payload or {}
    idem = payload.get("idempotency_key")
    if isinstance(payload.get("values"), dict):
        values = dict(payload["values"])
        for key, value in payload.items():
            if key not in ("values", "idempotency_key") and key not in values:
                values[key] = value
        idem = idem or values.get("idempotency_key")
        return values, idem
    return dict(payload), idem


# ---------------------------------------------------------------------
# 既有跨模块查询
# ---------------------------------------------------------------------
@router.get("/field-soil/{field_id}")
def field_to_soil(field_id: int):
    """地块登记 → 土壤检测匹配"""
    svc = SERVICES.get("field")
    if not svc:
        raise HTTPException(500, "field 服务未就绪")
    result = svc.match_soil_data(field_id)
    if not result.get("ok"):
        raise HTTPException(404, result.get("error", "匹配失败"))
    return result


@router.get("/field-water/{field_id}")
def field_water_sources(field_id: int):
    """地块 → 灌溉水源匹配"""
    svc = SERVICES.get("field")
    if not svc:
        raise HTTPException(500, "field 服务未就绪")
    result = svc.match_water_sources(field_id)
    if not result.get("ok"):
        raise HTTPException(404, result.get("error", "匹配失败"))
    return result


@router.get("/seed-seaplan/{seed_id}")
def seed_to_seasonplan(seed_id: int):
    """种子选型 → 种植计划关联"""
    svc = SERVICES.get("seed")
    if not svc:
        raise HTTPException(500, "seed 服务未就绪")
    result = svc.relate_seasonplan(seed_id)
    if not result.get("ok"):
        raise HTTPException(404, result.get("error", "关联失败"))
    return result


@router.get("/fertilize-quality/{fertilize_id}")
def fertilize_to_quality(fertilize_id: int):
    """施肥执行 → 质检建议"""
    svc = SERVICES.get("fertilize")
    if not svc:
        raise HTTPException(500, "fertilize 服务未就绪")
    result = svc.suggest_quality_check(fertilize_id)
    if not result.get("ok"):
        raise HTTPException(404, result.get("error", "生成失败"))
    return result


@router.get("/pesticide-quality/{pesticide_id}")
def pesticide_to_quality(pesticide_id: int):
    """农药喷洒 → 药残检测建议"""
    svc = SERVICES.get("pesticide")
    if not svc:
        raise HTTPException(500, "pesticide 服务未就绪")
    result = svc.suggest_residue_check(pesticide_id)
    if not result.get("ok"):
        raise HTTPException(404, result.get("error", "生成失败"))
    return result


@router.get("/harvest-storage/{harvest_id}")
def harvest_to_storage(harvest_id: int):
    """收割完成 → 仓储入库建议"""
    svc = SERVICES.get("harvest")
    if not svc:
        raise HTTPException(500, "harvest 服务未就绪")
    result = svc.to_storage_entry(harvest_id)
    if not result.get("ok"):
        raise HTTPException(404, result.get("error", "生成失败"))
    return result


@router.get("/drying-quality/{batch_id}")
def drying_to_quality(batch_id: int):
    """烘干完成 → 水分质检建议"""
    svc = SERVICES.get("drying")
    if not svc:
        raise HTTPException(500, "drying 服务未就绪")
    result = svc.suggest_moisture_check(batch_id)
    if not result.get("ok"):
        raise HTTPException(404, result.get("error", "生成失败"))
    return result


@router.get("/task-machine/{task_id}")
def task_to_machine(task_id: int):
    """任务调度 → 农机调配"""
    svc = SERVICES.get("task")
    if not svc:
        raise HTTPException(500, "task 服务未就绪")
    result = svc.match_machine(task_id)
    if not result.get("ok"):
        raise HTTPException(404, result.get("error", "匹配失败"))
    return result


@router.get("/change-hold-plan")
def change_hold_plan():
    """变更签收 → 种植计划 action_hold 阻塞检查"""
    svc = SERVICES.get("change")
    if not svc:
        raise HTTPException(500, "change 服务未就绪")
    return svc.check_hold_plan()


@router.get("/progress-dashboard")
def progress_dashboard():
    """进度看板 → 汇总所有模块状态"""
    svc = SERVICES.get("progress")
    if not svc:
        raise HTTPException(500, "progress 服务未就绪")
    return svc.aggregate_all_modules()


@router.get("/handover-freeze")
def handover_freeze():
    """农事交接 → 冻结未完成项"""
    svc = SERVICES.get("handover")
    if not svc:
        raise HTTPException(500, "handover 服务未就绪")
    return svc.freeze_incomplete()


# ---------------------------------------------------------------------
# 可播农时视图
# ---------------------------------------------------------------------
@router.get("/sowable-board")
def sowable_board(
    crop: str | None = Query(default=None),
    stage: str | None = Query(default=None),
    round_no: str | None = Query(default=None),
    field_code: str | None = Query(default=None),
):
    """可播农时视图：按作物阶段分组，逐田块逐日期呈现仍能领种的状态。

    已收获田块进入 excluded_fields，不占待播名额；窗期缩短后，
    已移除日期只出现在 season.removed_dates / out_of_window_claims 中。
    """
    svc = _service("seedclaim")
    return svc.build_board(crop=crop, stage=stage, round_no=round_no, field_code=field_code)


# ---------------------------------------------------------------------
# 播种受领联：出具 / 查询
# ---------------------------------------------------------------------
@router.post("/sow-claims")
def create_sow_claim(payload: dict[str, Any] = Body(default_factory=dict)):
    """田间领种人提交领种申请，校验现行生效农时窗期后出具播种受领联。"""
    svc = _service("seedclaim")
    values, _idem = _unpack_body(payload)
    return svc.create_claim(values)


@router.get("/sow-claims/by-no/{claim_no}")
def get_sow_claim_by_no(claim_no: str):
    """凭原受领号查询原联：窗期调整后的处置结论 + 关联实播事实（含实播量）。"""
    svc = _service("seedclaim")
    result = svc.get_claim_detail(claim_no=claim_no)
    if not result.get("ok"):
        raise HTTPException(404, result.get("message", "受领联不存在"))
    return result


@router.get("/sow-claims/{claim_ref}")
def get_sow_claim(claim_ref: str):
    """查询受领联：路径参数既可以是数字 id，也可以直接传原受领号。"""
    svc = _service("seedclaim")
    if str(claim_ref).isdigit():
        result = svc.get_claim_detail(claim_id=int(claim_ref))
    else:
        result = svc.get_claim_detail(claim_no=claim_ref)
    if not result.get("ok"):
        raise HTTPException(404, result.get("message", "受领联不存在"))
    return result


@router.get("/seed-claims/by-no/{claim_no}")
def get_seed_claim_by_no_alias(claim_no: str):
    """受领号查询的同义路径，便于播种记录页按原联反查。"""
    return get_sow_claim_by_no(claim_no)


# ---------------------------------------------------------------------
# 凭受领联在播种记录确认实播（幂等）
# ---------------------------------------------------------------------
@router.post("/sow-claims/{claim_id}/confirm-sowing")
def confirm_sowing_on_claim(claim_id: int, payload: dict[str, Any] = Body(default_factory=dict)):
    """持原联提交实播：实播日期/用量关联本次受领办理，二次提交不重复消耗种子。"""
    svc = _service("seedclaim")
    values, idem = _unpack_body(payload)
    return svc.confirm_sowing(claim_id=claim_id, values=values, idempotency_key=idem)


@router.post("/sowing/confirm-by-claim")
def confirm_sowing_by_claim_no(payload: dict[str, Any] = Body(default_factory=dict)):
    """播种记录页入口：直接凭受领号确认实际下种。"""
    seed_svc = _service("seed")
    values, idem = _unpack_body(payload)
    values.setdefault("idempotency_key", idem)
    return seed_svc.confirm_by_claim(values)


@router.post("/sow-claims/{claim_id}/reschedule")
def reschedule_sow_claim(claim_id: int, payload: dict[str, Any] = Body(default_factory=dict)):
    """窗期缩短后只能改期：在原联上改到现行窗期内日期，原受领号不变。"""
    svc = _service("seedclaim")
    values, _idem = _unpack_body(payload)
    return svc.reschedule(claim_id, values)


@router.post("/sow-claims/{claim_id}/return-leftover")
def return_leftover_claim(claim_id: int, payload: dict[str, Any] = Body(default_factory=dict)):
    """窗期/田块变化后需归还余种：登记归还斤并释放待播名额。"""
    svc = _service("seedclaim")
    values, _idem = _unpack_body(payload)
    return svc.return_leftover(claim_id, values)


@router.post("/sow-claims/{claim_id}/withdraw")
def withdraw_sow_claim(claim_id: int, payload: dict[str, Any] = Body(default_factory=dict)):
    svc = _service("seedclaim")
    values, _idem = _unpack_body(payload)
    return svc.withdraw(claim_id, values)


# ---------------------------------------------------------------------
# 农时窗期调整（缩短）与影响面
# ---------------------------------------------------------------------
@router.post("/season/{season_id}/adjust-window")
def adjust_season_window(season_id: int, payload: dict[str, Any] = Body(default_factory=dict)):
    """缩短/调整农时窗期并升版本，调整后即时生效，同时给出原联处置影响。"""
    svc = _service("season")
    values, _idem = _unpack_body(payload)
    result = svc.adjust_window(season_id, values)
    if not result.get("ok"):
        # 规则拒绝沿用统一 {ok:false,...} 契约（HTTP 200），与资源动作接口一致。
        return result
    return result


@router.get("/season/{season_id}/window-impact")
def season_window_impact(season_id: int):
    """查看一次窗期调整对各原联的处置影响（能登记/只能改期/需归还余种）。"""
    svc = _service("season")
    result = svc.window_impact(season_id)
    if not result.get("ok"):
        raise HTTPException(404, result.get("error", "农时不存在"))
    return result
