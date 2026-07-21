<script setup lang="ts">
import {
  ArrowRight,
  BarChart3,
  BookOpenText,
  BrainCircuit,
  CheckCircle2,
  CircleAlert,
  Clock3,
  Database,
  FileSearch,
  FileText,
  Hash,
  Info,
  Layers3,
  LoaderCircle,
  RefreshCw,
  Search,
  Sparkles,
  TextSearch,
  WandSparkles,
  Zap,
} from '@lucide/vue'
import { computed, onMounted, ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { ApiError, listKnowledgeBases, searchKnowledgeBase } from '@/services/api'
import { useAuthStore } from '@/stores/auth'
import type {
  KnowledgeBase,
  RetrievalHit,
  RetrievalMode,
  RetrievalSearchResponse,
} from '@/types/api'

interface RetrievalExperiment {
  id: string
  response: RetrievalSearchResponse
  durationMs: number
  createdAt: Date
}

const modeOptions: Array<{
  value: RetrievalMode
  label: string
  shortLabel: string
  description: string
  icon: typeof Search
}> = [
  { value: 'vector', label: '向量检索', shortLabel: 'Vector', description: '语义相似度召回', icon: BrainCircuit },
  { value: 'keyword', label: '关键词检索', shortLabel: 'Keyword', description: 'PostgreSQL全文匹配', icon: TextSearch },
  { value: 'hybrid', label: '混合检索', shortLabel: 'Hybrid', description: '双路召回与RRF融合', icon: Layers3 },
  { value: 'hybrid_rerank', label: '混合 + Rerank', shortLabel: 'Rerank', description: '融合候选后语义重排', icon: WandSparkles },
]
const sampleQueries = ['差旅住宿标准是多少？', '报销需要提供哪些材料？', '超过两万元由谁审批？']

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const knowledgeBases = ref<KnowledgeBase[]>([])
const selectedKnowledgeBaseId = ref('')
const loadingKnowledgeBases = ref(true)
const knowledgeBaseError = ref('')
const query = ref('')
const selectedMode = ref<RetrievalMode>('hybrid')
const topK = ref(5)
const searching = ref(false)
const searchError = ref('')
const experiments = ref<RetrievalExperiment[]>([])
const activeExperimentId = ref('')

const selectedKnowledgeBase = computed(() => knowledgeBases.value.find(
  (item) => item.id === selectedKnowledgeBaseId.value,
) || null)
const activeExperiment = computed(() => {
  if (!activeExperimentId.value) return null
  return experiments.value.find((item) => item.id === activeExperimentId.value) || null
})
const activeResponse = computed(() => activeExperiment.value?.response || null)
const selectedModeOption = computed(() => modeOptions.find((item) => item.value === selectedMode.value)!)
const scoreGuide = computed(() => {
  const mode = activeResponse.value?.mode
  if (mode === 'vector') return '主分数为余弦相似度，越接近1表示语义越相似。'
  if (mode === 'keyword') return '主分数来自PostgreSQL全文排名，只适合当前查询内排序。'
  if (mode === 'hybrid') return '主分数为RRF排名融合值，不是概率，也不等于相关性百分比。'
  if (mode === 'hybrid_rerank') return '主分数来自Rerank Provider，用于融合候选的最终排序。'
  return '不同模式的分数定义不同，不能直接作为同一量纲横向比较。'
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
  loadingKnowledgeBases.value = true
  knowledgeBaseError.value = ''
  try {
    knowledgeBases.value = await listKnowledgeBases(auth.token)
    const requestedId = typeof route.query.knowledgeBaseId === 'string'
      ? route.query.knowledgeBaseId
      : ''
    selectedKnowledgeBaseId.value = knowledgeBases.value.some((item) => item.id === requestedId)
      ? requestedId
      : knowledgeBases.value[0]?.id || ''
  } catch (error) {
    if (!handleUnauthorized(error)) knowledgeBaseError.value = '无法读取知识库列表。'
  } finally {
    loadingKnowledgeBases.value = false
  }
}

function selectKnowledgeBase(): void {
  experiments.value = []
  activeExperimentId.value = ''
  searchError.value = ''
  void router.replace({
    query: selectedKnowledgeBaseId.value
      ? { knowledgeBaseId: selectedKnowledgeBaseId.value }
      : {},
  })
}

function useSample(sample: string): void {
  query.value = sample
  searchError.value = ''
}

async function runSearch(): Promise<void> {
  if (!auth.token || !selectedKnowledgeBaseId.value || !query.value.trim()) return
  searching.value = true
  searchError.value = ''
  const startedAt = performance.now()
  try {
    const response = await searchKnowledgeBase(auth.token, selectedKnowledgeBaseId.value, {
      query: query.value.trim(),
      mode: selectedMode.value,
      top_k: topK.value,
    })
    const experiment: RetrievalExperiment = {
      id: `${Date.now()}-${response.mode}`,
      response,
      durationMs: Math.round(performance.now() - startedAt),
      createdAt: new Date(),
    }
    experiments.value = [
      experiment,
      ...experiments.value.filter((item) => !(
        item.response.mode === response.mode && item.response.query === response.query
      )),
    ].slice(0, 4)
    activeExperimentId.value = experiment.id
  } catch (error) {
    if (!handleUnauthorized(error)) {
      activeExperimentId.value = ''
      searchError.value = error instanceof ApiError ? error.message : '检索请求失败，请稍后重试。'
    }
  } finally {
    searching.value = false
  }
}

function modeLabel(mode: RetrievalMode): string {
  return modeOptions.find((item) => item.value === mode)?.shortLabel || mode
}

function formatScore(value: number | null, precision = 4): string {
  return value === null ? '—' : value.toFixed(precision)
}

function primaryScore(hit: RetrievalHit, mode: RetrievalMode): number {
  if (mode === 'vector') return hit.vector_score ?? hit.score
  if (mode === 'keyword') return hit.keyword_score ?? hit.score
  if (mode === 'hybrid') return hit.fusion_score ?? hit.score
  return hit.rerank_score ?? hit.score
}

function primaryScoreLabel(mode: RetrievalMode): string {
  if (mode === 'vector') return 'Vector score'
  if (mode === 'keyword') return 'Keyword score'
  if (mode === 'hybrid') return 'RRF fusion'
  return 'Rerank score'
}

function sourceLocation(hit: RetrievalHit): string {
  if (hit.page_start !== null) {
    return hit.page_end && hit.page_end !== hit.page_start
      ? `第 ${hit.page_start}–${hit.page_end} 页`
      : `第 ${hit.page_start} 页`
  }
  return `字符 ${hit.start_char}–${hit.end_char}`
}

function formatTime(value: Date): string {
  return new Intl.DateTimeFormat('zh-CN', {
    hour: '2-digit', minute: '2-digit', second: '2-digit',
  }).format(value)
}

onMounted(() => void loadKnowledgeBases())
</script>

<template>
  <div class="retrieval-page page-enter">
    <section class="retrieval-hero">
      <div>
        <span class="section-kicker"><Sparkles :size="14" /> RETRIEVAL OBSERVATORY</span>
        <h2>检索实验室</h2>
        <p>用同一个问题验证召回路径、排名分数和原文证据，让检索优化从“感觉”变成可解释实验。</p>
      </div>
      <div class="retrieval-hero__signal" aria-hidden="true"><span /><span /><span /><i /></div>
    </section>

    <div v-if="loadingKnowledgeBases" class="retrieval-loading surface-panel">
      <LoaderCircle :size="24" /><p>正在加载可访问的知识库…</p>
    </div>

    <section v-else-if="knowledgeBaseError" class="surface-panel large-empty-state retrieval-page-state">
      <span class="large-empty-state__icon large-empty-state__icon--error"><CircleAlert :size="24" /></span>
      <h3>知识库加载失败</h3><p>{{ knowledgeBaseError }}</p>
      <button class="button button--secondary" type="button" @click="loadKnowledgeBases"><RefreshCw :size="16" />重新加载</button>
    </section>

    <section v-else-if="!knowledgeBases.length" class="surface-panel large-empty-state retrieval-page-state">
      <span class="large-empty-state__icon"><BookOpenText :size="24" /></span>
      <h3>还没有可检索的知识库</h3>
      <p>先创建知识库并上传至少一份文档，完成索引后再进入检索实验。</p>
      <RouterLink class="button button--primary" to="/knowledge-bases">前往知识库 <ArrowRight :size="16" /></RouterLink>
    </section>

    <div v-else class="retrieval-workbench">
      <aside class="surface-panel retrieval-control">
        <header><div><span>EXPERIMENT SETUP</span><h3>检索参数</h3></div><span class="control-live"><i /> LIVE</span></header>

        <form @submit.prevent="runSearch">
          <label class="retrieval-field">
            <span>目标知识库</span>
            <div class="retrieval-select"><Database :size="16" /><select v-model="selectedKnowledgeBaseId" @change="selectKnowledgeBase"><option v-for="item in knowledgeBases" :key="item.id" :value="item.id">{{ item.name }}</option></select></div>
            <small v-if="selectedKnowledgeBase"><i :class="{ ready: selectedKnowledgeBase.embedding_model }" />{{ selectedKnowledgeBase.embedding_model || '尚未建立向量索引' }}</small>
          </label>

          <label class="retrieval-field">
            <span>测试问题</span>
            <textarea v-model="query" maxlength="2000" rows="4" placeholder="输入需要验证的企业知识问题" />
            <small>{{ query.length }}/2000</small>
          </label>

          <div class="query-presets">
            <span>示例问题</span>
            <button v-for="sample in sampleQueries" :key="sample" type="button" @click="useSample(sample)">{{ sample }}</button>
          </div>

          <fieldset class="mode-fieldset">
            <legend>检索策略</legend>
            <button v-for="item in modeOptions" :key="item.value" type="button" :class="{ active: selectedMode === item.value }" @click="selectedMode = item.value">
              <span><component :is="item.icon" :size="16" /></span><div><strong>{{ item.label }}</strong><small>{{ item.description }}</small></div><CheckCircle2 v-if="selectedMode === item.value" :size="15" />
            </button>
          </fieldset>

          <label class="top-k-control">
            <span><span>返回结果数</span><strong>Top {{ topK }}</strong></span>
            <input v-model.number="topK" type="range" min="1" max="10" step="1" />
            <small><span>1</span><span>10</span></small>
          </label>

          <p v-if="searchError" class="form-alert"><CircleAlert :size="16" />{{ searchError }}</p>
          <button class="button button--primary retrieval-submit" type="submit" :disabled="searching || !query.trim() || !selectedKnowledgeBaseId">
            <LoaderCircle v-if="searching" class="spin-icon" :size="16" /><Search v-else :size="16" />
            {{ searching ? '正在执行检索链路' : `运行 ${selectedModeOption.shortLabel} 实验` }}
          </button>
        </form>
      </aside>

      <main class="retrieval-results">
        <section v-if="experiments.length" class="experiment-strip surface-panel">
          <header><div><span>RECENT RUNS</span><h3>本轮实验对比</h3></div><p><Info :size="13" />仅比较相同问题更有意义</p></header>
          <div>
            <button v-for="experiment in experiments" :key="experiment.id" type="button" :class="{ active: activeExperiment?.id === experiment.id }" @click="activeExperimentId = experiment.id">
              <span>{{ modeLabel(experiment.response.mode) }}</span>
              <strong>{{ experiment.response.results.length }} hits</strong>
              <small>{{ experiment.durationMs }} ms · {{ experiment.response.cache_hit ? 'cache' : 'fresh' }}</small>
            </button>
          </div>
        </section>

        <section v-if="activeExperiment && activeResponse" class="surface-panel result-panel">
          <header class="result-summary">
            <div><span>RETRIEVAL RESULT</span><h3>“{{ activeResponse.query }}”</h3><p>{{ modeLabel(activeResponse.mode) }} · Top {{ activeResponse.results.length }} · {{ formatTime(activeExperiment.createdAt) }}</p></div>
            <span class="result-status"><CheckCircle2 :size="15" />执行完成</span>
          </header>

          <div class="retrieval-metrics">
            <article><span><Clock3 :size="16" /></span><div><strong>{{ activeExperiment.durationMs }} ms</strong><p>客户端总耗时</p></div></article>
            <article><span><BrainCircuit :size="16" /></span><div><strong>{{ activeResponse.vector_candidate_count }}</strong><p>向量候选</p></div></article>
            <article><span><TextSearch :size="16" /></span><div><strong>{{ activeResponse.keyword_candidate_count }}</strong><p>关键词候选</p></div></article>
            <article><span><Zap :size="16" /></span><div><strong>{{ activeResponse.cache_hit ? 'HIT' : 'MISS' }}</strong><p>Redis缓存</p></div></article>
          </div>

          <div class="retrieval-model-line">
            <span v-if="activeResponse.embedding_model"><BrainCircuit :size="13" />{{ activeResponse.embedding_model }}</span>
            <span v-if="activeResponse.rerank_model"><WandSparkles :size="13" />{{ activeResponse.rerank_model }}</span>
            <span v-if="activeResponse.rerank_latency_ms !== null"><Clock3 :size="13" />Rerank {{ activeResponse.rerank_latency_ms }} ms</span>
            <span v-if="activeResponse.rerank_total_tokens"><Hash :size="13" />{{ activeResponse.rerank_total_tokens }} tokens</span>
          </div>

          <div class="score-guide"><Info :size="15" /><p><strong>{{ primaryScoreLabel(activeResponse.mode) }}</strong>{{ scoreGuide }}</p></div>

          <div v-if="activeResponse.results.length" class="retrieval-hit-list">
            <article v-for="(hit, index) in activeResponse.results" :key="hit.chunk_id" class="retrieval-hit">
              <div class="retrieval-hit__rank"><span>RANK</span><strong>{{ String(index + 1).padStart(2, '0') }}</strong></div>
              <div class="retrieval-hit__body">
                <header>
                  <div><span><FileText :size="14" />{{ hit.document_name }}</span><small v-if="hit.heading_path?.length">{{ hit.heading_path.join(' / ') }}</small></div>
                  <div class="primary-score"><span>{{ primaryScoreLabel(activeResponse.mode) }}</span><strong>{{ formatScore(primaryScore(hit, activeResponse.mode), activeResponse.mode === 'hybrid' ? 5 : 4) }}</strong></div>
                </header>
                <p class="retrieval-hit__content">{{ hit.content }}</p>
                <footer>
                  <div class="score-pills">
                    <span v-if="hit.vector_score !== null">Vector {{ formatScore(hit.vector_score) }}<small v-if="hit.vector_rank">#{{ hit.vector_rank }}</small></span>
                    <span v-if="hit.keyword_score !== null">Keyword {{ formatScore(hit.keyword_score) }}<small v-if="hit.keyword_rank">#{{ hit.keyword_rank }}</small></span>
                    <span v-if="hit.fusion_score !== null">RRF {{ formatScore(hit.fusion_score, 5) }}</span>
                    <span v-if="hit.rerank_score !== null">Rerank {{ formatScore(hit.rerank_score) }}</span>
                  </div>
                  <span class="source-location"><FileSearch :size="13" />{{ sourceLocation(hit) }}</span>
                </footer>
              </div>
            </article>
          </div>

          <div v-else class="retrieval-empty-result"><FileSearch :size="26" /><h3>没有召回文本块</h3><p>尝试换一种检索模式、调整问题表达，或确认知识库已经完成索引。</p></div>
        </section>

        <section v-else class="surface-panel retrieval-welcome">
          <div class="retrieval-welcome__visual"><span /><span /><div><BarChart3 :size="25" /></div></div>
          <span>READY TO EXPERIMENT</span><h3>运行第一组检索实验</h3>
          <p>建议先使用混合检索，再用相同问题运行向量、关键词和Rerank模式，观察候选来源与排序变化。</p>
          <div class="retrieval-flow"><span>Query</span><i /><span>Recall</span><i /><span>Fusion</span><i /><span>Evidence</span></div>
        </section>
      </main>
    </div>
  </div>
</template>
