# 技术取舍
- 同源 FastAPI 托管 Vite 构建文件，避免演示时同时启动两个服务。单机 SQLite 参数化查询，按节点提交、保留历史，无需安装数据库服务。
- React、TypeScript、Radix Dialog、ECharts、Lucide 搭配自有样式。OpenPyXL 负责自动生成与导入，Word 周报使用 python-docx 便于容器复现。
- 日期明确分开固定模拟经营期与实际任务时间，预置批次从提效实测排除。
