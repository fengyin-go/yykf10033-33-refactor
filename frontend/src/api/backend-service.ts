import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type {
  ActionResult,
  CurrentRound,
  EntryRow,
  OverviewResult,
  PageResult,
  ReceiptDetail,
  ReceiptSummary,
  RepaymentChecks,
  ReportBasisDetail,
} from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
  values: Record<string, string> = {},
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action, values }),
  })
  return await response.json()
}

// ---- 还款核对轮次与报表核对依据（固定路径，独立于通用资源路由）----

async function getJson<T>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) throw new Error('核对依据读取失败')
  return (await response.json()) as T
}

export function fetchCurrentRound(): Promise<CurrentRound> {
  return getJson('/api/repayment/rounds/current')
}

export function fetchRepaymentChecks(repaymentId: number): Promise<RepaymentChecks> {
  return getJson(`/api/repayment/${repaymentId}/checks`)
}

export function fetchReportBasis(reportId: number): Promise<ReportBasisDetail> {
  return getJson(`/api/reports/${reportId}/basis`)
}

export function fetchReceipts(): Promise<{ items: ReceiptSummary[]; total: number }> {
  return getJson('/api/reports/receipts')
}

export function fetchReceipt(receiptNo: string): Promise<ReceiptDetail> {
  return getJson(`/api/reports/receipts/${encodeURIComponent(receiptNo)}`)
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}
