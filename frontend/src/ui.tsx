import { useEffect, useRef, useState, type ReactNode } from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { X, ChevronLeft, ChevronRight, Download, Search, Inbox, RefreshCw } from 'lucide-react'
export type Row = Record<string, any>
export type Child = ReactNode
export const kinds: Row = {
  A: '商品批量内容生成',
  B: '竞品价格监控',
  C: '运营周报生成',
  D: '驳回内容重写',
  E: '商品库存预警',
}
import {qs} from './model'
export {qs,fmt,ms} from './model'
export function go(id: string, p: Row = {}) {
  location.hash = id + (qs(p) ? '?' + qs(p) : '')
}
export const param = (k: string) => new URLSearchParams(location.hash.split('?')[1]).get(k) || ''
export function tell(text: string, error = false) {
  window.dispatchEvent(new CustomEvent('notice', { detail: { text, error } }))
}
export function Toast() {
  const [msg, set] = useState<Row>()
  useEffect(() => {
    let timer = 0
    function show(e: any) {
      clearTimeout(timer)
      set(e.detail)
      timer = window.setTimeout(() => set(undefined), e.detail.error ? 6500 : 3400)
    }
    window.addEventListener('notice', show)
    return () => {
      clearTimeout(timer)
      window.removeEventListener('notice', show)
    }
  }, [])
  return msg ? (
    <div role="alert" onClick={() => set(undefined)} className={'toast ' + (msg.error ? 'bad' : '')}>
      {msg.text}
      <X size={16} />
    </div>
  ) : null
}
export async function api(path: string, data?: any, method?: string, blob = false) {
  const form = data instanceof FormData
  const res = await fetch('/api/' + path, {
    method: method || (data === undefined ? 'GET' : 'POST'),
    headers: form || data === undefined ? {} : { 'Content-Type': 'application/json' },
    body: form ? data : JSON.stringify(data),
  })
  if (!res.ok) {
    let d = (await res.json().catch(() => null))?.detail
    throw Error(
      Array.isArray(d)
        ? d.map((r: Row) => r.loc.slice(1).join('.') + ' ' + r.msg).join('，')
        : d || '请求失败 · ' + res.status,
    )
  }
  return blob ? res.blob() : res.status === 204 ? null : res.json()
}
export function save(blob: Blob, name: string) {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = name
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 5000)
}
export function run(fn: () => Promise<any>, ok = '') {
  return fn()
    .then(() => {
      if (ok) tell(ok)
    })
    .catch((e) => tell(e.message || '操作失败', true))
}
export function useLoad<T = any>(path: string, interval = 0) {
  const [data, set] = useState<T>(),
    [err, error] = useState(''),
    [n, rev] = useState(0)
  useEffect(() => {
    set(undefined)
    error('')
  }, [path])
  useEffect(() => {
    let live = true,
      id = 0
    async function get() {
      try {
        let v = await api(path)
        if (live) {
          set(v)
          error('')
        }
      } catch (e: any) {
        if (live) error(e.message)
      }
      if (live && interval) id = window.setTimeout(get, interval)
    }
    if (path) get()
    return () => {
      live = false
      clearTimeout(id)
    }
  }, [path, n, interval])
  const refresh = () => rev((a) => a + 1)
  const wait = err ? (
    <div className="empty">
      {err}
      <button onClick={refresh}>
        <RefreshCw />
        重试
      </button>
    </div>
  ) : data === undefined && path ? (
    <div className="empty">正在读取数据…</div>
  ) : null
  return { data, refresh, wait, set }
}
export function Action({
  act,
  children,
  ok = '',
  ask = '',
  ...props
}: {
  act: () => Promise<any>
  children: Child
  ok?: string
  ask?: string
} & React.ButtonHTMLAttributes<HTMLButtonElement>) {
  const [busy, set] = useState(false)
  return (
    <button
      {...props}
      disabled={busy || props.disabled}
      onClick={() => {
        if (ask && !confirm(ask)) return
        set(true)
        run(act, ok).finally(() => set(false))
      }}
    >
      {busy ? '处理中…' : children}
    </button>
  )
}
export function FileLink({
  path,
  name,
  children,
  post,
  disabled = false,
}: {
  path: string
  name: string
  children: Child
  post?: any
  disabled?: boolean
}) {
  return (
    <Action
      disabled={disabled}
      act={async () => save(await api(path, post, undefined, true), name)}
      ok="文件已生成"
    >
      <Download />
      {children}
    </Action>
  )
}
export function Modal({
  title,
  close,
  children,
  wide = false,
}: {
  title: string
  close: () => void
  children: Child
  wide?: boolean
}) {
  return (
    <Dialog.Root open onOpenChange={(v) => !v && close()}>
      <Dialog.Portal>
        <Dialog.Overlay className="overlay" />
        <Dialog.Content aria-describedby={undefined} className={'modal ' + (wide ? 'wide' : '')}>
          <div className="between modalhead">
            <Dialog.Title>{title}</Dialog.Title>
            <Dialog.Close aria-label="关闭">
              <X />
            </Dialog.Close>
          </div>
          <div className="modalbody">{children}</div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
export function Heading({ title, sub, children }: { title: string; sub: string; children?: Child }) {
  return (
    <div className="heading between">
      <div>
        <h1>{title}</h1>
        <div className="muted">{sub}</div>
      </div>
      <div className="row">{children}</div>
    </div>
  )
}
export function Card({
  title,
  tools,
  children,
  cls = '',
}: {
  title?: Child
  tools?: Child
  children: Child
  cls?: string
}) {
  return (
    <section className={'card ' + cls}>
      {(title || tools) && (
        <div className="between cardhead">
          <h2>{title}</h2>
          <div className="row">{tools}</div>
        </div>
      )}
      {children}
    </section>
  )
}
export function Field({ title, children }: { title: string; children: Child }) {
  return (
    <label className="field">
      <span>{title}</span>
      {children}
    </label>
  )
}
export function Select({
  value,
  on,
  options,
  all,
}: {
  value: any
  on: (v: string) => void
  options: any[]
  all?: string
}) {
  return (
    <select value={value} onChange={(e) => on(e.target.value)}>
      {all && <option value="">{all}</option>}
      {options.map((x: any) => (
        <option key={x.id ?? x} value={x.id ?? x}>
          {x.name ?? x}
        </option>
      ))}
    </select>
  )
}
export function Query({
  value,
  on,
  hint = '搜索',
}: {
  value: string
  on: (v: string) => void
  hint?: string
}) {
  return (
    <div className="search">
      <Search />
      <input type="search" placeholder={hint} value={value} onChange={(e) => on(e.target.value)} />
    </div>
  )
}
export function Tag({ children }: { children: Child }) {
  const s = String(children)
  return (
    <span
      className={
        'tag ' +
        (/失效|驳回|失败|异常|警|低库存/.test(s)
          ? 'red'
          : /待|高库存|暂停|提醒/.test(s)
            ? 'orange'
            : /归档|取消|离线|模拟/.test(s)
              ? 'gray'
              : '')
      }
    >
      {children}
    </span>
  )
}
export function Numbers({ items }: { items: any[][] }) {
  return (
    <div className="numbers">
      {items.map(([label, v, note, Icon]) => (
        <div key={label}>
          <div className="between">
            {label}
            {Icon && <Icon />}
          </div>
          <strong>{v ?? '暂无数据'}</strong>
          {note && <small>{note}</small>}
        </div>
      ))}
    </div>
  )
}
export function Page({
  page,
  total,
  size,
  on,
}: {
  page: number
  total: number
  size: number
  on: (p: number) => void
}) {
  return (
    <div className="pager">
      <span>共 {total} 条</span>
      <button aria-label="上一页" disabled={page <= 1} onClick={() => on(page - 1)}>
        <ChevronLeft />
      </button>
      {page} / {Math.max(1, Math.ceil(total / size))}
      <button aria-label="下一页" disabled={page * size >= total} onClick={() => on(page + 1)}>
        <ChevronRight />
      </button>
    </div>
  )
}
export function Table({
  cols,
  rows,
  size = 12,
  empty = '暂无数据',
}: {
  cols: Child[]
  rows: Child[][]
  size?: number
  empty?: string
}) {
  const [p, set] = useState(1),
    page = Math.min(p, Math.ceil(rows.length / size) || 1)
  return (
    <>
      <div className="tablewrap">
        <table>
          <thead>
            <tr>
              {cols.map((c, i) => (
                <th key={i}>{c}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.slice((page - 1) * size, page * size).map((r, i) => (
              <tr key={i}>
                {r.map((v, j) => (
                  <td key={j}>{v ?? '—'}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!rows.length ? (
        <div className="empty">
          <Inbox />
          {empty}
        </div>
      ) : (
        rows.length > size && <Page page={page} total={rows.length} size={size} on={set} />
      )}
    </>
  )
}
export function Toggle({
  ids,
  set,
  values,
  label,
}: {
  ids: any[]
  set: (a: any[]) => void
  values: any[]
  label: string
}) {
  const checked = !!values.length && values.every((v) => ids.includes(v))
  return (
    <input
      type="checkbox"
      aria-label={label}
      checked={checked}
      onChange={() =>
        set(checked ? ids.filter((i) => !values.includes(i)) : [...new Set([...ids, ...values])])
      }
    />
  )
}
export function Trend({
  rows,
  pie = false,
  bar = false,
  series,
  height = 228,
}: {
  rows: Row[]
  pie?: boolean
  bar?: boolean
  series: string[][]
  height?: number
}) {
  const el = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!el.current || !rows.length) return
    let stop = false,
      clean = () => {}
    import('./charts').then(({ draw }) => {
      if (!stop && el.current) clean = draw(el.current, rows, series, pie, bar)
    })
    return () => {
      stop = true
      clean()
    }
  }, [JSON.stringify([rows, series, pie, bar])])
  return rows.length ? (
    <div style={{ height, width: '100%', minWidth: 0 }} ref={el} />
  ) : (
    <div className="empty">暂无数据</div>
  )
}
