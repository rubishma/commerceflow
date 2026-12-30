"""每个测试使用独立库。任务完成后等待日志线程退出，再由 pytest 还原环境变量。"""
import threading
import pytest


@pytest.fixture(autouse=True)
def finish_writers(monkeypatch):
    yield
    for worker in threading.enumerate():
        if worker.name.startswith("content-"):
            worker.join(10)
            assert not worker.is_alive(), f"后台写入未结束 {worker.name}"

