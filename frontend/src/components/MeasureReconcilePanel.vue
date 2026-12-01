<template>
  <article class="slip-panel" data-testid="slip-panel">
    <header class="slip-head">
      <div>
        <h4>计量核对联 · {{ slip?.编号 ?? '读取中…' }}</h4>
        <p class="page-desc">
          同一张联单办理旧箱单签收与新瓶单审批，交接中继续确认有效承诺。
        </p>
      </div>
      <span class="slip-state" data-testid="slip-state">{{ slip?.状态 ?? '—' }}</span>
    </header>

    <p v-if="errorMessage" class="error-text">{{ errorMessage }}</p>

    <template v-if="slip">
      <div class="slip-grid">
        <div class="slip-card">
          <span class="detail-label">旧箱单（#{{ slip.旧箱单 }}）</span>
          <strong>
            {{ oldSummary.boxes }} · {{ oldSummary.spec }}
          </strong>
          <p class="muted">签收状态：{{ oldSummary.status }}</p>
        </div>
        <div class="slip-card">
          <span class="detail-label">新瓶单（#{{ slip.新瓶单 }}）</span>
          <strong>{{ execution?.申请瓶数 ?? '—' }} 瓶</strong>
          <p class="muted">状态：{{ newSummary.status }}</p>
        </div>
        <div class="slip-card">
          <span class="detail-label">两站可发放量</span>
          <strong data-testid="slip-available">{{ slip.可发放量 }} 瓶</strong>
          <p class="muted">有效承诺 {{ slip.有效承诺瓶数 }} 瓶</p>
        </div>
        <div class="slip-card">
          <span class="detail-label">70瓶申请执行条件</span>
          <strong data-testid="slip-exec-condition">{{ execution?.可执行时间 ?? '—' }}</strong>
          <p class="muted">
            {{ execution?.是否充足 ? `充足，建议 ${describeSources(execution?.建议来源)}` : `短缺 ${execution?.短缺数量 ?? 0} 瓶` }}
          </p>
        </div>
      </div>

      <table class="data-table compact">
        <thead>
          <tr><th>站点</th><th>原箱数</th><th>已确认规格</th><th>换算瓶数</th><th>承诺瓶数</th><th>可发放量</th></tr>
        </thead>
        <tbody>
          <tr v-for="item in slip.站点计量" :key="item.站点ID" :data-testid="`slip-station-${item.站点ID}`">
            <td>{{ item.站点 }}</td>
            <td>{{ item.原箱数 }}{{ item.计量单位 }}</td>
            <td>{{ item.默认包装规格 ?? '待核' }}</td>
            <td>{{ item.新版现存数量 ?? '—' }}</td>
            <td>{{ item.承诺瓶数合计 }}</td>
            <td>{{ item.可发放量 }}</td>
          </tr>
        </tbody>
      </table>

      <div class="slip-actions">
        <label class="inline-field">
          <span>经办人</span>
          <input v-model="operator" data-testid="slip-operator" />
        </label>
        <button class="btn" type="button" data-testid="slip-signoff" @click="signoff">办理旧箱单签收</button>
        <button class="btn" type="button" data-testid="slip-approve" @click="approve">办理新瓶单审批</button>
        <button class="btn primary" type="button" data-testid="slip-handover" @click="handover">交接确认有效承诺</button>
      </div>
      <p v-if="actionMessage" class="action-note" data-testid="slip-action-message">{{ actionMessage }}</p>

      <h5 class="detail-section">交接记录</h5>
      <ul class="log-list">
        <li v-for="(log, index) in slip.交接记录 ?? []" :key="index">
          {{ log.时间 }} · {{ log.经办人 }} · 有效承诺 {{ log.有效承诺瓶数 }} 瓶
        </li>
        <li v-if="!(slip.交接记录 ?? []).length" class="muted">尚未交接确认</li>
      </ul>
    </template>
  </article>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  approveOnSlip,
  handoverOnSlip,
  loadReconcileSlip,
  signoffOnSlip,
  type SlipDetail,
} from '@/api/measure-service'
import { describeSources } from '@/domain/measure'

const props = defineProps<{ slipId: number }>()
const emit = defineEmits<{ (event: 'refresh'): void }>()

const slip = ref<SlipDetail | null>(null)
const errorMessage = ref('')
const actionMessage = ref('')
const operator = ref('调配班值班员')

const execution = computed(() => slip.value?.新瓶单执行核对 ?? null)

const oldSummary = computed(() => {
  const old = slip.value?.旧箱单详情 as Record<string, any> | null | undefined
  if (!old) return { boxes: '—', spec: '—', status: '—' }
  return {
    boxes: `原箱数 ${old.原箱数 ?? '—'}${old.计量单位 ?? '箱'}`,
    spec: `当时规格 ${old.包装规格快照 ?? '未记录'}`,
    status: old.签收状态 ?? old.status ?? '—',
  }
})

const newSummary = computed(() => {
  const fresh = slip.value?.新瓶单详情 as Record<string, any> | null | undefined
  return { status: fresh?.status ?? '—' }
})

async function load() {
  errorMessage.value = ''
  try {
    slip.value = await loadReconcileSlip(props.slipId)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '计量核对联读取失败'
  }
}

async function run(action: 'signoff' | 'approve' | 'handover') {
  actionMessage.value = ''
  try {
    const handler = { signoff: signoffOnSlip, approve: approveOnSlip, handover: handoverOnSlip }[action]
    const result = await handler(props.slipId, operator.value)
    actionMessage.value = String(result.message ?? '')
    await load()
    emit('refresh')
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '核对联办理失败'
  }
}

function signoff() { void run('signoff') }
function approve() { void run('approve') }
function handover() { void run('handover') }

onMounted(load)
</script>

<style scoped>
.slip-panel { background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 14px 16px; margin-top: 16px; }
.slip-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
.slip-state { background: #eef6ff; color: #1e429f; border-radius: 999px; padding: 2px 10px; font-size: 12px; }
.slip-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 10px; margin: 10px 0 14px; }
.slip-card { background: #f8fafc; border: 1px solid var(--border); border-radius: 8px; padding: 8px 10px; }
.detail-label { display: block; font-size: 12px; color: var(--muted); margin-bottom: 4px; }
.muted { color: var(--muted); font-size: 12px; }
.slip-actions { display: flex; flex-wrap: wrap; gap: 10px; align-items: flex-end; margin: 10px 0; }
.inline-field span { display: block; font-size: 12px; color: var(--muted); }
.inline-field input { border: 1px solid var(--border); border-radius: 6px; padding: 6px 8px; }
.action-note { font-size: 13px; color: #1f6feb; }
.detail-section { margin: 14px 0 6px; }
.log-list { margin: 0; padding-left: 18px; font-size: 13px; }
.data-table.compact th, .data-table.compact td { padding: 5px 8px; }
</style>
