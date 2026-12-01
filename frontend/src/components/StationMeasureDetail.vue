<template>
  <div class="modal-backdrop" data-testid="station-detail">
    <section class="modal wide">
      <header class="detail-head">
        <div>
          <h3>站点核对详情 · {{ detail?.站点?.站点名称 ?? '读取中…' }}</h3>
          <p class="page-desc">
            当时箱数与已确认包装规格、历史审批用量和签收状态逐项校对。
          </p>
        </div>
        <button class="btn ghost" type="button" data-testid="close-station-detail" @click="emit('close')">
          关闭
        </button>
      </header>

      <p v-if="errorMessage" class="error-text">{{ errorMessage }}</p>

      <template v-if="detail">
        <div class="detail-grid">
          <div>
            <span class="detail-label">当时箱数</span>
            <strong data-testid="station-boxes">{{ detail.当时箱数 }}{{ detail.站点?.计量单位 ?? '箱' }}</strong>
          </div>
          <div>
            <span class="detail-label">已确认包装规格</span>
            <strong data-testid="station-spec">
              {{ detail.默认包装规格 ?? '未确认（待核）' }}
            </strong>
          </div>
          <div>
            <span class="detail-label">箱→瓶换算</span>
            <strong data-testid="station-conversion">{{ conversion.converted }}</strong>
          </div>
          <div>
            <span class="detail-label">计量状态</span>
            <strong data-testid="station-measure-status">{{ detail.计量状态 }}</strong>
          </div>          <div>
            <span class="detail-label">新版现存 / 有效承诺</span>
            <strong>
              {{ detail.新版现存数量 ?? '—' }} 瓶 / {{ detail.有效承诺瓶数 }} 瓶
            </strong>
          </div>
          <div>
            <span class="detail-label">可发放量</span>
            <strong data-testid="station-available">{{ detail.可发放量 }} 瓶</strong>
          </div>
          <div>
            <span class="detail-label">计入可发放</span>
            <strong>{{ detail.计入可发放 ? '是' : '否' }}</strong>
          </div>
        </div>

        <p v-if="detail.待核说明" class="pending-note" data-testid="station-pending-note">
          {{ detail.待核说明 }}：保留原数量 {{ detail.原箱数 }}{{ detail.站点?.计量单位 ?? '箱' }}，暂不进入新计量可发放量。
        </p>

        <div class="detail-actions">
          <label class="inline-field">
            <span>经办人</span>
            <input v-model="operator" data-testid="station-operator" />
          </label>
          <button class="btn" type="button" data-testid="station-migrate" @click="migrate">
            重试迁移计量
          </button>
          <label class="inline-field">
            <span>补备案规格</span>
            <input v-model="spec" placeholder="如 12瓶/箱" data-testid="station-spec-input" />
          </label>
          <label class="inline-field">
            <span>每箱瓶数</span>
            <input v-model="perBox" type="number" min="1" data-testid="station-per-box" />
          </label>
          <button class="btn primary" type="button" data-testid="station-file-spec" @click="fileSpec">
            备案规格
          </button>
        </div>
        <p v-if="actionMessage" class="action-note" data-testid="station-action-message">{{ actionMessage }}</p>

        <h4 class="detail-section">历史审批用量（按当时规格换算）</h4>
        <table class="data-table compact">
          <thead>
            <tr>
              <th>调配单</th><th>批次号</th><th>原箱数</th><th>当时规格</th>
              <th>换算瓶数</th><th>签收状态</th><th>确认经办人</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in detail.历史审批用量.明细" :key="row.id" :data-testid="`usage-${row.id}`">
              <td>{{ row.id }}</td>
              <td>{{ row.批次号 ?? '—' }}</td>
              <td>{{ row.原箱数 ?? '—' }}</td>
              <td>{{ row.包装规格快照 ?? '—' }}</td>
              <td>{{ row.换算瓶数 }}</td>
              <td>{{ row.签收状态 ?? row.调配状态 }}</td>
              <td>{{ row.确认经办人 ?? '—' }}</td>
            </tr>
            <tr v-if="!detail.历史审批用量.明细.length">
              <td colspan="7" class="empty-state">暂无审批用量</td>
            </tr>
          </tbody>
        </table>

        <h4 class="detail-section">历史签收（实际确认经办人只读）</h4>
        <table class="data-table compact">
          <thead>
            <tr>
              <th>调配单</th><th>批次号</th><th>原箱数</th><th>当时规格</th>
              <th>确认瓶数</th><th>确认经办人</th><th>签收时间</th><th>签收状态</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in detail.历史签收" :key="row.id" :data-testid="`signoff-${row.id}`">
              <td>{{ row.id }}</td>
              <td>{{ row.批次号 ?? '—' }}</td>
              <td>{{ row.原箱数 ?? '—' }}</td>
              <td>{{ row.确认时规格 ?? row.包装规格快照 ?? '—' }}</td>
              <td>{{ row.确认瓶数 ?? '—' }}</td>
              <td>{{ row.确认经办人 ?? '—' }}</td>
              <td>{{ row.签收时间 ?? '—' }}</td>
              <td>{{ row.签收状态 }}</td>
            </tr>
            <tr v-if="!detail.历史签收.length">
              <td colspan="8" class="empty-state">暂无历史签收</td>
            </tr>
          </tbody>
        </table>

        <h4 class="detail-section">正在签收</h4>
        <table class="data-table compact">
          <thead>
            <tr><th>调配单</th><th>批次号</th><th>原箱数</th><th>当时规格</th><th>签收状态</th></tr>
          </thead>
          <tbody>
            <tr v-for="row in detail.正在签收" :key="row.id">
              <td>{{ row.id }}</td>
              <td>{{ row.批次号 ?? '—' }}</td>
              <td>{{ row.原箱数 ?? '—' }}</td>
              <td>{{ row.包装规格快照 ?? '—' }}</td>
              <td>{{ row.签收状态 }}</td>
            </tr>
            <tr v-if="!detail.正在签收.length">
              <td colspan="5" class="empty-state">暂无</td>
            </tr>
          </tbody>
        </table>
      </template>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  fileStationSpec,
  loadStationDetail,
  migrateStation,
  type StationDetail,
} from '@/api/measure-service'
import { describeConversion } from '@/domain/measure'

const props = defineProps<{ stationId: number }>()
const emit = defineEmits<{ (event: 'close'): void; (event: 'refresh'): void }>()

const detail = ref<StationDetail | null>(null)
const errorMessage = ref('')
const actionMessage = ref('')
const operator = ref('物资中心值班员')
const spec = ref('12瓶/箱')
const perBox = ref(12)

const conversion = computed(() =>
  describeConversion({
    原箱数: detail.value?.原箱数 ?? 0,
    计量单位: String(detail.value?.站点?.计量单位 ?? '箱'),
    每箱数量: detail.value?.每箱数量 ?? null,
    新版现存数量: detail.value?.新版现存数量 ?? null,
    迁移状态: detail.value?.计量状态 ?? '未迁移',
    计入可发放: detail.value?.计入可发放 ?? false,
    待核说明: detail.value?.待核说明 ?? '',
  }),
)

async function load() {
  errorMessage.value = ''
  try {
    detail.value = await loadStationDetail(props.stationId)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '站点核对详情读取失败'
  }
}

async function migrate() {
  actionMessage.value = ''
  try {
    const result = await migrateStation(props.stationId, operator.value)
    actionMessage.value = String(result.message ?? '')
    await load()
    emit('refresh')
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '迁移失败'
  }
}

async function fileSpec() {
  actionMessage.value = ''
  try {
    const result = await fileStationSpec(
      props.stationId,
      spec.value,
      Number(perBox.value),
    )
    actionMessage.value = String(result.message ?? '')
    await load()
    emit('refresh')
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '规格备案失败'
  }
}

onMounted(load)
</script>

<style scoped>
.modal.wide { width: min(960px, 100%); }
.detail-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
.detail-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(160px, 1fr)); gap: 10px; margin: 12px 0; }
.detail-grid > div { background: #f8fafc; border: 1px solid var(--border); border-radius: 8px; padding: 8px 10px; }
.detail-label { display: block; font-size: 12px; color: var(--muted); margin-bottom: 4px; }
.pending-note { background: #fff7e6; border: 1px solid #f5c26b; border-radius: 6px; padding: 8px 10px; font-size: 13px; color: #8a5a00; }
.action-note { font-size: 13px; color: #1f6feb; }
.detail-actions { display: flex; flex-wrap: wrap; gap: 10px; align-items: flex-end; margin: 10px 0; }
.inline-field span { display: block; font-size: 12px; color: var(--muted); }
.inline-field input { border: 1px solid var(--border); border-radius: 6px; padding: 6px 8px; }
.detail-section { margin: 16px 0 8px; }
.data-table.compact th, .data-table.compact td { padding: 5px 8px; }
</style>
