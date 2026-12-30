# 交接与扩展

当前可直接运行。先读 README、ACCEPTANCE、KNOWN_ISSUES 与 docs/11。离线使用本机 start.bat，无须打开 Docker。保留现有 work/commerce.db，若要做实验，先为 CF_DB 设置独立路径并选空闲 CF_PORT。

- 复测用 python -m pytest -q、frontend 的 npm test 和 npm run build。视觉和角色脚本需要本机运行初始演示库。n8n 另用 scripts/n8n_check.py。
- 后续最有价值的是本人独立演练、计时和抽查，不应从离线单轮耗时推断商业收益。
- 只有在获得数据发送与费用授权后才接真实模型。先用一件虚拟商品检验 JSON 和拒绝策略。
- 公开候选仅使用 scripts/package_public.py 的白名单，绝不直接打包工作区父目录。发布、接店铺、抓取、调用收费服务均未执行。

