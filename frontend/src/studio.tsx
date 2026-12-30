import { useState } from 'react'
import {
  ListChecks,
  Play,
  RefreshCw,
  Sparkles,
  CircleCheck,
  FileText,
  History,
  Pause,
  Square,
  Search,
} from 'lucide-react'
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
  ms,
} from './ui'

export function Studio() {
  const products = useLoad('products?size=10000'),
    templates = useLoad('templates'),
    engine = useLoad('engine')
  const [ids, I] = useState<string[]>(param('skus').split(',').filter(Boolean)),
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
    [poll, R] = useState(true)
  const jobs = useLoad('jobs', poll ? 1100 : 5000),
    j = jobs.data?.find((a: Row) => a.id === current) || jobs.data?.[0]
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
    await api('jobs/' + j.id + '/' + action, sku ? { sku } : {})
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
    jobs.refresh()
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
              <Action
                className="primary full"
                disabled={!ids.length || !config.limit || ids.length > 500}
                ask={mode ? '确认将所选资料交给已配置的模型推理并接受可能费用？' : ''}
                act={start}
              >
                <Sparkles />
                开始生成{ids.length ? ' · ' + ids.length + ' 款' : ''}
              </Action>
            </Card>
          </div>
          <div className="stack">
            {jobs.wait || !j ? (
              <Card title="生成任务">{jobs.wait || <div className="empty">暂无任务，请先选择商品</div>}</Card>
            ) : (
              <>
                <Card title={'生成任务 #' + j.id} tools={<Tag>{j.status}</Tag>}>
                  <div className="between">
                    <span>
                      {j.mode === 'offline' ? '离线规则' : '模型推理'} · {j.created_at}
                    </span>
                    <b>
                      {j.done} / {j.total} 套
                    </b>
                  </div>
                  <progress max={j.total} value={j.done + j.failed} />
                  <div className="between">
                    <small>
                      {j.seed ? '初始化样例 · 未计时' : '耗时 ' + ms(j.elapsed_ms)} · 失败 {j.failed}
                    </small>
                    <div className="row">
                      {j.origin === 'batch' && j.status === '运行中' && (
                        <Action act={ctrl('pause')}>
                          <Pause />
                          暂停
                        </Action>
                      )}
                      {j.status === '已暂停' && (
                        <Action act={ctrl('resume')}>
                          <Play />
                          恢复
                        </Action>
                      )}
                      {j.origin === 'batch' && ['运行中', '已暂停'].includes(j.status) && (
                        <Action ask="取消剩余任务？已生成内容会保留。" act={ctrl('cancel')}>
                          <Square />
                          取消
                        </Action>
                      )}
                      {!!j.failed && ['失败', '部分失败'].includes(j.status) && (
                        <Action act={ctrl('retry')}>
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
                  <Table
                    size={5}
                    cols={['SKU', '套次', '状态', '耗时', '结果']}
                    rows={j.items.map((r: Row) => [
                      r.sku,
                      r.variant,
                      <Tag>{r.status}</Tag>,
                      j.seed ? '—' : ms(r.elapsed_ms),
                      r.error ? (
                        <div className="issues">
                          {r.error}
                          <Action className="link" act={ctrl('retry', r.sku)}>
                            重试
                          </Action>
                        </div>
                      ) : r.content_id ? (
                        <button
                          className="link"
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
                <Card
                  title="历史批次"
                  tools={
                    <button className="link" onClick={() => go('flows', { kind: 'A' })}>
                      工作流记录 →
                    </button>
                  }
                >
                  <Table
                    size={5}
                    cols={['批次', '创建时间', '成功 / 总数', '状态']}
                    rows={jobs.data.map((r: Row) => [
                      <button
                        className="link"
                        onClick={() => {
                          J(r.id)
                          R(false)
                        }}
                      >
                        #{r.id}
                      </button>,
                      r.created_at,
                      r.done + ' / ' + r.total,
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
