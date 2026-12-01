/**
 * axios 实例：对接后端真实接口
 * 统一处理：请求注入登录令牌、响应解包 {code, message, data}、401 登录失效跳转、
 * 错误信息翻译成人话（避免把 "Request failed with status code 500" 抛给用户）
 * 文案规则见 utils/httpError.js
 */
import axios from 'axios'
import { getToken, clearLoginState } from '../utils/auth'
import { friendlyHttpMessage, friendlyNetworkMessage } from '../utils/httpError'

const request = axios.create({
  baseURL: '/api',
  timeout: 30000,
})

/** 把 axios 错误翻译成可读文案 */
function friendlyErrorMessage(error) {
  if (!error.response) return friendlyNetworkMessage(error)
  return friendlyHttpMessage(error.response.status, error.response.data)
}

// 请求拦截：注入登录令牌
request.interceptors.request.use((config) => {
  const token = getToken()
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// 响应拦截：解包统一响应结构 {code, message, data}；文件流（blob）直接透传
request.interceptors.response.use(
  (response) => {
    // 文件下载：透传 blob，并解析 Content-Disposition 中的原始文件名挂到 blob.name（供 a.download 使用）
    if (response.config.responseType === 'blob') {
      const blob = response.data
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
      return blob
    }
    const res = response.data
    if (res && res.code === 0) {
      return res.data
    }
    // 业务失败：后端 message 已是中文，直接透出；缺失时按 code 兜底
    const err = new Error(
      (res && res.message) || (res && res.code ? `操作失败（错误码 ${res.code}）` : '操作失败，请稍后重试')
    )
    err.code = res && res.code
    return Promise.reject(err)
  },
  (error) => {
    const resData = error.response?.data
    const err = new Error(friendlyErrorMessage(error))
    err.code = (resData && typeof resData === 'object' ? resData.code : undefined) ?? error.response?.status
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

export default request
