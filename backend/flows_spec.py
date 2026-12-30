"""单一流程定义。python -m backend.flows_spec 在 workflows 生成五份 n8n JSON。"""
from pathlib import Path
import json
from uuid import NAMESPACE_URL, uuid5


def spec(name, scene, inputs, output, steps, example):
    return dict(name=name, scene=scene, input=inputs, output=output,
                steps=steps.split(), version="1.1", example=example)


SPEC = {
    "A": spec("商品批量内容生成", "批量整理在售商品素材", "商品 SKU 列表", "待审核内容",
              "读取商品数据 校验商品资料 提取商品特征 生成结构化内容 校验输出格式 检查内容质量 写入待审核队列 汇总生成结果", {}),
    "B": spec("竞品价格监控", "发现竞品促销与调价", "采集记录、涨跌阈值（%）", "变价报告与提醒",
              "读取竞品快照 匹配历史价格 计算价格变化 筛选异常商品 编写竞品报告 发布变价提醒", {"threshold": 15}),
    "C": spec("运营周报自动生成", "汇总经营、库存、竞品与生产数据", "起止日期", "可编辑周报",
              "读取经营数据 汇总成交与排名 计算环比变化 识别经营异常 生成运营分析 保存运营周报", {}),
    "D": spec("内容审核与重新生成", "修订已驳回内容", "已驳回的内容 ID 列表", "待人工复核的新版本",
              "读取已驳回内容 获取驳回原因 加载商品事实 调整生成指令 重新生成内容 复检格式与质量 提交人工复核", {}),
    "E": spec("商品库存预警", "辅助制定补货计划", "销量回看天数", "库存异常清单",
              "读取库存与销量 计算日均销量 估算可售天数 筛选库存异常 编写补货建议 发布库存清单", {"days": 7}),
}


def file_path(kind):
    return Path(__file__).resolve().parents[1] / "workflows" / f"{kind}_{SPEC[kind]['name']}.json"


def make_workflow(kind, base="http://127.0.0.1:8765"):
    definition = SPEC[kind]
    nodes = []
    connections = {}

    def add(name, node_type, version, parameters, notes):
        if nodes:
            connections[nodes[-1]["name"]] = {"main": [[{"node": name, "type": "main", "index": 0}]]}
        if node_type == "httpRequest":
            # A retry inside the same n8n execution must not create an extra report or task.
            parameters.update(sendHeaders=True, headerParameters={"parameters": [{
                "name": "Idempotency-Key", "value": "=cf-{{ $workflow.id }}-{{ $execution.id }}"
            }]})
        nodes.append(dict(name=name, type="n8n-nodes-base." + node_type, typeVersion=version,
                          id=str(uuid5(NAMESPACE_URL, f"commerceflow/{kind}/{name}")),
                          parameters=parameters, position=[230 * len(nodes), 200], notes=notes))

    add("手动开始", "manualTrigger", 1, {}, "请先启动商流。使用虚拟数据，默认离线。")
    add("运行参数", "set", 3.4, {
        "mode": "raw",
        "jsonOutput": json.dumps(dict(base=base, payload=definition["example"]), ensure_ascii=False, indent=2),
        "options": {}
    }, f"base 为商流地址，payload 配置{definition['input']}。Docker 同网络使用 http://api:8765。")
    add("创建执行记录", "httpRequest", 4.2, {
        "method": "POST", "url": "={{ $json.base }}/api/flows/n8n/" + kind + "/start",
        "sendBody": True, "specifyBody": "json", "jsonBody": "={{ $json.payload }}",
        "options": {"timeout": 30000}
    }, "仅创建记录，不做业务处理。将返回的 id 传给下一个节点。")
    for stage, name in enumerate(definition["steps"], 1):
        url = "={{ $('运行参数').first().json.base }}/api/flows/n8n/" + kind
        url += "/{{ $json.id }}/steps/" + str(stage)
        add(f"{stage:02d} {name}", "httpRequest", 4.2, {
            "method": "POST", "url": url, "options": {"timeout": 600000}
        }, f"执行第 {stage} 步「{name}」，只传递运行编号，完整中间结果保存在本机。失败时停止后续节点。")
    return dict(name=f"商流 {kind} · {definition['name']}", nodes=nodes, connections=connections,
                active=False, settings={"executionOrder": "v1"}, pinData={}, tags=[])


if __name__ == "__main__":
    for key in SPEC:
        file_path(key).write_text(json.dumps(make_workflow(key), ensure_ascii=False, indent=2) + "\n",
                                  encoding="utf-8")

