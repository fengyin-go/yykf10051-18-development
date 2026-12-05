import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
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
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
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

// ---- 验收结算凭据包：完工验收按批次签发核对清册，结算员凭清册确认费用台账 ----

export type SettlementLine = {
  类型: string
  单号: string
  金额: number
  来源id: number
}

export type SettlementReceipt = {
  回执编号: string
  凭据编号: string
  验收批次: string
  核销金额: number
  冲销金额: number
  结算员: string
  办结时间: string
  明细: SettlementLine[]
}

export type SettlementVoucher = {
  id: number
  凭据编号: string
  验收批次: string
  结算员: string
  请求号: string
  明细: SettlementLine[]
  总金额: number
  状态: string
  签发时间: string
  办结时间: string | null
  核销回执: SettlementReceipt | null
}

export type SettlementResult = {
  ok: boolean
  message: string
  voucher?: SettlementVoucher | null
}

export async function issueSettlement(payload: {
  批次号: string
  结算员: string
  请求号?: string
}): Promise<SettlementResult> {
  const response = await request('/api/accept/settlement/issue', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return await response.json()
}

export async function listSettlement(
  batch: string,
): Promise<{ ok: boolean; items: SettlementVoucher[]; total: number }> {
  const response = await request(`/api/accept/settlement/${encodeURIComponent(batch)}`)
  if (!response.ok) throw new Error('核对清册读取失败')
  return await response.json()
}

export async function settleSettlement(
  batch: string,
  voucherNo: string,
): Promise<SettlementResult> {
  const response = await request(
    `/api/accept/settlement/${encodeURIComponent(batch)}/settle`,
    { method: 'POST', body: JSON.stringify({ 凭据编号: voucherNo }) },
  )
  return await response.json()
}

export async function downloadSettlement(batch: string, voucherNo?: string): Promise<void> {
  const query = voucherNo ? `?${new URLSearchParams({ 凭据编号: voucherNo })}` : ''
  const response = await request(
    `/api/accept/settlement/${encodeURIComponent(batch)}/export${query}`,
  )
  if (!response.ok) throw new Error('核销凭据包导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `settlement-${batch}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}
