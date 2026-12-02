/**
 * 前后端共享类型声明
 *
 * 约定：接口字段以后端《接口JSON契约文档》为准；这里只声明前端实际消费的字段，
 * 额外字段用索引签名保留，避免后端增字段时前端类型检查失败。
 */

/** 后端统一响应包装 { code, message, data } */
export interface ApiEnvelope<T = unknown> {
  code: number
  message: string
  data: T
}

/** 权限键（与后端 permissions 布尔字典一致） */
export type PermissionKey =
  | 'chat'
  | 'statistics'
  | 'knowledgeRead'
  | 'knowledgeWrite'
  | 'ragConfig'
  | 'accountManage'

/** 登录用户 */
export interface User {
  id?: number
  username?: string
  role?: 'admin' | 'user' | string
  level?: number
  permissions?: Partial<Record<PermissionKey, boolean>>
  [key: string]: unknown
}

/** 会话 */
export interface Conversation {
  id: number
  title: string
  createdAt?: string
  updatedAt?: string
  [key: string]: unknown
}

/** 引用片段 */
export interface ChatCitation {
  documentId?: number
  documentName?: string
  chunkId?: number
  content?: string
  score?: number
  [key: string]: unknown
}

/** 会话消息 */
export interface ChatMessage {
  id?: number
  role: 'user' | 'assistant' | 'system' | string
  content: string
  createdAt?: string
  citations?: ChatCitation[]
  [key: string]: unknown
}

/** SSE 流式事件：status / citations / token / done / error */
export type StreamEventType = 'status' | 'citations' | 'token' | 'done' | 'error' | string

export interface StreamEvent {
  type: StreamEventType
  [key: string]: unknown
}

/** 文档条目 */
export interface DocumentItem {
  id: number
  filename?: string
  name?: string
  fileType?: string
  size?: number
  status?: string
  chunkCount?: number
  createdAt?: string
  [key: string]: unknown
}

/** 文档预览（highlight 为引用定位结果） */
export interface DocumentPreview {
  content?: string
  totalChars?: number
  highlight?: {
    matched?: boolean
    start?: number
    end?: number
    mode?: string
    windowOffset?: number
    [key: string]: unknown
  }
  [key: string]: unknown
}

/** RAG 参数配置 */
export interface RagConfig {
  [key: string]: unknown
}

/** 统计总览 */
export interface StatisticsOverview {
  [key: string]: unknown
}

/** 缓存命中统计 */
export interface CacheStats {
  [key: string]: unknown
}

/** Trace 记录 */
export interface TraceRecord {
  traceId?: string
  id?: string
  [key: string]: unknown
}

/** MCP 风格工具描述（/api/debug/tools） */
export interface ToolDescriptor {
  name: string
  description: string
  inputSchema: {
    type: 'object'
    properties: Record<string, Record<string, unknown>>
    required?: string[]
    [key: string]: unknown
  }
  [key: string]: unknown
}

/** 评测报告 */
export interface EvalReport {
  id?: string
  name?: string
  meta?: Record<string, unknown>
  groups?: unknown[]
  [key: string]: unknown
}

/** 管理员账号条目 */
export interface AdminUser {
  id: number
  username: string
  role?: string
  level?: number
  isActive?: boolean
  [key: string]: unknown
}
