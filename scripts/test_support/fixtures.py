"""旧回归和新测试共享的项目内临时目录与账本注入。"""

import json
from pathlib import Path
from datetime import datetime, timezone
from tempfile import TemporaryDirectory
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]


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


def freeze_quote_clock(test):
    """将门禁时钟固定到明确的美股开市时间，避免周末运行改变业务夹具。"""
    instant = datetime(2026, 10, 16, 14, 5, tzinfo=timezone.utc)
    binding = patch("financial_core.engines.quote_freshness_gateway.datetime", wraps=datetime)
    clock = binding.start()
    clock.now.return_value = instant
    test.addCleanup(binding.stop)
    return instant
