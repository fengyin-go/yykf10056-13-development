<template>
  <article class="slip-card" data-testid="slip-detail">
    <header class="slip-card-head">
      <div>
        <h4>播种受领联 <span class="slip-no-text" data-testid="slip-no">{{ claim['受领号'] }}</span></h4>
        <p class="slip-sub">
          {{ claim['田块编号'] }} {{ claim['田块名称'] || '' }} ｜ {{ claim['作物类型'] }}·{{ claim['作业阶段'] }}
          ｜轮次 {{ claim['轮次'] || '—' }} ｜接单人 {{ claim['领种人'] }}
        </p>
      </div>
      <div class="slip-badges">
        <span class="tag status-tag" :data-status="String(claim['状态'])">{{ claim['状态'] }}</span>
        <span class="tag disposition-badge" :class="tagClass(disposition.code)" data-testid="disposition-badge">
          {{ disposition.label }}
        </span>
      </div>
    </header>

    <p class="disposition-message" data-testid="disposition-message">{{ disposition.message }}</p>

    <dl class="slip-grid">
      <div><dt>原申请播期</dt><dd>{{ claim['申请播期'] }}</dd></div>
      <div><dt>申请/发放用量</dt><dd>{{ claim['申请用量斤'] ?? '—' }} 斤</dd></div>
      <div><dt>办理时窗期</dt><dd>{{ claim['窗口起'] }} 至 {{ claim['窗口止'] }}（{{ claim['窗口版本'] }}）</dd></div>
      <div><dt>受领时刻</dt><dd>{{ claim['受领时刻'] }}</dd></div>
      <div v-if="claim['实播日期']"><dt>实播日期</dt><dd data-testid="slip-actual-date">{{ claim['实播日期'] }}</dd></div>
      <div v-if="claim['实播用量斤'] != null"><dt>实播用量</dt><dd><strong data-testid="slip-actual-amount">{{ claim['实播用量斤'] }}</strong> 斤</dd></div>
      <div v-if="claim['实播时刻']"><dt>实播时刻</dt><dd data-testid="slip-actual-at">{{ claim['实播时刻'] }}</dd></div>
      <div v-if="claim['播种记录编号']"><dt>播种记录</dt><dd data-testid="slip-seed-no">{{ claim['播种记录编号'] }}</dd></div>
    </dl>

    <!-- 已实播：展示按原联留存的实播事实，并允许模拟响应中断后的二次提交 -->
    <div v-if="disposition.code === 'SOWN'" class="slip-actions">
      <p class="ok-text">该原联的实播日期、用量与实播时刻均关联本次受领办理，窗期调整不会改写。</p>
      <button class="btn" data-testid="slip-retry-submit" type="button" :disabled="busy" @click="emitRetry">
        {{ busy ? '提交中…' : '模拟播种响应中断，原联二次提交' }}
      </button>
    </div>

    <!-- 能登记：凭原联提交实播 -->
    <form v-else-if="disposition.code === 'CAN_REGISTER'" class="slip-form" data-testid="slip-sow-form" @submit.prevent="emitSow(false)">
      <h5>凭本联到播种记录登记实际下种</h5>
      <div class="form-grid-3">
        <label class="create-field">
          <span>实播日期</span>
          <input v-model="sow.date" type="date" data-testid="slip-sow-date" required />
        </label>
        <label class="create-field">
          <span>实播用量（斤）</span>
          <input v-model="sow.amount" type="number" min="0" step="0.1" data-testid="slip-sow-amount" required />
        </label>
        <label class="create-field">
          <span>种子品种</span>
          <input v-model="sow.variety" data-testid="slip-sow-variety" :placeholder="String(claim['实播种子品种'] || '冬小麦')" />
        </label>
        <label class="create-field">
          <span>播种方式</span>
          <input v-model="sow.method" data-testid="slip-sow-method" />
        </label>
        <label class="create-field">
          <span>经办人</span>
          <input v-model="sow.operator" data-testid="slip-sow-operator" />
        </label>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="slip-sow-submit" type="submit" :disabled="busy">
          {{ busy ? '提交中…' : '提交实播（关联原受领号）' }}
        </button>
      </div>
    </form>

    <!-- 只能改期：在原联上改到现行窗期内日期，原受领号不变 -->
    <form v-else-if="disposition.code === 'RESCHEDULE_ONLY'" class="slip-form" data-testid="slip-reschedule-form" @submit.prevent="emitReschedule">
      <h5>原联只能改期（原受领号保持不变）</h5>
      <div class="form-grid-2">
        <label class="create-field">
          <span>改期至</span>
          <input v-model="reschedule.date" type="date" data-testid="slip-reschedule-date" required />
        </label>
        <label class="create-field">
          <span>改期原因</span>
          <input v-model="reschedule.reason" data-testid="slip-reschedule-reason" placeholder="窗期缩短" />
        </label>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="slip-reschedule-submit" type="submit" :disabled="busy">办理改期</button>
      </div>
    </form>

    <!-- 需归还余种 -->
    <form v-else-if="disposition.code === 'RETURN_LEFTOVER'" class="slip-form" data-testid="slip-return-form" @submit.prevent="emitReturn">
      <h5>领种有效但窗期/田块已变化，办理归还余种</h5>
      <div class="form-grid-2">
        <label class="create-field">
          <span>归还斤数</span>
          <input v-model="returnForm.amount" type="number" min="0" step="0.1" data-testid="slip-return-amount" required />
        </label>
        <label class="create-field">
          <span>归还原因</span>
          <input v-model="returnForm.reason" data-testid="slip-return-reason" placeholder="窗期缩短/田块已收获" />
        </label>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="slip-return-submit" type="submit" :disabled="busy">登记归还余种并释放名额</button>
      </div>
    </form>

    <p v-else class="muted">该原联当前无需在线办理，可凭受领号在播种记录中留档查询。</p>

    <p v-if="result" class="slip-action-result" :class="result.ok ? 'ok-text' : 'error-text'" data-testid="slip-action-result">
      {{ result.message }}
      <span v-if="result.idempotent" class="idem-flag">（幂等：未重复消耗种子）</span>
    </p>
  </article>
</template>

<script setup lang="ts">
import { computed, reactive, watch } from 'vue'
import type { ClaimActionResult, ClaimDetail, Disposition } from '@/api/sow'

const props = defineProps<{
  detail: ClaimDetail
  busy?: boolean
  result?: ClaimActionResult | null
}>()

const emit = defineEmits<{
  (e: 'sow', payload: { date: string; amount: string; variety: string; method: string; operator: string; retry: boolean }): void
  (e: 'reschedule', payload: { date: string; reason: string }): void
  (e: 'return', payload: { amount: string; reason: string }): void
}>()

// 父组件在办理成功后会用新的详情对象替换 detail；必须保持响应式，
// 否则卡片会停留在办理前的“能登记”表单，看不到刚回挂的实播事实。
const claim = computed(() => props.detail.claim)
const disposition = computed<Disposition>(() => props.detail.disposition)

const sow = reactive({
  date: String(claim.value['申请播期'] ?? ''),
  amount: String(claim.value['申请用量斤'] ?? ''),
  variety: String(claim.value['实播种子品种'] ?? ''),
  method: '条播',
  operator: String(claim.value['领种人'] ?? ''),
})
const reschedule = reactive({ date: String(disposition.value.suggested_date ?? claim.value['申请播期'] ?? ''), reason: '窗期缩短后改期' })
const returnForm = reactive({
  amount: String(disposition.value.suggested_return_jin ?? claim.value['发放用量斤'] ?? claim.value['申请用量斤'] ?? ''),
  reason: disposition.value.reason ?? '窗期调整后归还余种',
})

// 切换查询的联单时重置表单默认值。
watch(
  () => props.detail.claim.id,
  () => {
    sow.date = String(props.detail.claim['申请播期'] ?? '')
    sow.amount = String(props.detail.claim['申请用量斤'] ?? '')
    sow.variety = String(props.detail.claim['实播种子品种'] ?? '')
    sow.operator = String(props.detail.claim['领种人'] ?? '')
    reschedule.date = String(props.detail.disposition.suggested_date ?? props.detail.claim['申请播期'] ?? '')
    returnForm.amount = String(
      props.detail.disposition.suggested_return_jin
        ?? props.detail.claim['发放用量斤']
        ?? props.detail.claim['申请用量斤']
        ?? '',
    )
  },
)

function tagClass(code: string): string {
  if (code === 'CAN_REGISTER' || code === 'SOWN') return 'tag-green'
  if (code === 'RESCHEDULE_ONLY') return 'tag-amber'
  if (code === 'RETURN_LEFTOVER') return 'tag-red'
  return 'tag-gray'
}

function emitSow(retry: boolean) {
  emit('sow', { ...sow, retry })
}

function emitRetry() {
  emit('sow', { ...sow, retry: true })
}

function emitReschedule() {
  emit('reschedule', { ...reschedule })
}

function emitReturn() {
  emit('return', { ...returnForm })
}
</script>
