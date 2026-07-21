<script setup lang="ts">
import {
  ArrowRight,
  BookOpenText,
  Boxes,
  CircleAlert,
  Database,
  Edit3,
  Layers3,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  X,
} from '@lucide/vue'
import { computed, onMounted, reactive, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'

import {
  ApiError,
  createKnowledgeBase,
  listKnowledgeBases,
  updateKnowledgeBase,
} from '@/services/api'
import { useAuthStore } from '@/stores/auth'
import type { KnowledgeBase } from '@/types/api'

const auth = useAuthStore()
const router = useRouter()
const knowledgeBases = ref<KnowledgeBase[]>([])
const loading = ref(true)
const loadError = ref('')
const query = ref('')
const editorOpen = ref(false)
const editingKnowledgeBase = ref<KnowledgeBase | null>(null)
const submitting = ref(false)
const formError = ref('')
const form = reactive({ name: '', description: '' })

const filteredKnowledgeBases = computed(() => {
  const normalized = query.value.trim().toLowerCase()
  if (!normalized) return knowledgeBases.value
  return knowledgeBases.value.filter((item) =>
    `${item.name} ${item.description || ''}`.toLowerCase().includes(normalized),
  )
})
const indexedCount = computed(() => knowledgeBases.value.filter((item) => item.embedding_model).length)
const newThisMonth = computed(() => {
  const now = new Date()
  return knowledgeBases.value.filter((item) => {
    const date = new Date(item.created_at)
    return date.getFullYear() === now.getFullYear() && date.getMonth() === now.getMonth()
  }).length
})

function handleUnauthorized(error: unknown): boolean {
  if (error instanceof ApiError && error.status === 401) {
    auth.signOut()
    void router.replace('/auth')
    return true
  }
  return false
}

async function loadKnowledgeBases(): Promise<void> {
  if (!auth.token) return
  loading.value = true
  loadError.value = ''
  try {
    knowledgeBases.value = await listKnowledgeBases(auth.token)
  } catch (error) {
    if (!handleUnauthorized(error)) loadError.value = '无法读取知识库，请确认后端服务可用。'
  } finally {
    loading.value = false
  }
}

function openCreate(): void {
  editingKnowledgeBase.value = null
  form.name = ''
  form.description = ''
  formError.value = ''
  editorOpen.value = true
}

function openEdit(item: KnowledgeBase): void {
  editingKnowledgeBase.value = item
  form.name = item.name
  form.description = item.description || ''
  formError.value = ''
  editorOpen.value = true
}

function closeEditor(): void {
  if (!submitting.value) editorOpen.value = false
}

async function saveKnowledgeBase(): Promise<void> {
  if (!auth.token || !form.name.trim()) return
  submitting.value = true
  formError.value = ''
  const input = {
    name: form.name.trim(),
    description: form.description.trim() || null,
  }
  try {
    if (editingKnowledgeBase.value) {
      const updated = await updateKnowledgeBase(auth.token, editingKnowledgeBase.value.id, input)
      knowledgeBases.value = knowledgeBases.value.map((item) => item.id === updated.id ? updated : item)
    } else {
      const created = await createKnowledgeBase(auth.token, input)
      knowledgeBases.value = [created, ...knowledgeBases.value]
    }
    editorOpen.value = false
  } catch (error) {
    if (!handleUnauthorized(error)) {
      formError.value = error instanceof ApiError ? error.message : '保存失败，请稍后重试。'
    }
  } finally {
    submitting.value = false
  }
}

function formatDate(value: string): string {
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  }).format(new Date(value))
}

onMounted(() => void loadKnowledgeBases())
</script>

<template>
  <div class="knowledge-page page-enter">
    <section class="knowledge-hero">
      <div>
        <span class="section-kicker"><Sparkles :size="14" /> KNOWLEDGE DOMAINS</span>
        <h2>企业知识空间</h2>
        <p>按业务域组织制度、手册与数据资料，让每一次回答都能追溯到原始证据。</p>
      </div>
      <button class="button button--primary" type="button" @click="openCreate">
        <Plus :size="17" />新建知识库
      </button>
    </section>

    <section class="knowledge-overview" aria-label="知识库统计">
      <article><span><BookOpenText :size="18" /></span><div><strong>{{ knowledgeBases.length }}</strong><p>知识库总数</p></div></article>
      <article><span><Database :size="18" /></span><div><strong>{{ indexedCount }}</strong><p>已建立索引</p></div></article>
      <article><span><Layers3 :size="18" /></span><div><strong>{{ newThisMonth }}</strong><p>本月新增</p></div></article>
    </section>

    <section class="surface-panel knowledge-directory">
      <header class="directory-toolbar">
        <div>
          <span>KNOWLEDGE BASES</span>
          <h3>知识库目录</h3>
        </div>
        <label class="directory-search">
          <Search :size="16" />
          <input v-model="query" type="search" placeholder="搜索名称或描述" aria-label="搜索知识库" />
        </label>
      </header>

      <div v-if="loading" class="knowledge-card-grid">
        <article v-for="index in 6" :key="index" class="knowledge-card knowledge-card--skeleton">
          <span /><i /><i /><i />
        </article>
      </div>

      <div v-else-if="loadError" class="large-empty-state">
        <span class="large-empty-state__icon large-empty-state__icon--error"><CircleAlert :size="24" /></span>
        <h3>知识库加载失败</h3>
        <p>{{ loadError }}</p>
        <button class="button button--secondary" type="button" @click="loadKnowledgeBases"><RefreshCw :size="16" />重新加载</button>
      </div>

      <div v-else-if="filteredKnowledgeBases.length" class="knowledge-card-grid">
        <article v-for="(item, index) in filteredKnowledgeBases" :key="item.id" class="knowledge-card">
          <div class="knowledge-card__top">
            <span class="knowledge-card__icon" :class="`knowledge-card__icon--${index % 4}`"><Boxes :size="20" /></span>
            <button type="button" aria-label="编辑知识库" @click="openEdit(item)"><Edit3 :size="16" /></button>
          </div>
          <RouterLink :to="`/knowledge-bases/${item.id}`" class="knowledge-card__body">
            <h4>{{ item.name }}</h4>
            <p>{{ item.description || '尚未填写说明，可在编辑中补充这个知识域的业务范围。' }}</p>
          </RouterLink>
          <div class="knowledge-card__meta">
            <span :class="{ 'is-ready': item.embedding_model }"><i />{{ item.embedding_model || '等待首份文档' }}</span>
            <small>{{ formatDate(item.updated_at) }}</small>
          </div>
          <RouterLink :to="`/knowledge-bases/${item.id}`" class="knowledge-card__action">进入知识库 <ArrowRight :size="15" /></RouterLink>
        </article>
      </div>

      <div v-else-if="query" class="large-empty-state">
        <span class="large-empty-state__icon"><Search :size="24" /></span>
        <h3>没有匹配的知识库</h3>
        <p>换一个关键词，或者清空搜索条件查看全部知识库。</p>
        <button class="button button--secondary" type="button" @click="query = ''">清空搜索</button>
      </div>

      <div v-else class="large-empty-state">
        <span class="large-empty-state__icon"><BookOpenText :size="24" /></span>
        <h3>从第一个知识域开始</h3>
        <p>建议先创建“差旅与费用制度”，再上传项目中的合成示例文档。</p>
        <button class="button button--primary" type="button" @click="openCreate"><Plus :size="16" />创建知识库</button>
      </div>
    </section>

    <Teleport to="body">
      <Transition name="modal-fade">
        <div v-if="editorOpen" class="modal-backdrop" @mousedown.self="closeEditor">
          <section class="dialog-card" role="dialog" aria-modal="true" aria-labelledby="knowledge-editor-title">
            <header>
              <div><span>KNOWLEDGE SETUP</span><h3 id="knowledge-editor-title">{{ editingKnowledgeBase ? '编辑知识库' : '创建知识库' }}</h3></div>
              <button class="icon-button" type="button" aria-label="关闭弹窗" @click="closeEditor"><X :size="18" /></button>
            </header>
            <form @submit.prevent="saveKnowledgeBase">
              <label class="field-group">
                <span>知识库名称</span>
                <input v-model="form.name" maxlength="100" required placeholder="例如：差旅与费用制度" autofocus />
                <small>{{ form.name.length }}/100</small>
              </label>
              <label class="field-group">
                <span>业务说明</span>
                <textarea v-model="form.description" maxlength="2000" rows="4" placeholder="说明该知识库包含的资料和适用范围" />
                <small>{{ form.description.length }}/2000</small>
              </label>
              <p v-if="formError" class="form-alert"><CircleAlert :size="16" />{{ formError }}</p>
              <footer>
                <button class="button button--secondary" type="button" :disabled="submitting" @click="closeEditor">取消</button>
                <button class="button button--primary" type="submit" :disabled="submitting || !form.name.trim()">
                  <span v-if="submitting" class="button-spinner" />{{ submitting ? '正在保存' : editingKnowledgeBase ? '保存修改' : '创建知识库' }}
                </button>
              </footer>
            </form>
          </section>
        </div>
      </Transition>
    </Teleport>
  </div>
</template>
