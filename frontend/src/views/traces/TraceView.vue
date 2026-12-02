<template>
  <div class="page-container trace-page">
    <!-- 顶部：筛选 + 刷新 -->
    <div class="trace-toolbar">
      <div class="toolbar-left">
        <el-input
          v-model="keyword"
          placeholder="搜索提问关键词"
          clearable
          class="toolbar-search"
          @keyup.enter="reload"
          @clear="reload"
        >
          <template #prefix><el-icon><Search /></el-icon></template>
        </el-input>
        <el-select v-model="routeFilter" class="toolbar-route" placeholder="全部路由" @change="reload">
          <el-option label="全部路由" value="" />
          <el-option label="RAG 直调" value="rag_direct" />
          <el-option label="非业务直达" value="non_business" />
          <el-option label="ReAct" value="react" />
          <el-option label="缓存命中" value="cache_hit" />
        </el-select>
      </div>
      <div class="toolbar-right">
        <span class="toolbar-hint">仅管理员可见 · 记录含提问原文</span>
        <el-button :loading="toolsLoading" @click="openTools">
          <el-icon><Setting /></el-icon>
          <span>工具清单</span>
        </el-button>
        <el-button :loading="loading" @click="reload">
          <el-icon><Refresh /></el-icon>
          <span>刷新</span>
        </el-button>
      </div>
    </div>

    <div class="trace-body">
      <!-- 左：记录列表 -->
      <aside class="trace-sidebar">
        <TraceList :items="records" :selected-id="selectedId" @select="loadDetail" />
        <div v-if="total > pageSize" class="trace-pager">
          <el-button size="small" :disabled="page <= 1" @click="turnPage(-1)">上一页</el-button>
          <span class="pager-text">{{ page }} / {{ Math.ceil(total / pageSize) }}</span>
          <el-button size="small" :disabled="page * pageSize >= total" @click="turnPage(1)">下一页</el-button>
        </div>
      </aside>

      <!-- 右：详情 -->
      <section class="trace-detail">
        <!-- 未开启 / 加载失败 -->
        <div v-if="errorText" class="detail-state">
          <el-icon :size="36"><WarningFilled /></el-icon>
          <p>{{ errorText }}</p>
          <p class="state-hint">检查 backend/app/config/hybrid_config.yml 的 ENABLE_TRACE_API</p>
        </div>

        <div v-else-if="!detail" class="detail-state">
          <el-icon :size="36"><DataLine /></el-icon>
          <p>{{ loading ? '加载中…' : '选择左侧任意一条记录查看阶段耗时' }}</p>
        </div>

        <template v-else>
          <!-- 指标卡 -->
          <div class="metric-row">
            <div class="metric-card">
              <span class="metric-label">总耗时</span>
              <span class="metric-value">{{ formatMs(detail.total_ms) }}</span>
            </div>
            <div class="metric-card">
              <span class="metric-label">路由</span>
              <span class="metric-value metric-small">{{ routeLabel(detail.route) }}</span>
            </div>
            <div class="metric-card">
              <span class="metric-label">命中文档片段</span>
              <span class="metric-value">{{ docCount }}</span>
            </div>
            <div class="metric-card">
              <span class="metric-label">答案缓存</span>
              <span class="metric-value metric-small">{{ detail.route === 'cache_hit' ? '已命中' : '未命中' }}</span>
            </div>
          </div>

          <!-- 提问 + 路由原因 -->
          <div class="detail-header">
            <p class="detail-query">{{ detail.query }}</p>
            <p class="detail-meta">
              <span>{{ detail.started_at?.replace('T', ' ') }}</span>
              <span class="meta-sep">·</span>
              <span>{{ detail.answer_source }}</span>
              <span v-if="detail.route_reason" class="meta-sep">·</span>
              <span v-if="detail.route_reason">{{ detail.route_reason }}</span>
            </p>
          </div>

          <!-- 瀑布 -->
          <div class="detail-block">
            <div class="block-head">
              <span class="block-title">阶段耗时</span>
              <span class="block-hint">空隙表示该段时间没有埋点（如提示词组装）</span>
            </div>
            <TraceWaterfall :spans="detail.spans || []" :total-ms="detail.total_ms || 0" />
          </div>

          <!-- ReAct 步骤（有才显示） -->
          <div v-if="(detail.steps || []).length" class="detail-block">
            <div class="block-head">
              <span class="block-title">ReAct 步骤</span>
              <span class="block-hint">共 {{ detail.steps.length }} 步</span>
            </div>
            <el-collapse>
              <el-collapse-item
                v-for="step in detail.steps"
                :key="step.step"
                :name="step.step"
              >
                <template #title>
                  <span class="step-title">
                    第 {{ step.step }} 步 · {{ step.action }} · {{ formatMs(step.elapsed_ms) }}
                  </span>
                </template>
                <div class="step-body">
                  <p><b>thought</b>：{{ step.thought || '—' }}</p>
                  <p><b>action_input</b>：<code>{{ stringify(step.action_input) }}</code></p>
                  <p><b>observation</b>：<code>{{ stringify(step.observation) }}</code></p>
                </div>
              </el-collapse-item>
            </el-collapse>
          </div>

          <!-- 原始 JSON -->
          <div class="detail-block">
            <div class="block-head">
              <span class="block-title">原始数据</span>
              <span class="block-hint">trace_id: {{ detail.trace_id }}</span>
            </div>
            <el-collapse>
              <el-collapse-item name="raw">
                <template #title><span class="step-title">展开 JSON</span></template>
                <pre class="raw-json">{{ stringify(detail) }}</pre>
              </el-collapse-item>
            </el-collapse>
          </div>
        </template>
      </section>
    </div>

    <!-- MCP 风格工具清单 -->
    <el-dialog v-model="toolsVisible" title="Agent 工具清单（MCP 风格）" width="760px">
      <p class="tools-hint">
        模型每轮从下列函数中选择一个，输出 <code>action</code> 与 <code>action_input</code>；
        工具返回写入 <code>observation</code>，可在上方 ReAct 步骤中逐步回放。
      </p>
      <el-table :data="toolDescriptors" border size="small" max-height="420">
        <el-table-column prop="name" label="function_call" width="140" />
        <el-table-column prop="description" label="说明" min-width="240" />
        <el-table-column label="inputSchema" min-width="300">
          <template #default="{ row }">
            <pre class="tool-schema">{{ stringify(row.inputSchema) }}</pre>
          </template>
        </el-table-column>
      </el-table>
      <template #footer>
        <el-button @click="toolsVisible = false">关闭</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
/**
 * 链路追踪页：左侧问答记录列表 + 右侧单次请求的阶段耗时瀑布
 *
 * 数据来自 /api/debug/traces（列表）与 /api/debug/trace/{id}（详情）。
 * 页面本身不做任何缓存与重算，全部以后端记录为准。
 */
import { computed, onMounted, ref } from 'vue'
import { DataLine, Refresh, Search, Setting, WarningFilled } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'

import TraceList from '../../components/trace/TraceList.vue'
import TraceWaterfall from '../../components/trace/TraceWaterfall.vue'
import { getAgentTools, getTraceDetail, getTraces } from '../../api/debug'

const records = ref([])
const detail = ref(null)
const selectedId = ref('')
const loading = ref(false)
const errorText = ref('')

const keyword = ref('')
const routeFilter = ref('')
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)

const toolsVisible = ref(false)
const toolsLoading = ref(false)
const toolDescriptors = ref([])

const ROUTE_LABEL = {
  rag_direct: 'RAG 直调',
  rag_direct_fallback: '降级直调',
  non_business: '非业务直达',
  react: 'ReAct',
  cache_hit: '缓存命中',
}

const routeLabel = (route) => ROUTE_LABEL[route] || route || '未知'

/** 检索阶段的 meta.docs 就是本次送进生成的片段数 */
const docCount = computed(() => {
  const span = (detail.value?.spans || []).find((s) => s.name === '检索')
  return span?.meta?.docs ?? 0
})

function formatMs(ms) {
  if (!ms) return '0ms'
  return ms >= 1000 ? `${(ms / 1000).toFixed(2)}s` : `${ms}ms`
}

function stringify(value) {
  try {
    return JSON.stringify(value ?? {}, null, 2)
  } catch (e) {
    return String(value)
  }
}

async function reload() {
  loading.value = true
  errorText.value = ''
  try {
    const data = await getTraces({
      page: page.value,
      size: pageSize.value,
      q: keyword.value,
      route: routeFilter.value,
    })
    records.value = data.list || []
    total.value = data.total || 0
    if (records.value.length) {
      await loadDetail(records.value[0].trace_id)
    } else {
      detail.value = null
      selectedId.value = ''
    }
  } catch (e) {
    // 接口未开启（4044）等错误在这里统一展示，避免页面白屏
    errorText.value = e.message || '链路追踪数据加载失败'
    records.value = []
  } finally {
    loading.value = false
  }
}

async function loadDetail(traceId) {
  selectedId.value = traceId
  try {
    detail.value = await getTraceDetail(traceId)
  } catch (e) {
    detail.value = null
    ElMessage.error(e.message || 'trace 详情加载失败')
  }
}

function turnPage(delta) {
  page.value += delta
  reload()
}

async function openTools() {
  toolsVisible.value = true
  if (toolDescriptors.value.length) return
  toolsLoading.value = true
  try {
    const data = await getAgentTools()
    toolDescriptors.value = data.list || []
  } catch (e) {
    ElMessage.error(e.message || '工具清单加载失败')
  } finally {
    toolsLoading.value = false
  }
}

onMounted(reload)
</script>

<style scoped>
.trace-page {
  display: flex;
  flex-direction: column;
  gap: 12px;
  height: 100%;
}

/* ------- 工具栏 ------- */
.trace-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 16px;
  background-color: var(--bg-card);
  border-radius: 8px;
  box-shadow: var(--shadow-card);
}

.toolbar-left {
  display: flex;
  align-items: center;
  gap: 10px;
}

.toolbar-search {
  width: 220px;
}

.toolbar-route {
  width: 140px;
}

.toolbar-right {
  display: flex;
  align-items: center;
  gap: 12px;
}

.toolbar-hint {
  font-size: 12px;
  color: var(--text-secondary);
}

/* ------- 主体：左右分栏 ------- */
.trace-body {
  display: grid;
  grid-template-columns: 268px minmax(0, 1fr);
  gap: 12px;
  flex: 1;
  min-height: 0;
}

.trace-sidebar {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px 8px;
  background-color: var(--bg-card);
  border-radius: 8px;
  box-shadow: var(--shadow-card);
  min-height: 0;
}

.trace-sidebar :deep(.trace-list) {
  flex: 1;
}

.trace-pager {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 4px 6px 0;
}

.pager-text {
  font-size: 12px;
  color: var(--text-secondary);
}

.trace-detail {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px 18px;
  background-color: var(--bg-card);
  border-radius: 8px;
  box-shadow: var(--shadow-card);
  min-height: 0;
  overflow-y: auto;
}

/* ------- 空态 / 错误态 ------- */
.detail-state {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  color: var(--text-secondary);
  font-size: 13px;
}

.state-hint {
  font-size: 12px;
  color: var(--text-tertiary, #a9aeb8);
}

/* ------- 指标卡 ------- */
.metric-row {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.metric-card {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 12px 14px;
  background-color: var(--bg-page, #f7f8fa);
  border-radius: 6px;
}

.metric-label {
  font-size: 12px;
  color: var(--text-secondary);
}

.metric-value {
  font-size: 20px;
  font-weight: 500;
  color: var(--text-main);
  font-variant-numeric: tabular-nums;
}

.metric-small {
  font-size: 14px;
  line-height: 30px;
}

/* ------- 提问与元信息 ------- */
.detail-header {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.detail-query {
  margin: 0;
  font-size: 14px;
  color: var(--text-main);
}

.detail-meta {
  margin: 0;
  font-size: 12px;
  color: var(--text-secondary);
}

.meta-sep {
  margin: 0 6px;
}

/* ------- 分块 ------- */
.detail-block {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-top: 8px;
  border-top: 1px solid var(--border-light, #f2f3f5);
}

.block-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
}

.block-title {
  font-size: 13px;
  font-weight: 500;
  color: var(--text-main);
}

.block-hint {
  font-size: 12px;
  color: var(--text-secondary);
}

.step-title {
  font-size: 12px;
  color: var(--text-main);
}

.step-body p {
  margin: 4px 0;
  font-size: 12px;
  color: var(--text-secondary);
  line-height: 1.7;
}

.step-body code {
  font-family: Consolas, monospace;
  font-size: 11px;
  background: #f7f8fa;
  padding: 1px 4px;
  border-radius: 3px;
  word-break: break-all;
}

.raw-json {
  margin: 0;
  padding: 10px 12px;
  max-height: 320px;
  overflow: auto;
  font-family: Consolas, monospace;
  font-size: 11px;
  line-height: 1.6;
  background: #f7f8fa;
  border-radius: 6px;
  color: var(--text-main);
}

/* ------- 工具清单 ------- */
.tools-hint {
  margin: 0 0 12px;
  color: var(--text-muted);
  font-size: 13px;
  line-height: 1.6;
}

.tool-schema {
  margin: 0;
  max-height: 180px;
  overflow: auto;
  font-family: Consolas, monospace;
  font-size: 11px;
  line-height: 1.5;
  white-space: pre-wrap;
  color: var(--text-main);
}

/* ------- 窄屏 ------- */
@media (max-width: 1280px) {
  .trace-body {
    grid-template-columns: 220px minmax(0, 1fr);
  }

  .metric-row {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
