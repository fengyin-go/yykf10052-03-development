import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'
import type {
  DeliveryEvidence,
  DeliveryDetail,
  DeliveryReceipt,
  DeliveryView,
  PendingItem,
  VerificationActionResult,
} from '@/data/verification'

export { moduleMeta }

const VERIFY_BASE = '/api/notarize-verification'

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

// ------------------------------------------------------------ 链上存证核验视图
async function verificationJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(`${VERIFY_BASE}${path}`, init)
  if (!response.ok) {
    let message = '存证核验接口返回异常'
    try {
      const payload = await response.json()
      message = payload.detail || message
    } catch {
      /* 回包不是 JSON 时保留默认说明 */
    }
    throw new Error(message)
  }
  return (await response.json()) as T
}

export function loadDeliveryView(deliveryNo: string): Promise<DeliveryView> {
  return verificationJson<DeliveryView>(`/deliveries/${encodeURIComponent(deliveryNo)}`)
}

export function loadDeliveryHashes(deliveryNo: string): Promise<DeliveryView> {
  return loadDeliveryView(deliveryNo)
}

export function loadHashDetail(
  deliveryNo: string,
  hashNo: string,
): Promise<DeliveryDetail> {
  return verificationJson(`/deliveries/${encodeURIComponent(deliveryNo)}/hashes/${encodeURIComponent(hashNo)}`)
}

export function loadDeliveryEvidence(deliveryNo: string): Promise<DeliveryEvidence> {
  return verificationJson<DeliveryEvidence>(`/deliveries/${encodeURIComponent(deliveryNo)}/evidence`)
}

export function loadPendingList(): Promise<{ items: PendingItem[]; count: number }> {
  return verificationJson(`/pending`)
}

export function loadDeliveryReceipts(deliveryNo: string): Promise<{ items: DeliveryReceipt[]; total: number }> {
  return verificationJson(`/receipts?delivery_no=${encodeURIComponent(deliveryNo)}`)
}

export function loadReceipt(receiptNo: string): Promise<DeliveryReceipt> {
  return verificationJson<DeliveryReceipt>(`/receipts/${encodeURIComponent(receiptNo)}`)
}

export function runDeliveryAction(
  deliveryNo: string,
  action: string,
  values: Record<string, string | number | boolean> = {},
): Promise<VerificationActionResult> {
  return verificationJson<VerificationActionResult>(
    `/deliveries/${encodeURIComponent(deliveryNo)}/actions`,
    { method: 'POST', body: JSON.stringify({ action, values }) },
  )
}

export function runHashAction(
  deliveryNo: string,
  hashNo: string,
  action: string,
  values: Record<string, string | number | boolean> = {},
): Promise<VerificationActionResult> {
  return verificationJson<VerificationActionResult>(
    `/deliveries/${encodeURIComponent(deliveryNo)}/hashes/${encodeURIComponent(hashNo)}/actions`,
    { method: 'POST', body: JSON.stringify({ action, values }) },
  )
}
