# n8n 本地导入与执行实测

**5 条工作流均完成真实 n8n CLI 导入及执行。** 2026-12-29 在 Windows 上使用 Node.js 24.24.0、n8n 2.50.21、Python 3.13 和独立的商流 API 实例复测。模型为离线规则，所有商品、订单和竞品均为虚拟样本。此记录与浏览器操作、JSON 静态检查和 FastAPI 接口测试分别统计。

## 运行记录

复测的后端端口为 8767，n8n 使用独立本地用户目录和两个空闲端口 15678、15679。导入结果显示 `Successfully imported 5 workflows.`，从新建的 n8n SQLite 库中读到五个不同的工作流 ID。逐份用 `execute --id` 执行后，CLI 返回 `status=success` 和 `finished=true`。商流后端日志记录了 5 次创建和 33 次节点推进，38 个 POST 请求均为 HTTP 200。

| 流程 | 商流执行编号 | 本地开始时间 | 通过的业务节点 | 实际检查 |
|---|---|---|---:|---|
| A 批量生成 | 4 | 22:06:05 | 8 | 任务 15 生成 10 组，素材 120 至 129 全部待审 |
| B 竞品监控 | 5 | 22:06:13 | 6 | 分析 120 款，触发 11 条提醒。第一条从 106.98 元变为 74.57 元 |
| C 周报 | 6 | 22:06:21 | 6 | 报告 2 已保存。12 月 21 日至 27 日成交 329 单，20,466.83 元 |
| D 驳回复核 | 7 | 22:06:28 | 7 | 任务 16 写入 1 组新素材，编号 130，待人工审核 |
| E 库存 | 8 | 22:06:35 | 6 | 检查 320 款，形成 185 条库存提醒 |

开始时间取自本次复测库的 `flow_runs.started_at`。编号 1 至 3 是初始化过程中执行的 B、C、E，来源为 seed，未计入五条外部流程。复测库另核对了 `seed=0` 的 11 组待审核内容、模型调用记录数为零、SQLite `integrity_check` 返回 ok。测试结束后确认本次服务及两个 n8n 端口均已释放。

B、C、E 通过历史记录下载的 XLSX 均通过 ZIP 完整性检查与 OpenPyXL 读回。主表含表头分别为 121 行 15 列、50 行 3 列、321 行 9 列，各表设置冻结窗格 B2 与筛选。抽查竞品日期、基准价、变化率、周报成交额、库存和零销量留空值。没有将自动生成的 A 或 D 草稿直接导出为正式素材。

## 复现方式

先按 [部署与启动指南](09_部署与启动指南.md) 准备项目 Python 依赖和七份示例表。项目的日常演示不依赖 n8n。下面是额外的完整编排测试，需提前安装 Node.js 和相应的 n8n npm 包。脚本本身不安装软件，不会自动启用真实 AI。

从项目根目录运行。若已准备好本机 n8n，跳过安装命令。安装命令需要网络，只在自行准备测试依赖时执行。

```powershell
npm install --prefix work/automation n8n@2.50.21
```

```powershell
.\.venv\Scripts\python.exe scripts\n8n_check.py
```

也可指定已有 npm 包的实际 JS 入口和其他空闲端口。

```powershell
.\.venv\Scripts\python.exe scripts\n8n_check.py --cli "D:\tools\node_modules\n8n\bin\n8n" --port 8877 --n8n-port 16578 --broker 16579
```

[复测脚本](../scripts/n8n_check.py) 依次检查以下步骤。

1. 创建全新的 `work/flows_n8n_*` 目录，使用独立 `CF_DB` 和 `N8N_USER_FOLDER`。强制 `CF_AI_MODE=offline`，关闭诊断、版本通知、模板和社区包功能。
2. 复制五份正式配置，只替换目标服务端口。用当前 Python 解释器启动 uvicorn，检查健康接口与离线模式。
3. 调用 n8n 的 `import:workflow --separate`，只读复测目录中 n8n 自己的 `workflow_entity` 取回 ID，逐条执行。
4. 核对 CLI 结果、商流记录来源、执行编号和节点顺序，以及待审素材、提醒与周报。下载三份 Excel，并确认模型计数为零。
5. 无论成功或异常，仅关闭本次创建的后端进程。证据保留在运行时打印的目录中，包括 `result.json`、`import.log`、`A.log` 至 `E.log`、`backend.log`、三份工作簿和本次数据库。此目录可能含本地 n8n 自动生成的配置，应始终排除在公开项目之外。表格读回和数据库完整性检查是本次额外核验。

## 验证边界

CLI 提示内置 Python task runner 缺少其独立虚拟环境。五条流程使用 Manual Trigger、Edit Fields 和 HTTP Request，Python 业务在 FastAPI 服务执行，没有 Python Code 节点，因此该提示未影响本次结果。复测不涵盖 n8n 编辑器点选导入、定时调度、长期无人值守、其他版本兼容性、Docker 跨容器网络或外部大模型质量。配置与故障定位见 [工作流搭建指南](06_工作流搭建指南.md)。

## 追加的跨容器复测 · 2026-12-30

Docker Desktop 29.8.1 已成功启动。独立 Compose 项目的 API 在宿主 18765 端口通过健康检查。n8n 容器只读挂载配置，在容器临时目录另建副本，把 base 改为 http://api:8765。使用其 CLI 导入 5 份，按 A 至 E 顺序执行。后端分别写入运行 4 至 8，状态全部成功，业务节点为 8、6、6、7、6，模型记录 0。容器版 B/C/E 文件在本机 Excel 打开核对。验证完成已停止本次两个测试容器，保留独立数据卷。本机第二轮 JSON 摘要见 [复测结果](../assets/n8n-results.json)。
