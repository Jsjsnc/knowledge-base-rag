<script setup lang="ts">
import { ArrowLeft, BookOpenCheck, Braces, CircleDashed, Sparkles } from '@lucide/vue'
import { computed } from 'vue'
import { RouterLink, useRoute } from 'vue-router'

const route = useRoute()
const title = computed(() => String(route.meta.title || '功能模块'))

const moduleCopy = computed(() => ({
  'knowledge-bases': ['文档与权限工作台', '上传、摄取任务、版本与成员权限将在M6.2接入真实API。'],
  retrieval: ['可解释检索实验室', '在同一个视图中比较检索模式、排序分数与原文证据。'],
  assistant: ['带证据的流式问答', '让答案、引用和拒答原因在生成过程中清晰可见。'],
  evaluations: ['可复现效果评测', '展示真实实验配置、检索指标与逐题错误分析。'],
}[String(route.name)] || ['正在构建', '这个模块会在后续里程碑中完成。']))
</script>

<template>
  <div class="coming-soon page-enter">
    <section class="coming-soon__card">
      <div class="coming-soon__status"><CircleDashed :size="15" /> M6 PRODUCT ROADMAP</div>
      <div class="coming-soon__visual">
        <span class="coming-soon__ring coming-soon__ring--one" />
        <span class="coming-soon__ring coming-soon__ring--two" />
        <div><Braces :size="30" /></div>
        <i><Sparkles :size="15" /></i>
      </div>
      <span>{{ title }}</span>
      <h2>{{ moduleCopy[0] }}</h2>
      <p>{{ moduleCopy[1] }}</p>
      <div class="coming-soon__milestone"><BookOpenCheck :size="18" /><span><strong>当前阶段</strong>应用骨架与身份认证已就绪</span></div>
      <RouterLink class="button button--primary" to="/"><ArrowLeft :size="17" />返回工作台</RouterLink>
    </section>
  </div>
</template>
