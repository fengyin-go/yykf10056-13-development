<template>
  <section class="sow-panel" data-testid="sow-board">
    <div class="sow-panel-head">
      <div>
        <h3 class="sow-title">可播农时视图</h3>
        <p class="sow-subtitle">
          按作物阶段呈现仍能领种的日期，逐田块办理播种受领联；已收获田不占待播名额，窗期缩短后以当前生效农时为准。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="board-reload" type="button" :disabled="loading" @click="reload">
          {{ loading ? '加载中…' : '刷新看板' }}
        </button>
        <button class="btn primary" data-testid="claim-open" type="button" @click="openClaimModal()">
          出具播种受领联
        </button>
      </div>
    </div>

    <p v-if="boardError" class="error-text" role="alert" data-testid="board-error">{{ boardError }}</p>
    <p v-if="notice" class="sow-banner" :class="notice.kind === 'ok' ? 'ok' : 'error'" role="status" data-testid="board-notice">
      {{ notice.text }}
    </p>

    <div class="stat-row sow-stats" v-if="board">
      <article class="stat-card"><span class="stat-label">生效作物阶段</span><strong class="stat-value">{{ board.summary.season_count }}</strong></article>
      <article class="stat-card"><span class="stat-label">在板田块</span><strong class="stat-value">{{ board.summary.field_count }}</strong></article>
      <article class="stat-card"><span class="stat-label">仍可领种槽位</span><strong class="stat-value claimable-num">{{ board.summary.claimable_slots }}</strong></article>
      <article class="stat-card"><span class="stat-label">已受领待开播</span><strong class="stat-value occupied-num">{{ board.summary.occupied_slots }}</strong></article>
      <article class="stat-card"><span class="stat-label">已实播槽位</span><strong class="stat-value sown-num">{{ board.summary.sown_slots }}</strong></article>
      <article class="stat-card"><span class="stat-label">已收获排除田</span><strong class="stat-value excluded-num">{{ board.summary.excluded_fields }}</strong></article>
    </div>

    <!-- 原受领号查询：窗期调整后从原单查 能登记/只能改期/需归还余种 -->
    <div class="slip-lookup" data-testid="slip-lookup-bar">
      <label class="slip-lookup-field">
        <span>按原受领号查受领联</span>
        <input v-model="slipNo" data-testid="slip-input" placeholder="例如 SL-20261214-001" @keyup.enter="lookupSlip()" />
      </label>
      <button class="btn primary" data-testid="slip-query" type="button" :disabled="slipLoading" @click="lookupSlip()">
        {{ slipLoading ? '查询中…' : '查询原联' }}
      </button>
      <div class="slip-quick">
        <button v-for="no in quickSlips" :key="no" class="link slip-quick-link" type="button" @click="lookupSlip(no)">{{ no }}</button>
      </div>
    </div>
    <p v-if="slipError" class="error-text" data-testid="slip-error">{{ slipError }}</p>

    <SlipDetailCard
      v-if="slipDetail"
      :detail="slipDetail"
      :busy="slipBusy"
      :result="slipActionResult"
      @sow="onSlipSow"
      @reschedule="onSlipReschedule"
      @return="onSlipReturn"
    />

    <!-- 窗期调整影响面 -->
    <div v-if="lastImpact.length" class="window-impact" data-testid="window-impact">
      <h4>窗期调整后的原联办理结论</h4>
      <div class="table-scroll">
        <table class="data-table">
          <thead><tr><th>受领号</th><th>田块</th><th>接单人</th><th>原申请播期</th><th>调整后结论</th><th>说明</th></tr></thead>
          <tbody>
            <tr v-for="item in lastImpact" :key="item.受领号" :data-testid="`impact-${item.受领号}`">
              <td><button class="link" type="button" @click="lookupSlip(item.受领号)">{{ item.受领号 }}</button></td>
              <td>{{ item.田块编号 }}</td>
              <td>{{ item.领种人 }}</td>
              <td>{{ item.申请播期 }}</td>
              <td><span class="tag" :class="dispositionTagClass(item.处置)">{{ item.处置文案 }}</span></td>
              <td class="impact-msg">{{ item.message }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- 按作物阶段分组的看板 -->
    <div v-if="board" class="board-groups">
      <section
        v-for="(group, gi) in board.groups"
        :key="group.group_key"
        class="board-group"
        :data-testid="`board-group-${gi}`"
      >
        <header class="board-group-head">
          <div class="board-group-title">
            <h4>{{ group.crop }} · {{ group.stage }}阶段</h4>
            <span class="season-no">{{ group.season.登记编号 }}</span>
            <span class="tag version-tag">{{ group.season.生效版本 || group.season.版本 }}</span>
            <span class="season-window">现行窗期：{{ group.season.窗口起 }} 至 {{ group.season.窗口止 }}</span>
          </div>
          <div class="page-actions">
            <button class="btn small" :data-testid="`window-open-${group.season.id}`" type="button" @click="openWindowModal(group)">
              缩短/调整窗期
            </button>
            <button class="btn small primary" :data-testid="`claim-group-${group.season.id}`" type="button" @click="openClaimModal(group)">
              为本阶段领种
            </button>
          </div>
        </header>

        <p v-if="group.season.removed_dates?.length" class="removed-note" data-testid="removed-dates">
          窗期已收窄，以下日期不再可领：
          <span v-for="d in group.season.removed_dates" :key="d" class="tag removed-tag">{{ d }}</span>
        </p>

        <div class="table-scroll">
          <table class="data-table board-table">
            <thead>
              <tr>
                <th>田块</th>
                <th>面积(亩)</th>
                <th>当前阶段</th>
                <th v-for="day in group.window_dates" :key="day" :data-testid="`board-date-head-${day}`">{{ day }}</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="field in group.fields" :key="field.田块编号" :data-testid="`board-field-${field.田块编号}`">
                <td>
                  <strong>{{ field.田块编号 }}</strong>
                  <span class="field-name">{{ field.田块名称 }}</span>
                </td>
                <td>{{ field.面积亩 }}</td>
                <td>{{ field.当前阶段 || '—' }}</td>
                <td v-for="slot in field.slots" :key="slot.date" :data-testid="`board-cell-${field.田块编号}-${slot.date}`">
                  <span class="slot-tag" :class="slotClass(slot.state)" :title="slotTitle(slot)">
                    {{ slot.state }}
                  </span>
                  <div v-if="slot.受领号" class="slot-meta">
                    <button class="link slot-no" type="button" @click="lookupSlip(slot.受领号)">{{ slot.受领号 }}</button>
                    <span v-if="slot.领种人">{{ slot.领种人 }}</span>
                    <span v-if="slot.实播用量斤 != null">实播 {{ slot.实播用量斤 }}斤</span>
                    <span v-else-if="slot.申请用量斤 != null">申领 {{ slot.申请用量斤 }}斤</span>
                  </div>
                  <button
                    v-if="slot.state === '可领种'"
                    class="link quick-claim"
                    :data-testid="`claim-quick-${field.田块编号}-${slot.date}`"
                    type="button"
                    @click="openClaimModal(group, field, slot.date)"
                  >领种</button>
                </td>
                <td>
                  <button v-if="field.active_claim" class="link" type="button" @click="lookupSlip(field.active_claim!.受领号)">
                    查原联
                  </button>
                  <span v-else class="muted">可申请</span>
                </td>
              </tr>
              <tr v-if="!group.fields.length">
                <td :colspan="group.window_dates.length + 4" class="empty-state">该作物阶段下暂无匹配田块</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div v-if="group.out_of_window_claims.length" class="out-window">
          <h5>窗期调整后落在现行窗口外的原联</h5>
          <ul>
            <li v-for="item in group.out_of_window_claims" :key="item.claim.受领号" :data-testid="`out-window-${item.claim.受领号}`">
              <button class="link" type="button" @click="lookupSlip(item.claim.受领号)">{{ item.claim.受领号 }}</button>
              ｜{{ item.claim.田块编号 }}｜{{ item.claim.领种人 }}｜原申请 {{ item.claim.申请播期 }}
              → <span class="tag" :class="dispositionTagClass(item.disposition.code)">{{ item.disposition.label }}</span>
              <span class="out-window-msg">{{ item.disposition.message }}</span>
            </li>
          </ul>
        </div>
      </section>
    </div>

    <!-- 已收获田块：明确排除，不占待播名额 -->
    <section v-if="board && board.excluded_fields.length" class="excluded-box" data-testid="excluded-fields">
      <h4>已收获田块（不占待播名额）</h4>
      <div class="table-scroll">
        <table class="data-table">
          <thead><tr><th>田块编号</th><th>田块名称</th><th>作物</th><th>当前阶段</th><th>排除原因</th></tr></thead>
          <tbody>
            <tr v-for="f in board.excluded_fields" :key="f.田块编号" :data-testid="`excluded-${f.田块编号}`">
              <td>{{ f.田块编号 }}</td><td>{{ f.田块名称 }}</td><td>{{ f.作物类型 }}</td>
              <td>{{ f.当前阶段 }}</td><td>{{ f.原因 }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <p v-if="!loading && board && !board.groups.length" class="empty-state">
      暂无已生效的播种农时，请先在「农时编排」登记并确认农时窗期。
    </p>

    <!-- 出具受领联弹窗 -->
    <div v-if="showClaim" class="modal-backdrop" data-testid="claim-modal">
      <form class="modal sow-modal" @submit.prevent="submitClaim">
        <h3>出具播种受领联（田间领种申请）</h3>
        <p class="modal-hint">新申请的播期必须落在所选农时当前生效窗期内；窗期已缩短时，15 日等被剔除日期会被拒绝。</p>
        <label class="create-field">
          <span>生效农时（作物阶段 / 当前窗期）</span>
          <select v-model="claimForm.seasonRef" data-testid="claim-season" required>
            <option value="" disabled>请选择已确认农时</option>
            <option v-for="opt in seasonOptions" :key="opt.id" :value="opt.no">
              {{ opt.label }}
            </option>
          </select>
        </label>
        <label class="create-field">
          <span>田块（仅未收获且作物匹配）</span>
          <select v-model="claimForm.fieldCode" data-testid="claim-field" required>
            <option value="" disabled>请选择田块</option>
            <option v-for="opt in fieldOptions" :key="opt.code + opt.seasonId" :value="opt.code">
              {{ opt.label }}
            </option>
          </select>
        </label>
        <div class="form-grid-2">
          <label class="create-field">
            <span>轮次</span>
            <input v-model="claimForm.round" data-testid="claim-round" list="round-options" placeholder="例如 R-20261214-冬小麦" />
            <datalist id="round-options">
              <option v-for="r in board?.rounds ?? []" :key="r" :value="r"></option>
            </datalist>
          </label>
          <label class="create-field">
            <span>领种人 / 接单人</span>
            <input v-model="claimForm.claimant" data-testid="claim-claimant" required placeholder="田间领种人姓名" />
          </label>
        </div>
        <div class="form-grid-2">
          <label class="create-field">
            <span>申请播期</span>
            <input v-model="claimForm.sowDate" type="date" data-testid="claim-date" required :list="`date-list-${claimForm.seasonRef}`" />
            <datalist :id="`date-list-${claimForm.seasonRef}`">
              <option v-for="d in selectedSeasonDates" :key="d" :value="d"></option>
            </datalist>
          </label>
          <label class="create-field">
            <span>申请用量（斤）</span>
            <input v-model="claimForm.amount" type="number" min="0" step="0.1" data-testid="claim-amount" required placeholder="例如 20" />
          </label>
        </div>
        <label class="create-field">
          <span>备注</span>
          <input v-model="claimForm.remark" data-testid="claim-remark" placeholder="可选" />
        </label>
        <p v-if="claimError" class="error-text claim-error" data-testid="claim-error">{{ claimError }}</p>
        <div class="page-actions modal-actions">
          <button class="btn" type="button" @click="showClaim = false">取消</button>
          <button class="btn primary" data-testid="claim-submit" type="submit" :disabled="claimBusy">
            {{ claimBusy ? '受理中…' : '受理并出具受领联' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 窗期调整弹窗 -->
    <div v-if="showWindow" class="modal-backdrop" data-testid="window-modal">
      <form class="modal sow-modal" @submit.prevent="submitWindow">
        <h3>缩短 / 调整农时窗期</h3>
        <p class="modal-hint">调整保存后立即升版生效；此前已出具的原联保留办理快照，并按新窗期给出处置结论。</p>
        <p class="window-current">农时：{{ windowForm.seasonName }}（{{ windowForm.seasonNo }}，当前 {{ windowForm.start }} 至 {{ windowForm.end }}）</p>
        <div class="form-grid-2">
          <label class="create-field">
            <span>新窗口起</span>
            <input v-model="windowForm.start" type="date" data-testid="window-start" required />
          </label>
          <label class="create-field">
            <span>新窗口止</span>
            <input v-model="windowForm.end" type="date" data-testid="window-end" required />
          </label>
        </div>
        <label class="create-field">
          <span>调整原因</span>
          <input v-model="windowForm.reason" data-testid="window-reason" placeholder="例如 寒潮提前，15日不再安排" />
        </label>
        <label class="create-field">
          <span>操作人</span>
          <input v-model="windowForm.operator" data-testid="window-operator" placeholder="农技员" />
        </label>
        <p v-if="windowError" class="error-text" data-testid="window-error">{{ windowError }}</p>
        <div class="page-actions modal-actions">
          <button class="btn" type="button" @click="showWindow = false">取消</button>
          <button class="btn primary" data-testid="window-submit" type="submit" :disabled="windowBusy">
            {{ windowBusy ? '调整中…' : '保存并立即生效' }}
          </button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'

import SlipDetailCard from './SlipDetailCard.vue'
import {
  adjustSeasonWindow,
  createSowClaim,
  fetchClaimByNo,
  fetchSowBoard,
  rescheduleClaim,
  returnLeftoverClaim,
  confirmSowingOnClaim,
  type BoardGroup,
  type ClaimActionResult,
  type ClaimDetail,
  type WindowAdjustResult,
} from '@/api/sow'

const loading = ref(false)
const boardError = ref('')
const board = ref<Awaited<ReturnType<typeof fetchSowBoard>> | null>(null)
const notice = ref<{ kind: 'ok' | 'error'; text: string } | null>(null)
const lastImpact = ref<NonNullable<WindowAdjustResult['impact']>>([])

const quickSlips = ['SL-20261214-001', 'SL-20261215-002', 'SL-20261214-003', 'SL-20261215-004']

async function reload() {
  loading.value = true
  boardError.value = ''
  try {
    board.value = await fetchSowBoard()
  } catch (error) {
    boardError.value = error instanceof Error ? error.message : '可播农时看板读取失败'
  } finally {
    loading.value = false
  }
}

onMounted(reload)

function slotClass(state: string): string {
  if (state === '可领种') return 'slot-claimable'
  if (state === '已受领待开播') return 'slot-occupied'
  if (state === '已实播') return 'slot-sown'
  return 'slot-other'
}

function slotTitle(slot: { state: string; 受领号?: string; 领种人?: string }): string {
  const parts = [slot.state]
  if (slot.受领号) parts.push(`受领号 ${slot.受领号}`)
  if (slot.领种人) parts.push(`接单人 ${slot.领种人}`)
  return parts.join('｜')
}

function dispositionTagClass(code: string): string {
  if (code === 'CAN_REGISTER' || code === 'SOWN') return 'tag-green'
  if (code === 'RESCHEDULE_ONLY') return 'tag-amber'
  if (code === 'RETURN_LEFTOVER') return 'tag-red'
  return 'tag-gray'
}

// ---- 原联查询与办理 ----
const slipNo = ref('')
const slipLoading = ref(false)
const slipDetail = ref<ClaimDetail | null>(null)
const slipError = ref('')
const slipBusy = ref(false)
const slipActionResult = ref<ClaimActionResult | null>(null)

async function lookupSlip(no?: string) {
  const target = (no ?? slipNo.value).trim()
  if (!target) {
    slipError.value = '请输入受领号'
    return
  }
  slipNo.value = target
  slipLoading.value = true
  slipError.value = ''
  slipActionResult.value = null
  try {
    slipDetail.value = await fetchClaimByNo(target)
  } catch (error) {
    slipDetail.value = null
    slipError.value = error instanceof Error ? error.message : '受领联查询失败'
  } finally {
    slipLoading.value = false
  }
}

async function refreshSlipAndBoard() {
  if (slipNo.value) {
    try {
      slipDetail.value = await fetchClaimByNo(slipNo.value)
    } catch {
      /* 保留旧详情 */
    }
  }
  await reload()
}

async function onSlipSow(payload: {
  date: string
  amount: string
  variety: string
  method: string
  operator: string
  retry: boolean
}) {
  if (!slipDetail.value) return
  const claim = slipDetail.value.claim
  slipBusy.value = true
  slipActionResult.value = null
  try {
    const result = await confirmSowingOnClaim(claim.id, {
      播种日期: payload.date || claim['申请播期'],
      播种量斤: payload.amount || claim['申请用量斤'],
      种子品种: payload.variety,
      播种方式: payload.method,
      经办人: payload.operator || claim['领种人'],
    })
    slipActionResult.value = result
    if (!result.ok) {
      notice.value = { kind: 'error', text: result.message }
      return
    }
    notice.value = {
      kind: 'ok',
      text: result.idempotent
        ? `重复提交已幂等处理：${result.message}`
        : result.message,
    }
    await refreshSlipAndBoard()
  } catch (error) {
    notice.value = { kind: 'error', text: error instanceof Error ? error.message : '实播提交失败' }
  } finally {
    slipBusy.value = false
  }
}

async function onSlipReschedule(payload: { date: string; reason: string }) {
  await runSlipAction(() =>
    rescheduleClaim(slipDetail.value!.claim.id, { 新播期: payload.date, 原因: payload.reason }),
  )
}

async function onSlipReturn(payload: { amount: string; reason: string }) {
  await runSlipAction(() =>
    returnLeftoverClaim(slipDetail.value!.claim.id, { 归还斤: payload.amount, 原因: payload.reason }),
  )
}

async function runSlipAction(call: () => Promise<ClaimActionResult>) {
  if (!slipDetail.value) return
  slipBusy.value = true
  slipActionResult.value = null
  try {
    const result = await call()
    slipActionResult.value = result
    notice.value = { kind: result.ok ? 'ok' : 'error', text: result.message }
    if (result.ok) await refreshSlipAndBoard()
  } catch (error) {
    notice.value = { kind: 'error', text: error instanceof Error ? error.message : '办理失败' }
  } finally {
    slipBusy.value = false
  }
}

// ---- 出具受领联 ----
const showClaim = ref(false)
const claimBusy = ref(false)
const claimError = ref('')
const claimForm = reactive({
  seasonRef: '', fieldCode: '', round: '', claimant: '', sowDate: '', amount: '', remark: '',
})

const seasonOptions = computed(() =>
  (board.value?.groups ?? []).map((g: BoardGroup) => ({
    id: g.season.id,
    no: g.season.登记编号,
    label: `${g.season.登记编号}｜${g.crop}·${g.stage}｜${g.season.窗口起} 至 ${g.season.窗口止}`,
  })),
)

const fieldOptions = computed(() => {
  const options: Array<{ code: string; label: string; seasonId: number }> = []
  for (const g of board.value?.groups ?? []) {
    for (const f of g.fields) {
      options.push({
        code: f.田块编号,
        seasonId: g.season.id,
        label: `${f.田块编号} ${f.田块名称}（${g.crop}·${g.stage}，${f.面积亩}亩）`,
      })
    }
  }
  return options
})

const selectedSeasonDates = computed<string[]>(() => {
  const group = (board.value?.groups ?? []).find((g) => g.season.登记编号 === claimForm.seasonRef)
  return group?.window_dates ?? []
})

function openClaimModal(group?: BoardGroup, field?: { 田块编号: string }, date?: string) {
  claimError.value = ''
  claimForm.seasonRef = group?.season.登记编号 ?? seasonOptions.value[0]?.no ?? ''
  claimForm.fieldCode = field?.田块编号 ?? ''
  claimForm.round = group?.season.轮次 ?? board.value?.rounds?.[0] ?? ''
  claimForm.claimant = ''
  claimForm.sowDate = date ?? selectedSeasonDates.value[0] ?? ''
  claimForm.amount = ''
  claimForm.remark = ''
  showClaim.value = true
}

async function submitClaim() {
  claimError.value = ''
  claimBusy.value = true
  try {
    const result = await createSowClaim({
      农时编号: claimForm.seasonRef,
      田块编号: claimForm.fieldCode,
      轮次: claimForm.round,
      领种人: claimForm.claimant,
      申请播期: claimForm.sowDate,
      申请用量斤: claimForm.amount,
      备注说明: claimForm.remark,
    })
    if (!result.ok) {
      claimError.value = result.message || '受领申请被拒绝'
      return
    }
    showClaim.value = false
    notice.value = { kind: 'ok', text: result.message }
    await reload()
    if (result.claim?.['受领号']) {
      slipNo.value = String(result.claim['受领号'])
      await lookupSlip()
    }
  } catch (error) {
    claimError.value = error instanceof Error ? error.message : '受领申请提交失败'
  } finally {
    claimBusy.value = false
  }
}

// ---- 窗期调整 ----
const showWindow = ref(false)
const windowBusy = ref(false)
const windowError = ref('')
const windowForm = reactive({ seasonId: 0, seasonNo: '', seasonName: '', start: '', end: '', reason: '', operator: '林禾' })

function openWindowModal(group: BoardGroup) {
  windowError.value = ''
  windowForm.seasonId = group.season.id
  windowForm.seasonNo = group.season.登记编号
  windowForm.seasonName = group.season.农时名称
  windowForm.start = group.season.窗口起
  windowForm.end = group.season.窗口止
  windowForm.reason = ''
  showWindow.value = true
}

async function submitWindow() {
  windowError.value = ''
  windowBusy.value = true
  try {
    const result = await adjustSeasonWindow(windowForm.seasonId, {
      窗口起: windowForm.start,
      窗口止: windowForm.end,
      原因: windowForm.reason,
      负责人: windowForm.operator,
    })
    if (!result.ok) {
      windowError.value = result.message || '窗期调整失败'
      return
    }
    showWindow.value = false
    lastImpact.value = result.impact ?? []
    notice.value = { kind: 'ok', text: result.message }
    await reload()
    if (slipNo.value) await lookupSlip()
  } catch (error) {
    windowError.value = error instanceof Error ? error.message : '窗期调整失败'
  } finally {
    windowBusy.value = false
  }
}
</script>
