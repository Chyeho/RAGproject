/**
 * 链路追踪接口层（仅管理员）
 * 后端：/api/debug/traces（列表）、/api/debug/trace/{id}（详情）
 */
import request from './request'

/** trace 列表 GET /api/debug/traces */
export async function getTraces(params = {}) {
  return request.get('/debug/traces', { params })
}

/** trace 详情（含 spans / steps） GET /api/debug/trace/{id} */
export async function getTraceDetail(traceId) {
  return request.get(`/debug/trace/${traceId}`)
}
