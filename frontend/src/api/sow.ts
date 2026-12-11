/** 可播农时视图 / 播种受领联 专用接口封装。 */
import { request } from './client'
import type { EntryRow } from '@/data/types'

export type DispositionCode =
  | 'CAN_REGISTER'
  | 'RESCHEDULE_ONLY'
  | 'RETURN_LEFTOVER'
  | 'SOWN'
  | 'CLOSED'
  | 'SEASON_INACTIVE'

export type Disposition = {
  code: DispositionCode | string
  label: string
  can_register: boolean
  action: string
  message: string
  suggested_date?: string | null
  suggested_return_jin?: number | null
  reason?: string | null
  actual?: {
    受领号?: string
    实播日期?: string
    实播用量斤?: number
    实播时刻?: string
    播种记录编号?: string
  }
}

export type BoardSlot = {
  date: string
  state: '可领种' | '已受领待开播' | '已实播' | string
  受领号?: string
  领种人?: string
  轮次?: string
  申请用量斤?: number
  实播用量斤?: number
  实播时刻?: string
  播种记录编号?: string
  受领时刻?: string
}

export type BoardField = {
  field_id: number
  田块编号: string
  田块名称: string
  面积亩: number | string
  土壤类型: string
  作物类型: string
  当前阶段: string
  eligible: boolean
  slots: BoardSlot[]
  available_dates: string[]
  active_claim: ClaimBrief | null
}

export type ClaimBrief = {
  id: number
  受领号: string
  轮次?: string
  田块编号: string
  田块名称?: string
  领种人: string
  申请播期: string
  申请用量斤?: number
  状态: string
  受领时刻?: string
}

export type BoardSeason = {
  id: number
  农时名称: string
  登记编号: string
  status: string
  负责人?: string
  轮次?: string
  窗口起: string
  窗口止: string
  window_dates: string[]
  removed_dates: string[]
  版本?: string
  生效版本?: string
  调整次数?: number
}

export type OutOfWindowClaim = {
  claim: ClaimBrief
  disposition: Disposition
}

export type BoardGroup = {
  crop: string
  stage: string
  group_key: string
  season: BoardSeason
  window_dates: string[]
  fields: BoardField[]
  out_of_window_claims: OutOfWindowClaim[]
}

export type ExcludedField = {
  田块编号: string
  田块名称: string
  作物类型: string
  当前阶段: string
  原因: string
  收获安排?: string | null
  所属作物阶段: string
}

export type ClaimableSlot = {
  date: string
  作物类型: string
  作业阶段: string
  农时编号: string
  农时名称: string
  窗口版本?: string
  田块编号: string
  田块名称: string
  面积亩?: number | string
  轮次?: string
}

export type SowBoard = {
  ok: boolean
  generated_at: string
  rounds: string[]
  groups: BoardGroup[]
  claimable: ClaimableSlot[]
  excluded_fields: ExcludedField[]
  summary: {
    season_count: number
    field_count: number
    claimable_slots: number
    occupied_slots: number
    sown_slots: number
    excluded_fields: number
  }
}

export type ClaimDetail = {
  ok: boolean
  code?: string
  message?: string
  claim: EntryRow
  entry?: EntryRow
  disposition: Disposition
  season: (BoardSeason & { 作物类型?: string; 作业阶段?: string }) | null
  field: EntryRow | null
  seed_record: EntryRow | null
}

export type ClaimActionResult = {
  ok: boolean
  message: string
  code?: string
  entry?: EntryRow
  claim?: EntryRow
  seed_record?: EntryRow
  disposition?: Disposition
  idempotent?: boolean
  duplicated?: boolean
  consumed_portions?: number
  returned_jin?: number
}

export type WindowAdjustResult = ClaimActionResult & {
  season?: EntryRow
  impact?: Array<{
    claim_id: number
    受领号: string
    田块编号: string
    领种人: string
    申请播期: string
    状态: string
    处置: string
    处置文案: string
    message: string
    suggested_date?: string | null
  }>
}

async function parseJson<T>(response: Response): Promise<T> {
  const text = await response.text()
  if (!text) return {} as T
  return JSON.parse(text) as T
}

async function postJson<T>(path: string, body: Record<string, unknown>): Promise<T> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  return parseJson<T>(response)
}

export async function fetchSowBoard(params: Record<string, string> = {}): Promise<SowBoard> {
  const query = new URLSearchParams(params)
  const qs = query.toString()
  const response = await request(`/api/business/sowable-board${qs ? `?${qs}` : ''}`)
  if (!response.ok) throw new Error('可播农时看板读取失败')
  return parseJson<SowBoard>(response)
}

export async function fetchClaimByNo(claimNo: string): Promise<ClaimDetail> {
  const response = await request(
    `/api/business/sow-claims/by-no/${encodeURIComponent(claimNo)}`,
  )
  const data = await parseJson<ClaimDetail & { detail?: string }>(response)
  if (!response.ok || data.ok === false) {
    throw new Error(data.message || data.detail || `受领联 ${claimNo} 查询失败`)
  }
  return data
}

export function createSowClaim(values: Record<string, unknown>): Promise<ClaimActionResult> {
  return postJson('/api/business/sow-claims', values)
}

export function confirmSowingOnClaim(
  claimId: number | string,
  values: Record<string, unknown>,
): Promise<ClaimActionResult> {
  return postJson(`/api/business/sow-claims/${claimId}/confirm-sowing`, values)
}

export function confirmSowingByClaimNo(values: Record<string, unknown>): Promise<ClaimActionResult> {
  return postJson('/api/business/sowing/confirm-by-claim', values)
}

export function rescheduleClaim(
  claimId: number | string,
  values: Record<string, unknown>,
): Promise<ClaimActionResult> {
  return postJson(`/api/business/sow-claims/${claimId}/reschedule`, values)
}

export function returnLeftoverClaim(
  claimId: number | string,
  values: Record<string, unknown>,
): Promise<ClaimActionResult> {
  return postJson(`/api/business/sow-claims/${claimId}/return-leftover`, values)
}

export function adjustSeasonWindow(
  seasonId: number | string,
  values: Record<string, unknown>,
): Promise<WindowAdjustResult> {
  return postJson(`/api/business/season/${seasonId}/adjust-window`, values)
}
