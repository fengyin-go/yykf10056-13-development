<template>
  <section class="page seed-claim-page" data-testid="seedclaim-page">
    <header class="page-head">
      <div>
        <h2>播种受领联</h2>
        <p class="page-desc">
          每张受领联记录接单人、轮次、田块、作物阶段、当时生效农时窗期与申领用量；
          播种记录凭原联确认实播，窗期调整后可在原单查到能登记、只能改期或需归还余种。
        </p>
      </div>
      <div class="page-actions">
        <RouterLink class="btn primary" data-testid="claim-go-board" to="/sow-board">到可播农时看板出具受领联</RouterLink>
        <button class="btn" data-testid="claim-reload" type="button" @click="reload">刷新</button>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card"><span class="stat-label">受领联总数</span><strong class="stat-value">{{ rows.length }}</strong></article>
      <article class="stat-card"><span class="stat-label">已受领待开播</span><strong class="stat-value occupied-num">{{ countByStatus('已受领') }}</strong></article>
      <article class="stat-card"><span class="stat-label">已实播</span><strong class="stat-value sown-num">{{ countByStatus('已实播') }}</strong></article>
      <article class="stat-card"><span class="stat-label">需归还/已改期</span><strong class="stat-value excluded-num">{{ countByStatus('已归还余种') + countByStatus('已改期') }}</strong></article>
    </div>

    <form class="filter-bar" @submit.prevent="() => {}">
      <label class="filter-item">
        <span>关键词（受领号/田块/接单人）</span>
        <input v-model="keyword" data-testid="claim-keyword" placeholder="例如 SL-20261214-001 或 FIELD-A01" />
      </label>
      <label class="filter-item">
        <span>状态</span>
        <select v-model="statusFilter" data-testid="claim-status-filter">
          <option value="">全部状态</option>
          <option v-for="s in statuses" :key="s" :value="s">{{ s }}</option>
        </select>
      </label>
    </form>

    <p v-if="errorMessage" class="error-text" role="alert">{{ errorMessage }}</p>

    <div class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th>受领号</th><th>轮次</th><th>作物阶段</th><th>田块</th><th>接单人</th>
            <th>申请播期/用量</th><th>状态</th><th>实播事实（日期/用量/时刻/记录号）</th><th>窗期版本</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in filteredRows" :key="String(row.id)" :data-testid="`claim-row-${row.id}`" :data-status="String(row.status)">
            <td><strong>{{ row['受领号'] }}</strong></td>
            <td>{{ row['轮次'] ?? '—' }}</td>
            <td>{{ row['作物类型'] }}·{{ row['作业阶段'] }}</td>
            <td>{{ row['田块编号'] }}<span class="field-name">{{ row['田块名称'] }}</span></td>
            <td>{{ row['领种人'] }}</td>
            <td>{{ row['申请播期'] }}<br />{{ row['申请用量斤'] }} 斤</td>
            <td><span class="tag" :class="rowStatusClass(String(row.status))">{{ row.status }}</span></td>
            <td class="actual-cell">
              <template v-if="row['状态'] === '已实播'">
                <div>{{ row['实播日期'] }} ｜ <strong>{{ row['实播用量斤'] }}</strong> 斤</div>
                <div class="muted">{{ row['实播时刻'] }}</div>
                <div class="muted">{{ row['播种记录编号'] }}</div>
              </template>
              <span v-else class="muted">未开播</span>
            </td>
            <td>{{ row['窗口版本'] }}</td>
            <td class="row-actions">
              <button class="link" :data-testid="`claim-view-${row.id}`" type="button" @click="openDetail(row)">查原联/办理</button>
            </td>
          </tr>
          <tr v-if="!filteredRows.length">
            <td colspan="10" class="empty-state">暂无符合条件的播种受领联</td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="detail" class="modal-backdrop" data-testid="claim-detail-modal" @click.self="closeDetail">
      <div class="modal claim-detail-modal">
        <div class="modal-detail-head">
          <h3>原受领联办理</h3>
          <button class="btn ghost" data-testid="claim-detail-close" type="button" @click="closeDetail">关闭</button>
        </div>
        <p v-if="actionNotice" class="sow-banner" :class="actionNotice.kind === 'ok' ? 'ok' : 'error'">{{ actionNotice.text }}</p>
        <SlipDetailCard
          :detail="detail"
          :busy="busy"
          :result="actionResult"
          @sow="onSow"
          @reschedule="onReschedule"
          @return="onReturn"
        />
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { listEntries } from '@/api/backend-service'
import {
  confirmSowingOnClaim,
  fetchClaimByNo,
  rescheduleClaim,
  returnLeftoverClaim,
  type ClaimActionResult,
  type ClaimDetail,
} from '@/api/sow'
import { moduleMeta } from '@/data/modules'
import type { EntryRow } from '@/data/types'
import SlipDetailCard from '@/components/SlipDetailCard.vue'

const meta = moduleMeta('seedclaim')
const statuses = meta.statuses

const rows = ref<EntryRow[]>([])
const errorMessage = ref('')
const keyword = ref('')
const statusFilter = ref('')

const detail = ref<ClaimDetail | null>(null)
const busy = ref(false)
const actionResult = ref<ClaimActionResult | null>(null)
const actionNotice = ref<{ kind: 'ok' | 'error'; text: string } | null>(null)

async function reload() {
  errorMessage.value = ''
  try {
    const payload = await listEntries('seedclaim')
    rows.value = payload.items
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '受领联列表读取失败'
  }
}

onMounted(reload)

const filteredRows = computed(() => {
  const kw = keyword.value.trim().toLowerCase()
  return rows.value.filter((row) => {
    if (statusFilter.value && String(row.status) !== statusFilter.value) return false
    if (!kw) return true
    const haystack = [row['受领号'], row['田块编号'], row['田块名称'], row['领种人'], row['轮次'], row['作物类型']]
      .map((v) => String(v ?? '').toLowerCase())
      .join(' ')
    return haystack.includes(kw)
  })
})

function countByStatus(status: string): number {
  return rows.value.filter((row) => String(row.status) === status).length
}

function rowStatusClass(status: string): string {
  if (status === '已实播') return 'tag-green'
  if (status === '已受领') return 'tag-amber'
  if (status === '已归还余种' || status === '已撤回') return 'tag-red'
  return 'tag-gray'
}

async function openDetail(row: EntryRow) {
  actionNotice.value = null
  actionResult.value = null
  try {
    detail.value = await fetchClaimByNo(String(row['受领号']))
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '原联读取失败'
  }
}

function closeDetail() {
  detail.value = null
  actionResult.value = null
  actionNotice.value = null
}

async function refreshDetailAndList(no: string) {
  await reload()
  try {
    detail.value = await fetchClaimByNo(no)
  } catch {
    /* 列表已刷新 */
  }
}

async function onSow(payload: { date: string; amount: string; variety: string; method: string; operator: string }) {
  if (!detail.value) return
  const no = String(detail.value.claim['受领号'])
  busy.value = true
  actionResult.value = null
  try {
    const result = await confirmSowingOnClaim(detail.value.claim.id, {
      播种日期: payload.date || detail.value.claim['申请播期'],
      播种量斤: payload.amount || detail.value.claim['申请用量斤'],
      种子品种: payload.variety,
      播种方式: payload.method,
      经办人: payload.operator,
    })
    actionResult.value = result
    actionNotice.value = { kind: result.ok ? 'ok' : 'error', text: result.message }
    if (result.ok) await refreshDetailAndList(no)
  } catch (error) {
    actionNotice.value = { kind: 'error', text: error instanceof Error ? error.message : '实播提交失败' }
  } finally {
    busy.value = false
  }
}

async function onReschedule(payload: { date: string; reason: string }) {
  if (!detail.value) return
  const no = String(detail.value.claim['受领号'])
  busy.value = true
  actionResult.value = null
  try {
    const result = await rescheduleClaim(detail.value.claim.id, { 新播期: payload.date, 原因: payload.reason })
    actionResult.value = result
    actionNotice.value = { kind: result.ok ? 'ok' : 'error', text: result.message }
    if (result.ok) await refreshDetailAndList(no)
  } catch (error) {
    actionNotice.value = { kind: 'error', text: error instanceof Error ? error.message : '改期失败' }
  } finally {
    busy.value = false
  }
}

async function onReturn(payload: { amount: string; reason: string }) {
  if (!detail.value) return
  const no = String(detail.value.claim['受领号'])
  busy.value = true
  actionResult.value = null
  try {
    const result = await returnLeftoverClaim(detail.value.claim.id, { 归还斤: payload.amount, 原因: payload.reason })
    actionResult.value = result
    actionNotice.value = { kind: result.ok ? 'ok' : 'error', text: result.message }
    if (result.ok) await refreshDetailAndList(no)
  } catch (error) {
    actionNotice.value = { kind: 'error', text: error instanceof Error ? error.message : '归还失败' }
  } finally {
    busy.value = false
  }
}
</script>
