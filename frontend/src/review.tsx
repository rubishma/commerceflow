import { useEffect, useRef, useState } from 'react'
import {
  Archive,
  Check,
  Copy,
  FileCheck2,
  History,
  RefreshCw,
  ShieldCheck,
  AlertTriangle,
  ArrowRight,
  ArrowDownToLine,
  ListFilter,
  PencilLine,
} from 'lucide-react'
import {
  type Row,
  Modal,
  api,
  go,
  tell,
  qs,
  useLoad,
  Table,
  Query,
  Select,
  Heading,
  Card,
  Tag,
  Action,
  FileLink,
  Toggle,
  param,
} from './ui'
import './review12.css'

const states = ['待审核', '已通过', '已驳回', '待修改', '已归档']
const factLabels: Record<string, string> = {
  sku: 'SKU',
  name: '名称',
  brand: '品牌',
  category: '分类',
  subcategory: '子类',
  material: '材质',
  color: '颜色',
  size: '尺寸',
  weight: '重量（克）',
  price: '售价（元）',
  scene: '场景',
  audience: '人群',
  features: '特点',
}

function matches(r: Row, status: string) {
  if (!status) return true
  if (status === '已失效') return r.stale
  if (status === '规则异常') return !r.stale && r.checks.length > 0
  return !r.stale && status.split(' / ').includes(r.status)
}

const pending = (r: Row) => !r.stale && r.status === '待审核'
const eligible = (r: Row) => pending(r) && !r.checks.length
const released = (r: Row) => !r.stale && !r.checks.length && ['已通过', '已归档'].includes(r.status)

function Decisions({ chosen, done }: { chosen: Row[]; done: () => void }) {
  const [sending, setSending] = useState(false)
  const enabled = chosen.length > 0 && chosen.length <= 1500 && !sending
  const canReview = enabled && chosen.every(pending)
  const canPublish = enabled && chosen.every(released)
  const ids = chosen.map((r) => r.id)
  const summary = chosen
    .slice(0, 4)
    .map((r) => r.sku + ' · #' + r.id + ' v' + r.version)
    .join('\n')
  return (
    <div className="row rv-decisions">
      {states.slice(1).map((target, i) => (
        <Action
          key={target}
          className={i === 0 ? 'primary' : ''}
          disabled={
            i === 3
              ? !canPublish || chosen.some((r) => r.status !== '已通过')
              : !canReview || (i === 0 && !chosen.every(eligible))
          }
          ask={
            '确认将 ' +
            chosen.length +
            ' 套素材设为“' +
            target +
            '”？\n' +
            summary +
            (chosen.length > 4 ? '\n另有 ' + (chosen.length - 4) + ' 套' : '') +
            (i === 0 ? '\n请确认已逐套核对商品参数和文案。' : '')
          }
          act={async () => {
            const reason = i === 1 || i === 2 ? prompt('请填写具体原因，适用于本次所选全部素材')?.trim() : ''
            if (reason == null) return
            if ((i === 1 || i === 2) && !reason) throw Error('请填写具体原因，未提交本次处理')
            setSending(true)
            try {
              await api('review', {
                ids,
                status: target,
                reason,
                versions: Object.fromEntries(chosen.map((r) => [r.id, r.version])),
              })
              tell('已处理 ' + chosen.length + ' 套')
              done()
            } finally {
              setSending(false)
            }
          }}
        >
          {i === 0 ? <Check /> : i === 3 ? <Archive /> : null}
          {['通过', '驳回', '待修改', '归档'][i]}
        </Action>
      ))}
      <FileLink
        disabled={!canPublish}
        path={'contents/export.xlsx?ids=' + ids.join(',')}
        name="商流_正式素材.xlsx"
      >
        导出已审素材
      </FileLink>
    </div>
  )
}

export function Review({ library = false }: { library?: boolean }) {
  const [q, setQ] = useState(''),
    [status, setStatus] = useState(param('status'))
  const [cat, setCat] = useState(''),
    [field, setField] = useState('短标题')
  const [ids, setIds] = useState<number[]>([]),
    [opened, setOpened] = useState(Number(param('id')))
  const [job, setJob] = useState(param('job'))
  const { data, refresh, wait, set } = useLoad<Row[]>('contents?' + qs({ job_id: job }))
  const rows = data || []
  const base = rows.filter(
    (r) =>
      (!cat || cat === r.category) &&
      (!q.trim() ||
        [r.sku, r.name, ...Object.values(r.body)].join(' ').toLowerCase().includes(q.trim().toLowerCase())),
  )
  const filtered = base.filter((r) => matches(r, status))
  const selected = new Set(ids)
  const chosen = filtered.filter((r) => selected.has(r.id))
  const safe = chosen.filter(eligible)
  const stale = chosen.filter((r) => r.stale).length
  const blocked = chosen.filter((r) => !r.stale && r.checks.length).length
  const other = chosen.filter((r) => !r.stale && !r.checks.length && !pending(r)).length
  const mixed = safe.length > 0 && safe.length < chosen.length
  const firstProblem = chosen.find((r) => r.stale || r.checks.length)
  const tabs = [
    '',
    ...states,
    '规则异常',
    '已失效',
    ...(param('status').includes('/') ? [param('status')] : []),
  ]
  const reset = () => {
    setIds([])
    refresh()
  }
  const toggle = (values: number[], label: string) => (
    <Toggle ids={ids} set={setIds} values={values} label={label} />
  )
  function updateRow(r: Row) {
    setIds([])
    set((list) => list?.map((entry) => (entry.id === r.id ? r : entry)))
  }
  return (
    <>
      <Heading
        title={library ? '业务素材库' : '内容审核中心'}
        sub={
          library
            ? '按分类和用途查找文案。复制与导出仅限仍然有效的已审版本。'
            : '先处理资料变更和规则异常，再人工核对文案。通过后可归档或导出。'
        }
      >
        <button aria-label="刷新素材" onClick={reset}>
          <RefreshCw />
          刷新
        </button>
        <button onClick={() => go(library ? 'review' : 'library')}>
          <FileCheck2 />
          {library ? '审核中心' : '素材库'}
        </button>
      </Heading>
      <Card cls="rv-board">
        <div className="between">
          <div className="row">
            <Query
              value={q}
              on={(v) => {
                setQ(v)
                setIds([])
              }}
              hint="搜索商品或文案"
            />
            <Select
              value={cat}
              on={(v) => {
                setCat(v)
                setIds([])
              }}
              options={[...new Set(rows.map((r) => r.category))]}
              all="全部分类"
            />
            <Select value={field} on={setField} options={Object.keys(rows[0]?.body || { 短标题: '' })} />
            {job && (
              <button
                onClick={() => {
                  setJob('')
                  setIds([])
                }}
              >
                批次 #{job} ×
              </button>
            )}
          </div>
          <small>共 {filtered.length} 套</small>
        </div>
        <div className="tabs">
          {tabs.map((s) => (
            <button
              key={s}
              className={s === status ? 'on' : ''}
              aria-pressed={s === status}
              onClick={() => {
                setStatus(s)
                setIds([])
              }}
            >
              {s || '全部'} {base.filter((r) => matches(r, s)).length}
            </button>
          ))}
        </div>
        <div className="between bar">
          <div className="row">
            <b>已选 {chosen.length} 套</b>
            {chosen.length > 0 ? (
              <button className="link" onClick={() => setIds([])}>
                清空
              </button>
            ) : (
              <small>表头全选跨页生效</small>
            )}
          </div>
          <Decisions chosen={wait ? [] : chosen} done={reset} />
        </div>
        {chosen.length > 0 && (
          <div
            role="status"
            className={
              'rv-selection' + (mixed || stale || blocked || chosen.length > 1500 ? ' rv-alert' : '')
            }
          >
            <ListFilter />
            <div>
              <b>待人工确认 {safe.length} 套</b>
              {!!blocked && <span>规则异常 {blocked} 套</span>}
              {!!stale && <span>已失效 {stale} 套</span>}
              {!!other && <span>其他状态 {other} 套</span>}
              <small>
                {chosen.length > 1500
                  ? '单次最多 1500 套，请缩小选择范围。'
                  : stale || blocked
                    ? '该批含异常或失效内容，无法整批通过。请查看问题或调整选择。'
                    : mixed
                      ? '所选状态不一致，请只选择待审核内容后再通过。'
                      : chosen.every(released)
                        ? '可导出。若要归档，请仅选择已通过的素材。'
                        : other
                          ? '请按状态筛选。驳回或待修改的稿件须编辑后重新送审。'
                          : '请核对所选版本，确认后整批提交。规则检查不能代替人工审核。'}
              </small>
            </div>
            <div className="row">
              {firstProblem && <button onClick={() => setOpened(firstProblem.id)}>查看首个问题</button>}
              {mixed && (
                <button onClick={() => setIds(safe.map((r) => r.id))}>仅保留可审核的 {safe.length} 套</button>
              )}
            </div>
          </div>
        )}
        {wait || (
          <Table
            key={JSON.stringify([q, cat, status, job])}
            cols={[
              toggle(
                filtered.map((r) => r.id),
                '全选筛选结果',
              ),
              '商品 / SKU',
              field,
              '来源',
              '规则质检',
              '状态',
              '版本',
              '操作',
            ]}
            empty="当前筛选下没有素材"
            rows={filtered.map((r) => [
              toggle([r.id], '选择 ' + r.sku),
              <>
                <b>{r.name}</b>
                <small>
                  {r.sku} · #{r.id}
                </small>
              </>,
              <div className="truncate" title={r.body[field]}>
                {r.body[field]}
              </div>,
              <>
                {r.mode === 'offline' ? '离线规则' : '模型'}
                <small>批次 #{r.job_id}</small>
              </>,
              r.stale || r.checks.length ? (
                <button className="link rv-problem" onClick={() => setOpened(r.id)}>
                  <AlertTriangle />
                  {r.stale ? '资料已变更' : r.checks.length + ' 条异常'}
                </button>
              ) : (
                <Tag>检查通过</Tag>
              ),
              <Tag>{r.stale ? '已失效' : r.status}</Tag>,
              'v' + r.version,
              <div className="row">
                <button className="link" onClick={() => setOpened(r.id)}>
                  {library ? '查看' : '审核 / 编辑'}
                </button>
                {library && (
                  <Action
                    title="复制当前已审字段"
                    disabled={!released(r)}
                    act={async () => {
                      const latest = await api('contents/' + r.id + '/approved?version=' + r.version)
                      await navigator.clipboard.writeText(latest[field])
                    }}
                    ok="已复制"
                  >
                    <Copy />
                  </Action>
                )}
              </div>,
            ])}
          />
        )}
      </Card>
      {opened > 0 && (
        <Editor key={opened} id={opened} close={() => setOpened(0)} changed={updateRow} refresh={reset} />
      )}
    </>
  )
}

// 连续差异区间去掉首尾相同的字符。保留原有空格、标点和换行，不注入 HTML。
function Difference({ before, after }: { before: string; after: string }) {
  const a = Array.from(before),
    b = Array.from(after)
  let head = 0,
    tail = 0
  while (head < a.length && head < b.length && a[head] === b[head]) head++
  while (tail < Math.min(a.length, b.length) - head && a[a.length - 1 - tail] === b[b.length - 1 - tail])
    tail++
  function render(chars: string[], removed: boolean) {
    const mid = chars.slice(head, chars.length - tail).join('')
    return (
      <div>
        {chars.slice(0, head).join('')}
        {mid && (removed ? <del>{mid}</del> : <ins>{mid}</ins>)}
        {chars.slice(chars.length - tail).join('')}
      </div>
    )
  }
  return (
    <div className="rv-diff">
      {render(a, true)}
      {render(b, false)}
    </div>
  )
}

function Facts({ row, leave }: { row: Row; leave: () => void }) {
  const latest = useLoad(row.stale ? 'products?' + qs({ skus: row.sku }) : '')
  const current = latest.data?.items?.[0]
  const keys = Object.keys(factLabels)
  const changes = current ? keys.filter((k) => String(row.facts[k] ?? '') !== String(current[k] ?? '')) : []
  return (
    <>
      {row.stale && (
        <section className="rv-invalid">
          <div className="row">
            <AlertTriangle />
            <b>
              商品资料已变更 · 第 {row.fact_rev + 1} 版 → 第 {row.current_rev + 1} 版
            </b>
          </div>
          <p>原结论为{row.status}。此稿只供查阅，请核对当前资料后重新生成并审核。</p>
          {latest.wait ||
            (!current ? (
              <small>商品已不存在，请先检查商品库。</small>
            ) : changes.length ? (
              <dl>
                {changes.map((k) => (
                  <div key={k}>
                    <dt>{factLabels[k]}</dt>
                    <dd>
                      <del>{row.facts[k] ?? '未填写'}</del>
                      <ArrowRight />
                      <strong>{current[k] ?? '未填写'}</strong>
                    </dd>
                  </div>
                ))}
              </dl>
            ) : (
              <small>当前字段值与原稿一致，但资料曾变更，旧稿仍需重新生成。</small>
            ))}
        </section>
      )}
      <div className="facts rv-facts">
        <div className="between">
          <div className="row">
            <b>生成时商品事实</b>
            <Tag>{row.stale ? '已失效' : row.status}</Tag>
          </div>
          <button className="link" onClick={leave}>
            查看当前商品 →
          </button>
        </div>
        <div className="rv-values">
          {keys
            .filter((k) => row.facts[k] != null)
            .map((k) => (
              <span key={k}>
                {factLabels[k]} · <b>{String(row.facts[k])}</b>
              </span>
            ))}
        </div>
        {row.reason && <p className="warn">审核意见 · {row.reason}</p>}
      </div>
    </>
  )
}

// 根据服务端规则的原始文字定位候选字段。无法精确配对时保留提示，交由人工判断。
function affected(issue: string, body: Row): string[] {
  const fields = Object.keys(body)
  const explicit = fields.filter((k) => issue.startsWith(k))
  if (explicit.length) return explicit
  if (issue.startsWith('标题')) return ['短标题', '长标题']
  const term = issue.split('：')[1]?.trim()
  if (term) return fields.filter((k) => body[k].toLowerCase().includes(term.toLowerCase()))
  if (issue.includes('价格')) return fields.filter((k) => /售价|价格|仅售|到手价|[¥￥]|\d\s*元/.test(body[k]))
  if (issue.includes('语气'))
    return fields.filter((k) => /[！!]{2}|疯抢|炸裂|秒杀|闭眼入|家人们/.test(body[k]))
  if (issue.includes('重复'))
    return fields.filter(
      (k) =>
        fields.some((other) => k !== other && body[k] === body[other]) ||
        /(.{6,60})\1/.test(body[k]) ||
        (k === '核心卖点' && new Set(body[k].split('\n')).size < body[k].split('\n').length),
    )
  return []
}

function Editor({
  id,
  close,
  changed,
  refresh,
}: {
  id: number
  close: () => void
  changed: (row: Row) => void
  refresh: () => void
}) {
  const url = 'contents/' + id
  const { data: r, wait, set } = useLoad<Row>(url)
  const versions = useLoad<Row[]>(url + '/versions')
  const [body, setBody] = useState<Row>({})
  const [compare, setCompare] = useState(0),
    [diffOnly, setDiffOnly] = useState(false)
  const refs = useRef<Record<string, HTMLTextAreaElement | null>>({})
  useEffect(() => {
    if (r) setBody(r.body)
  }, [r])
  if (!r || wait)
    return (
      <Modal title="素材详情" close={close}>
        {wait}
      </Modal>
    )
  const keys = Object.keys(body)
  const edited = keys.filter((k) => body[k] !== r.body[k])
  const dirty = edited.length > 0
  const history = (versions.data || []).filter((v) => v.version < r.version)
  const old = history.find((v) => v.version === compare)
  const diffs = old ? keys.filter((k) => old.body[k] !== body[k]) : []
  const issues = r.checks.map((issue: string) => ({ issue, fields: affected(issue, r.body) }))
  const flagged = new Set(issues.flatMap((item: Row) => item.fields))
  const limit = r.config.limit || 300
  const canLeave = () => !dirty || confirm('放弃未保存修改？')
  function sync(saved: Row) {
    set(saved)
    setBody(saved.body)
    changed(saved)
    versions.refresh()
    setCompare(0)
    setDiffOnly(false)
    document.querySelector('.rv-editor')?.closest('.modalbody')?.scrollTo({ top: 0 })
  }
  function focus(key: string) {
    setDiffOnly(false)
    requestAnimationFrame(() => {
      const target = refs.current[key]
      target?.focus({ preventScroll: true })
      target?.scrollIntoView({ block: 'center' })
    })
  }
  const shown = old && diffOnly ? diffs : keys
  return (
    <Modal
      wide
      title={r.name + ' · ' + r.sku + ' · v' + r.version}
      close={() => {
        if (canLeave()) close()
      }}
    >
      <div className="rv-editor">
        <Facts
          row={r}
          leave={() => {
            if (canLeave()) go('products', { sku: r.sku })
          }}
        />
        <div className="between rv-source">
          <small>
            批次 #{r.job_id} · {r.config.platform} / {r.config.template_name} v
            {r.config.template_version || 1} / {r.config.style}
          </small>
          <Action
            disabled={dirty}
            ask="按最新商品资料创建新稿？保留原稿与历史记录。模型模式可能产生费用。"
            act={async () => {
              const task = await api('jobs', {
                skus: [r.sku],
                reasons: { [r.sku]: r.reason || '' },
                request_id: crypto.randomUUID(),
              })
              go('studio', { job: task.id })
            }}
          >
            <RefreshCw />
            重新生成
          </Action>
        </div>
        <div className={'rv-checks' + (issues.length ? ' rv-alert' : '')}>
          <div className="row">
            <ShieldCheck />
            <b>规则检查</b>
            {dirty
              ? '以下为上次保存的结果，请保存后重新质检'
              : issues.length
                ? issues.length + ' 条异常，保存修改后重新质检'
                : r.stale
                  ? '此检查仅适用于旧资料'
                  : '未发现规则问题，仍需人工核对'}
          </div>
          {issues.map(({ issue, fields }: { issue: string; fields: string[] }) => (
            <div key={issue} className="rv-issue">
              <span>{issue}</span>
              {fields.length ? (
                fields.map((k) => (
                  <button key={k} onClick={() => focus(k)} aria-label={'定位' + k + '，' + issue}>
                    <ArrowDownToLine />
                    {k}
                  </button>
                ))
              ) : (
                <small>请对照商品事实逐项复核</small>
              )}
            </div>
          ))}
          <small>AI 辅助检查 · {r.ai_check || '未启用'}</small>
        </div>
        <div className="between rv-history">
          <div className="row">
            <History />
            <b>版本对比</b>
            {history.length ? (
              <Select
                value={compare || ''}
                on={(v) => {
                  setCompare(Number(v))
                  setDiffOnly(false)
                }}
                all="选择历史版本对比"
                options={history.map((v) => ({
                  id: v.version,
                  name: 'v' + v.version + ' · ' + v.action + ' · ' + v.created_at,
                }))}
              />
            ) : (
              <small>首次生成，暂无历史版本</small>
            )}
          </div>
          {old && (
            <Action
              disabled={dirty || r.stale}
              ask="确认恢复该版本并重新送审？"
              act={async () => {
                const latest = await api(url)
                if (latest.version !== r.version || latest.stale)
                  throw Error('资料或版本已变化，请重新打开核对')
                sync(await api(url + '/restore', { version: compare }))
              }}
              ok="已恢复"
            >
              恢复此版
            </Action>
          )}
        </div>
        {versions.wait}
        {old && (
          <div className="rv-compare">
            <div className="between">
              <b>
                v{old.version} → {dirty ? '当前草稿' : 'v' + r.version} · {diffs.length} / {keys.length}{' '}
                项文案变化
              </b>
              <label>
                <input type="checkbox" checked={diffOnly} onChange={(e) => setDiffOnly(e.target.checked)} />
                只看差异
              </label>
            </div>
            <small>
              历史状态 · {old.status} → {r.status}
              {old.reason ? '　原意见 · ' + old.reason : ''}
            </small>
            <div className="row">
              {diffs.map((k) => (
                <button key={k} className="link" onClick={() => focus(k)}>
                  {k}
                </button>
              ))}
            </div>
            {!diffs.length && <small>两版文案一致，可核对历史状态和审核意见。</small>}
          </div>
        )}
        <div className={'rv-fields' + (old ? ' rv-comparing' : '')}>
          {shown.map((k) => {
            const changed = diffs.includes(k)
            return (
              <section key={k} className={'rv-field' + (flagged.has(k) ? ' rv-mark' : '')} data-field={k}>
                <div className="between">
                  <label htmlFor={'rv-' + k}>
                    {k}
                    {changed && <i>有变化</i>}
                    {flagged.has(k) && <i>待核对</i>}
                  </label>
                  <small className={body[k].length > limit ? 'danger' : ''}>
                    {body[k].length} / {limit}
                  </small>
                </div>
                {old && changed && (
                  <>
                    <div className="rv-diff-label">
                      <b>原文 · v{compare}</b>
                      <b>{dirty ? '当前草稿' : '现稿 · v' + r.version}</b>
                    </div>
                    <Difference before={old.body[k]} after={body[k]} />
                  </>
                )}
                <textarea
                  id={'rv-' + k}
                  aria-label={k}
                  ref={(el) => {
                    refs.current[k] = el
                  }}
                  readOnly={r.stale}
                  rows={k.includes('标题') ? 2 : 4}
                  value={body[k]}
                  onChange={(e) => setBody({ ...body, [k]: e.target.value })}
                />
              </section>
            )
          })}
        </div>
        <div className="sticky between rv-bottom">
          {dirty ? (
            <>
              <span>
                <PencilLine /> 已修改 {edited.length} 项 · 保存后重新送审
              </span>
              <div className="row">
                <button
                  onClick={() => {
                    if (canLeave()) setBody(r.body)
                  }}
                >
                  撤销修改
                </button>
                <Action
                  className="primary"
                  disabled={edited.some((k) => !body[k].trim())}
                  act={async () => sync(await api(url, { body, version: r.version }, 'PUT'))}
                  ok="已保存，重新进入待审"
                >
                  保存修改并重新质检
                </Action>
              </div>
            </>
          ) : (
            <>
              <small>
                {r.stale
                  ? '已失效，请重新生成'
                  : issues.length
                    ? '请先修正规则异常'
                    : ['已驳回', '待修改'].includes(r.status)
                      ? '编辑并保存后重新送审'
                      : '当前版本 v' + r.version}
              </small>
              <Decisions
                chosen={[r]}
                done={() => {
                  refresh()
                  close()
                }}
              />
            </>
          )}
        </div>
      </div>
    </Modal>
  )
}
