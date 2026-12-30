# 商流 · 版本快照与逐版对比

[浏览运营案例](https://rubishma.github.io/commerceflow/) · [修改及回退说明](CHANGELOG.md) · [模拟交付样例与口径](samples/) · [最终复验记录](docs/v1.3-终验.md)

四个标签按开发顺序保留各阶段的功能、测试与操作说明。各版项目文档、打包规则和测试提示已统一整理。每个公开源码包去掉外层目录 CommerceFlow/ 后，文件内容与对应标签一致。提交日期表示发布整理时间。main 另含展示页、交付样例和下载入口。

|版本快照|本次改变|文件数|代码变化|公开源码包|
|---|---|---:|---|---|
|[v1.0.0](https://github.com/rubishma/commerceflow/tree/v1.0.0)|打通表格导入、内容审核、五条工作流与周报|108|首版|[源码包](release-sources/CommerceFlow_v1.0.0_source_20261230_030515.zip) · [SHA-256](release-sources/CommerceFlow_v1.0.0_source_20261230_030515.sha256)|
|[v1.1.0](https://github.com/rubishma/commerceflow/tree/v1.1.0)|修正重试、商品事实变更与审核失效处理|116|[对比上一版](https://github.com/rubishma/commerceflow/compare/v1.0.0...v1.1.0)|[源码包](release-sources/CommerceFlow_v1.1.0_source_20261230_081108.zip) · [SHA-256](release-sources/CommerceFlow_v1.1.0_source_20261230_081108.sha256)|
|[v1.2.0](https://github.com/rubishma/commerceflow/tree/v1.2.0)|按原表行定位异常，审核时对比修改字段|126|[对比上一版](https://github.com/rubishma/commerceflow/compare/v1.1.0...v1.2.0)|[源码包](release-sources/CommerceFlow_v1.2.0_source_20261230_081705.zip) · [SHA-256](release-sources/CommerceFlow_v1.2.0_source_20261230_081705.sha256)|
|[v1.3.0](https://github.com/rubishma/commerceflow/tree/v1.3.0)|隔离离线演示库，计时不全时停算并定位批次|131|[对比上一版](https://github.com/rubishma/commerceflow/compare/v1.2.0...v1.3.0)|[源码包](release-sources/CommerceFlow_v1.3.0_source_20261230_082435.zip) · [SHA-256](release-sources/CommerceFlow_v1.3.0_source_20261230_082435.sha256)|

## 如何复核

- 在「代码变化」里可逐版比对测试、界面、工作流和说明文档。源码包下载后用 PowerShell 的 Get-FileHash 命令计算 SHA-256，核对同名校验文件。
- [v1.1 业务修复](docs/v1.1-业务修复.md) · [v1.2 运营验收](docs/v1.2-运营验收.md) · [v1.3 终验](docs/v1.3-终验.md)
- [v1.3.0 运行方式](https://github.com/rubishma/commerceflow/tree/v1.3.0) 使用独立演示库。在线案例展示本机测试截图，模拟经营结果不代表商业收益。
