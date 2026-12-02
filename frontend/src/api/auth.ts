/**
 * 认证接口层（对接后端真实接口）
 */
import request from './request'
import type { User } from '../types/api'

/** 登录请求体 */
export interface LoginPayload {
  username: string
  password: string
  [key: string]: unknown
}

/** 登录结果 */
export interface LoginResult {
  token: string
  user: User
  [key: string]: unknown
}

/** 修改密码请求体 */
export interface ChangePasswordPayload {
  oldPassword: string
  newPassword: string
  confirmPassword: string
}

/** 登录 POST /api/auth/login */
export async function login(payload: LoginPayload): Promise<LoginResult> {
  return request.post<LoginResult>('/auth/login', payload)
}

/** 退出登录 POST /api/auth/logout */
export async function logout(): Promise<null> {
  return request.post<null>('/auth/logout')
}

/** 获取当前用户 GET /api/auth/me */
export async function getMe(): Promise<User> {
  return request.get<User>('/auth/me')
}

/** 修改密码 POST /api/auth/change-password */
export async function changePassword(payload: ChangePasswordPayload): Promise<null> {
  return request.post<null>('/auth/change-password', {
    oldPassword: payload.oldPassword,
    newPassword: payload.newPassword,
    confirmPassword: payload.confirmPassword,
  })
}
