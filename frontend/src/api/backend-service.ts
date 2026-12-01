import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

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

// --- 跨模块联动 API ---

export async function loadCrossDashboard(): Promise<any> {
  const response = await request('/api/cross/dashboard')
  if (!response.ok) throw new Error('跨模块看板读取失败')
  return await response.json()
}

export async function loadRouteObservations(routeId: number): Promise<any> {
  const response = await request(`/api/cross/route/${routeId}/observations`)
  if (!response.ok) throw new Error('路线关联观测加载失败')
  return await response.json()
}

export async function loadRouteIllegalClues(routeId: number): Promise<any> {
  const response = await request(`/api/cross/route/${routeId}/illegal-clues`)
  if (!response.ok) throw new Error('路线关联线索加载失败')
  return await response.json()
}

export async function loadReportSummary(reportId: number): Promise<any> {
  const response = await request(`/api/cross/report/${reportId}/summary`)
  if (!response.ok) throw new Error('报告汇总加载失败')
  return await response.json()
}

// --- 社区共管执行交接 API ---

export async function loadHandoverSnapshot(
  moduleKey: string,
  taskId: number,
  viewer?: { id?: number; role?: string },
): Promise<any> {
  const query = new URLSearchParams()
  if (viewer?.id) query.set('viewer_id', String(viewer.id))
  if (viewer?.role) query.set('viewer_role', viewer.role)
  const response = await request(`/api/handover/${moduleKey}/${taskId}?${query}`)
  if (!response.ok) throw new Error('执行交接现场读取失败')
  return await response.json()
}

export async function deliverFieldReceipts(
  moduleKey: string,
  taskId: number,
  receiptIds?: number[],
): Promise<any> {
  const response = await request(`/api/handover/${moduleKey}/${taskId}/receipts/deliver`, {
    method: 'POST',
    body: JSON.stringify({ receipt_ids: receiptIds ?? null }),
  })
  return await response.json()
}

export async function acceptFieldReceipts(
  moduleKey: string,
  taskId: number,
  receiptIds?: number[],
): Promise<any> {
  const response = await request(`/api/handover/${moduleKey}/${taskId}/receipts/accept`, {
    method: 'POST',
    body: JSON.stringify({ receipt_ids: receiptIds ?? null, reviewer: '保护站值班员' }),
  })
  return await response.json()
}

export async function loadDepartureSlips(): Promise<any> {
  const response = await request('/api/handover/departures')
  if (!response.ok) throw new Error('缺岗续办联读取失败')
  return await response.json()
}

export async function claimDepartureSlip(
  slipId: number,
  receiverName: string,
  receiverTeam = '',
): Promise<any> {
  const response = await request(`/api/handover/departures/${slipId}/claim`, {
    method: 'POST',
    body: JSON.stringify({ receiver_name: receiverName, receiver_team: receiverTeam }),
  })
  return await response.json()
}

export async function loadMyReceipts(volunteerId: number): Promise<any> {
  const response = await request(
    `/api/handover/volunteers/${volunteerId}/receipts?viewer_id=${volunteerId}&viewer_role=巡护队员`,
  )
  if (!response.ok) throw new Error('本人实地回执读取失败')
  return await response.json()
}
