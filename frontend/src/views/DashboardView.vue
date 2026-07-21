<script setup lang="ts">
import {
  ArrowRight,
  BookOpenText,
  Bot,
  Boxes,
  ChevronRight,
  CircleCheck,
  Clock3,
  FileSearch,
  FileText,
  FlaskConical,
  Layers3,
  MessageSquareText,
  Plus,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  TrendingUp,
  UploadCloud,
  UsersRound,
} from '@lucide/vue'
import { computed, onMounted, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'

import { ApiError, listKnowledgeBases } from '@/services/api'
import { useAuthStore } from '@/stores/auth'
import type { KnowledgeBase } from '@/types/api'

const auth = useAuthStore()
const router = useRouter()
const knowledgeBases = ref<KnowledgeBase[]>([])
const loading = ref(true)
const loadError = ref(false)

const greeting = computed(() => {
  const hour = new Date().getHours()
  if (hour < 11) return '早上好'
  if (hour < 14) return '中午好'
  if (hour < 18) return '下午好'
  return '晚上好'
})

const displayName = computed(() => auth.user?.username || 'there')
const recentKnowledgeBases = computed(() => knowledgeBases.value.slice(0, 3))

async function loadWorkspace(): Promise<void> {
  if (!auth.token) return
  loading.value = true
  loadError.value = false
  try {
    knowledgeBases.value = await listKnowledgeBases(auth.token)
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      auth.signOut()
      await router.replace('/auth')
      return
    }
    loadError.value = true
  } finally {
    loading.value = false
  }
}

function formatDate(value: string): string {
  return new Intl.DateTimeFormat('zh-CN', { month: 'short', day: 'numeric' }).format(new Date(value))
}

onMounted(() => void loadWorkspace())
</script>

<template>
  <div class="dashboard page-enter">
    <section class="dashboard-hero">
      <div class="dashboard-hero__copy">
        <span class="section-kicker"><Sparkles :size="14" /> AI KNOWLEDGE WORKSPACE</span>
        <h2>{{ greeting }}，{{ displayName }}</h2>
        <p>让散落的企业文档成为可检索、可引用、可评测的知识资产。</p>
      </div>
      <div class="dashboard-hero__actions">
        <RouterLink class="button button--ghost" to="/retrieval"><FlaskConical :size="17" />检索调试</RouterLink>
        <RouterLink class="button button--primary" to="/knowledge-bases"><Plus :size="17" />新建知识库</RouterLink>
      </div>
      <div class="dashboard-hero__mesh" aria-hidden="true">
        <span v-for="index in 21" :key="index" />
      </div>
    </section>

    <section class="metric-grid" aria-label="工作空间指标">
      <article class="metric-card metric-card--indigo">
        <div class="metric-card__top"><span><BookOpenText :size="19" /></span><small>实时</small></div>
        <strong>{{ loading ? '—' : knowledgeBases.length }}</strong>
        <p>知识库</p>
        <div class="metric-card__trend"><TrendingUp :size="14" />集中管理企业知识域</div>
      </article>
      <article class="metric-card metric-card--cyan">
        <div class="metric-card__top"><span><FileText :size="19" /></span><small>M6.2</small></div>
        <strong>—</strong>
        <p>已索引文档</p>
        <div class="metric-card__trend metric-card__trend--muted"><UploadCloud :size="14" />等待接入文档统计</div>
      </article>
      <article class="metric-card metric-card--violet">
        <div class="metric-card__top"><span><MessageSquareText :size="19" /></span><small>RAG</small></div>
        <strong>Hybrid</strong>
        <p>默认检索链路</p>
        <div class="metric-card__trend"><CircleCheck :size="14" />V2 评测验证方案</div>
      </article>
      <article class="metric-card metric-card--emerald">
        <div class="metric-card__top"><span><ShieldCheck :size="19" /></span><small>JWT</small></div>
        <strong>3</strong>
        <p>权限角色</p>
        <div class="metric-card__trend"><UsersRound :size="14" />Owner · Editor · Viewer</div>
      </article>
    </section>

    <div class="dashboard-grid">
      <section class="surface-panel knowledge-panel">
        <header class="panel-header">
          <div><span>KNOWLEDGE</span><h3>最近知识库</h3></div>
          <RouterLink to="/knowledge-bases">查看全部 <ArrowRight :size="15" /></RouterLink>
        </header>

        <div v-if="loading" class="knowledge-skeletons">
          <div v-for="index in 3" :key="index" class="knowledge-skeleton"><span /><div><i /><i /></div></div>
        </div>

        <div v-else-if="loadError" class="panel-state">
          <span class="panel-state__icon panel-state__icon--error"><RefreshCw :size="20" /></span>
          <div><strong>暂时无法读取知识库</strong><p>确认后端服务可用后重新加载。</p></div>
          <button type="button" @click="loadWorkspace">重试</button>
        </div>

        <div v-else-if="recentKnowledgeBases.length" class="knowledge-list">
          <RouterLink
            v-for="(knowledgeBase, index) in recentKnowledgeBases"
            :key="knowledgeBase.id"
            class="knowledge-row"
            :to="`/knowledge-bases/${knowledgeBase.id}`"
          >
            <div class="knowledge-row__icon" :class="`knowledge-row__icon--${index + 1}`"><Boxes :size="19" /></div>
            <div class="knowledge-row__main">
              <strong>{{ knowledgeBase.name }}</strong>
              <p>{{ knowledgeBase.description || '尚未添加知识库说明' }}</p>
            </div>
            <div class="knowledge-row__meta">
              <span><Layers3 :size="14" />{{ knowledgeBase.embedding_model || '待建立索引' }}</span>
              <small>{{ formatDate(knowledgeBase.updated_at) }}</small>
            </div>
            <ChevronRight :size="17" />
          </RouterLink>
        </div>

        <div v-else class="empty-knowledge">
          <div class="empty-knowledge__visual">
            <span /><span /><span />
            <BookOpenText :size="27" />
          </div>
          <strong>创建第一个知识库</strong>
          <p>上传制度、手册与业务文档，构建带原文证据的企业问答。</p>
          <RouterLink to="/knowledge-bases">开始创建 <ArrowRight :size="15" /></RouterLink>
        </div>
      </section>

      <section class="surface-panel capability-panel">
        <header class="panel-header">
          <div><span>PIPELINE</span><h3>RAG 工程链路</h3></div>
          <span class="live-pill"><i /> READY</span>
        </header>
        <div class="pipeline-list">
          <div class="pipeline-item">
            <span class="pipeline-item__number">01</span><div class="pipeline-item__icon"><UploadCloud :size="18" /></div>
            <div><strong>Document Ingestion</strong><p>多格式解析与异步摄取</p></div><CircleCheck :size="17" />
          </div>
          <div class="pipeline-connector"><span /></div>
          <div class="pipeline-item">
            <span class="pipeline-item__number">02</span><div class="pipeline-item__icon"><Layers3 :size="18" /></div>
            <div><strong>Index Building</strong><p>分块、Embedding与pgvector</p></div><CircleCheck :size="17" />
          </div>
          <div class="pipeline-connector"><span /></div>
          <div class="pipeline-item">
            <span class="pipeline-item__number">03</span><div class="pipeline-item__icon"><FileSearch :size="18" /></div>
            <div><strong>Hybrid Retrieval</strong><p>关键词与向量双路召回</p></div><CircleCheck :size="17" />
          </div>
          <div class="pipeline-connector"><span /></div>
          <div class="pipeline-item">
            <span class="pipeline-item__number">04</span><div class="pipeline-item__icon"><Bot :size="18" /></div>
            <div><strong>Grounded Answer</strong><p>拒答、引用与流式生成</p></div><CircleCheck :size="17" />
          </div>
        </div>
      </section>
    </div>

    <section class="quick-start">
      <div class="quick-start__heading"><span><Clock3 :size="15" /> NEXT STEPS</span><h3>继续构建你的知识工作空间</h3></div>
      <div class="quick-start__cards">
        <RouterLink to="/knowledge-bases"><span>01</span><div><strong>添加企业文档</strong><p>上传PDF、Word、Excel或抓取公开网页</p></div><ArrowRight :size="17" /></RouterLink>
        <RouterLink to="/retrieval"><span>02</span><div><strong>验证检索效果</strong><p>对比向量、关键词与混合检索结果</p></div><ArrowRight :size="17" /></RouterLink>
        <RouterLink to="/assistant"><span>03</span><div><strong>开始可信问答</strong><p>流式生成答案并追溯每一条引用</p></div><ArrowRight :size="17" /></RouterLink>
      </div>
    </section>
  </div>
</template>
