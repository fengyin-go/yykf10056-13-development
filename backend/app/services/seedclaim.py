"""播种受领联领域服务。

一条受领联记录“哪个接单人、在哪一轮、凭哪一版生效农时、为哪块田、申领哪一天多少种子”，
播种记录凭原受领联确认实际下种后，实播日期/用量/实播时刻都回挂到这张原联；
窗期缩短后，原联通过 disposition 给出“能登记 / 只能改期 / 需归还余种”的办理结论；
同一原联二次提交实播只返回首张播种记录，不重复消耗种子。
"""
from __future__ import annotations

import json
from typing import Any

from app.services.base import BaseModuleService
from app.services.season import SeasonService
from app.sow_domain import (
    DISPOSITION_RESCHEDULE,
    crop_matches,
    disposition_for_claim,
    find_field,
    find_season,
    format_amount,
    in_window,
    is_harvested_field,
    now_iso,
    parse_amount,
    parse_date,
    window_dates,
    window_of,
)
from app.store import store


class SeedClaimService(BaseModuleService):
    MODULE = "seedclaim"
    ENTITY = "播种受领联"
    OPERATION_TERM = "出具受领联"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "受领号", "轮次", "农时编号", "农时名称", "作物类型", "作业阶段",
        "田块编号", "田块名称", "领种人", "申请播期", "申请用量斤",
        "状态", "实播日期", "实播用量斤", "实播时刻", "播种记录编号",
        "窗口版本", "受领时刻", "登记编号", "负责人", "备注说明",
    ]
    REQUIRED_FIELDS = ["受领号", "田块编号", "领种人", "申请播期"]
    STATUS_ORDER = ["待受理", "已受领", "已实播", "已改期", "已归还余种", "已撤回"]
    ACTION_RULES = {
        "确认实播": "已实播",
        "改期": "已受领",
        "申请改期": "已受领",
        "归还余种": "已归还余种",
        "退还余种": "已归还余种",
        "撤回受领": "已撤回",
        "撤回记录": "已撤回",
        "提交确认": "已受领",
    }
    NEGATIVE_ACTIONS = ["撤回受领", "撤回记录"]

    # ------------------------------------------------------------------
    # 查询：原联详情 + 处置结论
    # ------------------------------------------------------------------
    def get_claim_detail(self, claim_id: int | None = None, claim_no: str | None = None) -> dict[str, Any]:
        claim = self._find_claim(claim_id, claim_no)
        if claim is None:
            return {"ok": False, "code": "CLAIM_NOT_FOUND",
                    "message": f"播种受领联不存在：{claim_no or claim_id}"}
        season = self._season_of_claim(claim)
        field = find_field(store.rows("field"), claim.get("田块编号"))
        verdict = disposition_for_claim(claim, season, field, store.rows("harvest"))
        seed_record = self._linked_seed(claim)
        return {
            "ok": True,
            "claim": claim,
            "entry": claim,
            "disposition": verdict,
            "season": self._season_brief(season),
            "field": field,
            "seed_record": seed_record,
        }

    def _find_claim(self, claim_id: int | None = None, claim_no: str | None = None) -> dict[str, Any] | None:
        claims = store.rows(self.MODULE)
        if claim_id is not None:
            return next((row for row in claims if int(row.get("id", -1)) == int(claim_id)), None)
        if claim_no:
            target = str(claim_no).strip()
            return next(
                (row for row in claims
                 if str(row.get("受领号") or row.get("登记编号") or "").strip() == target),
                None,
            )
        return None

    def _season_of_claim(self, claim: dict[str, Any]) -> dict[str, Any] | None:
        seasons = store.rows("season")
        season = find_season(seasons, claim.get("农时编号") or claim.get("season_id"))
        if season is None and claim.get("season_id") is not None:
            season = next((row for row in seasons if row.get("id") == claim.get("season_id")), None)
        return season

    @staticmethod
    def _season_brief(season: dict[str, Any] | None) -> dict[str, Any] | None:
        if not season:
            return None
        start, end = window_of(season)
        return {
            "id": season.get("id"),
            "登记编号": season.get("登记编号"),
            "农时名称": season.get("农时名称"),
            "作物类型": season.get("作物类型"),
            "作业阶段": season.get("作业阶段"),
            "轮次": season.get("轮次"),
            "status": season.get("status"),
            "生效版本": season.get("生效版本"),
            "窗口起": start.isoformat() if start else None,
            "窗口止": end.isoformat() if end else None,
            "window_dates": window_dates(season),
        }

    def _linked_seed(self, claim: dict[str, Any]) -> dict[str, Any] | None:
        seeds = store.rows("seed")
        if claim.get("播种记录id"):
            linked = next((row for row in seeds if row.get("id") == claim.get("播种记录id")), None)
            if linked:
                return linked
        return next((row for row in seeds if str(row.get("受领号") or "") == str(claim.get("受领号") or "")), None)

    # ------------------------------------------------------------------
    # 出具受领联（领种申请受理）
    # ------------------------------------------------------------------
    def create_claim(self, values: dict[str, Any]) -> dict[str, Any]:
        with store.edit(self.MODULE):
            claim, error = self._issue_claim(values or {})
            if error:
                return {"ok": False, **error}
            return {
                "ok": True,
                "message": f"播种受领联 {claim['受领号']} 已出具，{claim.get('领种人')} 可凭原联办理实播",
                "entry": claim,
                "claim": claim,
                "disposition": disposition_for_claim(
                    claim, self._season_of_claim(claim),
                    find_field(store.rows("field"), claim.get("田块编号")),
                    store.rows("harvest"),
                ),
            }

    # 通用资源路由 POST /api/seedclaim 走这里：失败抛领域异常由统一处理器转契约。
    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        from app.errors import ServiceError

        with store.edit(self.MODULE):
            claim, error = self._issue_claim(values or {})
            if error:
                raise ServiceError(error["message"], code=error.get("code", "CLAIM_REJECTED"),
                                   status_code=error.get("status", 400))
            return claim, []

    def _issue_claim(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        claims = store.rows(self.MODULE)

        # 1) 农时必须是当前已生效版本。
        season_ref = (
            values.get("season_id")
            or values.get("农时编号")
            or values.get("season_no")
            or values.get("农时")
            or values.get("农时名称")
        )
        season = find_season(store.rows("season"), season_ref) if season_ref else None
        if season is None:
            return None, {"code": "SEASON_REQUIRED",
                          "message": "出具受领联必须指定已登记的农时（农时编号或农时id）"}
        if season.get("status") != "已确认":
            return None, {"code": "SEASON_NOT_EFFECTIVE", "status": 409,
                         "message": f"农时「{season.get('农时名称')}」当前状态为「{season.get('status')}」，"
                                    "尚未生效；新申请必须符合已经生效的农时，请先确认农时。"}

        # 2) 田块必须存在，且已收获田块不得占用待播名额。
        field_ref = values.get("田块编号") or values.get("field_code") or values.get("田块") or values.get("field_id")
        field = find_field(store.rows("field"), field_ref) if field_ref else None
        if field is None:
            return None, {"code": "FIELD_NOT_FOUND",
                         "message": f"田块不存在：{field_ref}，受领联必须登记到具体田块"}
        harvested, reason, _ = is_harvested_field(field, store.rows("harvest"))
        if harvested:
            return None, {"code": "FIELD_HARVESTED", "status": 409,
                          "message": f"田块 {field.get('田块编号')} 已收获（{reason}），不能占用待播名额"}

        # 3) 作物阶段要与农时分组一致。
        if not crop_matches(season.get("作物类型"), field.get("作物类型")):
            return None, {"code": "CROP_MISMATCH", "status": 409,
                          "message": f"田块作物「{field.get('作物类型') or '未登记'}」与农时作物"
                                     f"「{season.get('作物类型')}」不一致，不能按该作物阶段领种"}

        # 4) 申请播期必须落在“当前生效”窗期内——窗期缩短后，15 日新申请在此被拒。
        requested = parse_date(values.get("申请播期") or values.get("播期") or values.get("sow_date") or values.get("日期"))
        start, end = window_of(season)
        if requested is None:
            return None, {"code": "SOW_DATE_REQUIRED",
                          "message": "请填写申请播期（YYYY-MM-DD）"}
        if not (start and end and start <= requested <= end):
            current = f"{start.isoformat()} 至 {end.isoformat()}" if start and end else "未登记"
            history = season.get("窗口调整历史") or []
            shortened = any(str(item.get("方式")) == "缩短" for item in history)
            hint = "（农时窗期已经缩短，只承认当前生效窗期）" if shortened else ""
            return None, {"code": "DATE_OUT_OF_WINDOW", "status": 409,
                          "message": f"申请播期 {requested.isoformat()} 不在已生效农时 "
                                     f"{season.get('登记编号')} 的当前窗期 {current} 内{hint}；"
                                     "缩短窗口后提交的新申请必须符合已经生效的农时。"}

        # 5) 同一田块在同一农时轮次已有有效联单时，不重复占名额。
        field_code = str(field.get("田块编号") or field.get("登记编号"))
        season_no = str(season.get("登记编号") or "")
        for existing in claims:
            if str(existing.get("田块编号") or "") != field_code:
                continue
            same_season = str(existing.get("农时编号") or "") == season_no or existing.get("season_id") == season.get("id")
            if not same_season:
                continue
            if existing.get("status") == "已受领":
                return None, {"code": "FIELD_SLOT_OCCUPIED", "status": 409,
                              "message": f"田块 {field_code} 在本农时已有待开播受领联 "
                                         f"{existing.get('受领号')}（领种人 {existing.get('领种人')}），"
                                         "不能重复占用待播名额；如需改期请在原联上办理。",
                              "existing_claim_no": existing.get("受领号")}
            if existing.get("status") == "已实播":
                return None, {"code": "FIELD_ALREADY_SOWN", "status": 409,
                              "message": f"田块 {field_code} 已凭 {existing.get('受领号')} 实际播种，"
                                         "无需再次领种。",
                              "existing_claim_no": existing.get("受领号")}

        # 6) 编号、人员、用量与快照。
        next_id = max((int(row.get("id", 0)) for row in claims), default=0) + 1
        claim_no = str(values.get("受领号") or values.get("claim_no") or "").strip()
        if claim_no and any(str(row.get("受领号")) == claim_no for row in claims):
            return None, {"code": "CLAIM_NO_DUPLICATE", "status": 409,
                          "message": f"受领号 {claim_no} 已存在"}
        if not claim_no:
            claim_no = f"SL-{requested.strftime('%Y%m%d')}-{next_id:03d}"

        claimant = str(values.get("领种人") or values.get("接单人") or values.get("claimant") or "").strip()
        if not claimant:
            return None, {"code": "CLAIMANT_REQUIRED", "message": "请填写田间领种人（接单人）"}
        amount = parse_amount(values.get("申请用量斤") or values.get("用量斤") or values.get("amount_jin"))
        amount = format_amount(amount if amount is not None else 0)
        round_no = str(values.get("轮次") or values.get("round") or season.get("轮次")
                       or f"R-{start.strftime('%Y%m%d') if start else requested.strftime('%Y%m%d')}")
        operator = str(values.get("经办人") or values.get("负责人") or season.get("负责人") or claimant).strip()
        timestamp = now_iso()

        claim: dict[str, Any] = {
            "id": next_id,
            "status": "已受领",
            "pending": True,
            "abnormal": False,
            "受领号": claim_no,
            "登记编号": claim_no,
            "农时编号": season_no,
            "season_id": season.get("id"),
            "农时名称": season.get("农时名称"),
            "作物类型": season.get("作物类型"),
            "作业阶段": season.get("作业阶段"),
            "田块编号": field_code,
            "田块名称": field.get("田块名称") or field.get("承包农户") or "",
            "面积亩": field.get("面积亩", ""),
            "轮次": round_no,
            "领种人": claimant,
            "接单人": claimant,
            "申请播期": requested.isoformat(),
            "申请用量斤": amount,
            "发放用量斤": amount,
            "窗口起": start.isoformat() if start else None,
            "窗口止": end.isoformat() if end else None,
            "窗口版本": season.get("生效版本"),
            "受领时刻": timestamp,
            "消耗状态": "未消耗",
            "消耗份数": 0,
            "办理记录": [
                {"时刻": timestamp, "动作": "出具受领联", "办理人": operator,
                 "说明": f"凭 {season.get('生效版本')} 窗期 {start} 至 {end} 受理，申领 {amount} 斤"}
            ],
            "负责人": operator,
            "生效版本": season.get("生效版本"),
            "备注说明": str(values.get("备注说明") or values.get("remark") or ""),
        }
        claims.append(claim)
        return claim, None

    # ------------------------------------------------------------------
    # 凭原联确认实播（幂等：二次提交只回原播种记录，不重复消耗种子）
    # ------------------------------------------------------------------
    def confirm_sowing(
        self,
        *,
        claim_id: int | None = None,
        claim_no: str | None = None,
        values: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        values = values or {}
        with store.edit(self.MODULE):
            claim = self._find_claim(claim_id, claim_no or values.get("受领号"))
            if claim is None:
                return {"ok": False, "code": "CLAIM_NOT_FOUND",
                        "message": f"播种受领联不存在：{claim_no or claim_id or values.get('受领号')}"}

            # 幂等命中：响应中断后原联二次提交，直接回查首次办理结果。
            if claim.get("status") == "已实播" or claim.get("播种记录id"):
                seed_record = self._linked_seed(claim)
                return {
                    "ok": True,
                    "idempotent": True,
                    "duplicated": True,
                    "message": f"原联 {claim.get('受领号')} 已办理实播（播种记录 "
                               f"{claim.get('播种记录编号') or claim.get('播种记录id')}），"
                               "本次为中断后的重复提交，未重复生成播种记录、未消耗第二份种子",
                    "entry": claim,
                    "claim": claim,
                    "seed_record": seed_record,
                    "consumed_portions": claim.get("消耗份数", 1),
                }

            if claim.get("status") in ("已归还余种", "已撤回"):
                return {"ok": False, "code": "CLAIM_CLOSED", "status": 409,
                        "message": f"原联 {claim.get('受领号')} 状态为「{claim.get('status')}」，不能再办理实播"}

            sow_date = parse_date(
                values.get("播种日期") or values.get("实播日期")
                or values.get("实际播种日期") or claim.get("申请播期")
            )
            if sow_date is None:
                return {"ok": False, "code": "SOW_DATE_REQUIRED",
                        "message": "请填写实际播种日期（YYYY-MM-DD）"}
            amount = parse_amount(
                values.get("播种量斤") or values.get("实播用量斤")
                or values.get("实际用量") or claim.get("申请用量斤") or claim.get("发放用量斤")
            )
            if amount is None or amount <= 0:
                return {"ok": False, "code": "SOW_AMOUNT_REQUIRED",
                        "message": "请填写实际播种用量（斤，正数）"}
            amount = format_amount(amount)

            season = self._season_of_claim(claim)
            # 实播日期必须能落在现行窗期；若原申请日已被缩短剔除，先改期再登记。
            if season is not None and season.get("status") == "已确认" and not in_window(sow_date, season):
                verdict = disposition_for_claim(
                    claim, season, find_field(store.rows("field"), claim.get("田块编号")),
                    store.rows("harvest"),
                )
                if verdict["code"] == DISPOSITION_RESCHEDULE:
                    return {"ok": False, "code": "NEED_RESCHEDULE", "status": 409,
                            "message": f"实播日期 {sow_date.isoformat()} 不在现行窗期，"
                                       f"原联当前结论为「只能改期」，请先办理改期（建议 {verdict.get('suggested_date')}）"}
                if verdict["code"] == DISPOSITION_RETURN_LEFTOVER:
                    return {"ok": False, "code": "NEED_RETURN_LEFTOVER", "status": 409,
                            "message": f"原联当前结论为「需归还余种」：{verdict['message']}"}
                return {"ok": False, "code": "DATE_OUT_OF_WINDOW", "status": 409,
                        "message": f"实播日期 {sow_date.isoformat()} 不符合现行生效农时窗期"}

            db, _module, _records = store.active.get()  # type: ignore[misc]
            seed_rows = store.read(db, "seed")
            seed_id = max((int(row.get("id", 0)) for row in seed_rows), default=0) + 1
            timestamp = now_iso()
            seed_no = f"SEED-{seed_id:04d}"
            variety = str(values.get("种子品种") or values.get("品种")
                          or claim.get("种子品种") or "冬小麦")
            method = str(values.get("播种方式") or values.get("方式") or "条播")
            operator = str(values.get("经办人") or values.get("办理人")
                           or claim.get("领种人") or "田间领种人").strip()
            remark = str(values.get("备注说明") or values.get("remark") or "")

            seed_record: dict[str, Any] = {
                "id": seed_id,
                "status": "已确认",
                "pending": False,
                "abnormal": False,
                "播种日期": sow_date.isoformat(),
                "实播时刻": timestamp,
                "种子品种": variety,
                "播种量斤": amount,
                "单位": "斤",
                "播种方式": method,
                "田块编号": claim.get("田块编号"),
                "田块名称": claim.get("田块名称"),
                "受领号": claim.get("受领号"),
                "受领联id": claim.get("id"),
                "领种人": claim.get("领种人"),
                "经办人": operator,
                "登记编号": seed_no,
                "负责人": operator,
                "生效版本": claim.get("窗口版本") or (season or {}).get("生效版本") or "",
                "备注说明": remark or f"凭播种受领联 {claim.get('受领号')} 确认实际下种",
            }
            seed_rows.append(seed_record)
            db.execute(
                "UPDATE modules SET records=? WHERE name=?",
                (json.dumps(seed_rows, ensure_ascii=False), "seed"),
            )

            # 原联回挂实播事实：时刻与原受领号永久保留，窗期调整不改写。
            claim.update({
                "status": "已实播",
                "pending": False,
                "abnormal": False,
                "实播日期": sow_date.isoformat(),
                "实播用量斤": amount,
                "实播时刻": timestamp,
                "实播种子品种": variety,
                "播种记录id": seed_id,
                "播种记录编号": seed_no,
                "消耗状态": "已消耗",
                "消耗份数": 1,
                "最近办理时刻": timestamp,
            })
            records_log = list(claim.get("办理记录") or [])
            records_log.append({
                "时刻": timestamp,
                "动作": "确认实播",
                "办理人": operator,
                "播种记录编号": seed_no,
                "实播日期": sow_date.isoformat(),
                "实播用量斤": amount,
                "幂等键": idempotency_key or "",
                "说明": f"凭原受领联 {claim.get('受领号')} 登记实播 {amount} 斤",
            })
            claim["办理记录"] = records_log
            if idempotency_key:
                claim["last_idempotency_key"] = idempotency_key

            return {
                "ok": True,
                "idempotent": False,
                "duplicated": False,
                "message": f"已凭受领联 {claim.get('受领号')} 确认实播：{sow_date.isoformat()} 播种 {amount} 斤，"
                           f"生成播种记录 {seed_no}（实播时刻 {timestamp}）",
                "entry": claim,
                "claim": claim,
                "seed_record": seed_record,
                "consumed_portions": 1,
            }

    # ------------------------------------------------------------------
    # 改期 / 归还余种 / 撤回（均在原联上办理，原受领号不变）
    # ------------------------------------------------------------------
    def reschedule(self, claim_id: int, values: dict[str, Any]) -> dict[str, Any]:
        with store.edit(self.MODULE):
            claim = store.find(self.MODULE, claim_id)
            if claim is None:
                return {"ok": False, "code": "CLAIM_NOT_FOUND", "message": f"受领联 {claim_id} 不存在"}
            if claim.get("status") == "已实播":
                return {"ok": False, "code": "CLAIM_SOWN", "message": "已实播联单不能改期，实播事实按原联留存"}
            if claim.get("status") in ("已归还余种", "已撤回"):
                return {"ok": False, "code": "CLAIM_CLOSED", "message": f"原联状态为「{claim.get('status')}」"}
            new_date = parse_date(values.get("新播期") or values.get("申请播期")
                                  or values.get("播种日期") or values.get("date"))
            if new_date is None:
                return {"ok": False, "code": "DATE_REQUIRED", "message": "请填写改期后的播期（YYYY-MM-DD）"}
            season = self._season_of_claim(claim)
            if season is None or season.get("status") != "已确认" or not in_window(new_date, season):
                start, end = window_of(season or {})
                current = f"{start} 至 {end}" if start and end else "无生效窗期"
                return {"ok": False, "code": "RESCHEDULE_DATE_OUT_OF_WINDOW", "status": 409,
                        "message": f"改期日期 {new_date.isoformat()} 不在现行窗期 {current} 内"}
            timestamp = now_iso()
            old_date = claim.get("申请播期")
            claim.setdefault("原申请播期", old_date)
            claim["申请播期"] = new_date.isoformat()
            claim["改期时刻"] = timestamp
            claim["status"] = "已受领"
            claim["pending"] = True
            history = list(claim.get("改期记录") or [])
            history.append({"时刻": timestamp, "原播期": old_date, "新播期": new_date.isoformat(),
                            "原因": str(values.get("原因") or values.get("remark") or "窗期调整后改期")})
            claim["改期记录"] = history
            log = list(claim.get("办理记录") or [])
            log.append({"时刻": timestamp, "动作": "办理改期", "办理人": values.get("经办人") or claim.get("领种人"),
                        "说明": f"{old_date} → {new_date.isoformat()}，原受领号 {claim.get('受领号')} 不变"})
            claim["办理记录"] = log
            verdict = disposition_for_claim(claim, season, find_field(store.rows("field"), claim.get("田块编号")),
                                            store.rows("harvest"))
            return {"ok": True, "message": f"原联 {claim.get('受领号')} 已改期至 {new_date.isoformat()}，现在结论为「{verdict['label']}」",
                    "entry": claim, "claim": claim, "disposition": verdict}

    def return_leftover(self, claim_id: int, values: dict[str, Any]) -> dict[str, Any]:
        with store.edit(self.MODULE):
            claim = store.find(self.MODULE, claim_id)
            if claim is None:
                return {"ok": False, "code": "CLAIM_NOT_FOUND", "message": f"受领联 {claim_id} 不存在"}
            if claim.get("status") == "已实播":
                used = parse_amount(claim.get("实播用量斤")) or 0
                issued = parse_amount(claim.get("发放用量斤") or claim.get("申请用量斤")) or used
                leftover = format_amount(max(issued - used, 0))
                returned = parse_amount(values.get("归还斤") or values.get("余量斤"))
                returned = format_amount(returned if returned is not None else leftover)
                timestamp = now_iso()
                claim["归还记录"] = list(claim.get("归还记录") or []) + [
                    {"时刻": timestamp, "归还斤": returned, "原因": values.get("原因") or "实播后余种归还"}
                ]
                claim["余种归还斤"] = returned
                return {"ok": True, "message": f"原联 {claim.get('受领号')} 实播 {format_amount(used)} 斤，"
                                               f"登记归还余种 {returned} 斤（联单保持已实播）",
                        "entry": claim, "claim": claim, "returned_jin": returned}
            if claim.get("status") != "已受领":
                return {"ok": False, "code": "CLAIM_CLOSED",
                        "message": f"原联状态为「{claim.get('status')}」，无需归还余种"}
            issued = parse_amount(claim.get("发放用量斤") or claim.get("申请用量斤")) or 0
            returned = parse_amount(values.get("归还斤") or values.get("余量斤") or values.get("申请用量斤"))
            returned = format_amount(returned if returned is not None else issued)
            timestamp = now_iso()
            claim["status"] = "已归还余种"
            claim["pending"] = False
            claim["abnormal"] = False
            claim["归还时刻"] = timestamp
            claim["余种归还斤"] = returned
            claim["归还记录"] = [{"时刻": timestamp, "归还斤": returned,
                                  "原因": str(values.get("原因") or values.get("remark") or "窗期调整/田块变化，退回余种")}]
            log = list(claim.get("办理记录") or [])
            log.append({"时刻": timestamp, "动作": "归还余种", "办理人": values.get("经办人") or claim.get("领种人"),
                        "说明": f"归还种子 {returned} 斤，原受领号 {claim.get('受领号')} 作废归档，待播名额释放"})
            claim["办理记录"] = log
            return {"ok": True, "message": f"原联 {claim.get('受领号')} 已办理归还余种 {returned} 斤，待播名额已释放",
                    "entry": claim, "claim": claim, "returned_jin": returned}

    def withdraw(self, claim_id: int, values: dict[str, Any] | None = None) -> dict[str, Any]:
        with store.edit(self.MODULE):
            claim = store.find(self.MODULE, claim_id)
            if claim is None:
                return {"ok": False, "code": "CLAIM_NOT_FOUND", "message": f"受领联 {claim_id} 不存在"}
            if claim.get("status") in ("已实播",):
                return {"ok": False, "code": "CLAIM_SOWN", "message": "已实播联单不能撤回"}
            claim["status"] = "已撤回"
            claim["pending"] = False
            claim["abnormal"] = True
            claim["撤回时刻"] = now_iso()
            log = list(claim.get("办理记录") or [])
            log.append({"时刻": now_iso(), "动作": "撤回受领",
                        "说明": str((values or {}).get("remark") or "领种申请撤回，名额释放")})
            claim["办理记录"] = log
            return {"ok": True, "message": f"受领联 {claim.get('受领号')} 已撤回，待播名额释放",
                    "entry": claim, "claim": claim}

    # ------------------------------------------------------------------
    # 通用动作分派（POST /api/seedclaim/{id}/actions，带 values）
    # ------------------------------------------------------------------
    def run_action(self, entry_id: int, action: str, values: dict[str, Any] | None = None,
                  idempotency_key: str | None = None) -> tuple[dict[str, Any] | None, str]:
        values = values or {}
        if action in ("确认实播", "登记实播", "凭联实播"):
            result = self.confirm_sowing(claim_id=entry_id, values=values, idempotency_key=idempotency_key)
            return (result.get("entry"), result["message"]) if result.get("ok") else (None, result["message"])
        if action in ("改期", "申请改期", "办理改期"):
            result = self.reschedule(entry_id, values)
            return (result.get("entry"), result["message"]) if result.get("ok") else (None, result["message"])
        if action in ("归还余种", "退还余种", "归还种子"):
            result = self.return_leftover(entry_id, values)
            return (result.get("entry"), result["message"]) if result.get("ok") else (None, result["message"])
        if action in ("撤回受领", "撤回记录"):
            result = self.withdraw(entry_id, values)
            return (result.get("entry"), result["message"]) if result.get("ok") else (None, result["message"])
        return super().run_action(entry_id, action, values=values, idempotency_key=idempotency_key)

    # ------------------------------------------------------------------
    # 可播农时视图：按作物阶段分组 × 田块 × 窗期日期的可领状态
    # ------------------------------------------------------------------
    def build_board(
        self,
        *,
        crop: str | None = None,
        stage: str | None = None,
        round_no: str | None = None,
        field_code: str | None = None,
    ) -> dict[str, Any]:
        season_service = SeasonService()
        seasons = season_service.effective_seasons(sowing_only=True)
        if crop:
            seasons = [s for s in seasons if str(crop).casefold() in str(s.get("作物类型", "")).casefold()]
        if stage:
            seasons = [s for s in seasons if str(stage).casefold() in str(s.get("作业阶段", "")).casefold()]

        fields = store.rows("field")
        harvests = store.rows("harvest")
        claims = store.rows(self.MODULE)
        seeds = store.rows("seed")

        rounds = sorted({
            str(c.get("轮次")) for c in claims if c.get("轮次")
        } | {str(s.get("轮次")) for s in seasons if s.get("轮次")})

        groups: list[dict[str, Any]] = []
        claimable: list[dict[str, Any]] = []
        excluded_fields: list[dict[str, Any]] = []
        total_slots = {"可领种": 0, "已受领待开播": 0, "已实播": 0}

        for season in seasons:
            summary = season_service.board_window_summary(season)
            dates = summary["window_dates"]
            season_claims = [
                c for c in claims
                if str(c.get("农时编号") or "") == str(season.get("登记编号") or "")
                or c.get("season_id") == season.get("id")
            ]
            group_fields: list[dict[str, Any]] = []

            for field in fields:
                if not crop_matches(season.get("作物类型"), field.get("作物类型")):
                    continue
                code = str(field.get("田块编号") or field.get("登记编号"))
                if field_code and field_code.casefold() not in code.casefold() \
                        and field_code.casefold() not in str(field.get("田块名称", "")).casefold():
                    continue
                harvested, reason, harvest = is_harvested_field(field, harvests)
                if harvested:
                    excluded_fields.append({
                        "田块编号": code,
                        "田块名称": field.get("田块名称") or "",
                        "作物类型": field.get("作物类型"),
                        "当前阶段": field.get("当前阶段"),
                        "原因": reason,
                        "收获安排": harvest.get("登记编号") if harvest else None,
                        "所属作物阶段": f"{season.get('作物类型')}/{season.get('作业阶段')}",
                    })
                    continue

                field_claims = [c for c in season_claims if str(c.get("田块编号") or "") == code]
                slots = []
                available_dates: list[str] = []
                for day in dates:
                    day_claims = [
                        c for c in field_claims
                        if str(c.get("申请播期") or "") == day
                        and c.get("status") in ("已受领", "已实播")
                    ]
                    if day_claims:
                        claim = sorted(day_claims, key=lambda c: c.get("id", 0))[-1]
                        if claim.get("status") == "已实播" or claim.get("播种记录id"):
                            state = "已实播"
                            total_slots["已实播"] += 1
                            slot = {
                                "date": day, "state": state,
                                "受领号": claim.get("受领号"), "领种人": claim.get("领种人"),
                                "实播用量斤": claim.get("实播用量斤"),
                                "实播时刻": claim.get("实播时刻"),
                                "播种记录编号": claim.get("播种记录编号"),
                            }
                        else:
                            state = "已受领待开播"
                            total_slots["已受领待开播"] += 1
                            slot = {
                                "date": day, "state": state,
                                "受领号": claim.get("受领号"), "领种人": claim.get("领种人"),
                                "轮次": claim.get("轮次"), "申请用量斤": claim.get("申请用量斤"),
                                "受领时刻": claim.get("受领时刻"),
                            }
                    else:
                        state = "可领种"
                        total_slots["可领种"] += 1
                        available_dates.append(day)
                        slot = {"date": day, "state": state}
                        claimable.append({
                            "date": day,
                            "作物类型": season.get("作物类型"),
                            "作业阶段": season.get("作业阶段"),
                            "农时编号": season.get("登记编号"),
                            "农时名称": season.get("农时名称"),
                            "窗口版本": season.get("生效版本"),
                            "田块编号": code,
                            "田块名称": field.get("田块名称") or "",
                            "面积亩": field.get("面积亩", ""),
                            "轮次": season.get("轮次") or (field_claims[0].get("轮次") if field_claims else None),
                        })
                    slots.append(slot)

                active = next((c for c in reversed(field_claims) if c.get("status") == "已受领"), None)
                group_fields.append({
                    "field_id": field.get("id"),
                    "田块编号": code,
                    "田块名称": field.get("田块名称") or "",
                    "面积亩": field.get("面积亩", ""),
                    "土壤类型": field.get("土壤类型", ""),
                    "作物类型": field.get("作物类型", ""),
                    "当前阶段": field.get("当前阶段", ""),
                    "eligible": True,
                    "slots": slots,
                    "available_dates": available_dates,
                    "active_claim": self._claim_brief(active) if active else None,
                })

            out_of_window = []
            for claim in season_claims:
                planned = str(claim.get("申请播期") or "")
                if planned and planned not in dates and claim.get("status") == "已受领":
                    fld = find_field(fields, claim.get("田块编号"))
                    verdict = disposition_for_claim(claim, season, fld, harvests)
                    out_of_window.append({
                        "claim": self._claim_brief(claim),
                        "disposition": verdict,
                    })

            groups.append({
                "crop": season.get("作物类型"),
                "stage": season.get("作业阶段"),
                "group_key": f"{season.get('作物类型')}·{season.get('作业阶段')}",
                "season": {
                    "id": season.get("id"),
                    "农时名称": season.get("农时名称"),
                    "登记编号": season.get("登记编号"),
                    "status": season.get("status"),
                    "负责人": season.get("负责人"),
                    "轮次": season.get("轮次"),
                    **summary,
                },
                "window_dates": dates,
                "fields": group_fields,
                "out_of_window_claims": out_of_window,
            })

        # 去重排除田块（同一田块可能被多个分组命中时按编号去重）。
        seen_excluded: set[str] = set()
        unique_excluded = []
        for item in excluded_fields:
            key = item["田块编号"]
            if key not in seen_excluded:
                seen_excluded.add(key)
                unique_excluded.append(item)

        return {
            "ok": True,
            "generated_at": now_iso(),
            "rounds": rounds,
            "groups": groups,
            "claimable": claimable,
            "excluded_fields": unique_excluded,
            "summary": {
                "season_count": len(groups),
                "field_count": len({f["田块编号"] for g in groups for f in g["fields"]}),
                "claimable_slots": total_slots["可领种"],
                "occupied_slots": total_slots["已受领待开播"],
                "sown_slots": total_slots["已实播"],
                "excluded_fields": len(unique_excluded),
            },
        }

    @staticmethod
    def _claim_brief(claim: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": claim.get("id"),
            "受领号": claim.get("受领号"),
            "轮次": claim.get("轮次"),
            "田块编号": claim.get("田块编号"),
            "田块名称": claim.get("田块名称"),
            "领种人": claim.get("领种人"),
            "申请播期": claim.get("申请播期"),
            "申请用量斤": claim.get("申请用量斤"),
            "状态": claim.get("status"),
            "受领时刻": claim.get("受领时刻"),
        }
