/**
 * 评测中心接口层（仅管理员）
 * 数据来源：后端只读陈列 docs/rag_eval_reports 下的历史评测报告
 */
import request from './request'
import type { EvalReport } from '../types/api'

/** 报告列表 GET /api/eval/reports */
export async function getEvalReports(): Promise<EvalReport[]> {
  return request.get<EvalReport[]>('/eval/reports')
}

/** 单份报告详情 GET /api/eval/report/{id} */
export async function getEvalReport(
  reportId: string,
  params: Record<string, unknown> = {}
): Promise<EvalReport> {
  return request.get<EvalReport>(`/eval/report/${reportId}`, { params })
}
