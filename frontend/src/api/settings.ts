/**
 * 系统设置接口层（对接后端真实接口）
 * 函数签名与返回结构与 mock 阶段保持一致，页面无需改动
 */
import request from './request'
import type { RagConfig } from '../types/api'

/** 获取 RAG 参数配置 GET /api/settings/rag-config */
export async function getRagConfig(): Promise<RagConfig> {
  return request.get<RagConfig>('/settings/rag-config')
}

/** 保存 RAG 参数配置 PUT /api/settings/rag-config */
export async function saveRagConfig(payload: RagConfig): Promise<null> {
  return request.put<null>('/settings/rag-config', payload)
}
