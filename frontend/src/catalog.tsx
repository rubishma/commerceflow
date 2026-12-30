import { useState } from 'react'
import { FileSpreadsheet, Upload, ArrowRight, PencilLine, Sparkles, SlidersHorizontal } from 'lucide-react'
import {
  type Row,
  Modal,
  api,
  go,
  tell,
  qs,
  param,
  useLoad,
  Table,
  Field,
  Query,
  Select,
  Heading,
  Card,
  Tag,
  Action,
  FileLink,
  Page,
  Toggle,
} from './ui'
const kinds: Row = { products: '商品', competitors: '竞品', orders: '订单' }
const names = [
  '',
  '商品标准导入模板',
  '商品正常数据示例',
  '商品异常数据测试',
  '竞品价格数据',
  '经营订单数据',
  '库存数据',
  'AI提效评估记录表',
]
export const Sample = ({ id }: { id: number }) => (
  <FileLink path={'files/' + id} name={'0' + id + '_' + names[id] + '.xlsx'}>
    {names[id]}
  </FileLink>
)
type PreviewRow = { row: number; data: Row; errors: string[]; warnings: string[] }
type Group = 'all' | 'block' | 'warn' | 'pass'
const groupNames = { all: '全部', block: '仅阻断', warn: '仅提醒', pass: '无异常' }
function issueGroup(r: PreviewRow): Group {
  return r.errors.length ? 'block' : r.warnings.length ? 'warn' : 'pass'
}

function PreviewTable({ v, kind }: { v: Row; kind: string }) {
  const [filter, setFilter] = useState<Group>('all'),
    [search, setSearch] = useState('')
  const [showAll, setShowAll] = useState(false)
  const rows: PreviewRow[] = v.rows
  const query = search.trim().toLowerCase()
  const visible = rows.filter((r) => {
    if (filter !== 'all' && issueGroup(r) !== filter) return false
    if (/^\d+$/.test(query)) return r.row === Number(query)
    return [...Object.values(r.data), ...r.errors, ...r.warnings].join(' ').toLowerCase().includes(query)
  })
  const entries = Object.keys(v.fields)
  const key = [filter, query, showAll].join(':')
  const identity = (r: PreviewRow) => {
    const a = r.data
    const id = kind === 'orders' ? a.order_id : kind === 'competitors' ? a.name : a.sku
    const info =
      kind === 'orders' ? [a.sku, a.status] : kind === 'competitors' ? [a.brand, a.day] : [a.name, a.color]
    return (
      <div className="cf-item">
        <b>{id || '缺少编号或名称'}</b>
        <small>{info.filter(Boolean).join(' · ')}</small>
      </div>
    )
  }
  return (
    <section className="cf-preview" aria-label="导入预览">
      <div className="between cf-check-controls">
        <div className="row cf-groups" role="group" aria-label="筛选预览行">
          {(Object.keys(groupNames) as Group[]).map((g) => (
            <button key={g} aria-pressed={filter === g} onClick={() => setFilter(g)}>
              {groupNames[g]} {g === 'all' ? rows.length : rows.filter((r) => issueGroup(r) === g).length}
            </button>
          ))}
        </div>
        <Query hint="原表行号、SKU 或问题关键词" value={search} on={setSearch} />
        <label>
          <input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} />
          全部字段
        </label>
      </div>
      {v.total > rows.length && (
        <small>仅筛选本次返回的 {rows.length} 行，优先显示异常。要核查整份文件，请导出异常。</small>
      )}
      <Table
        key={key}
        size={8}
        cols={[
          '原表行号',
          kind === 'products' ? '商品 / SKU' : kind === 'orders' ? '订单号 / SKU' : '竞品 / 采集日',
          '结论',
          '处理建议与结果',
          ...(showAll ? entries.map((k) => v.fields[k]) : ['核对栏']),
        ]}
        rows={visible.map((r) => [
          <b>{r.row}</b>,
          identity(r),
          <span className={'cf-result ' + issueGroup(r)}>
            {{ block: '阻断', warn: '提醒', pass: '通过', all: '' }[issueGroup(r)]}
          </span>,
          <div className="issues">
            {r.errors.map((a, i) => (
              <div key={'e' + i} className="danger">
                {a}
              </div>
            ))}
            {r.warnings.map((a, i) => (
              <div key={'w' + i} className="warn">
                {a}
              </div>
            ))}
            {issueGroup(r) === 'pass' && <span>可导入</span>}
          </div>,
          ...(showAll
            ? entries.map((k) => <span className="cf-val">{String(r.data[k] ?? '') || '—'}</span>)
            : [
                <details className="cf-line">
                  <summary>查看字段</summary>
                  <dl>
                    {entries.map((k) => (
                      <div key={k}>
                        <dt>{v.fields[k]}</dt>
                        <dd>{String(r.data[k] ?? '') || '—'}</dd>
                      </div>
                    ))}
                  </dl>
                </details>,
              ]),
        ])}
        empty={rows.length ? '预览中没有匹配行，请尝试其他关键词。' : '文件中没有有效数据行，请先填写模板。'}
      />
      {rows.length > 0 && !visible.length && (
        <button
          className="link"
          onClick={() => {
            setFilter('all')
            setSearch('')
          }}
        >
          清除预览筛选
        </button>
      )}
    </section>
  )
}

export function Importer({
  kind = 'products',
  close,
  finish,
}: {
  kind?: string
  close: () => void
  finish: (d: Row) => void
}) {
  const [file, setFile] = useState<File>(),
    [v, setPreview] = useState<Row>()
  const [mapping, setMapping] = useState<Row>({}),
    [dirty, setDirty] = useState(false)
  const [busy, setBusy] = useState(''),
    [error, setError] = useState('')
  const [cycle, setCycle] = useState(0)
  const path = 'import/' + kind + '/'
  const locked = !!busy
  const isProduct = kind === 'products'
  function body(f = file, map = mapping) {
    const fd = new FormData()
    if (f) fd.append('file', f)
    fd.append('mapping', JSON.stringify(map))
    return fd
  }
  async function action(label: string, fn: () => Promise<void>) {
    setBusy(label)
    setError('')
    try {
      await fn()
    } catch (e) {
      setError(e instanceof Error ? e.message : '未能读取文件，请检查后重试。')
    } finally {
      setBusy('')
    }
  }
  async function preview(source?: File | number) {
    if (locked) return
    const recheck = source === undefined
    if (!recheck) {
      setPreview(undefined)
      setMapping({})
      setDirty(false)
      setFile(undefined)
    }
    await action('正在校验…', async () => {
      let f = source ?? file
      if (typeof f === 'number') {
        const sample = await api('files/' + f, undefined, 'GET', true)
        f = new File([sample], '0' + f + '_' + names[f] + '.xlsx')
      }
      if (!f) throw Error('请先选择文件。')
      setFile(f)
      if (f.size > 5 * 1024 * 1024) throw Error('文件超过 5 MB，请拆成小文件后上传。')
      const r = await api(path + 'preview', body(f, recheck ? mapping : {}))
      setPreview(r)
      setMapping(r.mapping)
      setDirty(false)
      setCycle((x) => x + 1)
      tell('已校验 ' + r.total + ' 行')
    })
  }
  const missing = v ? Object.keys(v.fields).filter((k) => !['note', 'refund'].includes(k) && !mapping[k]) : []
  const sampleAlert = isProduct && file?.name.startsWith('03_')
  const importNow = () =>
    action('正在导入…', async () => {
      const r = await api(path + 'commit', body())
      if (!r.imported) {
        setPreview(r)
        setCycle((x) => x + 1)
        setError('提交时未找到可新增的行，请检查重复编号或数据是否已变更。')
        return
      }
      finish(r)
      tell('新增 ' + r.imported + ' 行' + (r.blocked ? '，跳过 ' + r.blocked + ' 行阻断记录' : ''))
      close()
    })
  return (
    <Modal
      wide
      title={kinds[kind] + '数据导入'}
      close={() => {
        if (busy !== '正在导入…') close()
      }}
    >
      <div className="cf-ingest" aria-busy={locked}>
        <div className="between cf-samples">
          <div className="row">
            {(isProduct ? [1, 2, 3] : [kind === 'competitors' ? 4 : 5]).map((id) => (
              <Sample key={id} id={id} />
            ))}
          </div>
          <small>首张表 · 首行列名 · 每批最多 10,000 行</small>
        </div>
        <label className={'upload' + (file ? ' cf-compact' : '')}>
          <FileSpreadsheet />
          <b>{busy || file?.name || '点击选择 Excel 或 CSV 文件'}</b>
          <span>{file ? '点击更换文件' : '支持 .xlsx、.csv，最大 5 MB，请将公式粘贴为值'}</span>
          <input
            type="file"
            disabled={locked}
            accept=".xlsx,.csv"
            onChange={(e) => {
              const f = e.target.files?.[0]
              if (f) void preview(f)
              e.target.value = ''
            }}
          />
        </label>
        {isProduct ? (
          <div className="cf-trial between">
            <div>
              <b>
                {sampleAlert
                  ? '异常样表仅供练习，建议先导出异常再换正常样表。'
                  : '第一次使用？可直接试用样表。'}
              </b>
              {!v && <small>先查看异常行，再选择正常样表。确认前不会新增商品。</small>}
            </div>
            <div className="row">
              <button disabled={locked} onClick={() => preview(3)}>
                试用异常样表
              </button>
              <button disabled={locked} onClick={() => preview(2)}>
                试用正常样表
              </button>
            </div>
          </div>
        ) : (
          <div className="cf-trial">
            示例首表已在库中。要体验新增，请将“新增样例”工作表单独另存为文件后导入。
            {kind === 'orders' && (
              <small>订单金额填写原金额。若提供退款金额，已退款行须与原金额相等，其他行留空或填零。</small>
            )}
          </div>
        )}
        {error && (
          <div role="alert" className="cf-import-error">
            {error}
          </div>
        )}
        {v && (
          <>
            <details className="cf-mapping">
              <summary>
                字段映射 · {Object.keys(v.fields).length} 项
                {missing.length > 0 && (
                  <span className="danger">　缺少 {missing.length} 个必填字段，展开调整</span>
                )}
              </summary>
              <fieldset disabled={locked} className="form">
                {Object.keys(v.fields).map((k) => (
                  <Field title={v.fields[k]} key={k}>
                    <Select
                      value={mapping[k] || ''}
                      all="未映射"
                      options={v.headers}
                      on={(a) => {
                        setDirty(true)
                        setMapping({ ...mapping, [k]: a })
                        setError('')
                      }}
                    />
                  </Field>
                ))}
              </fieldset>
            </details>
            <div className="between cf-counts">
              {dirty ? (
                <b className="warn">映射已变更，请重新校验。</b>
              ) : (
                <div className="row" role="status">
                  <b>共 {v.total} 行</b>
                  <Tag>有效 {v.valid}</Tag>
                  <Tag>异常阻断 {v.blocked}</Tag>
                  <Tag>提醒 {v.warnings}</Tag>
                </div>
              )}
              <button className={dirty ? 'primary' : ''} disabled={locked} onClick={() => preview()}>
                重新校验
              </button>
            </div>
            {!dirty && (
              <>
                <PreviewTable key={cycle} kind={kind} v={v} />
                <div className="between sticky cf-commit">
                  <div>
                    <b>
                      将新增 {v.valid} 行{v.warnings > 0 ? '，含 ' + v.warnings + ' 行提醒' : ''}
                      {v.blocked > 0 ? '，跳过 ' + v.blocked + ' 行阻断记录' : ''}
                    </b>
                    <small>
                      {v.blocked || v.warnings
                        ? '先按原表行号核对，修改源文件后重新上传。'
                        : '仅新增有效行，已有记录不会被覆盖。'}
                      预览筛选不改变提交范围。
                    </small>
                  </div>
                  <div className="row">
                    <FileLink
                      disabled={locked || (!v.blocked && !v.warnings)}
                      post={body()}
                      path={path + 'errors'}
                      name="异常行.xlsx"
                    >
                      导出异常
                    </FileLink>
                    <Action
                      className="primary"
                      disabled={locked || !v.valid}
                      ask={
                        (sampleAlert ? '当前是异常测试文件。' : '') +
                        '确认新增 ' +
                        v.valid +
                        ' 行有效数据？其中含 ' +
                        v.warnings +
                        ' 行提醒，跳过 ' +
                        v.blocked +
                        ' 行阻断记录。'
                      }
                      act={importNow}
                    >
                      确认导入
                    </Action>
                  </div>
                </div>
              </>
            )}
          </>
        )}
      </div>
    </Modal>
  )
}
export function Products() {
  const [filters, S] = useState<Row>({
    q: param('sku'),
    category: '',
    status: '',
    sort: 'sku',
    desc: false,
    pending: param('status') === 'pending',
    page: 1,
    size: 12,
  })
  const { data: d, wait, refresh } = useLoad('products?' + qs(filters))
  const [ids, I] = useState<string[]>([]),
    [edit, E] = useState<Row>(),
    [imp, U] = useState(param('import') === '1'),
    [selectedOpen, setSelectedOpen] = useState(false),
    [receipt, setReceipt] = useState<Row>()
  const pageIds: string[] = d?.items?.map((r: Row) => r.sku) || []
  const offPage = ids.filter((i) => !pageIds.includes(i))
  const hasFilter = !!(filters.pending || filters.q || filters.category || filters.status)
  const selectedCsv = ids.join(',')
  const overLimit = ids.length > 500
  function selectFirstTen() {
    const ten = pageIds.slice(0, 10)
    if (
      ids.some((id) => !ten.includes(id)) &&
      !confirm('将改为仅选择本页前 ' + ten.length + ' 款，替换之前的勾选。继续吗？')
    )
      return
    I(ten)
    tell('已选取本页 ' + ten.length + ' 款，可以批量生成或导出。')
  }
  function update(next: Row) {
    S({ ...filters, page: 1, ...next })
  }
  const toggle = (values: string[], label: string) => (
    <Toggle ids={ids} set={I} values={values} label={label} />
  )
  return (
    <>
      <Heading title="商品管理" sub="维护商品事实，按 SKU 校验并批量导入新品。">
        <Sample id={1} />
        <button className="primary" onClick={() => U(true)}>
          <Upload />
          导入商品
        </button>
      </Heading>
      <Card cls="cf-products">
        {receipt && (
          <div className="between cf-receipt" role="status">
            <div>
              <b>导入完成　新增 {receipt.imported} 款</b>
              <small>
                导入时已自动勾选新增商品。
                {receipt.blocked
                  ? '另有 ' + receipt.blocked + ' 行未导入，请核对源表。'
                  : '确认所选范围后，点击“批量生成”。'}
              </small>
            </div>
            <button className="link" onClick={() => setReceipt(undefined)}>
              收起结果
            </button>
          </div>
        )}
        <div className="between">
          <div className="row">
            <Query value={filters.q} hint="搜索 SKU、名称或品牌" on={(q) => update({ q })} />
            <label>
              <input
                type="checkbox"
                checked={filters.pending}
                onChange={() => update({ pending: !filters.pending })}
              />{' '}
              仅未生成
            </label>
            {['category', 'status'].map((k) => (
              <Select
                key={k}
                all={k === 'category' ? '全部分类' : '全部状态'}
                value={filters[k]}
                options={(k === 'category' ? d?.categories : d?.statuses) || []}
                on={(v) => update({ [k]: v })}
              />
            ))}
          </div>
          {hasFilter && (
            <button
              className="link"
              onClick={() => update({ pending: false, q: '', category: '', status: '' })}
            >
              清除筛选
            </button>
          )}
          <div className="row">
            <SlidersHorizontal />
            <Select
              options={['sku', 'price', 'stock', 'listed'].map((id, i) => ({
                id,
                name: ['SKU', '销售价', '库存', '上架日期'][i],
              }))}
              value={filters.sort}
              on={(sort) => update({ sort })}
            />
            <button onClick={() => update({ desc: !filters.desc })}>
              {filters.desc ? '降序 ↓' : '升序 ↑'}
            </button>
          </div>
        </div>
        <div className={'between cf-batch' + (ids.length ? ' has-selection' : '')}>
          <div>
            <div className="row">
              <b aria-live="polite">已选 {ids.length} 款</b>
              <button className="link" disabled={!pageIds.length} onClick={selectFirstTen}>
                选择本页前 10 款
              </button>
              {!!ids.length && (
                <>
                  <button className="link" onClick={() => setSelectedOpen(true)}>
                    查看已选
                  </button>
                  <button className="link" onClick={() => I([])}>
                    清空
                  </button>
                </>
              )}
            </div>
            {overLimit ? (
              <small className="warn">单批最多 500 款，请分批选择。当前超出 {ids.length - 500} 款。</small>
            ) : !!ids.length && offPage.length > 0 ? (
              <small className="warn">还有 {offPage.length} 款不在本页，生成和导出将一并处理。</small>
            ) : (
              <small>
                {ids.length
                  ? '生成和导出只处理所选商品。'
                  : '勾选商品后可生成文案。未勾选时导出所有符合筛选条件的商品。'}
              </small>
            )}
          </div>
          <div className="row">
            <FileLink
              disabled={!ids.length && !d?.total}
              path={'products/export?' + qs(ids.length ? { skus: selectedCsv } : filters)}
              name="商品清单.xlsx"
            >
              导出{ids.length ? '所选' : '筛选结果'}
            </FileLink>
            <button
              className="primary"
              disabled={!ids.length || overLimit}
              onClick={() => go('studio', { skus: selectedCsv })}
            >
              <Sparkles />
              批量生成 <ArrowRight />
            </button>
          </div>
        </div>
        {wait ||
          (d && (
            <>
              <Table
                size={filters.size}
                empty={
                  hasFilter ? '没有符合条件的商品，请调整筛选条件。' : '暂无商品，点击“导入商品”试用样表。'
                }
                cols={[
                  toggle(
                    d.items.map((r: Row) => r.sku),
                    '全选本页',
                  ),
                  '商品 / SKU',
                  '品类',
                  '材质 · 颜色',
                  '成本',
                  '售价',
                  '库存',
                  '上架日期',
                  '状态',
                  '操作',
                ]}
                rows={d.items.map((r: Row) => [
                  toggle([r.sku], r.sku),
                  <>
                    <b>{r.name}</b>
                    <small>{r.sku}</small>
                  </>,
                  r.category,
                  r.material + ' · ' + r.color,
                  '¥' + Number(r.cost).toFixed(2),
                  <span
                    className={r.price < r.cost ? 'danger' : ''}
                    title={r.price < r.cost ? '售价低于成本，请核对' : ''}
                  >
                    ¥{Number(r.price).toFixed(2)}
                  </span>,
                  <span className={r.stock < 5 ? 'cf-low' : ''}>
                    {r.stock}
                    {r.stock < 5 ? ' · 低' : ''}
                  </span>,
                  r.listed,
                  <Tag>{r.status}</Tag>,
                  <button className="link" onClick={() => E(r)}>
                    <PencilLine />
                    编辑
                  </button>,
                ])}
              />
              <div className="between cf-pages">
                <label>
                  每页{' '}
                  <select value={filters.size} onChange={(e) => update({ size: Number(e.target.value) })}>
                    {[12, 24, 48].map((n) => (
                      <option key={n} value={n}>
                        {n} 款
                      </option>
                    ))}
                  </select>
                </label>
                <Page
                  page={filters.page}
                  size={filters.size}
                  total={d.total}
                  on={(page) => update({ page })}
                />
              </div>
            </>
          ))}
      </Card>
      {selectedOpen && (
        <Modal title={'已选商品 · ' + ids.length + ' 款'} close={() => setSelectedOpen(false)}>
          <div className="cf-selection">
            <p className="muted">
              下列 SKU 包含其他页和当前筛选范围外的勾选。移除仅取消选中，商品资料会保留。
            </p>
            {!!offPage.length && (
              <button onClick={() => I(ids.filter((id) => pageIds.includes(id)))}>
                仅保留本页已选 {ids.length - offPage.length} 款
              </button>
            )}
            {overLimit && <button onClick={() => I(ids.slice(0, 500))}>保留前 500 款</button>}
            <Table
              size={12}
              cols={['SKU', '所在范围', '操作']}
              rows={ids.map((id) => [
                id,
                pageIds.includes(id) ? '当前页' : '本页之外',
                <button
                  className="link"
                  aria-label={'移除 ' + id}
                  onClick={() => I(ids.filter((s) => s !== id))}
                >
                  移除
                </button>,
              ])}
              empty="已清空勾选"
            />
            <div className="sticky between">
              <small>当前选择即时生效</small>
              <button className="primary" onClick={() => setSelectedOpen(false)}>
                完成
              </button>
            </div>
          </div>
        </Modal>
      )}
      {imp && (
        <Importer
          close={() => U(false)}
          finish={(r) => {
            I(r.skus || [])
            setReceipt({ imported: r.imported, blocked: r.blocked })
            update({ sort: 'sku', desc: true, pending: false, q: '', status: '', category: '' })
            refresh()
          }}
        />
      )}
      {edit && d && (
        <Modal
          title={'修改商品 · ' + edit.sku}
          close={() => {
            const original = d.items.find((p: Row) => p.sku === edit.sku)
            if (
              !original ||
              JSON.stringify(original) === JSON.stringify(edit) ||
              confirm('放弃未保存的商品修改？')
            )
              E(undefined)
          }}
          wide
        >
          <div className="cf-trial">
            除备注外均需填写。重量以克为单位，成本和售价以元为单位，尺寸请写明单位。
          </div>
          <div className="form">
            {Object.keys(d.fields)
              .filter((k) => k !== 'sku')
              .map((k) => {
                let opts =
                  k === 'category'
                    ? d.categories
                    : k === 'status'
                      ? d.statuses
                      : k === 'subcategory'
                        ? d.subcategories[edit.category]
                        : null
                function on(v: string) {
                  E({ ...edit, [k]: v, ...(k === 'category' ? { subcategory: d.subcategories[v][0] } : {}) })
                }
                return (
                  <Field key={k} title={d.fields[k]}>
                    {opts ? (
                      <Select options={opts} value={edit[k]} on={on} />
                    ) : (
                      <input
                        type={k === 'listed' ? 'date' : 'text'}
                        value={edit[k] ?? ''}
                        onChange={(e) => on(e.target.value)}
                      />
                    )}
                  </Field>
                )
              })}
          </div>
          <Action
            className="primary"
            ask="确认更新商品事实？请复核关联的旧文案。"
            act={async () => {
              const r = await api('products/' + encodeURIComponent(edit.sku), edit, 'PUT')
              tell('已更新 ' + r.warnings.join(' '))
              E(undefined)
              refresh()
            }}
          >
            保存修改
          </Action>
        </Modal>
      )}
    </>
  )
}
