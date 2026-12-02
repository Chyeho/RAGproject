<template>
  <div class="trace-list">
    <button
      v-for="item in items"
      :key="item.trace_id"
      type="button"
      class="trace-item"
      :class="{ active: item.trace_id === selectedId }"
      @click="$emit('select', item.trace_id)"
    >
      <div class="item-head">
        <span class="item-time">{{ formatTime(item.started_at) }}</span>
        <span class="item-total">{{ formatMs(item.total_ms) }}</span>
      </div>
      <div class="item-query" :title="item.query">{{ item.query }}</div>
      <div class="item-foot">
        <span class="item-route" :style="{ color: routeColor(item.route), background: routeBg(item.route) }">
          {{ routeLabel(item.route) }}
        </span>
        <span v-if="item.fallback" class="item-fallback">已降级</span>
        <span v-if="item.tool_calls" class="item-tools">{{ item.tool_calls }} 次工具</span>
      </div>
    </button>

    <p v-if="!items.length" class="list-empty">暂无记录</p>
  </div>
</template>

<script setup>
/**
 * 左侧 trace 列表：一条一行三行式（时间/总耗时、提问、路由标签）
 * 纯展示 + 抛事件，不直接请求接口
 */
defineProps({
  items: { type: Array, default: () => [] },
  selectedId: { type: String, default: '' },
})
defineEmits(['select'])

const ROUTE_META = {
  rag_direct: { label: 'RAG 直调', color: '#2B4FE0', bg: '#DCE4FF' },
  rag_direct_fallback: { label: '降级直调', color: '#854F0B', bg: '#FAEEDA' },
  non_business: { label: '非业务直达', color: '#5F5E5A', bg: '#F1EFE8' },
  react: { label: 'ReAct', color: '#534AB7', bg: '#EEEDFE' },
  cache_hit: { label: '缓存命中', color: '#0F6E56', bg: '#E1F5EE' },
}

function metaOf(route) {
  return ROUTE_META[route] || { label: route || '未知', color: '#5F5E5A', bg: '#F1EFE8' }
}

function routeLabel(route) {
  return metaOf(route).label
}

function routeColor(route) {
  return metaOf(route).color
}

function routeBg(route) {
  return metaOf(route).bg
}

function formatTime(value) {
  if (!value) return ''
  const text = String(value)
  const datePart = text.slice(0, 10) // 2026-12-01
  const timePart = text.slice(11, 19) // 01:12:26
  if (datePart.length !== 10 || timePart.length !== 8) return text
  const now = new Date()
  const pad = (n) => String(n).padStart(2, '0')
  const todayStr = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
  // 当天只显示时间；跨天补上 MM-DD，否则昨天的记录看起来和今天一模一样
  return datePart === todayStr ? timePart : `${datePart.slice(5)} ${timePart.slice(0, 5)}`
}

function formatMs(ms) {
  if (!ms) return '0s'
  return ms >= 1000 ? `${(ms / 1000).toFixed(2)}s` : `${ms}ms`
}
</script>

<style scoped>
.trace-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  overflow-y: auto;
}

.trace-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 10px 12px;
  text-align: left;
  background-color: transparent;
  border: none;
  border-left: 3px solid transparent;
  border-radius: 6px;
  cursor: pointer;
  transition: background-color 0.15s ease;
}

.trace-item:hover {
  background-color: var(--bg-hover, #f7f8fa);
}

.trace-item.active {
  background-color: #eef2ff;
  border-left-color: var(--brand-color, #2b4fe0);
}

.item-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 11px;
  color: var(--text-tertiary, #86909c);
  font-variant-numeric: tabular-nums;
}

.item-query {
  font-size: 12px;
  color: var(--text-main);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.item-foot {
  display: flex;
  align-items: center;
  gap: 6px;
}

.item-route {
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 4px;
}

.item-fallback,
.item-tools {
  font-size: 11px;
  color: var(--text-secondary);
}

.list-empty {
  padding: 24px 0;
  text-align: center;
  font-size: 13px;
  color: var(--text-secondary);
}
</style>
