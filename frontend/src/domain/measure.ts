/** 纯前端计量核对逻辑：把后端返回的站点/调配数据换算成页面要展示的口径。 */

export type SpecLike = {
  规格: string
  每箱数量: number
}

/** 每箱瓶数；换算不了返回 0。 */
export function perBoxOf(spec: SpecLike | string | null | undefined): number {
  if (!spec) return 0
  if (typeof spec === 'string') {
    const digits = spec.split('瓶')[0].replace(/[^\d]/g, '')
    return Number.parseInt(digits, 10) || 0
  }
  if (spec.每箱数量 > 0) return spec.每箱数量
  return perBoxOf(spec.规格)
}

/** 旧箱数按已确认规格换算成瓶；规格未确认返回 null（保留原数量待核）。 */
export function boxesToBottles(boxes: number | null | undefined, perBox: number | null | undefined): number | null {
  if (boxes === null || boxes === undefined) return null
  if (!perBox || perBox <= 0) return null
  return boxes * perBox
}

export type ConversionTone = 'migrated' | 'pending' | 'legacy' | 'unmigrated'

export type ConversionView = {
  label: string
  tone: ConversionTone
  original: string
  converted: string
  note: string
}

type MeasureLike = {
  原箱数: number
  计量单位: string
  每箱数量: number | null
  新版现存数量: number | null
  迁移状态: string
  计入可发放: boolean
  待核说明: string
}

/** 站点在列表页/核对页展示的换算口径：箱数 + 已确认规格 -> 瓶数。 */
export function describeConversion(measure: MeasureLike): ConversionView {
  const original = `${measure.原箱数}${measure.计量单位}`
  if (!measure.计入可发放) {
    return {
      label: measure.迁移状态 === '待核' ? '待核' : measure.迁移状态,
      tone: measure.迁移状态 === '待核' ? 'pending' : 'unmigrated',
      original,
      converted: '—（保留原数量，不计入可发放量）',
      note: measure.待核说明,
    }
  }
  if (measure.每箱数量 === null || measure.新版现存数量 === null) {
    return { label: '待核', tone: 'pending', original, converted: '—', note: measure.待核说明 }
  }
  return {
    label: '已迁移',
    tone: 'migrated',
    original,
    converted: `${measure.原箱数}×${measure.每箱数量}=${measure.新版现存数量}瓶`,
    note: `已确认规格 ${measure.每箱数量}瓶/箱`,
  }
}

/** 建议来源描述：例如「甲站 36瓶 + 乙站 34瓶」。 */
export function describeSources(
  sources: Array<{ 站点: string; 建议取用瓶数: number }> | undefined,
): string {
  if (!sources || !sources.length) return '待可发放量确定'
  return sources.map((item) => `${item.站点}${item.建议取用瓶数}瓶`).join(' + ')
}

/** 旧调配回查：原箱数和当时规格只读，不随新规格改写。 */
export function describeHistoricalAllocation(row: {
  原箱数?: number | null
  调配数量?: number | null
  计量单位?: string | null
  当时包装规格?: string | null
  确认时规格?: string | null
}) {
  const snapshot = row.当时包装规格 ?? row.确认时规格 ?? '未记录'
  const boxes = row.原箱数 ?? (row.计量单位 === '箱' ? row.调配数量 : null)
  return {
    boxes: boxes === null || boxes === undefined ? '—' : `${boxes}${row.计量单位 ?? '箱'}`,
    spec: snapshot,
    rewriteSafe: true,
  }
}
