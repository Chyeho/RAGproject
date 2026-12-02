/**
 * 链路追踪接口层（仅管理员）
 * 后端：/api/debug/traces（列表）、/api/debug/trace/{id}（详情）
 */
import request from './request'
import type { ToolDescriptor, TraceRecord } from '../types/api'

/** trace 列表 GET /api/debug/traces */
export async function getTraces(params: Record<string, unknown> = {}): Promise<TraceRecord[]> {
  return request.get<TraceRecord[]>('/debug/traces', { params })
}

/** trace 详情（含 spans / steps） GET /api/debug/trace/{id} */
export async function getTraceDetail(traceId: string): Promise<TraceRecord> {
  return request.get<TraceRecord>(`/debug/trace/${traceId}`)
}

/** MCP 风格工具清单 GET /api/debug/tools */
export async function getAgentTools(): Promise<{ list: ToolDescriptor[]; total: number }> {
  return request.get('/debug/tools')
}
