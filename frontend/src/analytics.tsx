import { useState } from 'react'
import Markdown from 'react-markdown'
import gfm from 'remark-gfm'
import {
  FileText,
  Upload,
  CalendarDays,
  Save,
  Settings2,
  Clock3,
  Layers,
  Activity,
  Timer,
  PackageOpen,
  ChartNoAxesCombined,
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
  Trend,
  Numbers,
  ms,
  fmt,
} from './ui'
import { Importer, Sample } from './catalog'
function Body({ text }: { text: string }) {
  return (
    <article>
      <Markdown
        remarkPlugins={[gfm]}
        components={{ img: () => null, a: ({ children }) => <span>{children}</span> }}
      >
        {text}
      </Markdown>
    </article>
  )
}
function Dates({ value, on }: { value: Row; on: (v: Row) => void }) {
  return (
    <div className="row">
      <CalendarDays />
      <input
        aria-label="开始日期"
        type="date"
        value={value.start || ''}
        onChange={(e) => on({ ...value, start: e.target.value })}
      />{' '}
      至{' '}
      <input
        aria-label="结束日期"
        type="date"
        value={value.end || ''}
        onChange={(e) => on({ ...value, end: e.target.value })}
      />
    </div>
  )
}
function Trace({ item, close }: { item: Row; close: () => void }) {
  const { data, wait } = useLoad('market/history?' + qs({ brand: item.brand, name: item.name }))
  return (
    <Modal title={item.brand + ' · ' + item.name} close={close}>
      {wait ||
        (data && (
          <>
            <Trend rows={data.items} series={[['price', '有效价（元）']]} />
            <Table
              cols={['采集日', '价格', '活动', '销量']}
              rows={data.items.map((r: Row) => [r.date, r.price, r.activity, r.sales])}
            />
          </>
        ))}
    </Modal>
  )
}
export function Market() {
  const [params, S] = useState<Row>({ threshold: 15 }),
    [filter, F] = useState<Row>(params),
    [importing, U] = useState(false),
    [item, I] = useState<Row>(),
    [alert, A] = useState(false),
    [show, V] = useState(false)
  const path = '?' + qs(params),
    { data: d, wait, refresh } = useLoad('market' + path)
  return (
    <>
      <Heading title="竞品分析" sub="对照同品类价格，追踪活动、新品与异常调价。数据来自虚拟竞品采样。">
        <button onClick={() => U(true)}>
          <Upload />
          导入竞品
        </button>
        <button onClick={() => V(true)} disabled={!d}>
          预览周报
        </button>
        <FileLink path={'market/export' + path} name="竞品分析周报.xlsx">
          导出分析
        </FileLink>
      </Heading>
      <div className="toolbar row">
        <Dates value={filter} on={F} />
        <Select
          all="全部品类"
          options={d?.categories || []}
          value={filter.category || ''}
          on={(v) => F({ ...filter, category: v })}
        />
        涨跌阈值{' '}
        <input
          type="number"
          aria-label="涨跌阈值"
          style={{ width: 75 }}
          min="1"
          value={filter.threshold}
          onChange={(e) => F({ ...filter, threshold: e.target.value })}
        />
        %
        <button className="primary" onClick={() => S({ ...filter })}>
          应用
        </button>
        <button
          onClick={() => {
            F({ threshold: 15 })
            S({ threshold: 15 })
          }}
        >
          最近 7 天
        </button>
      </div>
      {wait ||
        (d && (
          <>
            <p className="muted">
              {d.start} 至 {d.end}　·　区间末次采样与基准价比较　·　自有商品取当前售价
            </p>
            <Numbers
              items={[
                ['跟踪竞品', d.count, '本期上新 ' + d.new_count + ' 款'],
                ['竞品均价', fmt(d.avg, ' 元'), '自有均价 ' + fmt(d.own_avg, ' 元')],
                ['活动频率', fmt(d.promo_rate, '%'), '活动采样 / 全部采样'],
                ['异常调价', d.items.filter((i: Row) => i.alert).length, '绝对涨跌 ≥ ' + d.threshold + '%'],
              ]}
            />
            <div className="split">
              <Card title="每日竞品均价">
                <Trend rows={d.trend} series={[['price', '有效价（元）']]} />
              </Card>
              <Card title="价格带分布">
                <Trend bar rows={d.bands} series={[['count', '商品数']]} />
              </Card>
            </div>
            <Card
              title="监控明细"
              tools={
                <label>
                  <input type="checkbox" checked={alert} onChange={() => A(!alert)} /> 仅看异常
                </label>
              }
            >
              <Table
                cols={[
                  '品牌 / 商品',
                  '分类',
                  '有效价',
                  '基准价',
                  '涨跌幅',
                  '活动',
                  '销量 / 评价数',
                  '上新日期',
                  '采集日',
                  '追溯',
                ]}
                rows={d.items
                  .filter((r: Row) => !alert || r.alert)
                  .map((r: Row) => [
                    <div title={r.feature}>
                      <b>{r.name}</b>
                      <small>{r.brand}</small>
                    </div>,
                    r.category,
                    r.price,
                    r.previous,
                    <span className={r.alert ? 'danger' : ''}>{fmt(r.change, '%')}</span>,
                    r.activity,
                    r.sales + ' / ' + r.reviews,
                    r.launch,
                    r.date,
                    <button className="link" onClick={() => I(r)}>
                      价格历史
                    </button>,
                  ])}
              />
            </Card>
            <div className="grid2">
              <Card title="自有与竞品均价">
                <Table
                  cols={['品类', '自有', '竞品', '差额']}
                  rows={d.comparison.map((r: Row) => [r.category, r.own, r.market, r.diff])}
                />
              </Card>
              <Card title="热销卖点与活动">
                <p className="muted">热销商品的高频卖点</p>
                <div className="row">
                  {d.features.map((r: Row) => (
                    <Tag key={r.name}>
                      {r.name} · {r.count}
                    </Tag>
                  ))}
                </div>
                <Table
                  cols={['活动类型', '采样次数']}
                  rows={d.activities.map((r: Row) => [r.name, r.count])}
                />
              </Card>
            </div>
            {show && (
              <Modal title="分析预览" close={() => V(false)} wide>
                <Body text={d.markdown} />
              </Modal>
            )}
          </>
        ))}
      {item && <Trace item={item} close={() => I(undefined)} />}
      {importing && <Importer kind="competitors" finish={refresh} close={() => U(false)} />}
    </>
  )
}
export function Reports() {
  const [dates, S] = useState<Row>({}),
    [id, I] = useState(''),
    [edit, E] = useState<string>(),
    [importing, U] = useState(false)
  const { data: d, wait, refresh } = useLoad('reports'),
    selected = useLoad(id ? 'reports/' + id : ''),
    r = id ? selected.data : d?.latest
  const m = r?.metrics
  return (
    <>
      <Heading title="运营周报" sub="默认取最新交易日及此前六天。选择日期后，与紧邻的等长上期比较。">
        <button onClick={() => U(true)}>
          <Upload />
          导入订单
        </button>
        <button onClick={() => go('inventory')}>
          <PackageOpen />
          库存清单
        </button>
      </Heading>
      <div className="toolbar between">
        <Dates value={dates} on={S} />
        <Action
          className="primary"
          disabled={edit !== undefined}
          act={async () => {
            const v = await api('reports', Object.fromEntries(Object.entries(dates).filter(([, v]) => v)))
            I(String(v.id))
            refresh()
          }}
          ok="新周报已保存"
        >
          <FileText />
          生成周报
        </Action>
      </div>
      {wait || selected.wait || !r ? (
        wait || selected.wait || <div className="empty">暂无周报，请先生成</div>
      ) : (
        <>
          <div className="between bar">
            <select disabled={edit !== undefined} value={r.id} onChange={(e) => I(e.target.value)}>
              {d.items.map((v: Row) => (
                <option key={v.id} value={v.id}>
                  #{v.id}　{v.title}
                </option>
              ))}
            </select>
            <div className="row">
              {['xlsx', 'md', 'docx'].map((f, i) => (
                <FileLink
                  disabled={edit !== undefined}
                  key={f}
                  path={'reports/' + r.id + '/export?fmt=' + f}
                  name={r.title + '.' + f}
                >
                  {['Excel', 'Markdown', 'Word'][i]}
                </FileLink>
              ))}
            </div>
          </div>
          <Numbers
            items={[
              ['成交额', fmt(m.revenue, ' 元'), '环比 ' + fmt(m.amount_mom, '%')],
              ['有效订单', m.orders, '环比 ' + fmt(m.orders_mom, '%')],
              ['成交件数', m.units, '退款 ' + fmt(m.refunds, ' 单')],
              ['低库存商品', m.low, '高库存 ' + m.high + ' 款'],
            ]}
          />
          {!m.observed && (
            <div className="warn">区间内没有订单记录，空集合合计为零，无法判断真实成交情况。</div>
          )}
          <Card
            title="周报正文"
            tools={
              edit === undefined ? (
                <button onClick={() => E(r.markdown)}>编辑正文</button>
              ) : (
                <>
                  <button onClick={() => E(undefined)}>取消</button>
                  <Action
                    className="primary"
                    ask="更新周报正文？统计指标保持原值。"
                    act={async () => {
                      await api('reports/' + r.id, { markdown: edit }, 'PUT')
                      E(undefined)
                      refresh()
                      selected.refresh()
                    }}
                    ok="周报已更新"
                  >
                    <Save />
                    保存
                  </Action>
                </>
              )
            }
          >
            {edit !== undefined ? (
              <textarea className="report" rows={24} value={edit} onChange={(e) => E(e.target.value)} />
            ) : (
              <Body text={r.markdown} />
            )}
          </Card>
        </>
      )}
      {importing && <Importer kind="orders" finish={refresh} close={() => U(false)} />}
    </>
  )
}
export function Inventory() {
  const [days, S] = useState('7'),
    [filter, F] = useState(''),
    [q, Q] = useState(''),
    { data: d, wait } = useLoad('inventory?days=' + days)
  return (
    <>
      <Heading title="库存与补货" sub="按近期成交件数估算可售天数。零销量不推算售罄时间。">
        <Sample id={6} />
        <button className="primary" onClick={() => go('flows', { kind: 'E' })}>
          运行库存预警
        </button>
      </Heading>
      <Card
        title="当前库存"
        tools={
          <>
            <Query value={q} on={Q} hint="名称或 SKU" />
            <Select value={filter} on={F} all="全部状态" options={['低库存', '高库存', '正常']} />
            回看
            <Select value={days} on={S} options={['7', '14', '30', '60', '90']} /> 天
          </>
        }
      >
        {wait ||
          (d && (
            <>
              <small>销量统计截至 {d.end}</small>
              <Table
                cols={['SKU', '名称', '库存', '销量', '日均销量', '可售天数', '状态']}
                rows={d.items
                  .filter((r: Row) => (!filter || r.alert === filter) && (r.name + r.sku).includes(q))
                  .map((r: Row) => [r.sku, r.name, r.stock, r.sales, r.avg, r.days, <Tag>{r.alert}</Tag>])}
              />
            </>
          ))}
      </Card>
    </>
  )
}
export function Metrics() {
  const { data: d, wait, refresh } = useLoad('metrics')
  const [b, S] = useState<Row>()
  return (
    <>
      <Heading
        title="AI 提效评估"
        sub="仅汇总此数据库中的实际运行记录。人工基准需要自行计时，节省工时属于估计。"
      >
        <Sample id={7} />
        <button className="primary" disabled={!d} onClick={() => S(d.baseline)}>
          <Settings2 />
          设置基准
        </button>
      </Heading>
      {wait ||
        (d && (
          <>
            <Numbers
              items={[
                ['处理商品', d.products, '产出 ' + d.generated + ' 套 · 去重 SKU', Layers],
                ['任务成功率', fmt(d.task_success, '%'), '完全成功 / 已结束批次', Activity],
                ['累计执行时间', ms(d.elapsed), '平均每套 ' + ms(d.avg), Timer],
                [
                  '预估节省工时',
                  fmt(d.saved, ' h'),
                  d.timing_gaps?.length
                    ? '计时不完整，暂停估算'
                    : d.baseline.minutes
                      ? '人工 ' + d.baseline.minutes + ' 分钟 / 套'
                      : '尚未设置人工基准',
                  Clock3,
                ],
              ]}
            />
            {!!d.timing_gaps?.length && (
              <Card title="计时不完整，暂停估算">
                <p>
                  以下批次有中断、零耗时或升级前的历史记录。重试无法补回丢失的时间。为避免高估，累计、均值和节省工时均留空。
                </p>
                <div className="row">
                  {d.timing_gaps.map((id: number) => (
                    <button key={id} onClick={() => go('studio', { job: id })}>
                      查看 #{id}
                    </button>
                  ))}
                  <small>仅完整批次合计 {ms(d.measured_ms)}，图表排除计时不全的批次。</small>
                </div>
              </Card>
            )}
            <div className="split">
              <Card title="批次耗时" tools={<Tag>实际执行</Tag>}>
                <Trend
                  bar
                  rows={d.jobs
                    .filter((x: Row) => x.timed)
                    .slice(0, 12)
                    .reverse()
                    .map((x: Row) => ({ name: '#' + x.id, ms: x.elapsed_ms }))}
                  series={[['ms', '毫秒']]}
                />
              </Card>
              <Card title="质量与成本">
                <div className="keylist">
                  {[
                    ['已结束工作流', d.flows + ' 次'],
                    ['工作流成功率', fmt(d.success, '%')],
                    ['人工修改', d.edits + ' 次'],
                    ['首审通过率', fmt(d.first, '%')],
                    ['重新生成率', fmt(d.regenerated, '%')],
                    ['模型调用', d.calls + ' 次'],
                    ['输入 / 输出 Token', fmt(d.input_tokens) + ' / ' + fmt(d.output_tokens)],
                    ['模型费用估算', fmt(d.cost, ' 元')],
                  ].map(([k, v]) => (
                    <div key={k} className="between">
                      {k}
                      <b>{v}</b>
                    </div>
                  ))}
                </div>
                {!!d.missing && <small>有 {d.missing} 次用量缺失，暂停估价</small>}
              </Card>
            </div>
            <Card
              title="任务计时明细"
              tools={
                <button className="link" onClick={() => go('studio')}>
                  创建任务 →
                </button>
              }
            >
              <Table
                cols={['批次', '创建时间', '执行模式', '成功 / 总数', '失败', '实际耗时', '状态']}
                rows={d.jobs.map((r: Row) => [
                  <button className="link" onClick={() => go('studio', { job: r.id })}>
                    #{r.id}
                  </button>,
                  r.created_at,
                  r.mode === 'offline' ? '离线规则' : '模型推理',
                  r.done + ' / ' + r.total,
                  r.failed,
                  r.timed
                    ? ms(r.elapsed_ms)
                    : ['运行中', '已暂停'].includes(r.status)
                      ? '尚未结束'
                      : '计时不全',
                  <Tag>{r.status}</Tag>,
                ])}
              />
              <details open>
                <summary>计算口径与限制 · 已排除 {d.samples} 套初始模拟素材</summary>
                <p>
                  当所有已结束任务计时完整时，估计节省工时 =（已结束任务成功套数 × 人工每套分钟 − 累计执行毫秒
                  ÷ 60000）÷ 60。未扣除选品、人工复核与返工，不代表实际净收益。并行批次耗时分别累加。
                </p>
                <p>
                  首审通过率按有首次审核结论的素材计算。重新生成率为标记重复生成的套数占比。调用次数包括重试，离线不计。仅用完整
                  Token 与配置的统一单价估价。
                </p>
              </details>
            </Card>
          </>
        ))}
      {b && (
        <Modal title="人工基准与模型单价" close={() => S(undefined)}>
          <p>按同类商品独立计时。未测量或不清楚的单价请留空。</p>
          {['minutes', 'input_price', 'output_price'].map((k, i) => (
            <Field
              key={k}
              title={
                ['手工制作一套耗时（分钟）', '输入每百万 Token 单价（元）', '输出每百万 Token 单价（元）'][i]
              }
            >
              <input
                type="number"
                min={0}
                value={b[k] ?? ''}
                onChange={(e) => S({ ...b, [k]: e.target.value === '' ? null : Number(e.target.value) })}
              />
            </Field>
          ))}
          <Action
            className="primary"
            act={async () => {
              await api('metrics', b, 'PUT')
              refresh()
              S(undefined)
            }}
            ok="基准已更新"
          >
            保存基准
          </Action>
        </Modal>
      )}
    </>
  )
}
