/**
 * axios 实例：对接后端真实接口
 * 统一处理：请求注入登录令牌、响应解包 {code, message, data}、401 登录失效跳转、
 * 错误信息翻译成人话（避免把 "Request failed with status code 500" 抛给用户）
 *
 * 注意：响应拦截器已经把 data 解包，所以对外暴露的 request.get/post 等
 * 直接返回业务数据（而不是 AxiosResponse），泛型 T 描述的就是业务数据类型。
 */
import axios, {
  type AxiosInstance,
  type AxiosRequestConfig,
  type AxiosResponse,
  type InternalAxiosRequestConfig,
} from 'axios'
import { getToken, clearLoginState } from '../utils/auth'
import { friendlyHttpMessage, friendlyNetworkMessage } from '../utils/httpError'
import type { ApiEnvelope } from '../types/api'

/** 带业务错误码与原始错误的前端异常，供页面统一-catch 后判断 */
export class ApiError extends Error {
  code?: number | string
  raw?: unknown

  constructor(message: string) {
    super(message)
    this.name = 'ApiError'
  }
}

const http: AxiosInstance = axios.create({
  baseURL: '/api',
  timeout: 30000,
})

/** 把 axios 错误翻译成可读文案 */
function friendlyErrorMessage(error: unknown): string {
  if (!axios.isAxiosError(error) || !error.response) {
    return friendlyNetworkMessage(error)
  }
  return friendlyHttpMessage(error.response.status, error.response.data)
}

// 请求拦截：注入登录令牌
http.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  const token = getToken()
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// 响应拦截：解包统一响应结构 {code, message, data}；文件流（blob）直接透传
http.interceptors.response.use(
  (response: AxiosResponse) => {
    // 文件下载：透传 blob，并解析 Content-Disposition 中的原始文件名挂到 blob.name（供 a.download 使用）
    if (response.config.responseType === 'blob') {
      const blob = response.data as Blob & { name?: string }
      const cd = response.headers['content-disposition'] || ''
      // 优先 filename*=utf-8''xxx，回退 filename="xxx"
      const m = cd.match(/filename\*=utf-8''([^;]+)/i) || cd.match(/filename="?([^";]+)"?/i)
      if (m && m[1]) {
        try {
          blob.name = decodeURIComponent(m[1])
        } catch (e) {
          blob.name = m[1]
        }
      }
      // 运行时返回的是 blob 本身；类型上按拦截器约定 cast，避免改变既有行为
      return blob as unknown as AxiosResponse
    }
    const res = response.data as ApiEnvelope | undefined
    if (res && res.code === 0) {
      // 运行时返回解包后的业务数据；类型上按拦截器约定 cast
      return res.data as unknown as AxiosResponse
    }
    // 业务失败：后端 message 已是中文，直接透出；缺失时按 code 兜底
    const err = new ApiError(
      (res && res.message) || (res && res.code ? `操作失败（错误码 ${res.code}）` : '操作失败，请稍后重试')
    )
    err.code = res && res.code
    return Promise.reject(err)
  },
  (error: unknown) => {
    const axiosError = axios.isAxiosError(error) ? error : undefined
    const resData = axiosError?.response?.data
    const err = new ApiError(friendlyErrorMessage(error))
    err.code = (resData && typeof resData === 'object' && 'code' in resData
      ? (resData as { code?: number | string }).code
      : undefined) ?? axiosError?.response?.status
    err.raw = error // 保留原始错误，便于排查时打印完整信息
    // 登录失效（契约 code=3001）：清除本地登录态并跳转登录页
    if (err.code === 3001) {
      clearLoginState()
      if (!window.location.pathname.startsWith('/login')) {
        window.location.href = '/login'
      }
    }
    return Promise.reject(err)
  }
)

/** 解包后的请求接口：泛型直接描述业务数据类型 */
export interface TypedRequest {
  get<T = unknown>(url: string, config?: AxiosRequestConfig): Promise<T>
  post<T = unknown>(url: string, data?: unknown, config?: AxiosRequestConfig): Promise<T>
  put<T = unknown>(url: string, data?: unknown, config?: AxiosRequestConfig): Promise<T>
  patch<T = unknown>(url: string, data?: unknown, config?: AxiosRequestConfig): Promise<T>
  delete<T = unknown>(url: string, config?: AxiosRequestConfig): Promise<T>
}

const request: TypedRequest = {
  get: <T>(url: string, config?: AxiosRequestConfig) => http.get(url, config) as unknown as Promise<T>,
  post: <T>(url: string, data?: unknown, config?: AxiosRequestConfig) =>
    http.post(url, data, config) as unknown as Promise<T>,
  put: <T>(url: string, data?: unknown, config?: AxiosRequestConfig) =>
    http.put(url, data, config) as unknown as Promise<T>,
  patch: <T>(url: string, data?: unknown, config?: AxiosRequestConfig) =>
    http.patch(url, data, config) as unknown as Promise<T>,
  delete: <T>(url: string, config?: AxiosRequestConfig) => http.delete(url, config) as unknown as Promise<T>,
}

export default request
