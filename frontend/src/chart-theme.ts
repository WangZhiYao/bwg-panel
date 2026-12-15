/** ECharts canvas 侧唯一色源（canvas 读不到 CSS 变量，双源为必然）。
 *  与 tokens.css 的同步义务由 chart-theme.test.ts 强制：
 *  primary=--primary, axis=--ink-3, grid=--track, title=--ink-2。 */
export const CHART = {
  primary: '#1a73e8',   // 流量
  secondary: '#00897b', // 磁盘
  axis: '#80868b',
  grid: '#e8eaed',
  title: '#5f6368',
} as const
