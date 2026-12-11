<template>
  <section class="claim-sowing-panel" data-testid="claim-sowing-panel">
    <header class="sow-panel-head">
      <div>
        <h3 class="sow-title">凭播种受领联确认实播</h3>
        <p class="sow-subtitle">
          播种记录凭原受领联确认实际下种：实播日期与播种量关联当时的受领办理，并保留实播时刻与原受领号；
          播种响应中断后用原联二次提交只会回查首张播种记录，不重复消耗种子。
        </p>
      </div>
    </header>

    <div class="slip-lookup" data-testid="seed-claim-lookup-bar">
      <label class="slip-lookup-field">
        <span>播种受领号</span>
        <input v-model="claimNo" data-testid="seed-claim-input" placeholder="持原联输入受领号，例如 SL-20261214-001" @keyup.enter="lookup()" />
      </label>
      <button class="btn primary" data-testid="seed-claim-query" type="button" :disabled="loading" @click="lookup()">
        {{ loading ? '查询中…' : '查原联并办理实播' }}
      </button>
      <div class="slip-quick">
        <button v-for="no in quickSlips" :key="no" class="link slip-quick-link" type="button" @click="lookup(no)">{{ no }}</button>
      </div>
    </div>

    <p v-if="error" class="error-text" role="alert" data-testid="seed-claim-error">{{ error }}</p>
    <p v-if="notice" class="sow-banner" :class="notice.kind === 'ok' ? 'ok' : 'error'" role="status" data-testid="seed-claim-notice">
      {{ notice.text }}
    </p>

    <SlipDetailCard
      v-if="detail"
      :detail="detail"
      :busy="busy"
      :result="actionResult"
      @sow="onSow"
      @reschedule="onReschedule"
      @return="onReturn"
    />

    <p v-else-if="!loading && !error" class="panel-hint" data-testid="seed-claim-hint">
      可在「可播农时看板」出具受领联；已存在的样例原联：SL-20261214-001（14日待开播）、
      SL-20261214-003（14日已实播20斤）、SL-20261215-002（只能改期）、SL-20261215-004（需归还余种）。
    </p>
  </section>
</template>

<script setup lang="ts">
import { ref } from 'vue'

import SlipDetailCard from './SlipDetailCard.vue'
import {
  confirmSowingByClaimNo,
  fetchClaimByNo,
  rescheduleClaim,
  returnLeftoverClaim,
  type ClaimActionResult,
  type ClaimDetail,
} from '@/api/sow'

const quickSlips = ['SL-20261214-001', 'SL-20261214-003', 'SL-20261215-002', 'SL-20261215-004']

const claimNo = ref('')
const loading = ref(false)
const busy = ref(false)
const error = ref('')
const notice = ref<{ kind: 'ok' | 'error'; text: string } | null>(null)
const detail = ref<ClaimDetail | null>(null)
const actionResult = ref<ClaimActionResult | null>(null)

async function lookup(no?: string) {
  const target = (no ?? claimNo.value).trim()
  if (!target) {
    error.value = '请输入播种受领号'
    return
  }
  claimNo.value = target
  loading.value = true
  error.value = ''
  actionResult.value = null
  try {
    detail.value = await fetchClaimByNo(target)
  } catch (e) {
    detail.value = null
    error.value = e instanceof Error ? e.message : '受领联查询失败'
  } finally {
    loading.value = false
  }
}

async function refresh() {
  if (claimNo.value) {
    try {
      detail.value = await fetchClaimByNo(claimNo.value)
    } catch {
      /* 保留当前卡片 */
    }
  }
}

async function onSow(payload: {
  date: string
  amount: string
  variety: string
  method: string
  operator: string
}) {
  if (!detail.value) return
  busy.value = true
  actionResult.value = null
  try {
    const result = await confirmSowingByClaimNo({
      受领号: claimNo.value,
      播种日期: payload.date || detail.value.claim['申请播期'],
      播种量斤: payload.amount || detail.value.claim['申请用量斤'],
      种子品种: payload.variety,
      播种方式: payload.method,
      经办人: payload.operator,
    })
    actionResult.value = result
    notice.value = {
      kind: result.ok ? 'ok' : 'error',
      text: result.ok && result.idempotent ? `原联二次提交已幂等处理：${result.message}` : result.message,
    }
    if (result.ok) await refresh()
  } catch (e) {
    notice.value = { kind: 'error', text: e instanceof Error ? e.message : '实播提交失败' }
  } finally {
    busy.value = false
  }
}

async function onReschedule(payload: { date: string; reason: string }) {
  if (!detail.value) return
  busy.value = true
  actionResult.value = null
  try {
    const result = await rescheduleClaim(detail.value.claim.id, { 新播期: payload.date, 原因: payload.reason })
    actionResult.value = result
    notice.value = { kind: result.ok ? 'ok' : 'error', text: result.message }
    if (result.ok) await refresh()
  } catch (e) {
    notice.value = { kind: 'error', text: e instanceof Error ? e.message : '改期失败' }
  } finally {
    busy.value = false
  }
}

async function onReturn(payload: { amount: string; reason: string }) {
  if (!detail.value) return
  busy.value = true
  actionResult.value = null
  try {
    const result = await returnLeftoverClaim(detail.value.claim.id, { 归还斤: payload.amount, 原因: payload.reason })
    actionResult.value = result
    notice.value = { kind: result.ok ? 'ok' : 'error', text: result.message }
    if (result.ok) await refresh()
  } catch (e) {
    notice.value = { kind: 'error', text: e instanceof Error ? e.message : '归还失败' }
  } finally {
    busy.value = false
  }
}
</script>
