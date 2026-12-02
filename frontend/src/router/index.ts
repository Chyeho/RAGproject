/**
 * 完整路由配置 + 登录/权限守卫
 */
import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import { hasPermission, isLoggedIn } from '../utils/auth'
import type { PermissionKey } from '../types/api'

/** 扩展 vue-router 的 meta 类型，页面与守卫共享 */
declare module 'vue-router' {
  interface RouteMeta {
    title?: string
    requiresPermission?: PermissionKey
  }
}

const routes: RouteRecordRaw[] = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('../views/LoginRegister.vue'),
    meta: { title: '登录' },
  },
  {
    path: '/',
    component: () => import('../layout/AppLayout.vue'),
    redirect: '/chat',
    children: [
      {
        path: 'chat',
        name: 'Chat',
        component: () => import('../views/chat/ChatView.vue'),
        meta: { title: 'Bot问答' },
      },
      {
        path: 'knowledge',
        name: 'Knowledge',
        component: () => import('../views/knowledge/KnowledgeView.vue'),
        meta: { title: '知识库' },
      },
      {
        path: 'statistics',
        name: 'Statistics',
        component: () => import('../views/statistics/StatisticsView.vue'),
        meta: { title: '统计数据' },
      },
      {
        path: 'settings',
        name: 'Settings',
        component: () => import('../views/settings/SettingsView.vue'),
        meta: { title: '系统设置' },
      },
      {
        path: 'eval',
        name: 'Eval',
        component: () => import('../views/eval/EvalView.vue'),
        meta: { title: '评测中心', requiresPermission: 'accountManage' },
      },
      {
        path: 'traces',
        name: 'Traces',
        component: () => import('../views/traces/TraceView.vue'),
        meta: { title: '链路追踪', requiresPermission: 'accountManage' },
      },
      {
        path: 'admin/users',
        name: 'AccountManage',
        component: () => import('../views/admin/AccountManageView.vue'),
        meta: { title: '账号管理', requiresPermission: 'accountManage' },
      },
    ],
  },
  // 未匹配路由统一回主框架
  { path: '/:pathMatch(.*)*', redirect: '/chat' },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

// 路由守卫：未登录访问主页路由 -> 重定向登录页；已登录访问登录页 -> 跳转主框架；
// 带权限要求的路由 -> 无权限时回退 Bot 问答
router.beforeEach((to, from, next) => {
  const logged = isLoggedIn()
  if (to.path !== '/login' && !logged) {
    next({ path: '/login', query: { redirect: to.fullPath } })
  } else if (to.path === '/login' && logged) {
    next('/chat')
  } else if (to.meta?.requiresPermission && !hasPermission(to.meta.requiresPermission)) {
    next('/chat')
  } else {
    next()
  }
})

router.afterEach((to) => {
  const title = to.meta?.title
  document.title = title ? `${title} · 宸甄 PrivRAG` : '宸甄 PrivRAG'
})

export default router
