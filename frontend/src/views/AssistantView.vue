<script setup lang="ts">
import {
  ArrowUp,
  BookOpenText,
  Bot,
  CheckCircle2,
  CircleAlert,
  Clock3,
  Database,
  FileText,
  LoaderCircle,
  MessageSquareText,
  Plus,
  RefreshCw,
  SearchCheck,
  ShieldCheck,
  Sparkles,
  Square,
  Trash2,
  UserRound,
  WandSparkles,
  Zap,
} from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import {
  ApiError,
  ChatStreamError,
  deleteConversation,
  getConversationMessages,
  listConversations,
  listKnowledgeBases,
  streamChat,
} from '@/services/api'
import { useAuthStore } from '@/stores/auth'
import type {
  ChatResponse,
  ChatStreamEvent,
  Citation,
  ConversationMessage,
  ConversationSummary,
  KnowledgeBase,
  ModelCall,
  RetrievalMode,
} from '@/types/api'

interface WorkspaceMessage {
  id: string
  role: 'USER' | 'ASSISTANT'
  content: string
  createdAt: Date
  citations: Citation[]
  refused: boolean
  refusalReason: string | null
  retrievalQuery: string | null
  retrievalMode: RetrievalMode | null
  modelCall: ModelCall | null
  citationAlignmentApplied: boolean
  streaming?: boolean
  interrupted?: boolean
  error?: string
}

const sampleQuestions = [
  '一线城市的住宿报销上限是多少？',
  '超过两万元的费用需要谁审批？',
  '个人娱乐消费可以报销吗？',
]

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const knowledgeBases = ref<KnowledgeBase[]>([])
const selectedKnowledgeBaseId = ref('')
const conversations = ref<ConversationSummary[]>([])
const conversationId = ref<string | null>(null)
const messages = ref<WorkspaceMessage[]>([])
const question = ref('')
const topK = ref(5)
const loading = ref(true)
const loadingConversation = ref(false)
const streaming = ref(false)
const streamPhase = ref('')
const pageError = ref('')
const conversationError = ref('')
const pendingDeleteId = ref('')
const activeCitationKey = ref('')
const messageScroll = ref<HTMLElement | null>(null)
let streamController: AbortController | null = null

const selectedKnowledgeBase = computed(() => knowledgeBases.value.find(
  (item) => item.id === selectedKnowledgeBaseId.value,
) || null)
const activeConversation = computed(() => conversations.value.find(
  (item) => item.id === conversationId.value,
) || null)
const assistantMessages = computed(() => messages.value.filter(
  (message) => message.role === 'ASSISTANT',
))
const totalCitations = computed(() => assistantMessages.value.reduce(
  (total, message) => total + message.citations.length,
  0,
))
const turnCount = computed(() => messages.value.filter((message) => message.role === 'USER').length)
const canSend = computed(() => Boolean(
  auth.token && selectedKnowledgeBaseId.value && question.value.trim() && !streaming.value,
))

function handleUnauthorized(error: unknown): boolean {
  if (error instanceof ApiError && error.status === 401) {
    auth.signOut()
    void router.replace('/auth')
    return true
  }
  return false
}

async function loadWorkspace(): Promise<void> {
  if (!auth.token) {
    loading.value = false
    void router.replace({ name: 'auth', query: { redirect: route.fullPath } })
    return
  }
  loading.value = true
  pageError.value = ''
  try {
    knowledgeBases.value = await listKnowledgeBases(auth.token)
    const requestedKnowledgeBaseId = typeof route.query.knowledgeBaseId === 'string'
      ? route.query.knowledgeBaseId
      : ''
    selectedKnowledgeBaseId.value = knowledgeBases.value.some(
      (item) => item.id === requestedKnowledgeBaseId,
    )
      ? requestedKnowledgeBaseId
      : knowledgeBases.value[0]?.id || ''
    if (selectedKnowledgeBaseId.value) {
      await refreshConversations()
      const requestedConversationId = typeof route.query.conversationId === 'string'
        ? route.query.conversationId
        : ''
      if (conversations.value.some((item) => item.id === requestedConversationId)) {
        await openConversation(requestedConversationId)
      } else {
        updateRoute()
      }
    }
  } catch (error) {
    if (!handleUnauthorized(error)) pageError.value = '无法加载问答工作空间，请检查后端服务。'
  } finally {
    loading.value = false
  }
}

async function refreshConversations(): Promise<void> {
  if (!auth.token || !selectedKnowledgeBaseId.value) return
  try {
    conversations.value = await listConversations(auth.token, selectedKnowledgeBaseId.value)
  } catch (error) {
    if (!handleUnauthorized(error)) conversationError.value = '会话列表加载失败。'
  }
}

async function selectKnowledgeBase(): Promise<void> {
  stopGeneration()
  conversationId.value = null
  messages.value = []
  conversations.value = []
  conversationError.value = ''
  pendingDeleteId.value = ''
  activeCitationKey.value = ''
  updateRoute()
  await refreshConversations()
}

function newConversation(): void {
  if (streaming.value) return
  conversationId.value = null
  messages.value = []
  conversationError.value = ''
  pendingDeleteId.value = ''
  activeCitationKey.value = ''
  updateRoute()
  void nextTick(scrollToBottom)
}

async function openConversation(id: string): Promise<void> {
  if (!auth.token || streaming.value) return
  loadingConversation.value = true
  conversationError.value = ''
  activeCitationKey.value = ''
  try {
    const response = await getConversationMessages(auth.token, id)
    if (response.knowledge_base_id !== selectedKnowledgeBaseId.value) {
      throw new Error('Conversation knowledge base mismatch')
    }
    conversationId.value = response.conversation_id
    messages.value = response.messages.map(mapConversationMessage)
    updateRoute()
    await nextTick(scrollToBottom)
  } catch (error) {
    if (!handleUnauthorized(error)) conversationError.value = error instanceof ApiError
      ? error.message
      : '无法加载该会话。'
  } finally {
    loadingConversation.value = false
  }
}

async function confirmDeleteConversation(id: string): Promise<void> {
  if (!auth.token || streaming.value) return
  conversationError.value = ''
  try {
    await deleteConversation(auth.token, id)
    if (conversationId.value === id) newConversation()
    pendingDeleteId.value = ''
    await refreshConversations()
  } catch (error) {
    if (!handleUnauthorized(error)) conversationError.value = error instanceof ApiError
      ? error.message
      : '删除会话失败。'
  }
}

async function sendQuestion(): Promise<void> {
  if (!canSend.value || !auth.token) return
  const text = question.value.trim()
  const optimisticId = `local-${Date.now()}`
  const userMessage: WorkspaceMessage = {
    id: `${optimisticId}-user`,
    role: 'USER',
    content: text,
    createdAt: new Date(),
    citations: [],
    refused: false,
    refusalReason: null,
    retrievalQuery: text,
    retrievalMode: null,
    modelCall: null,
    citationAlignmentApplied: false,
  }
  const assistantMessage: WorkspaceMessage = {
    id: `${optimisticId}-assistant`,
    role: 'ASSISTANT',
    content: '',
    createdAt: new Date(),
    citations: [],
    refused: false,
    refusalReason: null,
    retrievalQuery: null,
    retrievalMode: null,
    modelCall: null,
    citationAlignmentApplied: false,
    streaming: true,
  }
  messages.value.push(userMessage, assistantMessage)
  const trackedUserMessage = messages.value[messages.value.length - 2]!
  const trackedAssistantMessage = messages.value[messages.value.length - 1]!
  question.value = ''
  conversationError.value = ''
  activeCitationKey.value = ''
  streaming.value = true
  streamPhase.value = 'preparing'
  streamController = new AbortController()
  await nextTick(scrollToBottom)

  try {
    const done = await streamChat(
      auth.token,
      selectedKnowledgeBaseId.value,
      {
        question: text,
        conversation_id: conversationId.value,
        top_k: topK.value,
      },
      (event) => applyStreamEvent(event, trackedAssistantMessage),
      streamController.signal,
    )
    applyDone(done, trackedUserMessage, trackedAssistantMessage)
    await refreshConversations()
    updateRoute()
  } catch (error) {
    trackedAssistantMessage.streaming = false
    if (isAbortError(error)) {
      trackedAssistantMessage.interrupted = true
      trackedAssistantMessage.error = '生成已停止；已收到的临时文本不会作为完整回答保存。'
    } else {
      trackedAssistantMessage.error = error instanceof ChatStreamError || error instanceof ApiError
        ? error.message
        : '回答生成失败，请稍后重试。'
      conversationError.value = trackedAssistantMessage.error
      if (handleUnauthorized(error)) return
    }
    await refreshConversations()
  } finally {
    trackedAssistantMessage.streaming = false
    streaming.value = false
    streamPhase.value = ''
    streamController = null
    await nextTick(scrollToBottom)
  }
}

function applyStreamEvent(event: ChatStreamEvent, assistantMessage: WorkspaceMessage): void {
  if (event.event === 'status') {
    streamPhase.value = event.data.phase
    if (event.data.conversation_id) {
      conversationId.value = event.data.conversation_id
      updateRoute()
    }
    if (event.data.retrieval_query) assistantMessage.retrievalQuery = event.data.retrieval_query
  } else if (event.event === 'delta') {
    assistantMessage.content += event.data.text
  } else if (event.event === 'answer_reset') {
    assistantMessage.content = event.data.answer
    assistantMessage.refused = event.data.reason !== 'CITATION_ALIGNMENT'
    assistantMessage.refusalReason = event.data.reason
    assistantMessage.citationAlignmentApplied = event.data.reason === 'CITATION_ALIGNMENT'
  } else if (event.event === 'citation') {
    if (!assistantMessage.citations.some(
      (citation) => citation.source_index === event.data.source_index,
    )) assistantMessage.citations.push(event.data)
  }
  void nextTick(scrollToBottom)
}

function applyDone(
  response: ChatResponse,
  userMessage: WorkspaceMessage,
  assistantMessage: WorkspaceMessage,
): void {
  conversationId.value = response.conversation_id
  userMessage.id = response.user_message_id
  assistantMessage.id = response.assistant_message_id
  assistantMessage.content = response.answer
  assistantMessage.citations = response.citations
  assistantMessage.refused = response.refused
  assistantMessage.refusalReason = response.refusal_reason
  assistantMessage.retrievalQuery = response.retrieval_query
  assistantMessage.retrievalMode = response.retrieval_mode
  assistantMessage.modelCall = response.model_call
  assistantMessage.citationAlignmentApplied = response.citation_alignment_applied
  assistantMessage.streaming = false
}

function stopGeneration(): void {
  streamController?.abort()
}

function useSample(sample: string): void {
  question.value = sample
}

function mapConversationMessage(message: ConversationMessage): WorkspaceMessage {
  return {
    id: message.id,
    role: message.role,
    content: message.content,
    createdAt: new Date(message.created_at),
    citations: message.citations,
    refused: message.refused,
    refusalReason: message.refusal_reason,
    retrievalQuery: message.retrieval_query,
    retrievalMode: message.retrieval_mode,
    modelCall: message.model_call,
    citationAlignmentApplied: message.citation_alignment_applied,
  }
}

function toggleCitation(messageId: string, sourceIndex: number): void {
  const key = `${messageId}:${sourceIndex}`
  activeCitationKey.value = activeCitationKey.value === key ? '' : key
}

function isCitationOpen(messageId: string, sourceIndex: number): boolean {
  return activeCitationKey.value === `${messageId}:${sourceIndex}`
}

function formatLocation(citation: Citation): string {
  if (citation.page_start !== null) {
    return citation.page_end && citation.page_end !== citation.page_start
      ? `第 ${citation.page_start}–${citation.page_end} 页`
      : `第 ${citation.page_start} 页`
  }
  return `字符 ${citation.start_char}–${citation.end_char}`
}

function formatTime(value: Date): string {
  return new Intl.DateTimeFormat('zh-CN', { hour: '2-digit', minute: '2-digit' }).format(value)
}

function formatConversationTime(value: string): string {
  return new Intl.DateTimeFormat('zh-CN', { month: 'numeric', day: 'numeric' }).format(new Date(value))
}

function phaseLabel(): string {
  if (streamPhase.value === 'preparing') return '正在改写问题并检索证据'
  if (streamPhase.value === 'generating') return '证据已就绪，正在生成回答'
  return '正在运行RAG链路'
}

function refusalLabel(reason: string | null): string {
  const labels: Record<string, string> = {
    INSUFFICIENT_RETRIEVAL_SCORE: '检索证据不足',
    EMPTY_CONTEXT: '上下文为空',
    MODEL_INSUFFICIENT_EVIDENCE: '模型判断证据不足',
    INVALID_MODEL_CITATIONS: '引用校验未通过',
  }
  return reason ? labels[reason] || reason : '知识库无法回答'
}

function updateRoute(): void {
  const query: Record<string, string> = {}
  if (selectedKnowledgeBaseId.value) query.knowledgeBaseId = selectedKnowledgeBaseId.value
  if (conversationId.value) query.conversationId = conversationId.value
  void router.replace({ name: 'assistant', query })
}

function scrollToBottom(): void {
  const element = messageScroll.value
  if (element) element.scrollTop = element.scrollHeight
}

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

onMounted(() => void loadWorkspace())
onBeforeUnmount(stopGeneration)
</script>

<template>
  <div class="assistant-page page-enter">
    <section class="assistant-hero">
      <div>
        <span class="section-kicker"><Sparkles :size="14" /> GROUNDED ANSWER STUDIO</span>
        <h2>可信问答工作台</h2>
        <p>先检索证据，再流式生成回答；每个结论都能回到原文，每次拒答都有可审计原因。</p>
      </div>
      <div class="assistant-hero__metrics" aria-label="当前会话指标">
        <span><strong>{{ turnCount }}</strong>轮对话</span>
        <span><strong>{{ totalCitations }}</strong>条引用</span>
        <span><strong>SSE</strong>流式传输</span>
      </div>
    </section>

    <section v-if="loading" class="surface-panel assistant-page-state">
      <LoaderCircle class="spin-icon" :size="24" /><p>正在连接知识库与会话服务…</p>
    </section>

    <section v-else-if="pageError" class="surface-panel large-empty-state assistant-page-state">
      <span class="large-empty-state__icon large-empty-state__icon--error"><CircleAlert :size="24" /></span>
      <h3>问答工作空间加载失败</h3><p>{{ pageError }}</p>
      <button class="button button--secondary" type="button" @click="loadWorkspace"><RefreshCw :size="16" />重新加载</button>
    </section>

    <section v-else-if="!knowledgeBases.length" class="surface-panel large-empty-state assistant-page-state">
      <span class="large-empty-state__icon"><BookOpenText :size="24" /></span>
      <h3>还没有可问答的知识库</h3>
      <p>先创建知识库并完成至少一份文档的索引，再开始带引用的可信问答。</p>
      <RouterLink class="button button--primary" to="/knowledge-bases">前往知识库</RouterLink>
    </section>

    <div v-else class="assistant-workbench">
      <aside class="surface-panel conversation-panel">
        <header>
          <div><span>CONVERSATIONS</span><h3>会话空间</h3></div>
          <button type="button" aria-label="新建会话" :disabled="streaming" @click="newConversation"><Plus :size="17" /></button>
        </header>

        <label class="conversation-kb-select">
          <span>当前知识库</span>
          <div><Database :size="16" /><select v-model="selectedKnowledgeBaseId" :disabled="streaming" @change="selectKnowledgeBase"><option v-for="item in knowledgeBases" :key="item.id" :value="item.id">{{ item.name }}</option></select></div>
          <small><i :class="{ ready: selectedKnowledgeBase?.embedding_model }" />{{ selectedKnowledgeBase?.embedding_model || '等待建立索引' }}</small>
        </label>

        <button class="new-conversation-button" type="button" :disabled="streaming" @click="newConversation"><Plus :size="16" />新建对话</button>

        <div class="conversation-list-heading"><span>最近会话</span><strong>{{ conversations.length }}</strong></div>
        <p v-if="conversationError" class="conversation-error"><CircleAlert :size="14" />{{ conversationError }}</p>
        <div v-if="conversations.length" class="conversation-list">
          <article v-for="item in conversations" :key="item.id" :class="{ active: conversationId === item.id }">
            <button class="conversation-open" type="button" :disabled="streaming" @click="openConversation(item.id)">
              <MessageSquareText :size="16" />
              <span><strong>{{ item.title || '未命名会话' }}</strong><small>{{ Math.ceil(item.message_count / 2) }}轮 · {{ formatConversationTime(item.updated_at) }}</small></span>
            </button>
            <button class="conversation-delete" type="button" :aria-label="`删除会话 ${item.title || ''}`" :disabled="streaming" @click="pendingDeleteId = pendingDeleteId === item.id ? '' : item.id"><Trash2 :size="14" /></button>
            <div v-if="pendingDeleteId === item.id" class="conversation-delete-confirm"><span>确认删除？</span><button type="button" @click="confirmDeleteConversation(item.id)">删除</button><button type="button" @click="pendingDeleteId = ''">取消</button></div>
          </article>
        </div>
        <div v-else class="conversation-list-empty"><MessageSquareText :size="22" /><p>第一轮提问后，会话会在这里保留。</p></div>

        <footer><ShieldCheck :size="15" /><span>会话与引用按当前账号隔离</span></footer>
      </aside>

      <section class="surface-panel chat-stage">
        <header class="chat-stage__header">
          <div class="chat-agent-avatar"><Bot :size="20" /></div>
          <div><h3>{{ activeConversation?.title || 'Knowledge Copilot' }}</h3><p><i />{{ selectedKnowledgeBase?.name }} · 检索增强回答</p></div>
          <div class="chat-stage__badges"><span><SearchCheck :size="13" />Hybrid</span><span><Zap :size="13" />Streaming</span></div>
        </header>

        <div ref="messageScroll" class="message-scroll">
          <div v-if="loadingConversation" class="messages-loading"><LoaderCircle class="spin-icon" :size="22" /><span>正在恢复会话消息与引用…</span></div>

          <div v-else-if="!messages.length" class="chat-welcome">
            <span><WandSparkles :size="28" /></span>
            <p>KNOWLEDGE COPILOT</p>
            <h3>从一个可追溯的问题开始</h3>
            <p>系统会执行查询改写、混合检索、上下文组装、流式生成与引用校验；证据不足时会明确拒答。</p>
          </div>

          <article v-for="message in messages" v-else :key="message.id" class="chat-message" :class="[`chat-message--${message.role.toLowerCase()}`, { 'chat-message--refused': message.refused }]">
            <div class="chat-message__avatar"><UserRound v-if="message.role === 'USER'" :size="17" /><Bot v-else :size="18" /></div>
            <div class="chat-message__body">
              <header><strong>{{ message.role === 'USER' ? '你' : 'Knowledge Copilot' }}</strong><span>{{ formatTime(message.createdAt) }}</span><span v-if="message.refused" class="refusal-chip"><ShieldCheck :size="12" />已拒答</span></header>
              <div class="message-bubble">
                <p v-if="message.content" class="message-content">{{ message.content }}</p>
                <div v-if="message.streaming" class="streaming-line"><LoaderCircle class="spin-icon" :size="15" /><span>{{ phaseLabel() }}</span><i /></div>
                <div v-if="message.refused" class="refusal-note"><CircleAlert :size="16" /><div><strong>{{ refusalLabel(message.refusalReason) }}</strong><p>系统没有用资料外知识补全答案，你可以补充文档或调整问题。</p></div></div>
                <p v-if="message.error" class="message-error"><CircleAlert :size="15" />{{ message.error }}</p>

                <div v-if="message.citations.length" class="citation-chips">
                  <span>原文证据</span>
                  <button v-for="citation in message.citations" :key="citation.source_index" type="button" :class="{ active: isCitationOpen(message.id, citation.source_index) }" @click="toggleCitation(message.id, citation.source_index)">
                    <FileText :size="13" />{{ citation.source_label }} · {{ citation.document_name }}
                  </button>
                </div>

                <section v-for="citation in message.citations.filter((item) => isCitationOpen(message.id, item.source_index))" :key="`open-${citation.source_index}`" class="citation-evidence">
                  <header><div><span>{{ citation.source_label }}</span><strong>{{ citation.document_name }}</strong></div><small>{{ formatLocation(citation) }}</small></header>
                  <p>{{ citation.content }}</p>
                  <footer><span v-if="citation.heading_path?.length">{{ citation.heading_path.join(' / ') }}</span><span>Score {{ citation.score.toFixed(4) }}</span></footer>
                </section>
              </div>

              <footer v-if="message.role === 'ASSISTANT' && (message.retrievalQuery || message.modelCall)" class="answer-audit">
                <span v-if="message.retrievalQuery"><SearchCheck :size="13" />检索：{{ message.retrievalQuery }}</span>
                <span v-if="message.retrievalMode">{{ message.retrievalMode }}</span>
                <span v-if="message.modelCall"><Clock3 :size="13" />{{ message.modelCall.latency_ms }} ms</span>
                <span v-if="message.modelCall">{{ message.modelCall.total_tokens }} tokens</span>
                <span v-if="message.citationAlignmentApplied"><CheckCircle2 :size="13" />引用已对齐</span>
              </footer>
            </div>
          </article>
        </div>

        <footer class="chat-composer">
          <div v-if="messages.length < 2" class="composer-samples"><button v-for="sample in sampleQuestions" :key="sample" type="button" :disabled="streaming" @click="useSample(sample)">{{ sample }}</button></div>
          <div class="composer-box" :class="{ active: question.length }">
            <textarea v-model="question" maxlength="4000" rows="3" placeholder="向知识库提问，Ctrl + Enter 发送" :disabled="streaming || loadingConversation" @keydown.ctrl.enter.prevent="sendQuestion" />
            <div>
              <label><span>Top K</span><select v-model.number="topK" :disabled="streaming"><option v-for="value in [3, 5, 8, 10]" :key="value" :value="value">{{ value }}</option></select></label>
              <span>{{ question.length }}/4000</span>
              <button v-if="streaming" class="composer-stop" type="button" @click="stopGeneration"><Square :size="14" />停止</button>
              <button v-else class="composer-send" type="button" :disabled="!canSend" @click="sendQuestion"><ArrowUp :size="17" /><span>发送问题</span></button>
            </div>
          </div>
          <p><ShieldCheck :size="13" />回答仅依据当前账号可访问的文档；重要结论请点击引用核对原文。</p>
        </footer>
      </section>
    </div>
  </div>
</template>
