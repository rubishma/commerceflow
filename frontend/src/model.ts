export const qs = (v: Record<string, unknown>) =>
  new URLSearchParams(
    Object.fromEntries(
      Object.entries(v)
        .filter(([, a]) => a !== '' && a != null)
        .map(([key, value]) => [key, String(value)]),
    ),
  ).toString()
export const fmt = (v: any, s = '') =>
  v == null
    ? '暂无数据'
    : (typeof v === 'number' ? v.toLocaleString('zh-CN', { maximumFractionDigits: 6 }) : v) + s
export const ms = (n: any) => (n == null ? '—' : n >= 1000 ? (n / 1000).toFixed(2) + ' 秒' : n + ' ms')
