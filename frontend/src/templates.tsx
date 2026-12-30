import { useState } from 'react'
import { Plus, Copy, Upload, Trash2, FileCode2 } from 'lucide-react'
import {
  type Row,
  Modal,
  api,
  tell,
  run,
  useLoad,
  Field,
  Query,
  Select,
  Heading,
  Card,
  Tag,
  Action,
  FileLink,
} from './ui'
const keys: Row = {
  name: '模板名称',
  scene: '使用场景',
  variables: '输入变量',
  model: '适用模型',
  system: '系统指令',
  user: '用户指令',
  format: '输出格式',
  banned: '禁止事项 / 禁用词',
  example_input: '输入示例',
  example_output: '输出示例',
  note: '修改说明',
}
export function Templates() {
  const { data, wait, refresh } = useLoad('templates')
  const [item, S] = useState<Row>(),
    [query, Q] = useState(''),
    [sku, K] = useState('CF-0001'),
    [v, V] = useState(''),
    [result, R] = useState<Row>()
  const path = 'templates/' + item?.id,
    versions = useLoad(item?.id ? path + '/versions' : '')
  function close() {
    S(undefined)
    R(undefined)
    V('')
    refresh()
  }
  const rows = data?.filter((r: Row) => (r.scene + r.name + r.system).includes(query))
  return (
    <>
      <Heading title="提示词模板" sub="统一输入事实、输出结构与禁止事项，记录每一次修改。">
        <label className="btn">
          <Upload />
          导入 JSON
          <input
            hidden
            type="file"
            accept=".json"
            onChange={(e) => {
              let f = e.target.files?.[0]
              if (f)
                run(async () => {
                  await api('templates/import', JSON.parse(await f.text()))
                  refresh()
                }, '模板已导入')
              e.target.value = ''
            }}
          />
        </label>
        <FileLink path="templates/export.json" name="商流模板.json">
          导出模板
        </FileLink>
        <button className="primary" onClick={() => S({})}>
          <Plus />
          新建模板
        </button>
      </Heading>
      <Query value={query} on={Q} hint="搜索名称、场景或指令" />
      {wait || (
        <div className="tiles">
          {rows?.map((r: Row) => (
            <Card
              key={r.id}
              title={
                <>
                  <FileCode2 />
                  {r.name}
                </>
              }
              tools={<Tag>v{r.version}</Tag>}
            >
              <small>
                {r.scene} · {r.model}
              </small>
              <p>{r.system}</p>
              <div className="row">
                <button className="link" onClick={() => S(r)}>
                  编辑与测试 →
                </button>
                <button onClick={() => S({ ...r, id: undefined, name: r.name + ' 副本' })}>
                  <Copy />
                  复制
                </button>
              </div>
            </Card>
          ))}
          {!rows?.length && <div className="empty">暂无匹配模板</div>}
        </div>
      )}
      {item && (
        <Modal wide title={item.id ? '编辑模板 · v' + item.version : '新建模板'} close={close}>
          {item.id && (
            <div className="row">
              <Select
                value={v}
                on={V}
                all="历史版本"
                options={(versions.data || []).map((a: Row) => ({
                  id: a.version,
                  name: 'v' + a.version + ' ' + a.note,
                }))}
              />
              <Action
                disabled={!v}
                ask="将历史版本恢复为新版本？"
                act={async () => {
                  await api(path + '/restore', { version: Number(v) })
                  close()
                }}
                ok="已恢复"
              >
                回退
              </Action>
              <input aria-label="测试 SKU" value={sku} onChange={(e) => K(e.target.value)} />
              <Action act={async () => R(await api(path + '/test', { sku }))}>离线测试已保存版本</Action>
            </div>
          )}
          {result && <pre>{JSON.stringify(result, null, 2)}</pre>}
          <div className="form two">
            {Object.keys(keys).map((key, i) => {
              let p = { value: item[key] || '', onChange: (e: any) => S({ ...item, [key]: e.target.value }) }
              return (
                <Field key={key} title={keys[key]}>
                  {i < 4 ? <input {...p} /> : <textarea rows={3} {...p} />}
                </Field>
              )
            })}
          </div>
          <div className="sticky between">
            <Action
              className="primary"
              disabled={!item.name?.trim()}
              act={async () => {
                await api(item.id ? path : 'templates', item, item.id ? 'PUT' : 'POST')
                close()
              }}
              ok="模板已保存"
            >
              保存模板
            </Action>
            {item.id && (
              <Action
                className="danger"
                ask="确定删除模板？已保存的内容版本会保留。"
                act={async () => {
                  await api(path, undefined, 'DELETE')
                  close()
                }}
                ok="已删除"
              >
                <Trash2 />
                删除模板
              </Action>
            )}
          </div>
        </Modal>
      )}
    </>
  )
}
