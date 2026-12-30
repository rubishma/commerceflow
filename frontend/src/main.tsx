import { useState, useEffect } from 'react'
import { createRoot } from 'react-dom/client'
import {
  LayoutDashboard,
  Boxes,
  Sparkles,
  ClipboardCheck,
  FolderOpen,
  ChartSpline,
  FileText,
  Waypoints,
  Timer,
  ScrollText,
  PackageSearch,
  ArrowRight,
  ChevronRight,
  Menu,
  X,
  RotateCcw,
  Store,
  CircleHelp,
  ArrowUpRight,
  BookOpen,
  FileInput,
  Layers3,
  ShieldCheck,
  Workflow,
  ClipboardList,
  PanelLeft,
  CheckCircle2,
  ChartPie,
  BellDot,
  Package,
  Activity,
} from 'lucide-react'
import {
  type Row,
  go,
  api,
  tell,
  run,
  useLoad,
  Numbers,
  Toast,
  Heading,
  Modal,
  Action,
  Card,
  Trend,
  Tag,
  fmt,
} from './ui'
import { Products, Sample } from './catalog'
import { Studio } from './studio'
import { Review } from './review'
import { Flows, Runs } from './flows'
import { Templates } from './templates'
import { Inventory, Market, Reports, Metrics } from './analytics'
import './style.css'

const pages: Row = {
  dashboard: ['运营工作台', LayoutDashboard, Dashboard, '工作空间'],
  products: ['商品管理', Boxes, Products, '商品与内容'],
  studio: ['AI 内容生产', Sparkles, Studio],
  review: ['内容审核', ClipboardCheck, Review],
  library: ['素材库', FolderOpen, () => <Review library />],
  market: ['竞品分析', ChartSpline, Market, '经营分析'],
  inventory: ['库存预警', PackageSearch, Inventory],
  reports: ['运营周报', FileText, Reports],
  flows: ['工作流中心', Waypoints, Flows, '自动化'],
  templates: ['提示词模板', ScrollText, Templates],
  metrics: ['提效评估', Timer, Metrics],
}
function Logo() {
  return (
    <div className="brand">
      <svg viewBox="0 0 40 40" width="36" height="36" aria-label="商流">
        <rect width="40" height="40" rx="11" fill="#116c58" />
        <path
          fill="none"
          stroke="white"
          strokeWidth="3.5"
          strokeLinecap="round"
          d="M27 11H17C6 11 6 29 17 29H26M18 20H29"
        />
        <circle cx="29" cy="20" r="3.4" fill="#ffb575" />
      </svg>
      <div>
        商流 <span>CommerceFlow</span>
      </div>
    </div>
  )
}
function Dashboard() {
  const { data: d, wait } = useLoad('dashboard')
  return (
    <>
      <Heading title="运营工作台" sub="木禾日用 · 从商品资料整理到内容交付，跟踪每个环节的进度。">
        <button onClick={() => go('products')}>
          <FileInput />
          导入商品
        </button>
        <button className="primary" onClick={() => go('studio')}>
          <Sparkles />
          新建生成任务
        </button>
      </Heading>
      {wait ||
        (d && (
          <>
            <Numbers
              items={[
                ['商品总数', d.products, '待生成 ' + d.pending + ' 款', Package],
                ['累计生成', d.generated, '待审核 ' + d.review + ' 套', Layers3],
                ['审核通过率', fmt(d.passed, '%'), '按当前已审状态统计', ShieldCheck],
                ['工作流成功率', fmt(d.success, '%'), '包含初始化执行', Activity],
              ]}
            />
            <div className="split dash">
              <Card title="内容生产趋势" tools={<small>最近 14 个生产日 · 套</small>}>
                <Trend
                  rows={d.trend}
                  series={[
                    ['total', '生成'],
                    ['passed', '已通过'],
                  ]}
                />
              </Card>
              <Card title="商品品类分布" tools={<small>{d.categories.length} 个品类</small>}>
                <Trend pie rows={d.categories} series={[]} />
              </Card>
            </div>
            <div className="split dash">
              <Card
                title="最近执行"
                tools={
                  <button className="link" onClick={() => go('flows')}>
                    全部记录 <ArrowUpRight />
                  </button>
                }
              >
                <Runs runs={d.recent} on={(r) => go('flows', { kind: r.kind, run: r.id })} />
              </Card>
              <Card title="运营待办" tools={<BellDot />}>
                {[
                  ['待审核内容', d.review, 'review', '待审核', ClipboardCheck],
                  ['待修改 / 已驳回', d.rejected, 'review', '待修改 / 已驳回', FileText],
                  ['未生成商品', d.pending, 'products', 'pending', Boxes],
                  ['导入异常与提醒', d.errors, 'products', 'issues', FileInput],
                ].map(([name, n, id, status, Icon]) => (
                  <button
                    key={name}
                    className="todo"
                    onClick={() =>
                      status === 'issues'
                        ? alert(
                            d.imports
                              .map(
                                (v: Row) =>
                                  (({ products: '商品', orders: '订单', competitors: '竞品' }) as Row)[
                                    v.kind
                                  ] +
                                  ' · ' +
                                  v.blocked +
                                  ' 行阻断，' +
                                  v.warnings +
                                  ' 行提醒 · ' +
                                  v.updated.replace('T', ' ').slice(0, 16),
                              )
                              .join('\n') || '暂无导入记录，请在商品管理、竞品分析或运营周报上传表格。',
                          )
                        : go(id, { status })
                    }
                  >
                    <Icon />
                    {name}
                    <b>{n}</b>
                    <ChevronRight />
                  </button>
                ))}
                <small>异常数按各类文件最近一次校验统计</small>
              </Card>
            </div>
            <small>
              经营数据截至 {d.period || '暂无数据'}　·　工作台包含模拟样例，真实任务计时见提效评估。
            </small>
          </>
        ))}
    </>
  )
}
function Help({ close }: { close: () => void }) {
  return (
    <Modal title="现场演示 · 约 4 分钟" close={close}>
      <ol>
        {[
          '下载两份样表，进入商品管理。先上传 03 查看异常，关闭预览。',
          '上传 02 并确认导入，系统自动勾选 10 款新品。',
          '批量生成 → 开始生成。进入工作流中心，查看 A 的节点日志。',
          '返回 AI 内容生产，审核本批。打开一套、改文案、保存后关闭。',
          '全选待审素材并通过，再勾选已通过素材导出 Excel。',
          '查看竞品价格历史、运营周报和提效评估。初始演示批次不计入提效。',
        ].map((x) => (
          <li key={x}>{x}</li>
        ))}
      </ol>
      <div className="row">
        <Sample id={3} />
        <Sample id={2} />
      </div>
      <hr />
      <p>重置会用初始样例替换当前数据，包括导入、模板和任务。系统会先在数据库旁生成备份。</p>
      <Action
        className="danger"
        ask="确定备份并重置整个演示数据库？"
        act={async () => {
          const v = await api('reset', { confirm: 'RESET' })
          alert('重置完成。原数据库已备份为 ' + v.backup)
          location.hash = 'dashboard'
          location.reload()
        }}
      >
        <RotateCcw />
        重置演示数据
      </Action>
    </Modal>
  )
}
function Portfolio() {
  const [shot, S] = useState('dashboard')
  const proof = useLoad('proof'),
    home = useLoad('dashboard'),
    reports = useLoad('reports')
  return (
    <div className="site">
      <header>
        <Logo />
        <div className="row">
          <a
            href="#case"
            onClick={(e) => {
              e.preventDefault()
              document.getElementById('case')?.scrollIntoView({ behavior: 'smooth' })
            }}
          >
            系统实景
          </a>
          <button className="primary" onClick={() => go('dashboard')}>
            进入系统 <ArrowUpRight />
          </button>
        </div>
      </header>
      <main>
        <div className="hero">
          <div className="copy">
            <div className="eyebrow">
              <i />
              个人实践项目　/　模拟家居电商
            </div>
            <h1>
              商流 <em>CommerceFlow</em>
            </h1>
            <h2>AI 电商运营自动化与业务提效平台</h2>
            <p>把分散的商品表格、重复的文案编写和每周的数据汇总，串成一条可审核、可追溯的运营流程。</p>
            <button className="primary" onClick={() => go('dashboard')}>
              进入系统演示 <ArrowRight />
            </button>
            <small>AI-Powered E-commerce Operations Automation</small>
          </div>
          <div className="heroart">
            <div className="arttop">
              <span>木禾日用　/　内容生产</span>
              <span>FLOW　01</span>
            </div>
            <div className="artgrid">
              {[
                [FileInput, '01', '商品表格', '清洗与校验'],
                [Sparkles, '02', '内容生成', '模型 / 离线规则'],
                [ClipboardCheck, '03', '人工审核', '质检与修订'],
                [FolderOpen, '04', '素材交付', '版本与导出'],
              ].map(([Icon, n, name, desc]: any) => (
                <div key={n}>
                  <span>{n}</span>
                  <Icon />
                  <b>{name}</b>
                  <small>{desc}</small>
                </div>
              ))}
            </div>
            <div className="artbottom">
              <Workflow /> 5 条 n8n 工作流 <span>本地独立运行</span>
            </div>
          </div>
        </div>
        <div id="case">
          <div className="eyebrow">01　/　产品实景</div>
          <div className="between">
            <h2>一款新品，如何走到审核交付</h2>
            <div className="row">
              {['dashboard', 'studio', 'review', 'flows', 'market', 'metrics'].map((p) => (
                <button key={p} className={shot === p ? 'primary' : ''} onClick={() => S(p)}>
                  {pages[p][0]}
                </button>
              ))}
            </div>
          </div>
          <a className="shot" href={'#' + shot}>
            <img
              loading="lazy"
              src={'/screenshots/' + shot + '.png'}
              alt={pages[shot][0] + ' · 本机实测截图'}
            />
          </a>
        </div>
        <div className="eyebrow">02　/　实践与验证</div>
        <h2>用模拟业务样本验证真实处理流程</h2>
        <div className="grid2">
          <Card title="可复现的本地测试">
            <p>{proof.data?.summary || '详见项目内测试与验收报告。'}</p>
            <small>{proof.data?.note}</small>
          </Card>
          <Card title="技术架构">
            <p>
              React + TypeScript 处理交互，FastAPI 校验数据并驱动 SQLite。n8n 按节点编排，Python
              可单独执行同一套逻辑。
            </p>
            <small>默认离线规则引擎 · 未接入真实企业数据</small>
          </Card>
        </div>
        <Card title="示例交付物">
          <div className="row">
            <Sample id={2} />
            <Sample id={4} />
            <Sample id={7} />
            {reports.data?.latest && (
              <a className="btn" href={'/api/reports/' + reports.data.latest.id + '/export?fmt=docx'}>
                下载运营周报
              </a>
            )}
          </div>
          <p>
            当前库有 {home.data?.products ?? '—'}{' '}
            款商品。样例经营结果仅用于演练，未经人工审核的内容无法导出为正式素材。
          </p>
        </Card>
      </main>
      <footer>商流 CommerceFlow　 ·　个人作品集　 /　 非线上商用系统</footer>
    </div>
  )
}
function App() {
  const [route, R] = useState(location.hash),
    [menu, M] = useState(false),
    [help, H] = useState(false),
    [mini, T] = useState(false)
  const id = route.slice(1).split('?')[0],
    page = pages[id],
    engine = useLoad('engine')
  useEffect(() => {
    const change = () => {
      R(location.hash)
      M(false)
      H(false)
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', change)
    return () => window.removeEventListener('hashchange', change)
  }, [])
  if (!page)
    return (
      <>
        <Portfolio />
        <Toast />
      </>
    )
  const Page = page[2]
  return (
    <div className={'app ' + (menu ? 'open ' : '') + (mini ? 'mini' : '')}>
      {menu && <div className="cover" onClick={() => M(false)} />}
      <aside>
        <button className="bare" onClick={() => go('')}>
          <Logo />
        </button>
        <nav>
          {Object.entries(pages).map(([k, [name, Icon, , section]]) => (
            <div key={k}>
              {section && <small>{section}</small>}
              <a title={name} href={'#' + k} onClick={() => M(false)} className={id === k ? 'active' : ''}>
                <Icon />
                <span>{name}</span>
              </a>
            </div>
          ))}
        </nav>
        <div className="asidefoot">
          <button onClick={() => H(true)} title="演示指南">
            <BookOpen />
            <span>演示指南与重置</span>
          </button>
          <button onClick={() => go('')} title="返回作品首页">
            <ArrowUpRight />
            <span>返回作品首页</span>
          </button>
        </div>
      </aside>
      <div className="main">
        <header>
          <div className="row">
            <button className="bare mobile" aria-label="菜单" onClick={() => M(true)}>
              <Menu />
            </button>
            <button className="bare desktop" title="收起或展开侧栏" onClick={() => T(!mini)}>
              <PanelLeft />
            </button>
            <span className="crumb">木禾日用　/　</span>
            <b>{page[0]}</b>
          </div>
          <div className="row">
            <span className="muted crumb">模拟经营数据</span>
            <span className="mode">
              <i />
              {!engine.data ? '连接中' : engine.data.mode === 'offline' ? '离线规则演示' : '模型推理'}
            </span>
            <button className="bare" aria-label="演示帮助" onClick={() => H(true)}>
              <CircleHelp />
            </button>
            <span className="avatar">木</span>
          </div>
        </header>
        <main key={route}>
          <Page />
        </main>
      </div>
      {help && <Help close={() => H(false)} />}
      <Toast />
    </div>
  )
}
createRoot(document.getElementById('root')!).render(<App />)
