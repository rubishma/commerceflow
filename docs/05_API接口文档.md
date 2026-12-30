# API 接口文档

**v1.3 接口补充**　demo.bat 端口为 18763。health 增加 version、instance，仅供本地版本与目录识别。jobs 提供 flow_id、flow_kind，历史无关联时允许缺失。正式复制走 GET /api/contents/{id}/approved?version=版本号。流程执行可传 Idempotency-Key，节点请求应保持一致。metrics 返回 timing_gaps 批次号列表及 measured_ms 完整子集合计，缺计时则 elapsed、avg、saved 返回 null。

默认服务 `http://127.0.0.1:8765`。下表的相对路径统一加 `/api`。运行后可读 [OpenAPI JSON](http://127.0.0.1:8765/openapi.json) 或 [交互文档](http://127.0.0.1:8765/docs)。离线时交互文档的外部静态资源可能不可用，业务界面和原始 JSON 可独立使用。

除下载和表单导入，接口按 UTF-8 JSON 交换。动态路径中的 `id` 取接口返回的整数。页面写请求需同源。服务不提供用户鉴权，仅供回环地址和受控本地容器网络使用。启动前确认 `CF_AI_MODE=offline`，避免测试时误用模型。服务端读取模型配置，前端请求体不含密钥。

## 先完成一次小批次

以下 PowerShell 示例会在当前演示库创建一条真实离线任务。请先确认已有初始商品。

```powershell
$api = 'http://127.0.0.1:8765/api'
$mode = Invoke-RestMethod "$api/engine"
if ($mode.mode -ne 'offline') { throw '请切回离线演示模式' }

$body = @{skus=@('CF-0001'); request_id=[guid]::NewGuid().ToString()} | ConvertTo-Json
$job = Invoke-RestMethod "$api/jobs" -Method Post -ContentType 'application/json' -Body $body
for ($i = 0; $i -lt 60; $i++) {
    $job = Invoke-RestMethod "$api/jobs/$($job.id)"
    if ($job.status -ne '运行中') { break }
    Start-Sleep -Milliseconds 300
}
$job | Select-Object id,status,done,failed
Invoke-RestMethod "$api/contents?job_id=$($job.id)" | ConvertTo-Json -Depth 6
```

核对实际返回的事实、十类正文和检查结果后，再由人工选择审核状态。示例故意停在审核之前。

## 服务、工作台与评估

| 方法和路径 | 参数与返回 |
|---|---|
| GET `/health` | `ok`、`name` |
| GET `/engine` | `mode` 为 offline 或 openai，另有当前 `model` 和可选 `models` |
| GET `/dashboard` | `products,pending,review,rejected,generated,passed,success,errors`，以及最近导入、内容趋势、分类、最近流程、最后订单日 |
| GET `/metrics` | `baseline,flows,success,generated,products,edits,first,regenerated,calls,input_tokens,output_tokens,missing,cost,elapsed,avg,units,saved,jobs,task_success,samples`。无基准或用量不全的收益、费用字段可为空 |
| PUT `/metrics` | 替换 `{"minutes":8,"input_price":null,"output_price":null}`。分钟按一组素材计，分别按每百万输入和输出 Token 设置单价。示例仅说明格式，未设置的字段留空。返回新评估 |
| POST `/reset` | 仅接受明确的 `{"confirm":"RESET"}`。会替换当前演示库，返回 `backup` 文件名。仍有运行、暂停或并行请求时拒绝 |

评估时间为毫秒，`saved` 为估算小时。百分比返回百分点数值，分母不成立时留空。初始化样例与真实执行分开，详见 [提效评估方案](12_AI提效评估方案.md)。

## 商品、订单和竞品导入

| 方法和路径 | 参数与返回 |
|---|---|
| GET `/files/{number}` | 1 至 7 对应 data 目录中的模板、正常、异常、竞品、订单、库存、计时表 |
| GET `/products` | 可选 `q,category,status,sort,desc,page,size,skus,pending`。默认按 sku 升序，第 1 页，每页 20 条，最大 10000 条。`skus` 用逗号分隔。返回 `items,total,categories,subcategories,fields,statuses` |
| PUT `/products/{sku}` | 传部分或全部商品字段，如 `{"stock":25}`。SKU 固定。返回 `item,warnings` |
| GET `/products/export` | 支持同商品查询的过滤和排序，无分页，返回 XLSX |
| POST `/import/{kind}/{action}` | multipart/form-data 表单。`kind` 取 products、orders、competitors。`action` 取 preview、commit、errors |

每次请求都附 `file`，可选 `mapping` 为 JSON 字符串，例如 `{"sku":"货号","name":"品名"}`。字段名使用返回的 `fields` 键。接受 XLSX 首表与 CSV，最多 5 MB、10000 行、48 列。`preview` 只写最近校验摘要，`commit` 再次校验后写入无阻断的行，`errors` 返回包含原行号和错误的 XLSX。预览和提交返回 `headers,fields,mapping,total,valid,blocked,warnings,rows,imported,skus`，`rows` 最多三十条，每条含 `row,data,errors,warnings`。已存在主键不会覆盖。

从项目根目录尝试异常预览，命令仅更新最近导入摘要。

```powershell
curl.exe -F "file=@data/03_商品异常数据测试.xlsx" http://127.0.0.1:8765/api/import/products/preview
```

## 生产任务

| 方法和路径 | 参数与返回 |
|---|---|
| GET `/jobs` | 返回任务数组，按 ID 倒序，包含各 SKU 明细 |
| POST `/jobs` | 必填 `skus`，返回任务对象。创建后按 ID 查询进度 |
| GET `/jobs/{jid}` | `status,total,done,failed,mode,config,items,elapsed_ms,seed,origin` 等。明细含 `sku,variant,status,attempts,error,content_id,elapsed_ms` |
| POST `/jobs/{jid}/{action}` | `pause,resume,cancel` 用空对象。`retry` 可传 `{"sku":"CF-0001"}`，省略时重试全部失败项。暂停、恢复、取消面向内容中心批次 |

常见创建请求如下。`request_id` 对同一操作保持不变，重发同一配置返回原任务，使用同一编号改配置会冲突。相同 SKU 仍有活跃任务时应等候或先处理原任务。

```json
{
  "skus":["CF-0001","CF-0002"],
  "platform":"淘宝",
  "tone":"自然温和",
  "style":"场景叙事",
  "audience":"桌面整理爱好者",
  "limit":300,
  "banned":["绝对"],
  "count":1,
  "template_id":1,
  "model":"离线规则",
  "concurrency":2,
  "reasons":{},
  "request_id":"demo-one-attempt"
}
```

一次 1 至 500 个 SKU，每款 1 至 3 组，单段限制 20 至 2000 字，并发 1 至 4。`reasons` 为 SKU 到驳回意见的映射，模型名须在 `/engine` 返回的范围内。状态包括运行中、已暂停、已完成、部分失败、失败、已取消。HTTP 200 仅代表任务已接收。

## 审核、版本与正式素材

| 方法和路径 | 参数与返回 |
|---|---|
| GET `/contents` | 可选 `status,sku,q,job_id`，返回素材数组 |
| GET `/contents/{cid}` | 返回一组素材，包含 `sku,name,category,job_id,body,facts,checks,ai_check,status,reason,version,mode,config` |
| PUT `/contents/{cid}` | 传完整 `body` 和建议附带的当前 `version`。更新后重新进入待审核 |
| GET `/contents/{cid}/versions` | 按版本倒序，含正文、审核状态、原因、动作和时间 |
| POST `/contents/{cid}/restore` | `{"version":1}`，将旧版正文恢复为新版本，仍需审核 |
| POST `/review` | `{"ids":[120],"status":"已驳回","reason":"请核对尺寸","versions":{"120":1}}`。可选版本映射防止过期操作。每批 1 至 1500 条，返回 count |
| GET `/contents/export.xlsx` | 必填 `ids=1,2`，最多 1500 个。正式导出仅允许已通过、已归档的内容，逐条复查规则及当前商品事实，任一不符整批拦截 |

`body` 的十个键为短标题、长标题、核心卖点、详情页文案、搜索关键词、小红书文案、短视频脚本、客服问答、场景图片提示词、营销文案。值均为字符串，核心卖点按换行分成 3 至 5 条。待审核可转已通过、已驳回或待修改。驳回、待修改必须说明原因。仅已通过可归档。`checks` 和 `ai_check` 分别标明规则和模型辅助检查，均不能替代人工核对。

## 提示词模板

| 方法和路径 | 参数与返回 |
|---|---|
| GET `/templates` | 当前未删除模板数组 |
| POST `/templates` | 新建对象，至少填 `name`。复制时可用读取的模板内容改名后提交 |
| PUT `/templates/{tid}` | 整体替换模板，缺省字段回到默认值，返回新版本 |
| DELETE `/templates/{tid}` | 软删除，返回 id |
| GET `/templates/{tid}/versions` | 历史版本，包含修改时间、说明及完整配置 |
| POST `/templates/{tid}/restore` | `{"version":1}` 创建一个恢复版本 |
| POST `/templates/{tid}/test` | `{"sku":"CF-0001"}` 或 `{}`。始终离线，返回 `prompt,body,checks,mode` |
| GET `/templates/export.json` | 导出模板数组 |
| POST `/templates/import` | 传 1 至 100 个模板组成的数组，按新模板创建并返回结果 |

模板正文可写字段为 `name,scene,variables,system,user,format,example_input,example_output,banned,model,note`。`id,version` 由服务管理。模板文本和输入数据边界见 [提示词设计](07_提示词设计与管理.md)。

## 工作流与 n8n

| 方法和路径 | 参数与返回 |
|---|---|
| GET `/flows` | `flows` 含定义、步骤、版本、累计次数、成功率、最近执行。`runs` 为最近 100 条记录 |
| GET `/flows/run/{run_id}` | 状态、输入输出预览、运行来源、各节点、累计毫秒、错误和 `retry_of` |
| POST `/flows/{kind}/run` | `kind` 为 A 至 E，按配置创建本地后台执行，返回运行对象 |
| POST `/flows/run/{run_id}/retry` | 失败时以原参数新建本地执行。批任务请走生产中心。已入队内容会跳过，已重试过的记录请转至最新执行 |
| GET `/flows/{kind}/download` | n8n 工作流 JSON |
| POST `/flows/n8n/{kind}/start` | 仅创建外部记录，返回 `id,kind,status` |
| POST `/flows/n8n/{kind}/{run_id}/steps/{stage}` | 从 1 开始顺序推进一个节点。无请求体，返回 `id,stage,status,output`。乱序、重复或来源不一致拒绝 |
| GET `/flows/run/{run_id}/result.xlsx` | B、E 读取成功时的历史快照，C 导出关联周报。A、D 通过审核后用素材导出 |
| GET `/alerts` | 必填 `kind=B` 或 `kind=E`。取对应流程最近成功的 `run_id` 与 `items`，每条含 `label,message` |

A 可传 `skus`，D 可传 `ids`，各 1 至 50 条。B 可传 `threshold,category,start,end`。C 可传 `start,end`。E 可传 `days`。空对象使用默认样例。节点和复现步骤见 [工作流指南](06_工作流搭建指南.md)。

## 竞品、库存与周报

| 方法和路径 | 参数与返回 |
|---|---|
| GET `/market` | `category,start,end,threshold` 均可选。返回 `count,new_count,promo_rate,avg,own_avg,trend,bands,activities,features,comparison,items,markdown` 等。阈值按百分数输入，默认 15 |
| GET `/market/history` | 必填 `brand,name`，返回按日期升序的 `items`，每条有 `date,price,activity,sales` |
| GET `/market/export` | 同竞品查询条件，返回当前明细与分析 XLSX |
| GET `/inventory` | `days` 为 1 至 365，默认 7。返回周期和 `items`，每条有 `sku,name,stock,sales,avg,days,alert` |
| GET `/reports` | `items` 为报告索引，`latest` 为最新完整报告或 null |
| POST `/reports` | `{"start":"2026-12-21","end":"2026-12-27"}` 或 `{}`，同步执行 C 并保存 |
| GET `/reports/{report_id}` | 返回 `id,title,start,end,created_at,markdown,metrics,run_id` |
| PUT `/reports/{report_id}` | 传 `{"markdown":"完整正文"}`，替换 1 至 100000 字的正文，指标快照不变 |
| GET `/reports/{report_id}/export` | `fmt` 可选 md、xlsx 或 docx，默认 md |

## 辅助接口与补充说明

GET /api/proof 返回展示页的实测摘要。商品查询和导出可传 pending=true，仅选取尚无内容的商品。

## 出错时先看什么

`detail` 通常为中文原因，框架参数校验也可能返回错误数组。400 检查导入表头、字段及数值，403 检查页面与接口来源，404 核对 ID，409 获取最新版本或状态，413 缩小请求，422 检查格式、范围或流程节点，429 等待已有任务结束。失败后的状态应先通过 GET 核对，特别是网络超时时，避免再次提交已完成的任务。

