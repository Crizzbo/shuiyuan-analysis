"""旧回归和新测试共享的项目内临时目录与账本注入。"""

import json
import unittest
from pathlib import Path
from datetime import datetime, timezone
from tempfile import TemporaryDirectory
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]


def require_local_files(*relative_paths: str) -> None:
    """用例依赖未纳入版本库的本机资料时，在用例开头声明。

    这些资料（真实公司的申报样例、公司档案索引、参考资料副本）只存在于日常使用的那份检出里。
    当前检出缺少时跳过用例并写明缺哪个文件，测试结果不随检出不同而报错；资料齐全时用例照常执行。
    """
    missing = [path for path in relative_paths if not (ROOT / path).exists()]
    if missing:
        raise unittest.SkipTest("依赖未纳入版本库的本机资料，当前检出缺少：" + "、".join(missing))


def project_temp(test, prefix):
    parent = ROOT / ".cache"
    parent.mkdir(exist_ok=True)
    directory = TemporaryDirectory(prefix=prefix, dir=parent)
    test.addCleanup(directory.cleanup)
    return Path(directory.name)


def archived_quote(directory: Path, ticker: str, price: float) -> str:
    """在项目内临时目录写一份最小归档行情文件，返回项目内相对路径。

    预测入账要求买入价引用归档行情文件且价格一致；测试用它代替正式行情归档。
    """
    path = Path(directory) / f"{ticker}_market_quote.json"
    payload = {"quotes": {ticker: {"ticker": ticker, "current_price": price, "is_valid": True}}}
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path.resolve().relative_to(ROOT).as_posix()


def isolated_facade_ledger(test, ledger):
    from financial_core.pipeline import canyon_linear_pipeline

    binding = patch.object(canyon_linear_pipeline, "PredictionLedger", return_value=ledger)
    binding.start()
    test.addCleanup(binding.stop)


def freeze_quote_clock(test, instant=None):
    """将门禁时钟固定到明确的时刻（默认是一个美股开市时间），避免运行日期改变业务夹具的时效判断。"""
    instant = instant or datetime(2026, 10, 16, 14, 5, tzinfo=timezone.utc)
    binding = patch("financial_core.engines.quote_freshness_gateway.datetime", wraps=datetime)
    clock = binding.start()
    clock.now.return_value = instant
    test.addCleanup(binding.stop)
    return instant
