"""可播农时与播种受领联的纯领域规则。

这里只放不依赖 Web/存储的判定：
- 农时窗期解析（兼容“2026-12-14 至 2026-12-15”、单个日期、显式起止字段）；
- 田块是否已收获（田块阶段或已确认的收获安排）；
- 窗期调整后，一张“领种有效但还没开播”的原联应当如何处置：
  能登记实播 / 只能改期 / 需归还余种。
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any, Iterable

# 处置码与界面文案、接口契约共用同一套词表。
DISPOSITION_CAN_REGISTER = "CAN_REGISTER"
DISPOSITION_RESCHEDULE = "RESCHEDULE_ONLY"
DISPOSITION_RETURN_LEFTOVER = "RETURN_LEFTOVER"
DISPOSITION_SOWN = "SOWN"
DISPOSITION_CLOSED = "CLOSED"
DISPOSITION_SEASON_INACTIVE = "SEASON_INACTIVE"

DISPOSITION_LABELS = {
    DISPOSITION_CAN_REGISTER: "能登记",
    DISPOSITION_RESCHEDULE: "只能改期",
    DISPOSITION_RETURN_LEFTOVER: "需归还余种",
    DISPOSITION_SOWN: "已实播",
    DISPOSITION_CLOSED: "已办结",
    DISPOSITION_SEASON_INACTIVE: "农时已失效",
}

_ACTIVE_CLAIM_STATUS = "已受领"
# 仍占用“田块×农时”待播名额的联单状态；已实播也算占用（已完成播种），
# 但看板上呈现为“已实播”而不是“可领种”。
OCCUPYING_STATUSES = {"已受领", "已实播"}
TERMINAL_CLAIM_STATUSES = {"已归还余种", "已撤回"}


def parse_date(value: Any) -> date | None:
    """宽容解析业务日期：ISO、2026/12/14、2026年12月14日、12月14日。"""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    match = re.search(
        r"(\d{4})\s*[-/年.]\s*(\d{1,2})\s*[-/月.]\s*(\d{1,2})", text
    )
    if match:
        try:
            return date(int(match[1]), int(match[2]), int(match[3]))
        except ValueError:
            return None
    match = re.fullmatch(r"\s*(\d{1,2})\s*[月\-/]\s*(\d{1,2})\s*日?\s*", text)
    if match:
        try:
            return date(date.today().year, int(match[1]), int(match[2]))
        except ValueError:
            return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def iso_day(value: Any) -> str | None:
    parsed = parse_date(value)
    return parsed.isoformat() if parsed else None


def now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


def parse_amount(value: Any) -> float | None:
    """从 '20'、20、'20斤'、'约 28.5 斤' 中取用量数值。"""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if value is None:
        return None
    match = re.search(r"-?\d+(?:\.\d+)?", str(value).replace(",", ""))
    return float(match.group()) if match else None


def format_amount(value: float | int | None) -> int | float | None:
    if value is None:
        return None
    return int(value) if float(value).is_integer() else round(float(value), 2)


def window_of(season: dict[str, Any]) -> tuple[date | None, date | None]:
    """取农时当前生效窗期 [起, 止]；显式字段优先，其次解析“起止日期”文本。"""
    start = parse_date(season.get("窗口起") or season.get("窗口开始"))
    end = parse_date(season.get("窗口止") or season.get("窗口结束"))

    raw = season.get("起止日期")
    tokens: list[date] = []
    if isinstance(raw, (list, tuple)):
        tokens = [d for d in (parse_date(item) for item in raw) if d]
    elif isinstance(raw, str):
        found = re.findall(
            r"\d{4}\s*[-/年.]\s*\d{1,2}\s*[-/月.]\s*\d{1,2}"
            r"|\d{1,2}\s*月\s*\d{1,2}\s*日?",
            raw,
        )
        tokens = [d for d in (parse_date(token) for token in found) if d]
    if tokens:
        start = start or tokens[0]
        end = end or tokens[-1]
    if start and not end:
        end = start
    return start, end


def window_dates(season: dict[str, Any]) -> list[str]:
    start, end = window_of(season)
    if not start or not end:
        return []
    days = []
    cursor = start
    while cursor <= end:
        days.append(cursor.isoformat())
        cursor += timedelta(days=1)
    return days


def in_window(day: Any, season: dict[str, Any]) -> bool:
    target = parse_date(day)
    start, end = window_of(season)
    return bool(target and start and end and start <= target <= end)


def normalize_code(value: Any) -> str:
    return str(value or "").strip().casefold()


def crop_matches(season_crop: Any, field_crop: Any) -> bool:
    """作物匹配：全等或任一方包含另一方（'冬小麦' 对 '冬小麦·济麦22'）。"""
    left = normalize_code(season_crop)
    right = normalize_code(field_crop)
    if not left or not right:
        return True  # 田块未登记作物时不在此环节误杀，由看板分组保留
    return left == right or left in right or right in left


def is_harvested_field(
    field: dict[str, Any] | None, harvest_rows: Iterable[dict[str, Any]]
) -> tuple[bool, str | None, dict[str, Any] | None]:
    """已收获判定：田块阶段写明“收获”，或存在同田块且已确认的收获安排。"""
    if not field:
        return False, None, None
    stage = str(field.get("当前阶段") or field.get("田块状态") or "")
    if "收获" in stage:
        return True, f"田块当前阶段为「{stage}」，已收获田块不占待播名额", None
    code = normalize_code(field.get("田块编号") or field.get("登记编号"))
    for harvest in harvest_rows:
        if harvest.get("status") in ("已撤回", "草稿"):
            continue
        ref = normalize_code(
            harvest.get("田块编号")
            or harvest.get("影响田块")
            or harvest.get("登记编号")
        )
        if code and ref and (code == ref or code in ref or ref in code):
            if harvest.get("status") == "已确认":
                return (
                    True,
                    f"已有已确认收获安排 {harvest.get('登记编号') or harvest.get('id')}",
                    harvest,
                )
    return False, None, None


def find_season(seasons: Iterable[dict[str, Any]], ref: Any) -> dict[str, Any] | None:
    """按 season id、登记编号、农时编号或农时名称解析农时。"""
    if ref is None or str(ref).strip() == "":
        return None
    text = str(ref).strip()
    if text.isdigit():
        for season in seasons:
            if int(season.get("id", -1)) == int(text):
                return season
    target = normalize_code(text)
    for season in seasons:
        candidates = [
            season.get("登记编号"),
            season.get("农时编号"),
            season.get("农时名称"),
            str(season.get("id", "")),
        ]
        if any(normalize_code(c) == target for c in candidates):
            return season
    # 容错：编号互相包含
    for season in seasons:
        for key in ("登记编号", "农时编号", "农时名称"):
            value = normalize_code(season.get(key))
            if value and (target in value or value in target):
                return season
    return None


def find_field(fields: Iterable[dict[str, Any]], ref: Any) -> dict[str, Any] | None:
    if ref is None or str(ref).strip() == "":
        return None
    text = str(ref).strip()
    if text.isdigit():
        for field in fields:
            if int(field.get("id", -1)) == int(text):
                return field
    target = normalize_code(text)
    for field in fields:
        candidates = [field.get("田块编号"), field.get("登记编号"), field.get("田块名称")]
        if any(normalize_code(c) == target for c in candidates):
            return field
    for field in fields:
        for key in ("田块编号", "登记编号", "田块名称"):
            value = normalize_code(field.get(key))
            if value and (target in value or value in target):
                return field
    return None


def suggest_date(season: dict[str, Any], planned: date | None) -> str | None:
    """窗期内距离原申请播期最近的可改期日期。"""
    days = [parse_date(d) for d in window_dates(season)]
    days = [d for d in days if d]
    if not days:
        return None
    if planned is None:
        return days[0].isoformat()
    return min(days, key=lambda d: abs((d - planned).days)).isoformat()


def disposition_for_claim(
    claim: dict[str, Any],
    season: dict[str, Any] | None,
    field: dict[str, Any] | None,
    harvest_rows: Iterable[dict[str, Any]],
) -> dict[str, Any]:
    """计算原联在当前数据（窗期可能已缩短）下的办理处置。

    返回 code/label 以及给前端/接单人的动作提示。已实播联单直接回查实播事实，
    窗期调整永不改写已下种记录的实播时刻与原受领号。
    """
    if claim.get("status") == "已实播" or claim.get("播种记录id") or claim.get("实播时刻"):
        return {
            "code": DISPOSITION_SOWN,
            "label": DISPOSITION_LABELS[DISPOSITION_SOWN],
            "can_register": False,
            "action": "query_sowing",
            "message": "该原联已凭单实际下种，实播日期、用量与实播时刻均按原受领号留存。",
            "actual": {
                "受领号": claim.get("受领号"),
                "实播日期": claim.get("实播日期"),
                "实播用量斤": claim.get("实播用量斤"),
                "实播时刻": claim.get("实播时刻"),
                "播种记录编号": claim.get("播种记录编号"),
            },
        }
    if claim.get("status") in TERMINAL_CLAIM_STATUSES:
        code = DISPOSITION_CLOSED if claim.get("status") == "已撤回" else DISPOSITION_RETURN_LEFTOVER
        return {
            "code": code,
            "label": claim.get("status") or DISPOSITION_LABELS[DISPOSITION_CLOSED],
            "can_register": False,
            "action": "none",
            "message": f"原联状态为「{claim.get('status')}」，不再办理实播。",
        }

    planned = parse_date(claim.get("申请播期"))
    harvested, reason, _ = is_harvested_field(field, harvest_rows)

    if season is None or season.get("status") != "已确认":
        return {
            "code": DISPOSITION_SEASON_INACTIVE,
            "label": DISPOSITION_LABELS[DISPOSITION_SEASON_INACTIVE],
            "can_register": False,
            "action": "reapply",
            "message": "原联对应的农时已不是生效版本，需按现行农时重新申领或退还余种。",
        }

    if planned and in_window(planned, season):
        return {
            "code": DISPOSITION_CAN_REGISTER,
            "label": DISPOSITION_LABELS[DISPOSITION_CAN_REGISTER],
            "can_register": True,
            "action": "confirm_sowing",
            "suggested_sow_date": planned.isoformat(),
            "message": (
                f"原申请播期 {planned.isoformat()} 仍在现行窗期 "
                f"{window_of(season)[0]} 至 {window_of(season)[1]} 内，"
                "持原联即可在播种记录登记实播（日期与用量关联本受领办理）。"
            ),
        }

    suggested = suggest_date(season, planned)
    if harvested:
        issued = format_amount(parse_amount(claim.get("发放用量斤") or claim.get("申请用量斤")))
        return {
            "code": DISPOSITION_RETURN_LEFTOVER,
            "label": DISPOSITION_LABELS[DISPOSITION_RETURN_LEFTOVER],
            "can_register": False,
            "action": "return_leftover",
            "suggested_return_jin": issued,
            "reason": reason,
            "message": (
                f"原申请播期 {claim.get('申请播期')} 已不在缩短后的窗期内，"
                f"且田块已收获（{reason}），不能再占待播名额；已领种子 {issued} 斤应办理归还余种。"
            ),
        }

    return {
        "code": DISPOSITION_RESCHEDULE,
        "label": DISPOSITION_LABELS[DISPOSITION_RESCHEDULE],
        "can_register": False,
        "action": "reschedule",
        "suggested_date": suggested,
        "message": (
            f"原申请播期 {claim.get('申请播期')} 已不在现行窗期 "
            f"{window_of(season)[0]} 至 {window_of(season)[1]} 内；"
            f"窗期内仍可播，建议改期至 {suggested}，原受领号保持不变。"
        ),
    }
