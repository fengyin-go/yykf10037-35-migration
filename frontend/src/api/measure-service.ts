import { request } from './client'
import type { EntryRow } from '@/data/types'

/** 计量核对接口：与后端 app/services/measure.py 的返回结构保持一致。 */

export type PackageSpec = {
  规格: string
  每箱数量: number
  确认状态?: string
  来源?: string
}

export type Commitments = {
  id: number
  批次号?: string | null
  调配数量?: number
  计量单位?: string | null
  包装规格快照?: string | null
  承诺瓶数: number | null
  调配状态?: string
  签收状态?: string
}

export type StationMeasure = {
  站点ID: number
  站点: string
  物资名称: string
  原箱数: number
  原数量: number
  计量单位: string
  已确认包装规格: PackageSpec[]
  默认包装规格: string | null
  每箱数量: number | null
  规格确认状态: string
  迁移状态: string
  新版现存数量: number | null
  有效承诺: Commitments[]
  承诺瓶数合计: number
  可发放量: number
  计入可发放: boolean
  待核说明: string
  迁移次数?: number
}

export type StationMeasuresResult = {
  物资名称: string
  可用储量: number
  可发放量: number
  站点明细: StationMeasure[]
  待核站点: Array<{
    站点: string
    原数量: number
    计量单位: string
    待核说明: string
  }>
}

export type SignedRecord = {
  id: number
  批次号?: string | null
  原箱数?: number | null
  调配数量?: number | null
  计量单位?: string | null
  包装规格快照?: string | null
  确认时规格?: string | null
  确认瓶数?: number | null
  确认经办人?: string | null
  签收时间?: string | null
  签收状态?: string
  换算瓶数?: number | null
  调配状态?: string
}

export type StationDetail = {
  站点: EntryRow
  站点ID: number
  物资名称: string
  计量状态: string
  原箱数: number
  当时箱数: number
  已确认包装规格: PackageSpec[]
  默认包装规格: string | null
  每箱数量: number | null
  新版现存数量: number | null
  有效承诺瓶数: number
  可发放量: number
  计入可发放: boolean
  待核说明: string
  迁移记录: Record<string, unknown> | null
  备案记录: Array<Record<string, unknown>>
  历史审批用量: { 合计瓶数: number; 明细: SignedRecord[] }
  历史签收: SignedRecord[]
  正在签收: SignedRecord[]
  调配记录: EntryRow[]
  核对联: ReconcileSlip[]
}

export type ExecutionResult = {
  ok: boolean
  调配单: number
  申请瓶数: number
  可用储量: number
  是否充足: boolean
  短缺数量: number
  建议来源: Array<{
    站点: string
    原箱数: number
    每箱数量: number | null
    换算瓶数: number | null
    承诺瓶数: number
    可发放量: number
    建议取用瓶数: number
  }>
  待核站点: Array<{ 站点: string; 原数量: number; 待核说明: string }>
  站点换算: Array<{
    站点: string
    原箱数: number
    每箱数量: number | null
    换算瓶数: number | null
    承诺瓶数: number
    可发放量: number
    计入可发放: boolean
  }>
  执行条件: string
  可执行时间: string
}

export type ReconcileSlip = {
  id: number
  编号: string
  物资名称: string
  旧箱单: number
  新瓶单: number
  站点: string[]
  状态: string
  最后交接人?: string
  签收记录?: Array<Record<string, unknown>>
  审批记录?: Array<Record<string, unknown>>
  交接记录?: Array<Record<string, unknown>>
}

export type SlipDetail = ReconcileSlip & {
  旧箱单详情: Record<string, unknown> | null
  新瓶单详情: Record<string, unknown> | null
  站点计量: StationMeasure[]
  可发放量: number
  有效承诺: Commitments[]
  有效承诺瓶数: number
  新瓶单执行核对: ExecutionResult | null
}

async function expectOk(response: Response, message: string) {
  if (!response.ok) throw new Error(message)
  return await response.json()
}

export async function listStationMeasures(material = '饮用水'): Promise<StationMeasuresResult> {
  const response = await request(`/api/measure/stations?material_name=${encodeURIComponent(material)}`)
  return await expectOk(response, '计量可发放量读取失败')
}

export async function loadStationDetail(stationId: number): Promise<StationDetail> {
  const response = await request(`/api/measure/stations/${stationId}`)
  return await expectOk(response, '站点核对详情读取失败')
}

export async function migrateStation(stationId: number, operator = '物资中心值班员') {
  const response = await request(`/api/measure/stations/${stationId}/migrate`, {
    method: 'POST',
    body: JSON.stringify({ operator }),
  })
  return await response.json()
}

export async function fileStationSpec(
  stationId: number,
  spec: string,
  perBox: number,
  batch?: string,
) {
  const response = await request(`/api/measure/stations/${stationId}/file-spec`, {
    method: 'POST',
    body: JSON.stringify({ spec, per_box: perBox, batch }),
  })
  return await response.json()
}

export async function loadAllocationDetail(allocId: number) {
  const response = await request(`/api/measure/allocations/${allocId}`)
  return await expectOk(response, '调配单回查失败')
}

export async function loadAllocationExecution(allocId: number): Promise<ExecutionResult> {
  const response = await request(`/api/measure/allocations/${allocId}/execution`)
  return await expectOk(response, '申请执行条件读取失败')
}

export async function listReconcileSlips(): Promise<{ items: ReconcileSlip[]; total: number }> {
  const response = await request('/api/measure/reconcile-slips')
  return await expectOk(response, '计量核对联读取失败')
}

export async function loadReconcileSlip(slipId: number): Promise<SlipDetail> {
  const response = await request(`/api/measure/reconcile-slips/${slipId}`)
  return await expectOk(response, '计量核对联详情读取失败')
}

export async function signoffOnSlip(slipId: number, operator: string) {
  const response = await request(`/api/measure/reconcile-slips/${slipId}/signoff`, {
    method: 'POST',
    body: JSON.stringify({ operator }),
  })
  return await response.json()
}

export async function approveOnSlip(slipId: number, operator: string) {
  const response = await request(`/api/measure/reconcile-slips/${slipId}/approve`, {
    method: 'POST',
    body: JSON.stringify({ operator }),
  })
  return await response.json()
}

export async function handoverOnSlip(slipId: number, operator: string) {
  const response = await request(`/api/measure/reconcile-slips/${slipId}/handover`, {
    method: 'POST',
    body: JSON.stringify({ operator }),
  })
  return await response.json()
}

export async function approveAllocation(allocId: number, operator: string) {
  const response = await request(`/api/measure/allocations/${allocId}/approve`, {
    method: 'POST',
    body: JSON.stringify({ operator }),
  })
  return await response.json()
}

export async function signoffAllocation(allocId: number, operator: string) {
  const response = await request(`/api/measure/allocations/${allocId}/signoff`, {
    method: 'POST',
    body: JSON.stringify({ operator }),
  })
  return await response.json()
}
