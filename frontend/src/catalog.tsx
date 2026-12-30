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
  run,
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
export function Importer({
  kind = 'products',
  close,
  finish,
}: {
  kind?: string
  close: () => void
  finish: (d: Row) => void
}) {
  const [file, F] = useState<File>(),
    [v, V] = useState<Row>(),
    [mapping, M] = useState<Row>({}),
    [dirty, D] = useState(false),
    [busy, B] = useState(false)
  function body(f = file, map = mapping) {
    let fd = new FormData()
    if (f) fd.append('file', f)
    fd.append('mapping', JSON.stringify(map))
    return fd
  }
  const path = 'import/' + kind + '/'
  function preview(f = file, map = mapping) {
    B(true)
    run(async () => {
      let r = await api(path + 'preview', body(f, map))
      V(r)
      M(r.mapping)
      D(false)
      tell('已校验 ' + r.total + ' 行')
    }).finally(() => B(false))
  }
  return (
    <Modal wide title={kinds[kind] + '数据导入'} close={close}>
      <div className="row">
        {(kind === 'products' ? [1, 2, 3] : [kind === 'competitors' ? 4 : 5]).map((id) => (
          <Sample key={id} id={id} />
        ))}
      </div>
      <label className="upload">
        <FileSpreadsheet />
        <b>{busy ? '正在校验…' : file?.name || '点击选择 Excel 或 CSV 文件'}</b>
        <span>读取第一张表 · 请保留首行字段名 · 仅新增有效数据</span>
        <input
          type="file"
          disabled={busy}
          accept=".xlsx,.csv"
          onChange={(e) => {
            let f = e.target.files?.[0]
            if (f) {
              F(f)
              V(undefined)
              M({})
              preview(f, {})
            }
            e.target.value = ''
          }}
        />
      </label>
      {kind !== 'products' && (
        <p className="muted">
          示例数据已在库中，可直接测试防重。要体验新增，请将“新增样例”工作表单独另存为文件后导入。
        </p>
      )}
      {v && (
        <>
          <details>
            <summary>字段映射 · {Object.keys(v.fields).length} 项</summary>
            <div className="form">
              {Object.keys(v.fields).map((k) => (
                <Field title={v.fields[k]} key={k}>
                  <Select
                    value={mapping[k] || ''}
                    on={(a) => {
                      D(true)
                      M({ ...mapping, [k]: a })
                    }}
                    all="未映射"
                    options={v.headers}
                  />
                </Field>
              ))}
            </div>
          </details>
          <div className="between bar">
            <div className="row">
              共 {v.total} 行<Tag>有效 {v.valid}</Tag>
              <Tag>异常阻断 {v.blocked}</Tag>
              <Tag>提醒 {v.warnings}</Tag>
            </div>
            <button disabled={busy} onClick={() => preview()}>
              重新校验
            </button>
          </div>
          {dirty ? (
            <p>映射已变更，请重新校验。</p>
          ) : (
            <>
              <Table
                cols={['原表行号', '处理建议与结果', ...Object.values(v.fields).map(String)]}
                rows={v.rows.map((r: Row) => [
                  r.row,
                  <div className="issues">
                    {r.errors.map((a: string, i: number) => (
                      <div key={i} className="danger">
                        {a}
                      </div>
                    ))}
                    {r.warnings.map((a: string, i: number) => (
                      <div key={i} className="warn">
                        {a}
                      </div>
                    ))}
                    {!r.errors.length && !r.warnings.length && <Tag>通过</Tag>}
                  </div>,
                  ...Object.keys(v.fields).map((k) => String(r.data[k] ?? '')),
                ])}
              />
              <div className="between bar">
                <small>预览 {v.rows.length} 行 · 完整异常可下载</small>
                <div className="row">
                  <FileLink
                    disabled={!v.blocked && !v.warnings}
                    post={body()}
                    path={path + 'errors'}
                    name="异常行.xlsx"
                  >
                    导出异常
                  </FileLink>
                  <Action
                    className="primary"
                    ask={'确认新增 ' + v.valid + ' 行有效数据？提醒行也会导入。'}
                    disabled={!v.valid || busy}
                    act={async () => {
                      const r = await api(path + 'commit', body())
                      finish(r)
                      tell('新增 ' + r.imported + ' 行')
                      close()
                    }}
                  >
                    确认导入
                  </Action>
                </div>
              </div>
            </>
          )}
        </>
      )}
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
    [imp, U] = useState(false)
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
      <Card>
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
        <div className="between bar">
          <div className="row">
            <b>已选 {ids.length} 款</b>
            <button className="link" onClick={() => I(d?.items.slice(0, 10).map((r: Row) => r.sku) || [])}>
              选择本页前 10 款
            </button>
            {!!ids.length && (
              <button className="link" onClick={() => I([])}>
                清空
              </button>
            )}
          </div>
          <div className="row">
            <FileLink
              path={'products/export?' + qs(ids.length ? { skus: ids.join(',') } : filters)}
              name="商品清单.xlsx"
            >
              导出{ids.length ? '所选' : '筛选结果'}
            </FileLink>
            <button
              className="primary"
              disabled={!ids.length}
              onClick={() => go('studio', { skus: ids.join(',') })}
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
                  '¥' + r.cost,
                  '¥' + r.price,
                  r.stock,
                  r.listed,
                  <Tag>{r.status}</Tag>,
                  <button className="link" onClick={() => E(r)}>
                    <PencilLine />
                    编辑
                  </button>,
                ])}
              />
              <Page page={filters.page} size={filters.size} total={d.total} on={(page) => update({ page })} />
            </>
          ))}
      </Card>
      {imp && (
        <Importer
          close={() => U(false)}
          finish={(r) => {
            I(r.skus || [])
            update({ sort: 'sku', desc: true, pending: false, q: '', status: '', category: '' })
            refresh()
          }}
        />
      )}
      {edit && d && (
        <Modal title={'修改商品 · ' + edit.sku} close={() => E(undefined)} wide>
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
