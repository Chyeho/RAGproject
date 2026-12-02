/**
 * 会话/问答接口层（对接后端真实接口）
 * 函数签名与返回结构与 mock 阶段保持一致，页面无需改动
 */
import request from './request'
import { getToken } from '../utils/auth'
import { friendlyHttpMessage, friendlyNetworkMessage } from '../utils/httpError'
import type { ApiEnvelope, ChatMessage, Conversation, StreamEvent } from '../types/api'

/** 获取会话列表 GET /api/chat/conversations */
export async function listConversations(): Promise<Conversation[]> {
  return request.get<Conversation[]>('/chat/conversations')
}

/** 新建会话 POST /api/chat/conversations */
export async function createConversation(title?: string): Promise<Conversation> {
  return request.post<Conversation>('/chat/conversations', { title: title || '新会话' })
}

/** 删除会话 DELETE /api/chat/conversations/{id} */
export async function deleteConversation(id: number): Promise<null> {
  return request.delete<null>(`/chat/conversations/${id}`)
}

/** 获取会话消息列表 GET /api/chat/conversations/{id}/messages */
export async function listMessages(conversationId: number): Promise<ChatMessage[]> {
  return request.get<ChatMessage[]>(`/chat/conversations/${conversationId}/messages`)
}

/** 清空会话消息 DELETE /api/chat/conversations/{id}/messages */
export async function clearMessages(conversationId: number): Promise<null> {
  return request.delete<null>(`/chat/conversations/${conversationId}/messages`)
}

/** 流式请求参数 */
export interface StreamParams {
  conversationId: number
  content: string
  onEvent: (event: StreamEvent) => void
  signal?: AbortSignal
}

/**
 * 发送消息（流式，SSE）POST /api/chat/messages/stream
 *
 * axios 会把响应读完才返回，无法逐段消费，因此这里改用 fetch + ReadableStream 手动解析 SSE。
 * 事件类型：status / citations / token / done / error，通过 onEvent 回调抛出。
 */
export async function sendMessageStream({
  conversationId,
  content,
  onEvent,
  signal,
}: StreamParams): Promise<void> {
  const token = getToken()
  let resp: Response
  try {
    resp = await fetch('/api/chat/messages/stream', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify({ conversationId, content }),
      signal,
    })
  } catch (e) {
    // fetch 仅在网络层失败时抛异常：后端未启动 / 断网 / 请求被取消
    throw new Error(friendlyNetworkMessage(e))
  }

  // 后端在参数校验失败时返回普通 JSON（非流），这里统一处理
  const contentType = resp.headers.get('content-type') || ''
  if (!contentType.includes('text/event-stream')) {
    let body: ApiEnvelope | null = null
    try {
      body = (await resp.json()) as ApiEnvelope
    } catch (e) {
      // 响应体不是 JSON（例如后端未启动时代理返回的空 500），交给文案工具兜底
      body = null
    }
    if (body && body.code === 3001) {
      window.location.href = '/login'
    }
    throw new Error(friendlyHttpMessage(resp.status, body))
  }

  const reader = resp.body?.getReader()
  if (!reader) {
    throw new Error('当前浏览器不支持流式响应，请更换浏览器后重试')
  }
  const decoder = new TextDecoder('utf-8')
  let buffer = ''

  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    // stream: true 保证多字节中文被网络切成两半时也能正确解码
    buffer += decoder.decode(value, { stream: true })

    let idx: number
    // SSE 以空行分隔事件；一个事件可能跨 chunk，未闭合的部分留在 buffer 里
    while ((idx = buffer.indexOf('\n\n')) >= 0) {
      const raw = buffer.slice(0, idx).trim()
      buffer = buffer.slice(idx + 2)
      if (!raw.startsWith('data:')) continue
      try {
        onEvent(JSON.parse(raw.slice(5).trim()) as StreamEvent)
      } catch (e) {
        // 单条事件解析失败不应中断整段回答
        console.warn('[stream] 事件解析失败', raw, e)
      }
    }
  }
}
