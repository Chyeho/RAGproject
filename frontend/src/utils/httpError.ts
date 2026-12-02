/**
 * HTTP 错误文案工具：把底层错误翻译成用户能看懂的中文
 *
 * 两类错误来源共用这套文案：
 *  - axios 请求（request.ts）：错误对象带 response
 *  - fetch 流式请求（chat.ts）：只有 resp.status，或干脆抛 TypeError
 *
 * 判定顺序（重要）：
 *  1. 后端统一响应体的 message / FastAPI 的 detail —— 最贴合业务，优先用；
 *  2. 5xx 且响应体不是 JSON —— 多半是开发代理或网关的错误页。
 *     典型：后端进程没起来时 Vite 代理返回 500 + 空 body + text/plain，
 *     若按状态码直接翻译成「服务器内部错误」，会让排查方向跑偏。
 */

/** 开发环境后端地址，仅用于提示文案 */
export const BACKEND_HINT = '请确认后端已启动（http://localhost:18000）后重试'

/** HTTP 状态码 → 用户能看懂的中文 */
export const STATUS_TEXT: Record<number, string> = {
  400: '请求参数有误，请检查后重试',
  401: '登录状态已失效，请重新登录',
  403: '没有权限执行该操作，请联系管理员',
  404: '请求的资源不存在，请刷新后重试',
  405: '请求方式不被支持',
  413: '文件太大，超出服务器限制',
  422: '提交的内容格式不正确',
  429: '操作太频繁，请稍后再试',
  500: '服务器内部错误，请查看后端日志',
  502: '网关错误，后端服务可能未启动',
  503: '服务暂时不可用，请稍后重试',
  504: '服务器响应超时，请稍后重试',
}

/** 带 code/message 的错误对象（axios 错误、普通 Error 都可能带） */
interface CodedError {
  code?: string | number
  message?: string
}

function asCodedError(error: unknown): CodedError | null {
  return error && typeof error === 'object' ? (error as CodedError) : null
}

/** 根据 HTTP 状态码 + 响应体给出提示 */
export function friendlyHttpMessage(status: number, data: unknown): string {
  if (data && typeof data === 'object') {
    const body = data as { message?: unknown; detail?: unknown }
    if (typeof body.message === 'string' && body.message) return body.message
    if (typeof body.detail === 'string' && body.detail) return body.detail
  }

  const isJsonBody = data !== null && typeof data === 'object'
  if (status >= 500 && !isJsonBody) {
    return `无法连接后端服务，${BACKEND_HINT}`
  }

  return STATUS_TEXT[status] || `请求失败（HTTP ${status}）`
}

/** 请求根本没拿到响应时的提示（断网 / 超时 / 后端未启动） */
export function friendlyNetworkMessage(error: unknown): string {
  const coded = asCodedError(error)
  const code = String(coded?.code ?? '')
  const raw = String(coded?.message ?? '')
  if (code === 'ECONNABORTED' || /timeout/i.test(raw)) {
    return '请求超时，请稍后重试'
  }
  if (code === 'ERR_NETWORK' || /network|failed to fetch/i.test(raw)) {
    return `无法连接后端服务，${BACKEND_HINT}`
  }
  return '网络异常，请检查网络连接后重试'
}
