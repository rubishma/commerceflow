import { useState } from 'react'
import {
  ArrowRight,
  Play,
  Clock3,
  CheckCircle2,
  Network,
  RefreshCw,
  ChevronRight,
  Activity,
} from 'lucide-react'
import {
  type Row,
  Modal,
  api,
  go,
  tell,
  kinds,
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
  param,
  ms,
  fmt,
} from './ui'
export const source: Row = { seed: '初始化', n8n: 'n8n', local: '手动触发', batch: '批量任务' }
export function Runs({ runs, on }: { runs: Row[]; on: (r: Row) => void }) {
  return (
    <Table
      size={7}
      cols={['执行编号', '工作流', '触发方式', '执行时间', '状态', '耗时', '日志']}
      rows={runs.map((r) => [
        '#' + r.id,
        kinds[r.kind],
        source[r.source],
        r.started_at,
        <Tag>{r.status}</Tag>,
        ms(r.ms),
        <button className="link" onClick={() => on(r)}>
          查看 <ChevronRight />
        </button>,
      ])}
    />
  )
}
function Json({ v }: { v: any }) {
  return <pre>{JSON.stringify(v, null, 2)}</pre>
}
function RunView({ id, on, close }: { id: number; on: (r: Row) => void; close: () => void }) {
  const { data: r, wait } = useLoad('flows/run/' + id, 1800)
  return (
    <Modal wide title={'执行记录 #' + id} close={close}>
      {wait ||
        (r && (
          <>
            <div className="between">
              <div className="row">
                <Tag>{r.status}</Tag>
                <b>{kinds[r.kind]}</b> {r.started_at} · {ms(r.ms)}
              </div>
              {r.status === '成功' && ['B', 'C', 'E'].includes(r.kind) && (
                <FileLink path={'flows/run/' + id + '/result.xlsx'} name={'执行结果_' + id + '.xlsx'}>
                  下载执行结果
                </FileLink>
              )}
              {r.status === '失败' &&
                (r.source === 'batch' ? (
                  <button onClick={() => go('studio')}>返回批次重试</button>
                ) : (
                  <Action
                    ask="确认按原参数重试？模型模式可能产生费用。"
                    act={async () => on(await api('flows/run/' + r.id + '/retry', {}))}
                  >
                    <RefreshCw />
                    失败重试
                  </Action>
                ))}
            </div>
            {r.error && <p className="danger">{r.error}</p>}
            {r.source === 'batch' && (
              <p className="muted">
                批次节点在任务结束后汇总。节点为各条目累计处理时间，可能与并发运行的任务计时不同。
              </p>
            )}
            <details>
              <summary>工作流输入 / 输出</summary>
              <Json v={r.input} />
              <Json v={r.output} />
            </details>
            {r.nodes.map((n: Row) => (
              <details key={n.stage}>
                <summary>
                  {n.stage}　{n.name}　<Tag>{n.status}</Tag>　{ms(n.ms)}
                </summary>
                {n.error && <p className="danger">{n.error}</p>}
                <div className="grid2">
                  <div>
                    输入预览
                    <Json v={n.input} />
                  </div>
                  <div>
                    输出预览
                    <Json v={n.output} />
                  </div>
                </div>
              </details>
            ))}
            {!r.nodes.length && <p>暂无节点记录</p>}
          </>
        ))}
    </Modal>
  )
}
export function Flows() {
  const [k, K] = useState(param('kind') || 'A'),
    [id, I] = useState(Number(param('run'))),
    [config, S] = useState(false),
    [value, V] = useState(''),
    [only, L] = useState(false)
  const { data: d, wait, refresh } = useLoad('flows', 3000),
    f = d?.flows.find((r: Row) => r.kind === k) || d?.flows[0]
  const latest = f?.latest
  const detail = useLoad(latest ? 'flows/run/' + latest.id : '', latest?.status === '运行中' ? 800 : 0)
  const alerts = useLoad(['B', 'E'].includes(k) ? 'alerts?kind=' + k : '', 4000)
  function on(r: Row) {
    K(r.kind)
    I(r.id)
    refresh()
  }
  return (
    <>
      <Heading
        title="工作流中心"
        sub="本地执行与 n8n 使用相同业务节点。选择流程查看运行记录与实际输入输出。"
      />
      {wait ||
        (f && (
          <>
            <div className="flowtabs">
              {d.flows.map((r: Row) => (
                <button key={r.kind} className={k === r.kind ? 'selected' : ''} onClick={() => K(r.kind)}>
                  <span className="step">{r.kind}</span>
                  <div>
                    {r.name}
                    <small>
                      {r.total} 次运行 · {fmt(r.success_rate, '%')}
                    </small>
                  </div>
                </button>
              ))}
            </div>
            <Card
              title={
                <>
                  <Network />
                  {f.name} <small className="inline">v{f.version}</small>
                </>
              }
              tools={
                <>
                  <FileLink path={'flows/' + k + '/download'} name={k + '_' + f.name + '.json'}>
                    n8n 配置
                  </FileLink>
                  <button
                    className="primary"
                    onClick={() => {
                      V(JSON.stringify(f.example || {}, null, 2))
                      S(true)
                    }}
                  >
                    <Play />
                    运行工作流
                  </button>
                </>
              }
            >
              <div className="muted">
                {f.scene}　·　{f.input} → {f.output}
              </div>
              <div className="canvas">
                {f.steps.map((s: string, i: number) => {
                  let n = detail.data?.nodes?.find((a: Row) => a.stage === i + 1)
                  return (
                    <div className="nodewrap" key={s}>
                      <button
                        className={
                          'node ' + (n?.status === '成功' ? 'done' : n?.status === '失败' ? 'fail' : '')
                        }
                        onClick={() => (latest ? I(latest.id) : tell('尚无执行记录，请先运行工作流'))}
                      >
                        <div className="between">
                          <span>0{i + 1}</span>
                          {n?.status === '成功' ? <CheckCircle2 /> : <Activity />}
                        </div>
                        <b>{s}</b>
                        <small>{n ? n.status + ' · ' + ms(n.ms) : '等待运行'}</small>
                      </button>
                      {i !== f.steps.length - 1 && <ArrowRight />}
                    </div>
                  )
                })}
              </div>
              <div className="between">
                <span className="muted">
                  <Clock3 />{' '}
                  {latest ? '最近执行　' + latest.started_at + '　·　' + ms(latest.ms) : '尚无记录'}
                </span>
                {latest && (
                  <button className="link" onClick={() => I(latest.id)}>
                    查看最近节点日志 →
                  </button>
                )}
              </div>
              {latest?.error && <p className="danger">{latest.error}</p>}
              {['B', 'E'].includes(k) && alerts.data && (
                <details>
                  <summary>最新预警清单 · {alerts.data.items.length} 项</summary>
                  <Table
                    cols={['对象', '提醒']}
                    rows={alerts.data.items.map((r: Row) => [r.label, r.message])}
                  />
                </details>
              )}
            </Card>
            <Card
              title="执行历史"
              tools={
                <label>
                  <input type="checkbox" checked={only} onChange={() => L(!only)} /> 仅看当前工作流
                </label>
              }
            >
              <Runs runs={d.runs.filter((r: Row) => !only || r.kind === k)} on={on} />
            </Card>
            {config && (
              <Modal title={'运行 · ' + f.name} close={() => S(false)}>
                <p>
                  {
                    (
                      {
                        A: '默认前 10 款。可指定 {"skus":["CF-0001"]}，最多 50 款。',
                        B: 'threshold 为价格涨跌预警百分比。',
                        C: '默认最近经营周，可填 {"start":"2026-12-21","end":"2026-12-27"}。',
                        D: '默认最近驳回记录。可指定 {"ids":[内容编号]}。',
                        E: 'days 为日均销量回看天数。',
                      } as Row
                    )[k]
                  }
                </p>
                <Field title="输入参数 · JSON">
                  <textarea rows={6} value={value} onChange={(e) => V(e.target.value)} />
                </Field>
                <Action
                  className="primary"
                  ask={['A', 'D'].includes(k) ? '确认写入待审核队列？真实模型模式可能产生费用。' : ''}
                  act={async () => {
                    const r = await api('flows/' + k + '/run', JSON.parse(value))
                    S(false)
                    on(r)
                  }}
                >
                  确认执行
                </Action>
              </Modal>
            )}
            {id > 0 && (
              <RunView
                id={id}
                on={on}
                close={() => {
                  I(0)
                  refresh()
                  detail.refresh()
                  alerts.refresh()
                }}
              />
            )}
          </>
        ))}
    </>
  )
}
