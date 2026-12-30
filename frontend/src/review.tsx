import { useState, useEffect } from 'react'
import { Archive, Check, Copy, History, RefreshCw, FileCheck2, ShieldCheck } from 'lucide-react'
import {
  type Row,
  Modal,
  api,
  go,
  tell,
  qs,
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
  Toggle,
  param,
} from './ui'
const states = ['待审核', '已通过', '已驳回', '待修改', '已归档']
export function Review({ library = false }: { library?: boolean }) {
  const [q, Q] = useState(''),
    [status, S] = useState(param('status')),
    [cat, C] = useState(''),
    [field, F] = useState('短标题')
  const [ids, I] = useState<number[]>([]),
    [opened, O] = useState(Number(param('id'))),
    [job, J] = useState(param('job'))
  const { data, refresh, wait } = useLoad('contents?' + qs({ job_id: job }))
  const rows: Row[] = data || [],
    filtered = rows.filter(
      (r) =>
        (!status || status.split(' / ').includes(r.status)) &&
        (!cat || cat === r.category) &&
        (!q || [r.sku, r.name, ...Object.values(r.body)].join(' ').toLowerCase().includes(q.toLowerCase())),
    )
  const selected = filtered.filter((r) => ids.includes(r.id)).map((r) => r.id)
  const toggle = (values: number[], label: string) => (
    <Toggle ids={selected} set={I} values={values} label={label} />
  )
  function actions(list: number[], close = () => {}) {
    const chosen = rows.filter((r) => list.includes(r.id)),
      ready =
        chosen.length === list.length &&
        chosen.every((r) => !r.stale && ['已通过', '已归档'].includes(r.status))
    return (
      <div className="row">
        {states.slice(1).map((v, i) => (
          <Action
            key={v}
            className={i === 0 ? 'primary' : ''}
            disabled={
              !list.length ||
              chosen.length !== list.length ||
              ((i === 0 || i === 3) && chosen.some((r) => r.stale)) ||
              (i === 3
                ? !chosen.every((r) => r.status === '已通过')
                : chosen.some((r) => r.status !== '待审核'))
            }
            ask={'确认将 ' + list.length + ' 套素材设为“' + v + '”？'}
            act={async () => {
              let reason = i === 1 || i === 2 ? prompt('请填写具体原因')?.trim() : ''
              if (reason == null) return
              await api('review', {
                ids: list,
                status: v,
                reason,
                versions: Object.fromEntries(chosen.map((r) => [r.id, r.version])),
              })
              tell('已处理 ' + list.length + ' 套')
              refresh()
              I([])
              close()
            }}
          >
            {i === 0 ? <Check /> : i === 3 ? <Archive /> : null}
            {['通过', '驳回', '待修改', '归档'][i]}
          </Action>
        ))}
        <FileLink
          disabled={!list.length || !ready}
          path={'contents/export.xlsx?ids=' + list.join(',')}
          name="商流_正式素材.xlsx"
        >
          导出已审素材
        </FileLink>
      </div>
    )
  }
  return (
    <>
      <Heading
        title={library ? '业务素材库' : '内容审核中心'}
        sub={
          library
            ? '按品类或内容类型查找素材。正式下载仅开放已通过与已归档版本。'
            : '对照商品事实检查文案。规则检查用于辅助判断，最终由人工确认。'
        }
      >
        <button onClick={() => go(library ? 'review' : 'library')}>
          <FileCheck2 />
          {library ? '审核中心' : '素材库'}
        </button>
      </Heading>
      <Card>
        <div className="between">
          <div className="row">
            <Query
              value={q}
              on={(v) => {
                Q(v)
                I([])
              }}
              hint="搜索商品或文案"
            />
            <Select
              value={cat}
              on={(v) => {
                C(v)
                I([])
              }}
              options={[...new Set(rows.map((r) => r.category))]}
              all="全部分类"
            />
            <Select value={field} on={F} options={Object.keys(rows[0]?.body || {})} />
            {job && (
              <button
                onClick={() => {
                  J('')
                  I([])
                }}
              >
                批次 #{job} ×
              </button>
            )}
          </div>
          <small>共 {filtered.length} 套</small>
        </div>
        <div className="tabs">
          {['', ...states, ...(param('status').includes('/') ? [param('status')] : [])].map((s) => (
            <button
              key={s}
              className={status === s ? 'on' : ''}
              onClick={() => {
                S(s)
                I([])
              }}
            >
              {s || '全部'} {rows.filter((r) => !s || s.split(' / ').includes(r.status)).length}
            </button>
          ))}
        </div>
        <div className="between bar">
          <div className="row">
            已选 {selected.length} 套
            {!!selected.length && (
              <button className="link" onClick={() => I([])}>
                清空
              </button>
            )}
          </div>
          {actions(selected)}
        </div>
        {wait || (
          <Table
            key={q + cat + status + job}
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
              <Tag>{r.checks.length ? r.checks.length + ' 条异常' : '检查通过'}</Tag>,
              <Tag>{r.stale ? '已失效' : r.status}</Tag>,
              'v' + r.version,
              <div className="row">
                <button className="link" onClick={() => O(r.id)}>
                  {library ? '查看' : '审核 / 编辑'}
                </button>
                {library && (
                  <Action
                    title="复制当前已审字段"
                    disabled={r.stale || !['已通过', '已归档'].includes(r.status)}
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
      {opened > 0 && <Editor id={opened} close={() => O(0)} refresh={refresh} actions={actions} />}
    </>
  )
}
function Editor({
  id,
  close,
  refresh,
  actions,
}: {
  id: number
  close: () => void
  refresh: () => void
  actions: (a: number[], c: () => void) => React.ReactNode
}) {
  const url = 'contents/' + id,
    { data: r, wait, refresh: reload } = useLoad(url),
    versions = useLoad(url + '/versions')
  const [body, B] = useState<Row>({}),
    [compare, V] = useState(0)
  useEffect(() => {
    if (r) B(r.body)
  }, [r])
  const dirty = r && JSON.stringify(body) !== JSON.stringify(r.body),
    old = versions.data?.find((v: Row) => v.version === compare)
  function sync() {
    refresh()
    reload()
    versions.refresh()
    V(0)
  }
  return (
    <Modal
      wide
      title={r ? r.name + ' · ' + r.sku + ' · v' + r.version : '素材详情'}
      close={() => {
        if (!dirty || confirm('放弃未保存修改？')) close()
      }}
    >
      {wait ||
        (r && (
          <>
            <div className="facts">
              <div className="row">
                <Tag>{r.stale ? '已失效' : r.status}</Tag>
                <b>生成时商品事实</b>
                <button className="link" onClick={() => go('products', { sku: r.sku })}>
                  查看当前商品 →
                </button>
                {Object.entries(r.facts).map(([k, v]) => (
                  <span key={k}>
                    {(
                      {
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
                      } as Row
                    )[k] || k}{' '}
                    · <b>{String(v ?? '')}</b>
                  </span>
                ))}
              </div>
              {r.stale && (
                <p className="danger">
                  商品资料已变更（第 {r.fact_rev + 1} 版 → 第 {r.current_rev + 1}{' '}
                  版），请重新生成并审核。历史结论为{r.status}。
                </p>
              )}
              {r.reason && <p className="warn">审核意见 · {r.reason}</p>}
            </div>
            <small>
              来源 · {r.config.platform} / {r.config.template_name} v{r.config.template_version || 1} /{' '}
              {r.config.style}
            </small>
            <div className="bar">
              <b>
                <ShieldCheck /> 规则检查
              </b>{' '}
              {r.checks.length ? r.checks.join(' ｜ ') : '未发现规则问题，仍需人工核对'}
              <small>AI 辅助检查 · {r.ai_check || '未启用'}</small>
            </div>
            <div className="row">
              <History />
              <Select
                value={compare || ''}
                on={(v) => V(Number(v))}
                all="选择历史版本对比"
                options={(versions.data || []).map((v: Row) => ({
                  id: v.version,
                  name: 'v' + v.version + ' · ' + v.action + ' · ' + v.created_at,
                }))}
              />
              {old && (
                <Action
                  ask="确认恢复该版本并重新送审？"
                  act={async () => {
                    await api(url + '/restore', { version: compare })
                    sync()
                  }}
                  ok="已恢复"
                >
                  恢复此版
                </Action>
              )}
              <Action
                ask="按最新商品资料重新生成？模型模式可能产生费用。"
                act={async () => {
                  let j = await api('jobs', {
                    skus: [r.sku],
                    reasons: { [r.sku]: r.reason || '' },
                    request_id: crypto.randomUUID(),
                  })
                  go('studio', { job: j.id })
                }}
              >
                <RefreshCw />
                重新生成
              </Action>
            </div>
            {versions.wait}
            {old && (
              <p>
                历史状态 · {old.status}　{old.reason}
              </p>
            )}
            <div className="form two">
              {Object.keys(body).map((k) => (
                <Field key={k} title={k}>
                  {old && (
                    <div className={old.body[k] === body[k] ? 'old' : 'old changed'}>
                      v{compare}　{old.body[k]}
                    </div>
                  )}
                  <textarea
                    rows={k.includes('标题') ? 2 : 4}
                    value={body[k]}
                    onChange={(e) => B({ ...body, [k]: e.target.value })}
                  />
                </Field>
              ))}
            </div>
            <div className="sticky">
              {dirty ? (
                <Action
                  className="primary"
                  act={async () => {
                    await api(url, { body, version: r.version }, 'PUT')
                    sync()
                  }}
                  ok="已保存，重新进入待审"
                >
                  保存修改并重新质检
                </Action>
              ) : (
                actions([id], close)
              )}
            </div>
          </>
        ))}
    </Modal>
  )
}
