import { useEffect, useRef, useState } from 'react'
import { ListChecks, Play, RefreshCw, Sparkles, CircleCheck, FileText, Pause, Square } from 'lucide-react'
import {
  type Row,
  Modal,
  api,
  go,
  tell,
  useLoad,
  Table,
  Field,
  Query,
  Select,
  Heading,
  Card,
  Tag,
  Action,
  Toggle,
  param,
  ms,
} from './ui'

function FlowTrace({ job }: { job: Row }) {
  const fallback = /^flow:(\d+)$/.exec(job.origin || '')
  const id = job.flow_id || (fallback && Number(fallback[1]))
  const [opened, setOpened] = useState<number>()
  const { data, wait } = useLoad(id ? 'flows/run/' + id : '', job.status === '运行中' ? 2000 : 0)
  if (!id || job.seed) return null
  const record = data?.id === Number(id) ? data : undefined
  const nodes: Row[] = record?.nodes || []
  const node = nodes.find((n) => n.stage === opened)
  const kind = record?.kind || job.flow_kind || 'A'
  return (
    <details className="cf-trace">
      <summary>
        工作流 {kind} · 执行 #{id}
        <span>{record ? '　' + record.status + ' · ' + nodes.length + ' 个节点' : ''}</span>
      </summary>
      {wait ||
        (record && (
          <>
            <div className="cf-node-buttons">
              {nodes.map((n) => (
                <button
                  key={n.stage}
                  className={n.status === '失败' ? 'cf-node-error' : ''}
                  onClick={() => setOpened(n.stage)}
                >
                  <b>{String(n.stage).padStart(2, '0')}</b>
                  {n.name}
                  <small>
                    {n.status} · {ms(n.ms)}
                  </small>
                </button>
              ))}
            </div>
            {record.error && <p className="danger">{record.error}</p>}
            {record.source === 'batch' && (
              <small>批次结束后汇总各节点的条目耗时，并发运行时与批次计时不同。</small>
            )}
            <button className="link" onClick={() => go('flows', { kind, run: id })}>
              打开执行记录 #{id} →
            </button>
          </>
        ))}
      {node && (
        <Modal title={node.name + ' · 节点 ' + node.stage} close={() => setOpened(undefined)} wide>
          <div className="between">
            <div className="row">
              <Tag>{node.status}</Tag>
              {node.started_at} · {ms(node.ms)}
            </div>
            <button className="link" onClick={() => go('flows', { kind, run: id })}>
              查看整条执行记录
            </button>
          </div>
          {node.error && <p className="danger">{node.error}</p>}
          <div className="grid2 cf-node-data">
            <div>
              输入预览<pre>{JSON.stringify(node.input, null, 2)}</pre>
            </div>
            <div>
              输出预览<pre>{JSON.stringify(node.output, null, 2)}</pre>
            </div>
          </div>
          <div className="between">
            <button
              disabled={!nodes.some((n) => n.stage === node.stage - 1)}
              onClick={() => setOpened(node.stage - 1)}
            >
              上个节点
            </button>
            <button
              disabled={!nodes.some((n) => n.stage === node.stage + 1)}
              onClick={() => setOpened(node.stage + 1)}
            >
              下个节点
            </button>
          </div>
        </Modal>
      )}
    </details>
  )
}

function nextAction(error: string) {
  if (/商品|SKU|资料|规格|字段|价格/.test(error)) return '先核对对应商品资料，修正后再重试。'
  if (/密钥|鉴权|授权|服务地址|配置/.test(error)) return '请核对服务端模型配置，再重试失败项。'
  if (/超时|网络|连接/.test(error)) return '确认服务已恢复，再对失败商品单独重试。'
  if (/JSON|格式|输出/.test(error)) return '检查模板的结构化输出约束和模型响应。'
  return '根据下方明细排查原因，仅重试未成功的条目。'
}

type BatchProps = {
  job: Row
  update: (action: string, sku?: string) => () => Promise<void>
  refresh: () => void
}

function Batch({ job: j, update, refresh }: BatchProps) {
  const [status, setStatus] = useState('全部')
  const [sku, setSku] = useState('')
  const [changing, setChanging] = useState(false)
  const rows: Row[] = j.items
  const running = j.status === '运行中'
  const paused = j.status === '已暂停'
  const controllable = j.origin === 'batch' || !!j.retry_active
  const canRetry = !!j.failed && ['失败', '部分失败'].includes(j.status)
  const failed = rows.filter((r) => r.status === '失败')
  const cancelled = rows.filter((r) => r.status === '已取消').length
  const finished = Number(j.done) + Number(j.failed) + cancelled
  const outstanding = Math.max(0, j.total - finished)
  const pct = (n: number) => (j.total ? (n / j.total) * 100 : 0)
  const tabs: [string, number][] = [
    ['全部', j.total],
    ['已完成', j.done],
    ['失败', j.failed],
    ['未完成', outstanding],
    ['已取消', cancelled],
  ]
  const filtered = rows.filter(
    (r) =>
      (status === '全部' ||
        status === r.status ||
        (status === '未完成' && ['等待中', '运行中'].includes(r.status))) &&
      r.sku.toLowerCase().includes(sku.trim().toLowerCase()),
  )
  const control = (action: string, target?: string) => async () => {
    setChanging(true)
    try {
      await update(action, target)()
      if (action === 'retry') {
        setStatus('全部')
        setSku(target || '')
      }
    } finally {
      setChanging(false)
    }
  }
  const retryConfirm = (target?: string) =>
    '仅重试' +
    (target ? ' ' + target + ' 的全部失败套次' : '本批次中的失败项') +
    '，保留已成功素材。' +
    (j.mode === 'openai' ? '将提交给原模型，可能产生费用。' : '') +
    '确认继续？'
  return (
    <Card
      cls="cf-batch"
      title={'生成任务 #' + j.id}
      tools={
        <>
          <Tag>{j.status}</Tag>
          <button className="bare" aria-label="刷新任务进度" title="刷新任务进度" onClick={refresh}>
            <RefreshCw />
          </button>
        </>
      }
    >
      <div className="between cf-batch-title">
        <span>
          {j.mode === 'offline' ? '离线规则' : '模型推理'} · {j.created_at}
        </span>
        <b>
          成功 {j.done} / {j.total} 套
        </b>
      </div>
      <div
        className="cf-track"
        role="progressbar"
        aria-label="任务已结束条目"
        aria-valuemax={j.total}
        aria-valuemin={0}
        aria-valuenow={finished}
      >
        <i style={{ width: pct(j.done) + '%' }} />
        <i style={{ width: pct(j.failed) + '%' }} />
        <i style={{ width: pct(cancelled) + '%' }} />
      </div>
      <div className="between">
        <small aria-live="polite">
          {running || paused ? '剩余 ' + outstanding + ' 套' : '已结束 ' + finished + ' 套'}
          {' · '}失败 {j.failed}
          {cancelled > 0 && ' · 已取消 ' + cancelled}
        </small>
        <small>
          {j.seed
            ? '初始化样例 · 未计时'
            : running || paused
              ? paused
                ? '已暂停'
                : '自动更新中'
              : '耗时 ' + ms(j.elapsed_ms)}
        </small>
      </div>
      <div className="between cf-batch-actions">
        <details className="cf-job-config">
          <summary>批次参数</summary>
          <div className="muted">
            {j.config.template_name} · {j.config.platform} · {j.config.tone} · {j.config.style}
            <br />
            {j.config.model} · 每款 {j.config.count} 套 · 每段上限 {j.config.limit} 字
            {j.config.audience && <div>目标人群　{j.config.audience}</div>}
            {!!j.config.banned?.length && <div>额外禁用词　{j.config.banned.join('、')}</div>}
          </div>
        </details>
        <div className="row">
          {controllable && running && (
            <Action disabled={changing} act={control('pause')}>
              <Pause />
              暂停
            </Action>
          )}
          {controllable && paused && (
            <Action disabled={changing} act={control('resume')}>
              <Play />
              恢复
            </Action>
          )}
          {controllable && (running || paused) && (
            <Action disabled={changing} ask="取消剩余任务？已生成内容会保留。" act={control('cancel')}>
              <Square />
              取消
            </Action>
          )}
          {canRetry && (
            <Action disabled={changing} ask={retryConfirm()} act={control('retry')}>
              <RefreshCw />
              重试失败项
            </Action>
          )}
          {!!j.done && (
            <button className="primary" onClick={() => go('review', { job: j.id })}>
              <CircleCheck />
              审核本批
            </button>
          )}
        </div>
      </div>
      <FlowTrace job={j} />
      {!!failed.length && (
        <div className="cf-trouble">
          <div>
            <b>{new Set(failed.map((r) => r.sku)).size} 款商品有失败记录</b>
            <small>
              {canRetry ? nextAction(failed[0].error || '') : '任务结束后可检查失败原因和重试条件。'}
            </small>
          </div>
          <button
            onClick={() => {
              setStatus('失败')
              setSku('')
            }}
          >
            仅看失败
          </button>
        </div>
      )}
      <div className="between cf-tools">
        <div className="cf-filters" role="group" aria-label="按条目状态筛选">
          {tabs
            .filter(([name, n]) => name === '全部' || n > 0 || name === status)
            .map(([name, n]) => (
              <button key={name} aria-pressed={status === name} onClick={() => setStatus(name)}>
                {name} {n}
              </button>
            ))}
        </div>
        <input
          type="search"
          aria-label="搜索批次内 SKU"
          placeholder="搜索批次内 SKU"
          value={sku}
          onChange={(e) => setSku(e.target.value)}
        />
      </div>
      <Table
        key={status + '-' + sku}
        size={5}
        empty="没有匹配条目，请调整状态或 SKU"
        cols={['SKU', '套次', '状态', '耗时', '结果']}
        rows={filtered.map((r) => [
          <button
            className="link"
            title="在商品管理中核对资料"
            onClick={() => go('products', { sku: r.sku })}
          >
            {r.sku}
          </button>,
          r.variant,
          <>
            <Tag>{r.status}</Tag>
            {r.attempts > 1 && <small>第 {r.attempts} 次</small>}
          </>,
          j.seed || ['等待中', '运行中'].includes(r.status) ? '—' : ms(r.elapsed_ms),
          r.error ? (
            <div className="cf-failure">
              <div>{r.error}</div>
              <div className="row">
                <button className="link" onClick={() => go('products', { sku: r.sku })}>
                  核对资料
                </button>
                {canRetry && r.status === '失败' && (
                  <Action
                    className="link"
                    disabled={changing}
                    title="重试该商品所有失败套次"
                    ask={retryConfirm(r.sku)}
                    act={control('retry', r.sku)}
                  >
                    重试
                  </Action>
                )}
              </div>
            </div>
          ) : r.content_id ? (
            <button
              className="link"
              title={'素材 #' + r.content_id}
              onClick={() => go('review', { job: j.id, id: r.content_id })}
            >
              预览
            </button>
          ) : (
            '—'
          ),
        ])}
      />
    </Card>
  )
}

export function Studio() {
  const products = useLoad('products?size=10000'),
    templates = useLoad('templates'),
    engine = useLoad('engine')
  const [ids, I] = useState<string[]>([...new Set(param('skus').split(',').filter(Boolean))]),
    [query, Q] = useState(''),
    [cat, C] = useState(''),
    [picker, P] = useState(false)
  const [config, S] = useState<Row>({
    platform: '淘宝',
    tone: '自然温和',
    style: '场景叙事',
    audience: '',
    limit: 300,
    banned: '',
    count: 1,
    concurrency: 2,
  })
  const [current, J] = useState(Number(param('job'))),
    [poll, R] = useState(true),
    [failedOnly, setFailedOnly] = useState(false)
  const panel = useRef<HTMLDivElement>(null)
  const jobs = useLoad('jobs', poll ? 900 : 5000),
    j = jobs.data?.find((a: Row) => a.id === current) || jobs.data?.[0]
  useEffect(() => {
    if (jobs.data) R(jobs.data.some((v: Row) => v.status === '运行中'))
  }, [jobs.data])
  const focusPanel = () => panel.current?.scrollIntoView({ block: 'start' })
  const items: Row[] = products.data?.items || [],
    chosen = items.filter((r) => ids.includes(r.sku))
  const visible = items.filter(
    (r) => (!cat || cat === r.category) && (r.name + r.sku).toLowerCase().includes(query.toLowerCase()),
  )
  function field(k: string, title: string, options?: any[], placeholder = '', number = false) {
    const on = (v: string) => S({ ...config, [k]: number ? Number(v) : v })
    return (
      <Field key={k} title={title}>
        {options ? (
          <Select value={config[k] ?? options[0]?.id ?? options[0] ?? ''} on={on} options={options} />
        ) : (
          <input
            type={number ? 'number' : 'text'}
            placeholder={placeholder}
            value={config[k]}
            onChange={(e) => on(e.target.value)}
          />
        )}
      </Field>
    )
  }
  const ctrl = (action: string, sku?: string) => async () => {
    const updated = await api('jobs/' + j.id + '/' + action, sku ? { sku } : {})
    jobs.set((list: Row[]) => list.map((row) => (row.id === updated.id ? updated : row)))
    tell(
      (
        {
          pause: '任务已暂停',
          resume: '任务已恢复',
          retry: '已提交失败项重试',
          cancel: '已取消剩余任务',
        } as Row
      )[action],
    )
    jobs.refresh()
    R(true)
  }
  const mode = engine.data?.mode === 'openai'
  const start = async () => {
    const v = await api('jobs', {
      ...config,
      model: config.model || engine.data?.model,
      template_id: Number(config.template_id || templates.data?.[0]?.id) || undefined,
      skus: ids,
      banned: config.banned
        .split(/[,，、]/)
        .map((s: string) => s.trim())
        .filter(Boolean),
      request_id: crypto.randomUUID(),
    })
    J(v.id)
    setFailedOnly(false)
    jobs.set((list: Row[] = []) => [v, ...list.filter((row) => row.id !== v.id)])
    jobs.refresh()
    if (window.innerWidth <= 1000) window.requestAnimationFrame(focusPanel)
    R(true)
    tell('批次 #' + v.id + ' 已创建')
  }
  return (
    <>
      <Heading
        title="AI 内容生产中心"
        sub="选择商品事实与表达风格，一次生成标题、卖点、详情及推广素材等十项内容。"
      >
        <button onClick={() => go('templates')}>
          <FileText />
          管理模板
        </button>
        <button onClick={() => go('review')}>
          <ListChecks />
          前往审核
        </button>
      </Heading>
      {products.wait || templates.wait || engine.wait || (
        <div className="split studio">
          <div className="stack">
            <Card
              title={
                <>
                  <span className="step">1</span>选择商品
                </>
              }
              tools={
                <button className="link" onClick={() => P(true)}>
                  选择 / 调整
                </button>
              }
            >
              {ids.length ? (
                <>
                  <div className="row">
                    {chosen.slice(0, 4).map((r) => (
                      <Tag key={r.sku}>{r.name}</Tag>
                    ))}
                  </div>
                  <div className="between bar">
                    {ids.length > 500 ? '每批最多 500 款。' : ''}已选 {ids.length} 款 · 预计{' '}
                    {ids.length * config.count} 套
                    <button onClick={() => I([])} className="link">
                      清空
                    </button>
                  </div>
                </>
              ) : (
                <div className="prompt">
                  <span>从商品库选择本次生产范围</span>
                  <button onClick={() => I(items.slice(0, 10).map((r) => r.sku))}>选取前 10 款</button>
                </div>
              )}
            </Card>
            <Card
              title={
                <>
                  <span className="step">2</span>生成设置
                </>
              }
              tools={<Tag>{mode ? '模型推理' : '离线规则演示'}</Tag>}
            >
              <div className="form two">
                {field('template_id', '内容模板', templates.data)}
                {field('platform', '目标平台', ['淘宝', '京东', '小红书', '抖音', '拼多多'])}
                {field('tone', '品牌调性', ['自然温和', '克制专业', '轻松活泼'])}
                {field('style', '文案风格', ['场景叙事', '简洁直给', '温暖生活'])}
                {field('audience', '目标人群', undefined, '沿用商品资料')}
                {field('count', '每款输出套数', [1, 2, 3], '', true)}
              </div>
              <details>
                <summary>模型、并发、字数与禁用词</summary>
                <div className="form two">
                  {field('model', '执行引擎', engine.data.models)}
                  {field('concurrency', '并发数量', [1, 2, 3, 4], '', true)}
                  {field('limit', '每段字数上限', undefined, '', true)}
                  {field('banned', '额外禁用词', undefined, '用逗号分隔')}
                </div>
              </details>
              <p className="muted">
                {mode
                  ? '将商品资料发送至已配置的模型服务，可能产生费用。'
                  : '使用本机规则组合已知商品事实，不发送资料，不消耗 Token。'}
              </p>
              {(config.limit < 20 || config.limit > 2000 || !Number.isInteger(config.limit)) && (
                <p className="danger">请展开模型设置，输入 20 至 2000 之间的整数字数上限。</p>
              )}
              <Action
                className="primary full"
                disabled={
                  !ids.length ||
                  config.limit < 20 ||
                  config.limit > 2000 ||
                  !Number.isInteger(config.limit) ||
                  ids.length > 500
                }
                ask={mode ? '确认将所选资料交给已配置的模型推理并接受可能费用？' : ''}
                act={start}
              >
                <Sparkles />
                开始生成{ids.length ? ' · ' + ids.length + ' 款' : ''}
              </Action>
            </Card>
          </div>
          <div className="stack cf-task-column" ref={panel}>
            {jobs.wait || !j ? (
              <Card title="生成任务">{jobs.wait || <div className="empty">暂无任务，请先选择商品</div>}</Card>
            ) : (
              <>
                <Batch key={j.id} job={j} update={ctrl} refresh={jobs.refresh} />
                <Card
                  title="历史批次"
                  tools={
                    <>
                      <label className="cf-history-filter">
                        <input
                          type="checkbox"
                          checked={failedOnly}
                          onChange={(e) => setFailedOnly(e.target.checked)}
                        />
                        仅看有失败项的批次
                      </label>
                      <button className="link" onClick={() => go('flows', { kind: j.flow_kind || 'A' })}>
                        工作流记录 →
                      </button>
                    </>
                  }
                >
                  <Table
                    size={5}
                    key={String(failedOnly)}
                    empty="暂无失败批次"
                    cols={['批次', '创建时间', '成功 / 总数', '状态']}
                    rows={jobs.data
                      .filter((r: Row) => !failedOnly || r.failed > 0)
                      .map((r: Row) => [
                        <button
                          className="link"
                          aria-current={r.id === j.id ? 'true' : undefined}
                          onClick={() => {
                            J(r.id)
                            focusPanel()
                          }}
                        >
                          #{r.id}
                        </button>,
                        r.created_at,
                        <>
                          {r.done + ' / ' + r.total}
                          {!!r.failed && <small className="danger">{r.failed} 套失败</small>}
                        </>,
                        <Tag>{r.status}</Tag>,
                      ])}
                  />
                </Card>
              </>
            )}
          </div>
        </div>
      )}
      {picker && (
        <Modal title="商品库" close={() => P(false)} wide>
          <div className="between">
            <div className="row">
              <Query value={query} on={Q} hint="名称 / SKU" />
              <Select all="全部品类" options={products.data.categories} value={cat} on={C} />
              <button onClick={() => I(visible.slice(0, 10).map((r) => r.sku))}>选前 10 款</button>
            </div>
            <button className="primary" onClick={() => P(false)}>
              确定 · {ids.length} 款
            </button>
          </div>
          <Table
            cols={['选择', 'SKU', '名称', '分类', '特点']}
            rows={visible.map((r) => [
              <Toggle ids={ids} set={I} values={[r.sku]} label={r.sku} />,
              r.sku,
              r.name,
              r.category,
              r.features,
            ])}
          />
        </Modal>
      )}
    </>
  )
}
