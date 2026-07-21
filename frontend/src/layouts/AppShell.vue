<script setup lang="ts">
import {
  BarChart3,
  Bell,
  BookOpenText,
  Bot,
  ChevronDown,
  Command,
  FlaskConical,
  HelpCircle,
  LayoutDashboard,
  LogOut,
  Menu,
  PanelLeftClose,
  Search,
  Settings,
  Sparkles,
  X,
} from '@lucide/vue'
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { RouterLink, RouterView, useRoute, useRouter } from 'vue-router'

import LogoMark from '@/components/brand/LogoMark.vue'
import { API_DOCS_URL, getReadiness } from '@/services/api'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const sidebarOpen = ref(false)
const userMenuOpen = ref(false)
const serviceReady = ref<boolean | null>(null)
let statusTimer: number | undefined

const navigation = [
  { label: '工作台概览', to: '/', icon: LayoutDashboard },
  { label: '知识库管理', to: '/knowledge-bases', icon: BookOpenText },
  { label: '检索实验室', to: '/retrieval', icon: FlaskConical },
  { label: '智能问答', to: '/assistant', icon: Bot, badge: 'RAG' },
  { label: '效果评测', to: '/evaluations', icon: BarChart3 },
]

const username = computed(() => auth.user?.username || 'user')
const initials = computed(() => username.value.slice(0, 2).toUpperCase())

async function checkService(): Promise<void> {
  try {
    serviceReady.value = (await getReadiness()).status === 'ready'
  } catch {
    serviceReady.value = false
  }
}

async function signOut(): Promise<void> {
  auth.signOut()
  userMenuOpen.value = false
  await router.replace('/auth')
}

onMounted(() => {
  void checkService()
  statusTimer = window.setInterval(() => void checkService(), 30_000)
})

onUnmounted(() => {
  if (statusTimer) window.clearInterval(statusTimer)
})
</script>

<template>
  <div class="workspace-shell">
    <div
      v-if="sidebarOpen"
      class="sidebar-backdrop"
      aria-hidden="true"
      @click="sidebarOpen = false"
    />

    <aside class="sidebar" :class="{ 'sidebar--open': sidebarOpen }">
      <div class="sidebar__brand">
        <LogoMark :size="39" />
        <div>
          <strong>Knowledge Base</strong>
          <span>RAG WORKSPACE</span>
        </div>
        <button class="icon-button sidebar__mobile-close" aria-label="关闭导航" @click="sidebarOpen = false">
          <X :size="18" />
        </button>
      </div>

      <div class="workspace-switcher">
        <div class="workspace-switcher__icon"><Sparkles :size="16" /></div>
        <div class="workspace-switcher__copy">
          <span>当前工作空间</span>
          <strong>Enterprise AI Lab</strong>
        </div>
        <ChevronDown :size="15" />
      </div>

      <nav class="sidebar__nav" aria-label="主导航">
        <span class="sidebar__section-label">工作空间</span>
        <RouterLink
          v-for="item in navigation"
          :key="item.to"
          :to="item.to"
          class="nav-item"
          exact-active-class="nav-item--active"
          @click="sidebarOpen = false"
        >
          <component :is="item.icon" :size="18" :stroke-width="1.8" />
          <span>{{ item.label }}</span>
          <small v-if="item.badge">{{ item.badge }}</small>
        </RouterLink>
      </nav>

      <div class="sidebar__spacer" />

      <div class="system-card">
        <div class="system-card__topline">
          <span>系统连接</span>
          <span class="status-dot" :class="{ 'status-dot--ready': serviceReady }" />
        </div>
        <strong>{{ serviceReady === null ? '正在检测' : serviceReady ? '服务运行正常' : '服务暂不可用' }}</strong>
        <p>PostgreSQL · pgvector · Redis</p>
      </div>

      <div class="sidebar__secondary">
        <RouterLink to="/settings" class="secondary-link"><Settings :size="17" />系统设置</RouterLink>
        <a class="secondary-link" :href="API_DOCS_URL" target="_blank" rel="noopener noreferrer">
          <HelpCircle :size="17" />API 文档
        </a>
      </div>

      <button class="sidebar__collapse" type="button">
        <PanelLeftClose :size="16" />
        <span>收起侧栏</span>
        <kbd>⌘ B</kbd>
      </button>
    </aside>

    <main class="workspace-main">
      <header class="topbar">
        <div class="topbar__title">
          <button class="icon-button topbar__menu" aria-label="打开导航" @click="sidebarOpen = true">
            <Menu :size="20" />
          </button>
          <div>
            <span>{{ route.meta.eyebrow }}</span>
            <h1>{{ route.meta.title }}</h1>
          </div>
        </div>

        <div class="topbar__actions">
          <button class="command-search" type="button">
            <Search :size="16" />
            <span>搜索知识、文档或功能</span>
            <kbd><Command :size="12" /> K</kbd>
          </button>
          <button class="icon-button notification-button" aria-label="通知">
            <Bell :size="18" />
            <span />
          </button>
          <div class="user-menu">
            <button class="user-trigger" type="button" @click="userMenuOpen = !userMenuOpen">
              <span class="avatar">{{ initials }}</span>
              <span class="user-trigger__copy">
                <strong>{{ username }}</strong>
                <small>Workspace member</small>
              </span>
              <ChevronDown :size="15" />
            </button>
            <Transition name="menu-pop">
              <div v-if="userMenuOpen" class="user-dropdown">
                <div>
                  <span>已登录账号</span>
                  <strong>{{ username }}</strong>
                </div>
                <button type="button" @click="signOut"><LogOut :size="16" />退出登录</button>
              </div>
            </Transition>
          </div>
        </div>
      </header>

      <section class="workspace-content">
        <RouterView />
      </section>
    </main>
  </div>
</template>
