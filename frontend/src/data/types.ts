/** 纯前端数据层的公共类型：与全栈版后端返回的结构保持一致，换回后端时页面不用改。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
  entry?: EntryRow
}

export type CheckItem = {
  id?: number
  round_id?: number
  repayment_id: number
  关联合同: string
  逾期天数: number
  is_overdue: boolean
  category: string
  status: string
  source?: string
  operator?: string
  checked_at?: string
  remark?: string
}

export type RoundSummary = {
  round_id: number
  round_no: number
  total_count: number
  overdue_count: number
  normal_count: number
  overdue_rate: string
}

export type CurrentRound =
  | { has_round: false; items: []; total: 0 }
  | {
      has_round: true
      round_id: number
      round_no: number
      opened_at: string
      summary: RoundSummary
      items: CheckItem[]
      total: number
    }

export type RepaymentChecks = {
  repayment_id: number
  current_status: string
  current_overdue_days: string
  last_check_round_no?: number
  last_check_category?: string
  items: CheckItem[]
  total: number
}

export type ReportBasisDetail =
  | { has_basis: false; report_id: number; message: string }
  | {
      has_basis: true
      report_id: number
      basis_id: number
      basis_no: string
      round_id: number
      round_no: number
      basis_at: string
      frozen: boolean
      sealed_at?: string | null
      receipt_no?: string | null
      total_count: number
      overdue_count: number
      normal_count: number
      overdue_rate: string
      items: CheckItem[]
    }

export type ReceiptSummary = {
  receipt_no: string
  basis_no: string
  report_id: number
  round_no: number
  sealed_at?: string
  total_count: number
  overdue_count: number
  overdue_rate: string
}

export type ReceiptDetail = ReceiptSummary & {
  report_name: string
  normal_count: number
  items: CheckItem[]
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
