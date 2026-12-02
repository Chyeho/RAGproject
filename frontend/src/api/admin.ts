/**
 * 账号管理接口层（仅管理员可用）
 */
import request from './request'
import type { AdminUser } from '../types/api'

/** 账号列表查询参数 */
export interface UserQuery {
  page?: number
  pageSize?: number
  [key: string]: unknown
}

/** 修改等级/状态的请求体 */
export interface UserUpdatePayload {
  level?: number
  isActive?: boolean
  [key: string]: unknown
}

/** 账号列表 GET /api/admin/users */
export async function listUsers(params?: UserQuery): Promise<AdminUser[]> {
  return request.get<AdminUser[]>('/admin/users', { params })
}

/** 新建普通账号 POST /api/admin/users */
export async function createUser(): Promise<AdminUser> {
  return request.post<AdminUser>('/admin/users')
}

/** 修改等级/状态 PATCH /api/admin/users/{id} */
export async function updateUser(id: number, payload: UserUpdatePayload): Promise<AdminUser> {
  return request.patch<AdminUser>(`/admin/users/${id}`, payload)
}

/** 重置密码 POST /api/admin/users/{id}/reset-password */
export async function resetUserPassword(id: number): Promise<null> {
  return request.post<null>(`/admin/users/${id}/reset-password`)
}

/** 软删除账号 DELETE /api/admin/users/{id} */
export async function deleteUser(id: number): Promise<null> {
  return request.delete<null>(`/admin/users/${id}`)
}
