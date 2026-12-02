<template>
  <div class="trace-waterfall">
    <!-- 时间轴刻度 -->
    <div class="wf-head">
      <span class="wf-col-name">阶段</span>
      <span class="wf-col-time">耗时</span>
      <div class="wf-scale">
        <div
          v-for="(tick, index) in ticks"
          :key="tick.value"
          class="wf-tick"
          :style="{ left: tick.percent + '%' }"
        >
          <span
            class="wf-tick-label"
            :class="{ 'is-first': index === 0, 'is-last': index === ticks.length - 1 && tick.percent > 85 }"
          >{{ tick.label }}</span>
        </div>
      </div>
    </div>

    <!-- 阶段条 -->
    <div v-for="(row, index) in rows" :key="index" class="wf-row" :title="row.tip">
      <span class="wf-name">{{ row.name }}</span>
      <span class="wf-dur">{{ formatMs(row.duration_ms) }}</span>
      <div class="wf-track">
        <div
          class="wf-bar"
          :style="{ left: row.left + '%', width: row.width + '%', background: row.color }"
        ></div>
        <span
          v-if="row.share >= 12"
          class="wf-share"
          :class="{ 'is-inside': row.labelInside }"
          :style="row.labelStyle"
        >{{ row.share }}%</span>
      </div>
    </div>

    <p v-if="!rows.length" class="wf-empty">该次请求没有记录到阶段耗时</p>
  </div>
</template>

<script setup>
/**
 * 阶段耗时瀑布条：横向按时间轴定位，纵向一行一个阶段
 *
 * 不用 ECharts 的原因：这里只有「若干横条 + 时间刻度」，用绝对定位的 div 更轻、
 * 更好控制最小宽度与 hover 提示，也避免整页再拉一个图表库。
 * 段与段之间允许出现空隙（例如提示词组装没埋点），如实呈现、不做补齐。
 */
import { computed } from 'vue'

const props = defineProps({
  spans: { type: Array, default: () => [] },
  totalMs: { type: Number, default: 0 },
})

/** 阶段配色：按语义固定，同一阶段在每次请求里颜色一致，方便对比 */
const SPAN_COLORS = {
  路由判定: '#8E4EC6',
  检索: '#378ADD',
  生成: '#185FA5',
  缓存命中: '#12A594',
  精排: '#F2A93B',
  'RRF 融合': '#12A594',
  '召回·向量': '#378ADD',
  '召回·BM25': '#85B7EB',
}

function colorOf(name) {
  return SPAN_COLORS[name] || '#888780'
}

function formatMs(ms) {
  if (!ms) return '0ms'
  return ms >= 1000 ? `${(ms / 1000).toFixed(2)}s` : `${ms}ms`
}

const maxMs = computed(() => {
  const spanEnd = props.spans.reduce((max, s) => Math.max(max, (s.start_ms || 0) + (s.duration_ms || 0)), 0)
  return Math.max(props.totalMs || 0, spanEnd, 1)
})

const rows = computed(() =>
  props.spans.map((span) => {
    const duration = span.duration_ms || 0
    const left = ((span.start_ms || 0) / maxMs.value) * 100
    // 至少留 0.6% 宽度，否则 2ms 的阶段会完全看不见
    const width = Math.max((duration / maxMs.value) * 100, 0.6)
    const metaText = Object.entries(span.meta || {})
      .map(([k, v]) => `${k}=${v}`)
      .join(' · ')
    const endPercent = left + width
    // 条子顶到右边界时，占比标签改为显示在条内，否则会被容器裁掉
    const labelInside = endPercent > 88
    return {
      ...span,
      left,
      width,
      share: Math.round((duration / (props.totalMs || maxMs.value)) * 100),
      color: colorOf(span.name),
      labelInside,
      labelStyle: labelInside
        ? { right: `${100 - endPercent}%`, marginRight: '6px' }
        : { left: `${endPercent}%`, marginLeft: '6px' },
      tip: `${span.name} · ${formatMs(duration)}${metaText ? ' · ' + metaText : ''}`,
    }
  })
)

/** 刻度：用「好看的步长」而非死板四等分，避免出现 4.75ms 这种读数 */
const ticks = computed(() => {
  const total = maxMs.value
  const step = niceStep(total / 4)
  const result = []
  for (let value = 0; value <= total * 0.98; value += step) {
    result.push({
      value,
      percent: (value / total) * 100,
      label: total >= 1000 ? `${(value / 1000).toFixed(1)}s` : `${Math.round(value)}ms`,
    })
  }
  return result.length ? result : [{ value: 0, percent: 0, label: '0ms' }]
})

/** 把任意步长收敛到 1/2/2.5/5/10 × 10^n */
function niceStep(raw) {
  if (!raw || raw <= 0) return 1
  const pow = Math.pow(10, Math.floor(Math.log10(raw)))
  const candidates = [1, 2, 2.5, 5, 10].map((m) => m * pow)
  return candidates.find((c) => c >= raw) || candidates[candidates.length - 1]
}
</script>

<style scoped>
.trace-waterfall {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.wf-head,
.wf-row {
  display: grid;
  grid-template-columns: 96px 64px minmax(0, 1fr);
  align-items: center;
  gap: 8px;
}

.wf-head {
  position: relative;
  height: 26px;
  margin-bottom: 4px;
}

.wf-col-name,
.wf-col-time {
  font-size: 12px;
  color: var(--text-secondary);
}

.wf-col-time {
  text-align: right;
}

.wf-scale {
  position: relative;
  height: 100%;
  border-bottom: 1px solid var(--border-light, #e5e6eb);
}

.wf-tick {
  position: absolute;
  top: 0;
  bottom: 0;
}

.wf-tick-label {
  position: absolute;
  top: 2px;
  left: 0;
  transform: translateX(-50%);
  font-size: 11px;
  color: var(--text-tertiary, #a9aeb8);
  white-space: nowrap;
}

/* 首尾刻度贴边对齐，否则会压到「耗时」列或跑出容器 */
.wf-tick-label.is-first {
  transform: none;
}

.wf-tick-label.is-last {
  transform: translateX(-100%);
}

.wf-row {
  height: 30px;
  border-radius: 4px;
}

.wf-row:hover {
  background-color: var(--bg-hover, #f7f8fa);
}

.wf-name {
  font-size: 12px;
  color: var(--text-main);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.wf-dur {
  font-size: 11px;
  color: var(--text-secondary);
  text-align: right;
  font-variant-numeric: tabular-nums;
}

.wf-track {
  position: relative;
  height: 14px;
}

.wf-bar {
  position: absolute;
  top: 0;
  height: 14px;
  min-width: 3px;
  border-radius: 3px;
}

.wf-share {
  position: absolute;
  top: 0;
  font-size: 11px;
  line-height: 14px;
  color: var(--text-secondary);
  font-variant-numeric: tabular-nums;
}

/* 显示在条内时用白字，保证在深色条上也清晰 */
.wf-share.is-inside {
  color: #ffffff;
}

.wf-empty {
  margin: 8px 0;
  font-size: 12px;
  color: var(--text-secondary);
}
</style>
