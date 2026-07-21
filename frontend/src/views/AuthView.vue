<script setup lang="ts">
import {
  ArrowRight,
  BadgeCheck,
  BookOpenText,
  Check,
  Eye,
  EyeOff,
  Fingerprint,
  KeyRound,
  Layers3,
  LoaderCircle,
  LockKeyhole,
  Network,
  UserRound,
} from '@lucide/vue'
import { computed, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import LogoMark from '@/components/brand/LogoMark.vue'
import { ApiError } from '@/services/api'
import { useAuthStore } from '@/stores/auth'

type AuthMode = 'login' | 'register'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()
const mode = ref<AuthMode>('login')
const passwordVisible = ref(false)
const errorMessage = ref('')
const form = reactive({
  username: '',
  password: '',
  passwordConfirm: '',
})

const heading = computed(() => mode.value === 'login' ? '欢迎回来' : '创建你的工作空间')
const description = computed(() => mode.value === 'login'
  ? '登录后继续管理文档、检索实验与可信问答。'
  : '用一个本地安全账号开始构建企业知识库。')

function switchMode(nextMode: AuthMode): void {
  mode.value = nextMode
  errorMessage.value = ''
  form.passwordConfirm = ''
}

function validate(): string | null {
  if (!/^[A-Za-z0-9_.-]{3,50}$/.test(form.username.trim())) {
    return '用户名需要 3–50 位，仅支持字母、数字、点、横线和下划线。'
  }
  if (form.password.length < 8) return '密码至少需要 8 位。'
  if (mode.value === 'register' && form.password !== form.passwordConfirm) {
    return '两次输入的密码不一致。'
  }
  return null
}

async function submit(): Promise<void> {
  errorMessage.value = validate() || ''
  if (errorMessage.value) return
  try {
    if (mode.value === 'login') {
      await auth.signIn(form.username, form.password)
    } else {
      await auth.signUp(form.username, form.password)
    }
    const redirect = typeof route.query.redirect === 'string' && route.query.redirect.startsWith('/')
      ? route.query.redirect
      : '/'
    await router.replace(redirect)
  } catch (error) {
    if (error instanceof ApiError) {
      if (error.status === 401) errorMessage.value = '用户名或密码不正确，请重新检查。'
      else if (error.status === 409) errorMessage.value = '这个用户名已经被使用。'
      else errorMessage.value = error.message
    } else {
      errorMessage.value = '暂时无法连接服务，请确认后端已经启动。'
    }
  }
}
</script>

<template>
  <main class="auth-page">
    <div class="auth-page__glow auth-page__glow--one" />
    <div class="auth-page__glow auth-page__glow--two" />

    <section class="auth-story">
      <div class="auth-brand">
        <LogoMark :size="45" />
        <div>
          <strong>Knowledge Base</strong>
          <span>RAG WORKSPACE</span>
        </div>
      </div>

      <div class="auth-story__content">
        <span class="auth-kicker"><span /> ENTERPRISE KNOWLEDGE INTELLIGENCE</span>
        <h1>让每一次回答，<br />都能追溯到<span>可靠证据。</span></h1>
        <p>从企业文档摄取、混合检索到可信问答，在一个可评测、可审计的工作空间中完成。</p>

        <div class="pipeline-orbit" aria-hidden="true">
          <div class="pipeline-orbit__line" />
          <div class="orbit-node orbit-node--doc"><BookOpenText :size="20" /><span>Documents</span></div>
          <div class="orbit-node orbit-node--index"><Layers3 :size="20" /><span>Index</span></div>
          <div class="orbit-node orbit-node--rag"><Network :size="20" /><span>RAG</span></div>
          <div class="orbit-core"><LogoMark :size="47" /><small>KNOWLEDGE<br />ENGINE</small></div>
        </div>
      </div>

      <div class="auth-story__proof">
        <div><BadgeCheck :size="18" /><span><strong>可追溯引用</strong>每条回答保留原文证据</span></div>
        <div><Fingerprint :size="18" /><span><strong>细粒度权限</strong>检索层执行文档访问控制</span></div>
      </div>
    </section>

    <section class="auth-panel">
      <div class="auth-card">
        <div class="auth-card__mobile-brand">
          <LogoMark :size="40" />
          <strong>Knowledge Base</strong>
        </div>

        <div class="auth-tabs" role="tablist">
          <button :class="{ active: mode === 'login' }" type="button" @click="switchMode('login')">登录</button>
          <button :class="{ active: mode === 'register' }" type="button" @click="switchMode('register')">创建账号</button>
          <span :class="{ 'auth-tabs__indicator--right': mode === 'register' }" />
        </div>

        <div class="auth-card__heading">
          <span class="auth-card__eyebrow">SECURE ACCESS</span>
          <h2>{{ heading }}</h2>
          <p>{{ description }}</p>
        </div>

        <form class="auth-form" @submit.prevent="submit">
          <label class="field-group">
            <span>用户名</span>
            <div class="field-control">
              <UserRound :size="18" />
              <input
                v-model="form.username"
                name="username"
                autocomplete="username"
                placeholder="输入你的用户名"
                maxlength="50"
              />
            </div>
          </label>

          <label class="field-group">
            <span>密码</span>
            <div class="field-control">
              <LockKeyhole :size="18" />
              <input
                v-model="form.password"
                name="password"
                :type="passwordVisible ? 'text' : 'password'"
                :autocomplete="mode === 'login' ? 'current-password' : 'new-password'"
                placeholder="至少 8 位字符"
                maxlength="128"
              />
              <button type="button" :aria-label="passwordVisible ? '隐藏密码' : '显示密码'" @click="passwordVisible = !passwordVisible">
                <EyeOff v-if="passwordVisible" :size="18" />
                <Eye v-else :size="18" />
              </button>
            </div>
          </label>

          <Transition name="field-slide">
            <label v-if="mode === 'register'" class="field-group">
              <span>确认密码</span>
              <div class="field-control">
                <KeyRound :size="18" />
                <input
                  v-model="form.passwordConfirm"
                  name="password-confirm"
                  :type="passwordVisible ? 'text' : 'password'"
                  autocomplete="new-password"
                  placeholder="再次输入密码"
                  maxlength="128"
                />
              </div>
            </label>
          </Transition>

          <Transition name="message-slide">
            <div v-if="errorMessage" class="auth-error" role="alert">
              <span>!</span>{{ errorMessage }}
            </div>
          </Transition>

          <button class="primary-button auth-submit" type="submit" :disabled="auth.loading">
            <LoaderCircle v-if="auth.loading" class="spin" :size="18" />
            <template v-else>
              {{ mode === 'login' ? '进入工作空间' : '创建并进入工作空间' }}
              <ArrowRight :size="18" />
            </template>
          </button>
        </form>

        <div class="auth-security-note">
          <span><Check :size="13" /> Argon2 密码哈希</span>
          <span><Check :size="13" /> JWT 身份认证</span>
        </div>
      </div>

      <p class="auth-footer">Knowledge Base RAG · Built for explainable enterprise AI</p>
    </section>
  </main>
</template>
