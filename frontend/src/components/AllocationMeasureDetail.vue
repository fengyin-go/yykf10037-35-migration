<template>
  <div class="modal-backdrop" data-testid="allocation-detail">
    <section class="modal wide">
      <header class="detail-head">
        <div>
          <h3>调配单回查 · #{{ allocId }}</h3>
          <p class="page-desc">原箱数、当时包装规格和实际确认经办人按当时值只读展示，不被新规格改写。</p>
        </div>
        <button class="btn ghost" type="button" data-testid="close-alloc-detail" @click="emit('close')">
          关闭
        </button>
      </header>

      <p v-if="errorMessage" class="error-text">{{ errorMessage }}</p>

      <template v-if="detail">
        <div class="detail-grid">
          <div>
            <span class="detail-label">物资 / 批次</span>
            <strong>{{ detail['物资名称'] }} / {{ detail['批次号'] ?? '—' }}</strong>
          </div>
          <div>
            <span class="detail-label">原箱数</span>
            <strong data-testid="alloc-boxes">{{ historical.boxes }}</strong>
          </div>
          <div>
            <span class="detail-label">调配数量</span>
            <strong>{{ detail['调配数量'] }}{{ detail['计量单位'] ?? '' }}</strong>
          </div>
          <div>
            <span class="detail-label">当时包装规格</span>
            <strong data-testid="alloc-spec">{{ historical.spec }}</strong>
          </div>
          <div>
            <span class="detail-label">实际确认经办人</span>
            <strong data-testid="alloc-operator">{{ detail['实际确认经办人'] ?? '—' }}</strong>
          </div>
          <div>
            <span class="detail-label">签收状态</span>
            <strong data-testid="alloc-sign-status">{{ detail['签收状态'] }}</strong>
          </div>
          <div>
            <span class="detail-label">确认瓶数</span>
            <strong>{{ detail['确认瓶数'] ?? '—' }}</strong>
          </div>
          <div>
            <span class="detail-label">回查改写</span>
            <strong>{{ detail['是否按新规格改写'] ? '是' : '否' }}</strong>
          </div>
        </div>

        <p class="pending-note">{{ detail['回查说明'] }}</p>

        <h4 class="detail-section">历史审批用量（同站、按当时规格）</h4>
        <table class="data-table compact">
          <thead>
            <tr><th>调配单</th><th>批次号</th><th>原箱数</th><th>当时规格</th><th>换算瓶数</th><th>调配状态</th><th>签收状态</th><th>确认经办人</th></tr>
          </thead>
          <tbody>
            <tr v-for="row in detail['历史审批用量'].明细" :key="row.id">
              <td>{{ row.id }}</td>
              <td>{{ row.批次号 ?? '—' }}</td>
              <td>{{ row.原箱数 ?? '—' }}</td>
              <td>{{ row.包装规格快照 ?? '—' }}</td>
              <td>{{ row.换算瓶数 }}</td>
              <td>{{ row.调配状态 }}</td>
              <td>{{ row.签收状态 ?? '—' }}</td>
              <td>{{ row.确认经办人 ?? '—' }}</td>
            </tr>
          </tbody>
        </table>

        <h4 class="detail-section">审批记录</h4>
        <ul class="log-list">
          <li v-for="(log, index) in detail['审批记录']" :key="index">
            {{ log.时间 }} · {{ log.动作 }} · {{ log.经办人 }} · {{ log.说明 }}
          </li>
          <li v-if="!detail['审批记录'].length" class="muted">暂无审批记录</li>
        </ul>
      </template>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { loadAllocationDetail } from '@/api/measure-service'
import { describeHistoricalAllocation } from '@/domain/measure'

const props = defineProps<{ allocId: number }>()
const emit = defineEmits<{ (event: 'close'): void }>()

type Detail = Record<string, any> & {
  历史审批用量: { 合计瓶数: number; 明细: Array<Record<string, any>> }
  审批记录: Array<Record<string, any>>
}

const detail = ref<Detail | null>(null)
const errorMessage = ref('')

const historical = computed(() =>
  describeHistoricalAllocation({
    原箱数: detail.value?.['原箱数'],
    调配数量: detail.value?.['调配数量'],
    计量单位: detail.value?.['计量单位'],
    当时包装规格: detail.value?.['当时包装规格'],
    确认时规格: detail.value?.['确认时规格'],
  }),
)

onMounted(async () => {
  try {
    detail.value = (await loadAllocationDetail(props.allocId)) as Detail
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '调配单回查失败'
  }
})
</script>

<style scoped>
.modal.wide { width: min(960px, 100%); }
.detail-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
.detail-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(160px, 1fr)); gap: 10px; margin: 12px 0; }
.detail-grid > div { background: #f8fafc; border: 1px solid var(--border); border-radius: 8px; padding: 8px 10px; }
.detail-label { display: block; font-size: 12px; color: var(--muted); margin-bottom: 4px; }
.pending-note { background: #eef6ff; border: 1px solid #b6d4fe; border-radius: 6px; padding: 8px 10px; font-size: 13px; color: #1e429f; }
.detail-section { margin: 16px 0 8px; }
.log-list { margin: 0; padding-left: 18px; font-size: 13px; }
.muted { color: var(--muted); }
.data-table.compact th, .data-table.compact td { padding: 5px 8px; }
</style>
