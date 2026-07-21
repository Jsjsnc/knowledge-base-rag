<script setup lang="ts">
import {
  AlertTriangle,
  ArrowLeft,
  Check,
  CircleAlert,
  Clock3,
  Database,
  Edit3,
  ExternalLink,
  FileArchive,
  FileCode2,
  FileSpreadsheet,
  FileText,
  Globe2,
  Layers3,
  Link2,
  LoaderCircle,
  MessageSquareText,
  MoreHorizontal,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  ShieldCheck,
  Trash2,
  UploadCloud,
  X,
} from '@lucide/vue'
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import {
  ApiError,
  deleteKnowledgeBase,
  getIngestionJob,
  getKnowledgeBase,
  ingestWebPage,
  listDocuments,
  retryIngestionJob,
  updateKnowledgeBase,
  uploadDocument,
} from '@/services/api'
import { useAuthStore } from '@/stores/auth'
import type { DocumentUploadResult, KnowledgeBase, KnowledgeDocument } from '@/types/api'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const knowledgeBaseId = String(route.params.knowledgeBaseId)
const knowledgeBase = ref<KnowledgeBase | null>(null)
const documents = ref<KnowledgeDocument[]>([])
const loading = ref(true)
const loadError = ref('')
const importOpen = ref(false)
const importMode = ref<'file' | 'web'>('file')
const selectedFile = ref<File | null>(null)
const webUrl = ref('')
const dragActive = ref(false)
const importing = ref(false)
const importError = ref('')
const editOpen = ref(false)
const editForm = reactive({ name: '', description: '' })
const saving = ref(false)
const editError = ref('')
const deleteOpen = ref(false)
const deleting = ref(false)
const deleteError = ref('')
const polling = ref(false)
let pollingTimer: number | undefined

const readyCount = computed(() => documents.value.filter((item) => item.status === 'READY').length)
const processingCount = computed(() => documents.value.filter((item) => ['UPLOADED', 'PROCESSING'].includes(item.status)).length)
const failedCount = computed(() => documents.value.filter((item) => item.status === 'FAILED').length)
const activeDocuments = computed(() => documents.value.filter((item) =>
  item.ingestion_job && ['PENDING', 'RUNNING'].includes(item.ingestion_job.status),
))

function handleUnauthorized(error: unknown): boolean {
  if (error instanceof ApiError && error.status === 401) {
    auth.signOut()
    void router.replace('/auth')
    return true
  }
  return false
}

async function loadDetail(): Promise<void> {
  if (!auth.token) return
  loading.value = true
  loadError.value = ''
  try {
    const [knowledgeData, documentData] = await Promise.all([
      getKnowledgeBase(auth.token, knowledgeBaseId),
      listDocuments(auth.token, knowledgeBaseId),
    ])
    knowledgeBase.value = knowledgeData
    documents.value = documentData
  } catch (error) {
    if (!handleUnauthorized(error)) {
      loadError.value = error instanceof ApiError && error.status === 404
        ? '知识库不存在，或当前账号没有访问权限。'
        : '暂时无法加载知识库，请确认后端服务可用。'
    }
  } finally {
    loading.value = false
  }
}

async function refreshDocuments(): Promise<void> {
  if (!auth.token) return
  try {
    documents.value = await listDocuments(auth.token, knowledgeBaseId)
  } catch (error) {
    handleUnauthorized(error)
  }
}

async function pollJobs(): Promise<void> {
  if (!auth.token || polling.value || !activeDocuments.value.length) return
  polling.value = true
  try {
    const results = await Promise.allSettled(
      activeDocuments.value.map((item) => getIngestionJob(auth.token!, item.ingestion_job!.id)),
    )
    const unauthorized = results.find((result) =>
      result.status === 'rejected'
      && result.reason instanceof ApiError
      && result.reason.status === 401,
    )
    if (unauthorized?.status === 'rejected' && handleUnauthorized(unauthorized.reason)) return
    let reachedTerminalState = false
    const jobs = new Map(results.flatMap((result) => {
      if (result.status !== 'fulfilled') return []
      if (['COMPLETED', 'FAILED'].includes(result.value.status)) reachedTerminalState = true
      return [[result.value.id, result.value] as const]
    }))
    documents.value = documents.value.map((item) => {
      if (!item.ingestion_job) return item
      const job = jobs.get(item.ingestion_job.id)
      return job ? { ...item, ingestion_job: job } : item
    })
    if (reachedTerminalState) await refreshDocuments()
  } finally {
    polling.value = false
  }
}

function openImport(mode: 'file' | 'web' = 'file'): void {
  importMode.value = mode
  selectedFile.value = null
  webUrl.value = ''
  importError.value = ''
  importOpen.value = true
}

function selectFile(file: File | undefined): void {
  if (!file) return
  const supported = ['.pdf', '.docx', '.xlsx', '.md', '.markdown', '.html', '.htm']
  const extension = `.${file.name.split('.').pop()?.toLowerCase()}`
  if (!supported.includes(extension)) {
    importError.value = '仅支持 PDF、DOCX、XLSX、Markdown 和 HTML 文件。'
    selectedFile.value = null
    return
  }
  selectedFile.value = file
  importError.value = ''
}

function handleDrop(event: DragEvent): void {
  dragActive.value = false
  selectFile(event.dataTransfer?.files[0])
}

function mergeUpload(result: DocumentUploadResult): void {
  const item: KnowledgeDocument = {
    ...result.document,
    latest_version: result.version,
    ingestion_job: result.ingestion_job,
  }
  documents.value = [item, ...documents.value.filter((document) => document.id !== item.id)]
}

async function submitImport(): Promise<void> {
  if (!auth.token) return
  importing.value = true
  importError.value = ''
  try {
    const result = importMode.value === 'file'
      ? await uploadDocument(auth.token, knowledgeBaseId, selectedFile.value!)
      : await ingestWebPage(auth.token, knowledgeBaseId, webUrl.value.trim())
    mergeUpload(result)
    importOpen.value = false
  } catch (error) {
    if (!handleUnauthorized(error)) {
      importError.value = error instanceof ApiError ? error.message : '摄取请求失败，请稍后重试。'
      await refreshDocuments()
    }
  } finally {
    importing.value = false
  }
}

async function retryDocument(item: KnowledgeDocument): Promise<void> {
  if (!auth.token || !item.ingestion_job) return
  try {
    const job = await retryIngestionJob(auth.token, item.ingestion_job.id)
    documents.value = documents.value.map((document) => document.id === item.id
      ? { ...document, status: 'UPLOADED', ingestion_job: job }
      : document,
    )
  } catch (error) {
    if (!handleUnauthorized(error) && item.ingestion_job) {
      item.ingestion_job.error_message = error instanceof ApiError ? error.message : '重新投递失败。'
    }
  }
}

function openEditor(): void {
  if (!knowledgeBase.value) return
  editForm.name = knowledgeBase.value.name
  editForm.description = knowledgeBase.value.description || ''
  editError.value = ''
  editOpen.value = true
}

async function saveKnowledgeBase(): Promise<void> {
  if (!auth.token || !knowledgeBase.value || !editForm.name.trim()) return
  saving.value = true
  editError.value = ''
  try {
    knowledgeBase.value = await updateKnowledgeBase(auth.token, knowledgeBase.value.id, {
      name: editForm.name.trim(),
      description: editForm.description.trim() || null,
    })
    editOpen.value = false
  } catch (error) {
    if (!handleUnauthorized(error)) editError.value = error instanceof ApiError ? error.message : '保存失败。'
  } finally {
    saving.value = false
  }
}

async function removeKnowledgeBase(): Promise<void> {
  if (!auth.token || !knowledgeBase.value) return
  deleting.value = true
  deleteError.value = ''
  try {
    await deleteKnowledgeBase(auth.token, knowledgeBase.value.id)
    await router.replace('/knowledge-bases')
  } catch (error) {
    if (!handleUnauthorized(error)) deleteError.value = error instanceof ApiError ? error.message : '删除失败。'
  } finally {
    deleting.value = false
  }
}

function fileIcon(extension: string | undefined) {
  if (extension === '.xlsx') return FileSpreadsheet
  if (['.html', '.htm'].includes(extension || '')) return FileCode2
  if (extension === '.pdf') return FileArchive
  return FileText
}

function formatSize(bytes: number | undefined): string {
  if (bytes === undefined) return '等待解析'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

function formatDate(value: string): string {
  return new Intl.DateTimeFormat('zh-CN', {
    month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
  }).format(new Date(value))
}

const statusCopy = {
  UPLOADED: '等待处理',
  PROCESSING: '正在摄取',
  READY: '索引就绪',
  FAILED: '处理失败',
} as const

onMounted(() => {
  void loadDetail()
  pollingTimer = window.setInterval(() => void pollJobs(), 1500)
})
onUnmounted(() => {
  if (pollingTimer) window.clearInterval(pollingTimer)
})
</script>

<template>
  <div class="knowledge-detail page-enter">
    <button class="detail-back" type="button" @click="router.push('/knowledge-bases')"><ArrowLeft :size="16" />返回知识库目录</button>

    <div v-if="loading" class="detail-loading">
      <span class="page-loader"><LoaderCircle :size="24" /></span><p>正在读取知识库与文档状态…</p>
    </div>

    <section v-else-if="loadError" class="surface-panel large-empty-state detail-error">
      <span class="large-empty-state__icon large-empty-state__icon--error"><CircleAlert :size="24" /></span>
      <h3>无法打开知识库</h3><p>{{ loadError }}</p>
      <div><button class="button button--secondary" type="button" @click="loadDetail"><RefreshCw :size="16" />重新加载</button><button class="button button--ghost-dark" type="button" @click="router.push('/knowledge-bases')">返回目录</button></div>
    </section>

    <template v-else-if="knowledgeBase">
      <section class="detail-hero">
        <div class="detail-hero__icon"><Database :size="25" /></div>
        <div class="detail-hero__copy">
          <span>KNOWLEDGE BASE</span>
          <h2>{{ knowledgeBase.name }}</h2>
          <p>{{ knowledgeBase.description || '尚未填写业务说明。' }}</p>
          <div><span><Layers3 :size="14" />{{ knowledgeBase.embedding_model || '等待首份文档建立索引' }}</span><span v-if="knowledgeBase.embedding_dimension">{{ knowledgeBase.embedding_dimension }} DIM</span></div>
        </div>
        <div class="detail-hero__actions">
          <button class="button button--ghost" type="button" @click="router.push({ path: '/retrieval', query: { knowledgeBaseId } })"><Search :size="16" />检索验证</button>
          <button class="button button--ghost" type="button" @click="router.push({ path: '/assistant', query: { knowledgeBaseId } })"><MessageSquareText :size="16" />开始问答</button>
          <button class="button button--ghost" type="button" @click="openEditor"><Edit3 :size="16" />编辑信息</button>
          <button class="button button--primary" type="button" @click="openImport()"><Plus :size="17" />添加资料</button>
          <button class="icon-button detail-more" type="button" aria-label="删除知识库" @click="deleteOpen = true"><MoreHorizontal :size="19" /></button>
        </div>
      </section>

      <section class="document-metrics" aria-label="文档统计">
        <article><span><FileText :size="17" /></span><div><strong>{{ documents.length }}</strong><p>全部文档</p></div></article>
        <article><span class="is-success"><Check :size="17" /></span><div><strong>{{ readyCount }}</strong><p>索引就绪</p></div></article>
        <article><span class="is-progress"><LoaderCircle :size="17" /></span><div><strong>{{ processingCount }}</strong><p>正在处理</p></div></article>
        <article><span class="is-danger"><AlertTriangle :size="17" /></span><div><strong>{{ failedCount }}</strong><p>需要处理</p></div></article>
      </section>

      <section class="surface-panel document-library">
        <header class="document-library__header">
          <div><span>DOCUMENT INGESTION</span><h3>知识资料</h3><p>原始文件保持不可变，解析、分块和索引由后台任务完成。</p></div>
          <div><button class="button button--secondary" type="button" @click="openImport('web')"><Globe2 :size="16" />抓取网页</button><button class="button button--primary" type="button" @click="openImport('file')"><UploadCloud :size="16" />上传文件</button></div>
        </header>

        <div v-if="documents.length" class="document-list">
          <article v-for="item in documents" :key="item.id" class="document-row" :class="`document-row--${item.status.toLowerCase()}`">
            <div class="document-row__file"><component :is="fileIcon(item.latest_version?.file_extension)" :size="20" /></div>
            <div class="document-row__main">
              <div class="document-row__title"><strong>{{ item.display_name }}</strong><span :class="`status-badge status-badge--${item.status.toLowerCase()}`"><i />{{ statusCopy[item.status] }}</span></div>
              <div class="document-row__meta">
                <span>{{ item.latest_version?.file_extension.toUpperCase() || 'FILE' }}</span>
                <span>{{ formatSize(item.latest_version?.size_bytes) }}</span>
                <span>v{{ item.latest_version?.version_number || 1 }}</span>
                <span>{{ formatDate(item.updated_at) }}</span>
                <span v-if="item.visibility === 'RESTRICTED'"><ShieldCheck :size="13" />受限</span>
                <a v-if="item.latest_version?.source_url" :href="item.latest_version.source_url" target="_blank" rel="noopener noreferrer"><ExternalLink :size="13" />来源网页</a>
              </div>
              <div v-if="item.ingestion_job && ['PENDING', 'RUNNING'].includes(item.ingestion_job.status)" class="job-progress">
                <div><span :style="{ width: `${item.ingestion_job.progress_percent}%` }" /></div>
                <p><LoaderCircle :size="13" />{{ item.ingestion_job.stage }} · {{ item.ingestion_job.progress_percent }}%</p>
              </div>
              <p v-if="item.ingestion_job?.status === 'FAILED'" class="document-error"><AlertTriangle :size="14" />{{ item.ingestion_job.error_message || '摄取任务执行失败，请重试。' }}</p>
            </div>
            <button v-if="item.ingestion_job?.status === 'FAILED'" class="retry-button" type="button" @click="retryDocument(item)"><RotateCcw :size="15" />重新处理</button>
            <span v-else-if="item.status === 'READY'" class="document-ready-mark"><Check :size="17" /></span>
            <span v-else class="document-working-mark"><Clock3 :size="17" /></span>
          </article>
        </div>

        <div v-else class="document-empty">
          <div><UploadCloud :size="28" /></div><h3>还没有知识资料</h3>
          <p>上传一份公开或合成的制度文档，系统会自动完成解析、分块、Embedding和索引。</p>
          <div><button class="button button--primary" type="button" @click="openImport('file')"><UploadCloud :size="16" />上传第一份文件</button><button class="button button--secondary" type="button" @click="openImport('web')"><Link2 :size="16" />添加公开网页</button></div>
        </div>
      </section>
    </template>

    <Teleport to="body">
      <Transition name="modal-fade">
        <div v-if="importOpen" class="modal-backdrop" @mousedown.self="!importing && (importOpen = false)">
          <section class="dialog-card import-dialog" role="dialog" aria-modal="true" aria-labelledby="import-dialog-title">
            <header><div><span>DOCUMENT INGESTION</span><h3 id="import-dialog-title">添加知识资料</h3></div><button class="icon-button" type="button" aria-label="关闭弹窗" @click="importOpen = false"><X :size="18" /></button></header>
            <div class="import-tabs"><button type="button" :class="{ active: importMode === 'file' }" @click="importMode = 'file'; importError = ''"><UploadCloud :size="16" />本地文件</button><button type="button" :class="{ active: importMode === 'web' }" @click="importMode = 'web'; importError = ''"><Globe2 :size="16" />公开网页</button></div>
            <div v-if="importMode === 'file'" class="import-file-panel">
              <input id="knowledge-file" type="file" hidden accept=".pdf,.docx,.xlsx,.md,.markdown,.html,.htm" @change="selectFile(($event.target as HTMLInputElement).files?.[0])" />
              <label for="knowledge-file" class="drop-zone" :class="{ 'drop-zone--active': dragActive, 'drop-zone--selected': selectedFile }" @dragenter.prevent="dragActive = true" @dragover.prevent @dragleave.prevent="dragActive = false" @drop.prevent="handleDrop">
                <span><component :is="selectedFile ? FileText : UploadCloud" :size="26" /></span>
                <strong>{{ selectedFile ? selectedFile.name : '拖放文件到这里，或点击选择' }}</strong>
                <p>{{ selectedFile ? formatSize(selectedFile.size) : '支持 PDF、DOCX、XLSX、Markdown、HTML，最大 20 MB' }}</p>
              </label>
            </div>
            <label v-else class="field-group web-url-field"><span>公开网页地址</span><div><Globe2 :size="17" /><input v-model="webUrl" type="url" placeholder="https://example.com/policy.html" /></div><p>仅抓取公开静态HTML；系统会校验目标地址并阻止内网访问。</p></label>
            <div class="import-explainer"><Database :size="17" /><p><strong>摄取流程</strong>保存原始资料后，后台依次执行解析、分块、Embedding和pgvector索引。</p></div>
            <p v-if="importError" class="form-alert"><CircleAlert :size="16" />{{ importError }}</p>
            <footer><button class="button button--secondary" type="button" :disabled="importing" @click="importOpen = false">取消</button><button class="button button--primary" type="button" :disabled="importing || (importMode === 'file' ? !selectedFile : !webUrl.trim())" @click="submitImport"><span v-if="importing" class="button-spinner" />{{ importing ? '正在提交' : '开始摄取' }}</button></footer>
          </section>
        </div>
      </Transition>

      <Transition name="modal-fade">
        <div v-if="editOpen" class="modal-backdrop" @mousedown.self="!saving && (editOpen = false)">
          <section class="dialog-card" role="dialog" aria-modal="true" aria-labelledby="detail-editor-title">
            <header><div><span>KNOWLEDGE SETTINGS</span><h3 id="detail-editor-title">编辑知识库</h3></div><button class="icon-button" type="button" aria-label="关闭弹窗" @click="editOpen = false"><X :size="18" /></button></header>
            <form @submit.prevent="saveKnowledgeBase"><label class="field-group"><span>知识库名称</span><input v-model="editForm.name" maxlength="100" required /></label><label class="field-group"><span>业务说明</span><textarea v-model="editForm.description" maxlength="2000" rows="4" /></label><p v-if="editError" class="form-alert"><CircleAlert :size="16" />{{ editError }}</p><footer><button class="button button--secondary" type="button" :disabled="saving" @click="editOpen = false">取消</button><button class="button button--primary" type="submit" :disabled="saving || !editForm.name.trim()"><span v-if="saving" class="button-spinner" />{{ saving ? '正在保存' : '保存修改' }}</button></footer></form>
          </section>
        </div>
      </Transition>

      <Transition name="modal-fade">
        <div v-if="deleteOpen" class="modal-backdrop" @mousedown.self="!deleting && (deleteOpen = false)">
          <section class="dialog-card danger-dialog" role="alertdialog" aria-modal="true" aria-labelledby="delete-dialog-title">
            <div class="danger-dialog__icon"><Trash2 :size="23" /></div><h3 id="delete-dialog-title">删除“{{ knowledgeBase?.name }}”？</h3><p>知识库、文档版本、索引和会话记录将被删除。该操作无法撤销。</p><p v-if="deleteError" class="form-alert"><CircleAlert :size="16" />{{ deleteError }}</p><footer><button class="button button--secondary" type="button" :disabled="deleting" @click="deleteOpen = false">取消</button><button class="button button--danger" type="button" :disabled="deleting" @click="removeKnowledgeBase"><span v-if="deleting" class="button-spinner" />{{ deleting ? '正在删除' : '确认删除' }}</button></footer>
          </section>
        </div>
      </Transition>
    </Teleport>
  </div>
</template>
