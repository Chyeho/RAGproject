/// <reference types="vite/client" />

/** Vue 单文件组件：由 @vitejs/plugin-vue 编译，类型检查时按通用组件处理 */
declare module '*.vue' {
  import type { DefineComponent } from 'vue'
  const component: DefineComponent<Record<string, unknown>, Record<string, unknown>, unknown>
  export default component
}

/** Element Plus 中文语言包（无官方类型声明） */
declare module 'element-plus/es/locale/lang/zh-cn' {
  const locale: Record<string, unknown>
  export default locale
}
