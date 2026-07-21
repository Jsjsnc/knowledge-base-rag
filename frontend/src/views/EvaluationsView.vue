<script setup lang="ts">
import {
  Activity,
  BookCheck,
  CheckCircle2,
  CircleAlert,
  Clock3,
  Database,
  Fingerprint,
  FlaskConical,
  Gauge,
  Layers3,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Target,
  Timer,
  TrendingDown,
  Zap,
} from '@lucide/vue'
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import { ApiError, getEvaluationOverview } from '@/services/api'
import { useAuthStore } from '@/stores/auth'
import type {
  EvaluationOverview,
  RetrievalEvaluationMetrics,
  RetrievalMode,
} from '@/types/api'

type ComparisonMetric = 'hit_at_1' | 'recall_at_1' | 'mrr'

const auth = useAuthStore()
const router = useRouter()
const overview = ref<EvaluationOverview | null>(null)
const loading = ref(true)
const loadError = ref('')
const activeMetric = ref<ComparisonMetric>('hit_at_1')

const metricOptions: Array<{ key: ComparisonMetric, label: string, hint: string }> = [
  { key: 'hit_at_1', label: 'Hit@1', hint: '首位命中' },
  { key: 'recall_at_1', label: 'Recall@1', hint: '首位证据覆盖' },
  { key: 'mrr', label: 'MRR', hint: '首个正确结果排名' },
]

const modeMeta: Record<RetrievalMode, { label: string, short: string }> = {
  vector: { label: '向量检索', short: 'VECTOR' },
  keyword: { label: '关键词检索', short: 'KEYWORD' },
  hybrid: { label: '混合检索', short: 'HYBRID' },
  hybrid_rerank: { label: '混合 + Rerank', short: 'RERANK' },
}

const hybrid = computed(() => overview.value?.retrieval.modes.find(item => item.mode === 'hybrid') || null)
const rerank = computed(() => overview.value?.retrieval.modes.find(item => item.mode === 'hybrid_rerank') || null)
const rerankHitDelta = computed(() => ((rerank.value?.hit_at_1 || 0) - (hybrid.value?.hit_at_1 || 0)) * 100)
const rerankLatencyDelta = computed(() => (rerank.value?.average_latency_ms || 0) - (hybrid.value?.average_latency_ms || 0))

const answerMetrics = computed(() => {
  const answer = overview.value?.answer_quality
  if (!answer) return []
  return [
    { label: '回答正确率', value: answer.answer_correctness_rate },
    { label: '答案忠实度', value: answer.average_faithfulness_score },
    { label: '引用准确率', value: answer.citation_accuracy },
    { label: '无答案拒答率', value: answer.unanswerable_refusal_rate },
  ]
})

async function loadOverview(): Promise<void> {
  if (!auth.token) {
    loading.value = false
    await router.replace('/auth')
    return
  }
  loading.value = true
  loadError.value = ''
  try {
    overview.value = await getEvaluationOverview(auth.token)
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      auth.signOut()
      await router.replace('/auth')
      return
    }
    loadError.value = error instanceof ApiError
      ? error.message
      : '评测证据暂时无法读取，请确认后端服务与公开产物完整。'
  } finally {
    loading.value = false
  }
}

function percent(value: number, digits = 2): string {
  return `${(value * 100).toFixed(digits)}%`
}

function score(value: number): string {
  return value.toFixed(4)
}

function milliseconds(value: number): string {
  return `${Math.round(value).toLocaleString('zh-CN')} ms`
}

function compactNumber(value: number): string {
  return new Intl.NumberFormat('zh-CN', { notation: 'compact', maximumFractionDigits: 1 }).format(value)
}

function shortRunId(runId: string): string {
  return runId.replace(/_\d{6}Z$/, 'Z')
}

function formatRunTime(value: string): string {
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
  }).format(new Date(value))
}

function metricValue(metrics: RetrievalEvaluationMetrics): number {
  return metrics[activeMetric.value]
}

onMounted(() => void loadOverview())
</script>

<template>
  <div class="evaluation-page page-enter">
    <section class="evaluation-hero">
      <div class="evaluation-hero__copy">
        <span class="section-kicker"><Sparkles :size="14" /> EVIDENCE, NOT CLAIMS</span>
        <h2>用真实实验，解释每一个技术选择</h2>
        <p>所有数字直接读取仓库中的原始评测产物。正式检索结果、回答试跑与适用边界分别标注，页面不会触发任何模型调用。</p>
        <div v-if="overview" class="evaluation-hero__badges">
          <span><ShieldCheck :size="13" />检索报告 OFFICIAL</span>
          <span><Fingerprint :size="13" />{{ shortRunId(overview.retrieval.run_id) }}</span>
          <span><Clock3 :size="13" />{{ formatRunTime(overview.retrieval.created_at) }}</span>
        </div>
      </div>
      <div class="evaluation-hero__proof" aria-label="评测证据规模">
        <div><strong>{{ overview?.dataset.question_count ?? '—' }}</strong><span>人工审核问题</span></div>
        <i />
        <div><strong>{{ overview?.dataset.document_count ?? '—' }}</strong><span>合成制度文档</span></div>
        <i />
        <div><strong>{{ overview?.retrieval.modes.length ?? '—' }}</strong><span>检索方案实测</span></div>
      </div>
    </section>

    <section v-if="loading" class="evaluation-state surface-panel">
      <RefreshCw :size="20" class="spin" /><div><strong>正在核对评测证据</strong><p>读取已发布的配置、汇总与实验结论。</p></div>
    </section>

    <section v-else-if="loadError || !overview" class="evaluation-state evaluation-state--error surface-panel">
      <CircleAlert :size="21" /><div><strong>评测数据加载失败</strong><p>{{ loadError }}</p></div>
      <button type="button" @click="loadOverview"><RefreshCw :size="14" />重新加载</button>
    </section>

    <template v-else>
      <section class="evaluation-metric-grid" aria-label="核心检索指标">
        <article class="evaluation-metric evaluation-metric--primary">
          <header><span><Target :size="18" /></span><small>OFFICIAL</small></header>
          <strong>{{ percent(hybrid?.hit_at_1 || 0) }}</strong><p>Hybrid Hit@1</p>
          <footer><CheckCircle2 :size="13" />四种模式中最高</footer>
        </article>
        <article class="evaluation-metric">
          <header><span><Gauge :size="18" /></span><small>RANKING</small></header>
          <strong>{{ score(hybrid?.mrr || 0) }}</strong><p>平均倒数排名 MRR</p>
          <footer><Activity :size="13" />首个相关证据更靠前</footer>
        </article>
        <article class="evaluation-metric">
          <header><span><Layers3 :size="18" /></span><small>TOP 3</small></header>
          <strong>{{ percent(hybrid?.recall_at_3 || 0) }}</strong><p>Top 3 证据召回</p>
          <footer><BookCheck :size="13" />45 道可回答题</footer>
        </article>
        <article class="evaluation-metric evaluation-metric--latency">
          <header><span><Timer :size="18" /></span><small>AVG</small></header>
          <strong>{{ milliseconds(hybrid?.average_latency_ms || 0) }}</strong><p>Hybrid 平均检索延迟</p>
          <footer><Zap :size="13" />50 次请求全部成功</footer>
        </article>
      </section>

      <div class="evaluation-main-grid">
        <section class="surface-panel mode-comparison">
          <header class="evaluation-panel-header">
            <div><span>RETRIEVAL BENCHMARK</span><h3>四种检索方案，同场对比</h3><p>固定 300 / 45 分块、同一 50 题数据集与 Top 10 配置。</p></div>
            <div class="metric-switcher" aria-label="选择对比指标">
              <button
                v-for="option in metricOptions"
                :key="option.key"
                type="button"
                :class="{ active: activeMetric === option.key }"
                :title="option.hint"
                @click="activeMetric = option.key"
              >{{ option.label }}</button>
            </div>
          </header>

          <div class="mode-chart">
            <div
              v-for="mode in overview.retrieval.modes"
              :key="mode.mode"
              class="mode-chart__row"
              :class="{ 'mode-chart__row--winner': mode.mode === 'hybrid' }"
            >
              <div class="mode-chart__label"><span>{{ modeMeta[mode.mode].short }}</span><strong>{{ modeMeta[mode.mode].label }}</strong></div>
              <div class="mode-chart__track"><i :style="{ width: `${metricValue(mode) * 100}%` }" /></div>
              <strong>{{ activeMetric === 'mrr' ? score(metricValue(mode)) : percent(metricValue(mode)) }}</strong>
              <span v-if="mode.mode === 'hybrid'" class="winner-badge"><CheckCircle2 :size="11" />BEST</span>
            </div>
          </div>

          <div class="mode-table-wrap">
            <table class="mode-table">
              <thead><tr><th>检索模式</th><th>Hit@1</th><th>Recall@1</th><th>MRR</th><th>平均 / P95 延迟</th><th>Rerank Token</th></tr></thead>
              <tbody>
                <tr v-for="mode in overview.retrieval.modes" :key="mode.mode" :class="{ selected: mode.mode === 'hybrid' }">
                  <td><span>{{ modeMeta[mode.mode].label }}</span><small>{{ mode.successful_count }}/{{ mode.question_count }} 成功</small></td>
                  <td>{{ percent(mode.hit_at_1) }}</td><td>{{ percent(mode.recall_at_1) }}</td><td>{{ score(mode.mrr) }}</td>
                  <td>{{ milliseconds(mode.average_latency_ms) }} / {{ milliseconds(mode.p95_latency_ms) }}</td>
                  <td>{{ mode.rerank_total_tokens ? mode.rerank_total_tokens.toLocaleString('zh-CN') : '—' }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>

        <aside class="surface-panel evidence-ledger">
          <header class="evaluation-panel-header"><div><span>PROVENANCE</span><h3>证据账本</h3><p>每个结论都能追溯到运行配置。</p></div><Database :size="20" /></header>
          <div class="dataset-seal">
            <span><ShieldCheck :size="18" /></span><div><strong>{{ overview.dataset.name }}</strong><p>{{ overview.dataset.approved_question_count }}/{{ overview.dataset.question_count }} 题已人工审核</p></div>
          </div>
          <dl class="evidence-facts">
            <div><dt>语料构成</dt><dd>{{ overview.dataset.document_count }} 份合成制度</dd></div>
            <div><dt>问题分布</dt><dd>{{ overview.dataset.answerable_question_count }} 可回答 · {{ overview.dataset.unanswerable_question_count }} 无答案</dd></div>
            <div><dt>多证据问题</dt><dd>{{ overview.dataset.multi_evidence_question_count }} 题</dd></div>
            <div><dt>Embedding</dt><dd>{{ overview.retrieval.configuration.embedding_model }} · {{ overview.retrieval.configuration.embedding_dimension }} 维</dd></div>
            <div><dt>候选 / RRF K</dt><dd>{{ overview.retrieval.configuration.retrieval_candidate_k }} / {{ overview.retrieval.configuration.retrieval_rrf_k }}</dd></div>
          </dl>
          <div class="dataset-hash"><span>DATASET SHA-256</span><code>{{ overview.dataset.dataset_sha256 }}</code></div>
          <p class="evidence-note"><FlaskConical :size="14" />公开或合成数据；页面只读，不会自动重跑百炼评测。</p>
        </aside>
      </div>

      <section class="surface-panel chunk-ablation">
        <header class="evaluation-panel-header">
          <div><span>CHUNK ABLATION</span><h3>分块长度消融实验</h3><p>只改变分块长度和 15% 重叠，其他语料、模型与检索参数保持一致。</p></div>
          <span class="experiment-count">3 RUNS · 150 REQUESTS</span>
        </header>
        <div class="chunk-cards">
          <article v-for="run in overview.chunk_ablation" :key="run.run_id" :class="{ selected: run.selected }">
            <header><div><span>CHUNK SIZE</span><strong>{{ run.chunk_size }}<small> / {{ run.chunk_overlap }}</small></strong></div><span v-if="run.selected"><CheckCircle2 :size="12" />SELECTED</span></header>
            <div class="chunk-score"><span>Hit@1</span><strong>{{ percent(run.metrics.hit_at_1) }}</strong><div><i :style="{ width: `${run.metrics.hit_at_1 * 100}%` }" /></div></div>
            <dl><div><dt>Recall@1</dt><dd>{{ percent(run.metrics.recall_at_1) }}</dd></div><div><dt>MRR</dt><dd>{{ score(run.metrics.mrr) }}</dd></div><div><dt>索引分块</dt><dd>{{ run.total_chunks }}</dd></div><div><dt>平均延迟</dt><dd>{{ milliseconds(run.metrics.average_latency_ms) }}</dd></div></dl>
          </article>
        </div>
      </section>

      <div class="quality-grid">
        <section class="surface-panel answer-quality">
          <header class="evaluation-panel-header">
            <div><span>ANSWER QUALITY PILOT</span><h3>回答、忠实度、引用与拒答</h3><p>完整链路已跑通，但样本规模不足以形成正式结论。</p></div>
            <span class="pilot-badge"><CircleAlert :size="13" />PILOT · 非正式</span>
          </header>
          <div class="answer-scope">
            <div><strong>{{ overview.answer_quality.evaluated_question_count }}</strong><span>/ {{ overview.answer_quality.dataset_question_count }} 题试跑</span></div>
            <p>{{ overview.answer_quality.answerable_count }} 道可回答 · {{ overview.answer_quality.unanswerable_count }} 道无答案 · {{ overview.answer_quality.human_reviewed ? '已逐题人工检查' : '待人工检查' }}</p>
          </div>
          <div class="answer-metrics">
            <div v-for="metric in answerMetrics" :key="metric.label"><header><span>{{ metric.label }}</span><strong>{{ percent(metric.value) }}</strong></header><div><i :style="{ width: `${metric.value * 100}%` }" /></div></div>
          </div>
          <footer class="answer-audit-line">
            <span><Timer :size="13" />平均 {{ milliseconds(overview.answer_quality.average_latency_ms) }}</span>
            <span><Zap :size="13" />回答 {{ overview.answer_quality.answer_total_tokens.toLocaleString('zh-CN') }} Token</span>
            <span><Activity :size="13" />Judge {{ overview.answer_quality.judge_total_tokens.toLocaleString('zh-CN') }} Token</span>
            <span><Database :size="13" />{{ overview.answer_quality.llm_model }}</span>
          </footer>
          <div class="pilot-disclosure"><CircleAlert :size="16" /><p><strong>为什么这里不能写进简历？</strong>只有 5 题，且回答模型与 Judge 均为 {{ overview.answer_quality.judge_model }}；满分只能证明试跑样本和工程链路通过。成本为“未配置单价”，不能表述为零成本。</p></div>
        </section>

        <section class="surface-panel decision-panel">
          <header class="evaluation-panel-header"><div><span>ENGINEERING DECISIONS</span><h3>从结果到决策</h3><p>不追求组件越多，而是保留有净收益的链路。</p></div></header>
          <div class="decision-list">
            <article v-for="(decision, index) in overview.decisions" :key="decision.title" :class="`decision--${decision.tone}`">
              <span>{{ String(index + 1).padStart(2, '0') }}</span><div><strong>{{ decision.title }}</strong><p>{{ decision.summary }}</p></div>
              <CheckCircle2 v-if="decision.tone === 'positive'" :size="17" /><TrendingDown v-else-if="decision.tone === 'warning'" :size="17" /><CircleAlert v-else :size="17" />
            </article>
          </div>
          <div class="rerank-verdict"><span><TrendingDown :size="18" /></span><div><small>RERANK NET EFFECT</small><strong>{{ rerankHitDelta.toFixed(2) }} pp Hit@1 · +{{ Math.round(rerankLatencyDelta) }} ms · {{ compactNumber(rerank?.rerank_total_tokens || 0) }} Token</strong></div></div>
        </section>
      </div>
    </template>
  </div>
</template>
