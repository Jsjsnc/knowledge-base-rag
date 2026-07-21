import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'

import AppShell from '@/layouts/AppShell.vue'
import { useAuthStore } from '@/stores/auth'

const routes: RouteRecordRaw[] = [
  {
    path: '/auth',
    name: 'auth',
    component: () => import('@/views/AuthView.vue'),
    meta: { guestOnly: true, title: '登录' },
  },
  {
    path: '/',
    component: AppShell,
    meta: { requiresAuth: true },
    children: [
      {
        path: '',
        name: 'dashboard',
        component: () => import('@/views/DashboardView.vue'),
        meta: { title: '工作台概览', eyebrow: 'Overview' },
      },
      {
        path: 'knowledge-bases',
        name: 'knowledge-bases',
        component: () => import('@/views/KnowledgeBasesView.vue'),
        meta: { title: '知识库管理', eyebrow: 'Knowledge' },
      },
      {
        path: 'knowledge-bases/:knowledgeBaseId',
        name: 'knowledge-base-detail',
        component: () => import('@/views/KnowledgeBaseDetailView.vue'),
        meta: { title: '知识库详情', eyebrow: 'Knowledge / Detail' },
      },
      {
        path: 'retrieval',
        name: 'retrieval',
        component: () => import('@/views/RetrievalLabView.vue'),
        meta: { title: '检索实验室', eyebrow: 'Retrieval Lab' },
      },
      {
        path: 'assistant',
        name: 'assistant',
        component: () => import('@/views/AssistantView.vue'),
        meta: { title: '智能问答', eyebrow: 'AI Assistant' },
      },
      {
        path: 'evaluations',
        name: 'evaluations',
        component: () => import('@/views/EvaluationsView.vue'),
        meta: { title: '效果评测', eyebrow: 'Evaluation' },
      },
      {
        path: 'settings',
        name: 'settings',
        component: () => import('@/views/ComingSoonView.vue'),
        meta: { title: '系统设置', eyebrow: 'Settings' },
      },
    ],
  },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

export function createAppRouter() {
  const router = createRouter({
    history: createWebHistory(),
    routes,
    scrollBehavior: () => ({ top: 0 }),
  })

  router.beforeEach((to) => {
    const auth = useAuthStore()
    if (to.meta.requiresAuth && !auth.isAuthenticated) {
      return { name: 'auth', query: { redirect: to.fullPath } }
    }
    if (to.meta.guestOnly && auth.isAuthenticated) {
      return { name: 'dashboard' }
    }
    document.title = `${String(to.meta.title || 'Workspace')} · Knowledge Base`
    return true
  })

  return router
}

declare module 'vue-router' {
  interface RouteMeta {
    requiresAuth?: boolean
    guestOnly?: boolean
    title?: string
    eyebrow?: string
  }
}
