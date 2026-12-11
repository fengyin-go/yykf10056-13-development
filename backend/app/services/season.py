"""农时编排领域服务：字段、状态和动作来自业务配置，窗期调整与可播视图规则在此扩展。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.sow_domain import (
    disposition_for_claim,
    find_field,
    now_iso,
    parse_date,
    window_dates,
    window_of,
)
from app.store import store


class SeasonService(BaseModuleService):
    MODULE = "season"
    ENTITY = "农时"
    OPERATION_TERM = "确认农时"
    ACTION_HOLD = None
    LIST_FIELDS = ["农时名称", "起止日期", "作物类型", "作业阶段", "窗口起", "窗口止", "生效版本", "登记编号", "负责人", "备注说明"]
    REQUIRED_FIELDS = ["农时名称", "起止日期", "作物类型"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认农时": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    # ---- 窗期读取 -------------------------------------------------------
    @staticmethod
    def current_window(season: dict[str, Any]) -> tuple[str | None, str | None]:
        start, end = window_of(season)
        return (start.isoformat() if start else None, end.isoformat() if end else None)

    def effective_seasons(self, *, sowing_only: bool = False) -> list[dict[str, Any]]:
        rows = [row for row in store.rows(self.MODULE) if row.get("status") == "已确认"]
        if sowing_only:
            def is_sowing(row: dict[str, Any]) -> bool:
                text = f"{row.get('作业阶段', '')}{row.get('农时名称', '')}"
                return "播" in text
            rows = [row for row in rows if is_sowing(row)]
        return sorted(rows, key=lambda row: str(row.get("窗口起") or row.get("起止日期") or ""))

    # ---- 窗期缩短/调整 --------------------------------------------------
    def adjust_window(self, season_id: int, values: dict[str, Any]) -> dict[str, Any]:
        """调整已生效农时的起止窗期并升版本；调整后立即成为“已经生效的农时”。

        同时重算所有未办结受领联的处置（能登记/只能改期/需归还余种），
        供原联查询与农时看板使用。历史窗期写入“窗口调整历史”，不覆盖办理快照。
        """
        with store.edit(self.MODULE):
            season = store.find(self.MODULE, season_id)
            if season is None:
                return {"ok": False, "code": "SEASON_NOT_FOUND",
                        "message": f"农时 {season_id} 不存在或已归档"}
            old_start, old_end = window_of(season)
            new_start = parse_date(values.get("窗口起") or values.get("开始日期") or values.get("start"))
            new_end = parse_date(values.get("窗口止") or values.get("结束日期") or values.get("end"))
            raw_range = values.get("起止日期")
            if raw_range:
                parsed_start, parsed_end = window_of({"起止日期": raw_range})
                new_start = new_start or parsed_start
                new_end = new_end or parsed_end
            if not new_start and old_start:
                new_start = old_start
            if not new_end and old_end:
                new_end = old_end
            if not new_start or not new_end:
                return {"ok": False, "code": "WINDOW_DATE_REQUIRED",
                        "message": "调整窗期必须给出有效的起止日期（YYYY-MM-DD）"}
            if new_start > new_end:
                return {"ok": False, "code": "WINDOW_RANGE_INVALID",
                        "message": f"窗期起始 {new_start} 晚于结束 {new_end}"}

            reason = str(values.get("原因") or values.get("remark") or values.get("备注") or "").strip()
            operator = str(values.get("负责人") or values.get("经办人") or season.get("负责人") or "农技员").strip()
            history = list(season.get("窗口调整历史") or [])
            history.append({
                "时刻": now_iso(),
                "操作人": operator,
                "原窗期": f"{old_start.isoformat() if old_start else ''} 至 {old_end.isoformat() if old_end else ''}",
                "新窗期": f"{new_start.isoformat()} 至 {new_end.isoformat()}",
                "原因": reason,
                "方式": "缩短" if (old_start and old_end and (new_start > old_start or new_end < old_end)) else "调整",
            })
            version = self._bump_version(season.get("生效版本"), history)
            season["窗口起"] = new_start.isoformat()
            season["窗口止"] = new_end.isoformat()
            season["起止日期"] = f"{new_start.isoformat()} 至 {new_end.isoformat()}"
            season["生效版本"] = version
            season["窗口调整历史"] = history
            season["负责人"] = operator
            season["pending"] = False
            season["abnormal"] = False

            impact = self._window_impact(season)
            return {
                "ok": True,
                "message": f"农时「{season.get('农时名称')}」窗期已调整为 {new_start} 至 {new_end}，版本 {version} 即时生效",
                "season": season,
                "impact": impact,
            }

    @staticmethod
    def _bump_version(current: Any, history: list[dict[str, Any]]) -> str:
        text = str(current or "").strip()
        digits = ""
        if text:
            import re
            match = re.search(r"(\d+)\s*$", text)
            if match:
                return f"V{int(match[1]) + 1}"
        return f"V{len(history) + 1}"

    def _window_impact(self, season: dict[str, Any]) -> list[dict[str, Any]]:
        """对本农时名下所有受领联重算窗期调整后的处置。"""
        claims = [
            claim for claim in store.rows("seedclaim")
            if str(claim.get("农时编号") or "") == str(season.get("登记编号") or "")
            or claim.get("season_id") == season.get("id")
        ]
        fields = store.rows("field")
        harvests = store.rows("harvest")
        result = []
        for claim in claims:
            field = find_field(fields, claim.get("田块编号"))
            verdict = disposition_for_claim(claim, season, field, harvests)
            result.append({
                "claim_id": claim.get("id"),
                "受领号": claim.get("受领号"),
                "田块编号": claim.get("田块编号"),
                "领种人": claim.get("领种人"),
                "申请播期": claim.get("申请播期"),
                "状态": claim.get("status"),
                "处置": verdict["code"],
                "处置文案": verdict["label"],
                "message": verdict["message"],
                "suggested_date": verdict.get("suggested_date"),
            })
        return result

    def window_impact(self, season_id: int) -> dict[str, Any]:
        season = store.find(self.MODULE, season_id)
        if season is None:
            return {"ok": False, "error": f"农时 {season_id} 不存在"}
        return {"ok": True, "season": season, "impact": self._window_impact(season),
                "window_dates": window_dates(season)}

    # ---- 通用动作路由兼容：带 values 的窗期调整 -------------------------
    def run_action(self, entry_id: int, action: str, values: dict[str, Any] | None = None,
                   idempotency_key: str | None = None) -> tuple[dict[str, Any] | None, str]:
        if action in ("缩短窗口", "调整窗期", "收窄窗期", "调整农时窗期"):
            result = self.adjust_window(entry_id, values or {})
            if result.get("ok"):
                return result["season"], result["message"]
            return None, result.get("message", "窗期调整失败")
        return super().run_action(entry_id, action, values=values, idempotency_key=idempotency_key)

    # ---- 看板辅助（供业务路由调用）-------------------------------------
    def board_window_summary(self, season: dict[str, Any]) -> dict[str, Any]:
        start, end = self.current_window(season)
        history = season.get("窗口调整历史") or []
        removed: list[str] = []
        if history:
            last = history[-1]
            old_text = str(last.get("原窗期") or "")
            import re
            old_days = re.findall(r"\d{4}-\d{1,2}-\d{1,2}", old_text)
            current = set(window_dates(season))
            for day in old_days:
                iso = parse_date(day)
                key = iso.isoformat() if iso else day
                if key not in current and key not in removed:
                    removed.append(key)
        return {
            "窗口起": start,
            "窗口止": end,
            "window_dates": window_dates(season),
            "removed_dates": removed,
            "版本": season.get("生效版本"),
            "调整次数": len(history),
        }
