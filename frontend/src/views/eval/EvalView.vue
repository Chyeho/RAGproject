<template>
  <div class="page-container eval-page">
    <!-- 顶部：筛选与说明 -->
    <div class="eval-toolbar">
      <div class="toolbar-left">
        <el-radio-group v-model="datasetFilter" size="default">
          <el-radio-button label="">全部</el-radio-button>
          <el-radio-button label="80">80 题集</el-radio-button>
          <el-radio-button label="260">260 题集</el-radio-button>
        </el-radio-group>
        <span class="toolbar-hint">共 {{ filteredReports.length }} 份报告 · 数据来自离线评测脚本</span>
      </div>
      <el-button :loading="loadingList" @click="loadReports">
        <el-icon><Refresh /></el-icon>
        <span>刷新</span>
      </el-button>
    </div>

    <div class="eval-body">
      <!-- 左：报告列表 -->
      <aside class="eval-sidebar">
        <div
          v-for="item in filteredReports"
          :key="item.id"
          class="report-item"
          :class="{ active: item.id === selectedId }"
          @click="selectReport(item.id)"
        >
          <div class="report-head">
            <span class="report-tag">{{ item.tag }}</span>
            <span class="report-rate">{{ pct(item.hitRateDoc) }}</span>
          </div>
          <div class="report-sub">
            <span>{{ (item.finished_at || '').replace('T', ' ').slice(0, 16) }}</span>
            <span class="dot">·</span>
            <span>{{ item.num_questions }} 题</span>
            <span class="mode-tag">{{ item.mode === 'full' ? '含生成' : '仅检索' }}</span>
            <el-checkbox
              v-model="comparePick"
              :label="item.id"
              size="small"
              class="report-compare"
              @click.stop
            >
              对比
            </el-checkbox>
          </div>
        </div>

        <p v-if="!filteredReports.length" class="list-empty">
          {{ loadingList ? '加载中…' : '暂无评测报告' }}
        </p>
      </aside>

      <!-- 右：详情 -->
      <section class="eval-detail">
        <div v-if="errorText" class="detail-state">
          <el-icon :size="36"><WarningFilled /></el-icon>
          <p>{{ errorText }}</p>
        </div>

        <div v-else-if="!report" class="detail-state">
          <el-icon :size="36"><DataAnalysis /></el-icon>
          <p>{{ loadingDetail ? '加载中…' : '选择左侧任意一份报告查看指标' }}</p>
        </div>

        <template v-else>
          <!-- 指标卡 -->
          <div class="metric-row">
            <div class="metric-card">
              <span class="metric-label">文档级 HitRate</span>
              <span class="metric-value">{{ pct(report.retrieval.hit_rate_doc) }}</span>
            </div>
            <div class="metric-card">
              <span class="metric-label">片段级 HitRate</span>
              <span class="metric-value">{{ pct(report.retrieval.hit_rate_passage) }}</span>
            </div>
            <div class="metric-card">
              <span class="metric-label">内容召回率</span>
              <span class="metric-value">{{ pct(report.retrieval.recall_content) }}</span>
            </div>
            <div class="metric-card">
              <span class="metric-label">忠实度 / 相关性</span>
              <span v-if="hasGeneration" class="metric-value metric-small">
                {{ pct(report.generation.faithfulness?.mean, 2) }} / {{ pct(report.generation.answer_relevancy?.mean, 2) }}
              </span>
              <span v-else class="metric-value metric-small metric-muted">本次未评测</span>
            </div>
          </div>

          <p class="report-meta">
            <span>{{ report.meta.tag }}</span>
            <span class="dot">·</span>
            <span>preset={{ report.meta.preset || '—' }}</span>
            <span class="dot">·</span>
            <span>k={{ report.meta.k ?? '—' }}</span>
            <span class="dot">·</span>
            <span>{{ report.meta.finished_at?.replace('T', ' ') }}</span>
            <span class="dot">·</span>
            <span>{{ report.detailsTotal }} 题明细</span>
          </p>

          <!-- A/B 对比 -->
          <div v-if="compareList.length" class="detail-block">
            <div class="block-head">
              <span class="block-title">A/B 对比</span>
              <span class="block-hint">勾选左上「对比」最多两份，差值 = B − A</span>
            </div>
            <table class="compare-table">
              <thead>
                <tr>
                  <th>指标</th>
                  <th v-for="row in compareList" :key="row.id">{{ row.tag }}</th>
                  <th v-if="compareList.length === 2">差值</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="metric in COMPARE_METRICS" :key="metric.key">
                  <td>{{ metric.label }}</td>
                  <td v-for="row in compareList" :key="row.id">{{ pct(row[metric.key], 2) }}</td>
                  <td v-if="compareList.length === 2" :class="deltaClass(metric.key)">
                    {{ deltaText(metric.key) }}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <!-- 趋势 -->
          <div class="detail-block">
            <div class="block-head">
              <span class="block-title">指标趋势</span>
              <span class="block-hint">按题集分开画，避免不同难度的分数混在一条线上</span>
            </div>
            <div ref="trendRef" class="chart-box"></div>
          </div>

          <!-- 题型拆分 -->
          <div class="detail-block">
            <div class="block-head">
              <span class="block-title">题型表现</span>
              <span class="block-hint">当前报告按题型拆分的文档级 HitRate</span>
            </div>
            <div ref="typeRef" class="chart-box"></div>
          </div>

          <!-- 单题明细 -->
          <div class="detail-block">
            <div class="block-head">
              <span class="block-title">单题明细</span>
              <span class="block-hint">共 {{ detailsTotal }} 题</span>
              <el-checkbox v-model="missedOnly" class="block-switch" @change="reloadDetails">
                只看未命中
              </el-checkbox>
            </div>
            <el-table :data="details" size="small" class="detail-table" empty-text="没有符合条件的题目">
              <el-table-column type="expand">
                <template #default="{ row }">
                  <div class="row-detail">
                    <p><b>标准答案</b>：{{ row.ground_truth_answer || '—' }}</p>
                    <p><b>模型回答</b>：{{ row.answer || '—' }}</p>
                    <p><b>来源文档</b>：{{ row.source_file || '—' }}</p>
                    <div v-if="(row.retrieved || []).length" class="passages">
                      <p v-for="(doc, i) in row.retrieved.slice(0, 3)" :key="i" class="passage">
                        <span class="passage-idx">片段 {{ i + 1 }}</span>
                        {{ doc.text }}
                      </p>
                    </div>
                  </div>
                </template>
              </el-table-column>
              <el-table-column prop="qid" label="题号" width="72" />
              <el-table-column prop="question" label="问题" min-width="220" show-overflow-tooltip />
              <el-table-column prop="question_type" label="类型" width="90" />
              <el-table-column label="文档命中" width="90">
                <template #default="{ row }">
                  <span :class="row.doc_hit ? 'hit-yes' : 'hit-no'">{{ row.doc_hit ? '命中' : '未命中' }}</span>
                </template>
              </el-table-column>
              <el-table-column label="片段命中" width="90">
                <template #default="{ row }">
                  <span :class="row.passage_hit ? 'hit-yes' : 'hit-no'">{{ row.passage_hit ? '命中' : '未命中' }}</span>
                </template>
              </el-table-column>
            </el-table>

            <div class="detail-pager">
              <el-button size="small" :disabled="detailOffset <= 0" @click="turnPage(-1)">上一页</el-button>
              <span class="pager-text">
                {{ Math.floor(detailOffset / detailLimit) + 1 }} / {{ Math.max(1, Math.ceil(detailsTotal / detailLimit)) }}
              </span>
              <el-button
                size="small"
                :disabled="detailOffset + detailLimit >= detailsTotal"
                @click="turnPage(1)"
              >下一页</el-button>
            </div>
          </div>
        </template>
      </section>
    </div>
  </div>
</template>

<script setup>
/**
 * 评测中心：陈列离线评测的历史报告
 *
 * 数据全部来自 docs/rag_eval_reports 下的 JSON（后端只读接口），页面不做任何计算以外的事。
 * 关键取舍：趋势图按题集分组画——80 题集与 260 题集难度不同，混在一条线上会得出错误结论。
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import * as echarts from 'echarts'
import { DataAnalysis, Refresh, WarningFilled } from '@element-plus/icons-vue'

import { getEvalReport, getEvalReports } from '../../api/eval'


const reports = ref([])
const report = ref(null)
const details = ref([])
const detailsTotal = ref(0)
const detailOffset = ref(0)
const detailLimit = ref(50)
const missedOnly = ref(false)

const loadingList = ref(false)
const loadingDetail = ref(false)
const errorText = ref('')
const selectedId = ref('')
const datasetFilter = ref('')
const comparePick = ref([])

const trendRef = ref(null)
const typeRef = ref(null)
let trendChart = null
let typeChart = null

const COMPARE_METRICS = [
  { key: 'hitRateDoc', label: '文档级 HitRate' },
  { key: 'hitRatePassage', label: '片段级 HitRate' },
  { key: 'recallContent', label: '内容召回率' },
  { key: 'faithfulness', label: '忠实度' },
  { key: 'relevancy', label: '相关性' },
]

const filteredReports = computed(() => {
  if (!datasetFilter.value) return reports.value
  return reports.value.filter((r) => String(r.num_questions) === datasetFilter.value)
})

/** 只有 mode=full 的报告才有 faithfulness / relevancy，其余是纯检索评测 */
const hasGeneration = computed(() => {
  const gen = report.value?.generation || {}
  return Boolean(gen.faithfulness || gen.answer_relevancy)
})

const compareList = computed(() =>
  comparePick.value
    .map((id) => reports.value.find((r) => r.id === id))
    .filter(Boolean)
    .slice(0, 2)
)

function pct(value, digits = 1) {
  if (value === null || value === undefined) return '—'
  return `${(Number(value) * 100).toFixed(digits)}%`
}

function deltaText(key) {
  if (compareList.value.length !== 2) return ''
  const [a, b] = compareList.value
  if (a[key] === null || b[key] === null || a[key] === undefined || b[key] === undefined) return '—'
  const diff = Number(b[key]) - Number(a[key])
  const sign = diff > 0 ? '+' : ''
  return `${sign}${(diff * 100).toFixed(2)}pt`
}

function deltaClass(key) {
  if (compareList.value.length !== 2) return ''
  const [a, b] = compareList.value
  const diff = Number(b[key] ?? 0) - Number(a[key] ?? 0)
  if (Math.abs(diff) < 1e-9) return ''
  return diff > 0 ? 'delta-up' : 'delta-down'
}

async function loadReports() {
  loadingList.value = true
  errorText.value = ''
  try {
    const data = await getEvalReports()
    reports.value = data.list || []
    if (!reports.value.length) {
      errorText.value = data.message || '暂无评测报告，请先运行评测脚本'
      return
    }
    if (!selectedId.value || !reports.value.some((r) => r.id === selectedId.value)) {
      await selectReport(reports.value[0].id)
    }
  } catch (e) {
    errorText.value = e.message || '评测报告加载失败'
  } finally {
    loadingList.value = false
  }
}

async function selectReport(reportId) {
  selectedId.value = reportId
  detailOffset.value = 0
  await loadDetail()
}

async function loadDetail() {
  if (!selectedId.value) return
  loadingDetail.value = true
  errorText.value = ''
  try {
    const data = await getEvalReport(selectedId.value, {
      missed_only: missedOnly.value,
      limit: detailLimit.value,
      offset: detailOffset.value,
    })
    report.value = data
    details.value = data.details || []
    detailsTotal.value = data.detailsTotal || 0
    await nextTick()
    renderTrend()
    renderTypes()
  } catch (e) {
    errorText.value = e.message || '报告详情加载失败'
    report.value = null
  } finally {
    loadingDetail.value = false
  }
}

function reloadDetails() {
  detailOffset.value = 0
  loadDetail()
}

function turnPage(delta) {
  detailOffset.value = Math.max(0, detailOffset.value + delta * detailLimit.value)
  loadDetail()
}

function renderTrend() {
  if (!trendRef.value) return
  trendChart = trendChart || echarts.init(trendRef.value)

  // 按题集分组：80 题集与 260 题集难度不同，不能混画
  const groups = {}
  ;[...reports.value]
    .sort((a, b) => String(a.finished_at).localeCompare(String(b.finished_at)))
    .forEach((row) => {
      const key = `${row.num_questions} 题集`
      groups[key] = groups[key] || []
      groups[key].push(row)
    })

  const colors = ['#2B4FE0', '#12A594', '#F2A93B']
  const series = Object.entries(groups).map(([name, rows], index) => ({
    name,
    type: 'line',
    smooth: true,
    symbolSize: 6,
    data: rows.map((r) => [String(r.finished_at).slice(5, 16).replace('T', ' '), r.hitRateDoc]),
    lineStyle: { width: 2 },
    itemStyle: { color: colors[index % colors.length] },
  }))

  trendChart.setOption({
    grid: { left: 44, right: 16, top: 28, bottom: 40 },
    tooltip: { trigger: 'axis', valueFormatter: (v) => `${(v * 100).toFixed(2)}%` },
    legend: { top: 0, icon: 'circle', textStyle: { color: '#86909C', fontSize: 12 } },
    xAxis: { type: 'category', axisLabel: { color: '#86909C', fontSize: 11 }, axisLine: { lineStyle: { color: '#E5E6EB' } } },
    yAxis: {
      type: 'value', min: 0, max: 1,
      axisLabel: { color: '#86909C', fontSize: 11, formatter: (v) => `${Math.round(v * 100)}%` },
      splitLine: { lineStyle: { color: '#F2F3F5' } },
    },
    series,
  })
}

function renderTypes() {
  if (!typeRef.value) return
  typeChart = typeChart || echarts.init(typeRef.value)
  const byType = report.value?.retrieval_by_type || {}
  const names = Object.keys(byType)

  typeChart.setOption({
    grid: { left: 44, right: 16, top: 24, bottom: 34 },
    tooltip: { trigger: 'axis', valueFormatter: (v) => `${(v * 100).toFixed(2)}%` },
    xAxis: {
      type: 'category',
      data: names,
      axisLabel: { color: '#86909C', fontSize: 11 },
      axisLine: { lineStyle: { color: '#E5E6EB' } },
    },
    yAxis: {
      type: 'value', min: 0, max: 1,
      axisLabel: { color: '#86909C', fontSize: 11, formatter: (v) => `${Math.round(v * 100)}%` },
      splitLine: { lineStyle: { color: '#F2F3F5' } },
    },
    series: [{
      type: 'bar',
      barWidth: '42%',
      itemStyle: { color: '#2B4FE0', borderRadius: [4, 4, 0, 0] },
      data: names.map((n) => byType[n]?.hit_rate_doc ?? 0),
    }],
  })
}

function handleResize() {
  trendChart?.resize()
  typeChart?.resize()
}

onMounted(async () => {
  window.addEventListener('resize', handleResize)
  await loadReports()
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
  trendChart?.dispose()
  typeChart?.dispose()
})
</script>

<style scoped>
.eval-page {
  display: flex;
  flex-direction: column;
  gap: 12px;
  height: 100%;
}

.eval-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 16px;
  background-color: var(--bg-card);
  border-radius: 8px;
  box-shadow: var(--shadow-card);
}

.toolbar-left {
  display: flex;
  align-items: center;
  gap: 14px;
}

.toolbar-hint {
  font-size: 12px;
  color: var(--text-secondary);
}

.eval-body {
  display: grid;
  grid-template-columns: 272px minmax(0, 1fr);
  gap: 12px;
  flex: 1;
  min-height: 0;
}

.eval-sidebar {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 10px 8px;
  overflow-y: auto;
  background-color: var(--bg-card);
  border-radius: 8px;
  box-shadow: var(--shadow-card);
}

.report-item {
  padding: 8px 10px;
  border-left: 3px solid transparent;
  border-radius: 6px;
  cursor: pointer;
}

.report-item:hover {
  background-color: var(--bg-hover, #f7f8fa);
}

.report-item.active {
  background-color: #eef2ff;
  border-left-color: var(--brand-color, #2b4fe0);
}

.report-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.report-tag {
  font-size: 12px;
  color: var(--text-main);
  font-weight: 500;
}

.report-rate {
  font-size: 12px;
  color: var(--brand-color, #2b4fe0);
  font-variant-numeric: tabular-nums;
}

.report-sub {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-top: 4px;
  font-size: 11px;
  color: var(--text-tertiary, #86909c);
}

.dot {
  margin: 0 4px;
}

.mode-tag {
  padding: 0 4px;
  font-size: 10px;
  color: var(--text-tertiary, #86909c);
  border: 0.5px solid var(--border-light, #e5e6eb);
  border-radius: 3px;
}

.metric-muted {
  color: var(--text-tertiary, #a9aeb8);
}

.report-compare {
  margin-left: auto;
  transform: scale(0.85);
}

.list-empty {
  padding: 24px 0;
  text-align: center;
  font-size: 13px;
  color: var(--text-secondary);
}

.eval-detail {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 16px 18px;
  overflow-y: auto;
  background-color: var(--bg-card);
  border-radius: 8px;
  box-shadow: var(--shadow-card);
  min-height: 0;
}

.detail-state {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  font-size: 13px;
  color: var(--text-secondary);
}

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
  font-size: 15px;
  line-height: 28px;
}

.report-meta {
  margin: 0;
  font-size: 12px;
  color: var(--text-secondary);
}

.detail-block {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-top: 10px;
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

.block-switch {
  margin-left: auto;
}

.chart-box {
  width: 100%;
  height: 240px;
}

/* ------- A/B 对比表 ------- */
.compare-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}

.compare-table th,
.compare-table td {
  padding: 7px 10px;
  text-align: left;
  border-bottom: 1px solid var(--border-light, #f2f3f5);
  font-variant-numeric: tabular-nums;
}

.compare-table th {
  color: var(--text-secondary);
  font-weight: 500;
  background-color: var(--bg-page, #f7f8fa);
}

.delta-up {
  color: #0f6e56;
}

.delta-down {
  color: #a32d2d;
}

/* ------- 单题表 ------- */
.detail-table {
  width: 100%;
}

.hit-yes {
  color: #0f6e56;
}

.hit-no {
  color: #a32d2d;
}

.row-detail {
  padding: 6px 12px 10px;
  font-size: 12px;
  line-height: 1.8;
  color: var(--text-secondary);
}

.row-detail p {
  margin: 2px 0;
}

.passages {
  margin-top: 6px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.passage {
  padding: 6px 8px;
  background-color: var(--bg-page, #f7f8fa);
  border-radius: 4px;
  white-space: pre-wrap;
  word-break: break-all;
}

.passage-idx {
  margin-right: 6px;
  color: var(--brand-color, #2b4fe0);
}

.detail-pager {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
  padding-top: 4px;
}

.pager-text {
  font-size: 12px;
  color: var(--text-secondary);
}

@media (max-width: 1280px) {
  .eval-body {
    grid-template-columns: 220px minmax(0, 1fr);
  }

  .metric-row {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
