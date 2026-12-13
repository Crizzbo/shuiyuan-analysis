"""行情时效测试用的固定时钟。

行情时效门禁、交易日历和终端报价读取都会读取“当前时间”。测试若直接用真实时钟，
本地归档行情会随日期推移自动变成“过期”，同一份代码今天通过、过几天就失败。
本模块只在行情核验链路涉及的模块里把 datetime.now() 固定到指定时刻，不引入第三方依赖。

用法：在依赖本地行情归档的 TestCase 类上加 @pinned_to_quote_archive，
整个类（含 setUpClass 里创建的服务）都运行在“最新行情批次之后 10 分钟”。
"""

from contextlib import ExitStack, contextmanager
from datetime import datetime, timedelta, timezone
import importlib
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from typing import Iterator, Optional
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
RAW_QUOTE_DIR = ROOT / "data" / "google-finance" / "raw"

# 行情核验链路中读取当前时间的模块（均以 `from datetime import datetime` 方式引用）
CLOCK_MODULES = (
    "financial_core.engines.quote_freshness_gateway",
    "financial_core.engines.exchange_calendar_engine",
    "financial_reporting.terminal_mixins._quotes_ohlcv_mixin",
    "financial_reporting.terminal_mixins._common",
    "financial_reporting.data_collection_gateway",
    "finance_tools.governance_and_pipeline.data_readiness_tracker",
    "finance_tools.governance_and_pipeline.market_quote_verifier",
)


def _frozen_datetime_class(instant: datetime) -> type:
    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz: Optional[timezone] = None) -> datetime:  # type: ignore[override]
            return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)

        @classmethod
        def utcnow(cls) -> datetime:  # type: ignore[override]
            return instant.astimezone(timezone.utc).replace(tzinfo=None)

    return FrozenDateTime


@contextmanager
def frozen_market_clock(instant_iso: str) -> Iterator[datetime]:
    """在行情核验链路中把“当前时间”固定为 instant_iso（UTC ISO 字符串）。

    同时把 25 模型核算结果改读写项目 .cache 下的临时目录：既不读到真实时钟下的旧结果，
    也不把固定时钟下的结果写回 data/indicators。
    """
    instant = datetime.fromisoformat(instant_iso.replace("Z", "+00:00")).astimezone(timezone.utc)
    frozen_cls = _frozen_datetime_class(instant)
    with ExitStack() as stack:
        for name in CLOCK_MODULES:
            stack.enter_context(patch.object(importlib.import_module(name), "datetime", frozen_cls))
        cache_parent = ROOT / ".cache"
        cache_parent.mkdir(exist_ok=True)
        suite_cache = Path(stack.enter_context(TemporaryDirectory(prefix="frozen-suite-", dir=cache_parent)))
        stack.enter_context(patch(
            "financial_reporting.comprehensive_finance_suite.suite_cache_dir",
            lambda _data_dir: suite_cache,
        ))
        yield instant


_BATCH_NAME = re.compile(r"^(\d{8}T\d{6})_")

# 采集范围外股票（EXR、CAH、PTC、CLMB、7309 等）的日线停在 2026-11-27，之后不再更新。
# 依赖它们的用例固定到这批归档之后：那一刻它们仍是前一交易日收盘价，可通过时效核验。
OUT_OF_UNIVERSE_BATCH = "20261130T124906"


def latest_quote_batch_instant(
    raw_quote_dir: Path = RAW_QUOTE_DIR, settle_minutes: int = 10, batch: Optional[str] = None
) -> Optional[str]:
    """本地行情归档批次时间 + settle_minutes，作为测试的固定“当前时间”。

    batch 为空时取最新一批：之后采集到新行情，基准随之前移，不会因时间流逝变“过期”。
    batch 指定某个历史批次（如 "20261130T124906"）时固定到那一刻：归档只追加不删改，
    该时点能看到的数据永远不变；读取端会跳过晚于“当前时间”的批次，结果可长期复现。
    指定批次或任何归档都不存在时返回 None。
    """
    stamps = {m.group(1) for p in Path(raw_quote_dir).glob("*_market_quote.json") if (m := _BATCH_NAME.match(p.name))}
    if not stamps or (batch is not None and batch not in stamps):
        return None
    chosen = batch or max(stamps)
    instant = datetime.strptime(chosen, "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc)
    return (instant + timedelta(minutes=settle_minutes)).isoformat().replace("+00:00", "Z")


def pinned_to_quote_archive(cls: Optional[type] = None, *, batch: Optional[str] = None):
    """TestCase 类装饰器：整类运行在某一批行情归档之后 10 分钟。

    这些用例验证的是估值/报价逻辑本身，不应因为距离上次采集过了几天、
    行情被时效门禁判为过期（正确行为）而失败。
    - @pinned_to_quote_archive：固定到最新一批；
    - @pinned_to_quote_archive(batch="20261130T124906")：固定到指定历史批次，
      用于依赖“采集范围外、不再更新”的股票（日线停在旧日期）的用例。
    无对应归档时整类跳过。
    """
    if cls is None:
        return lambda klass: _pin_class(klass, batch)
    return _pin_class(cls, batch)


def _pin_class(cls: type, batch: Optional[str]) -> type:
    original_setup = cls.setUpClass
    original_teardown = cls.tearDownClass

    def setUpClass(klass) -> None:
        instant = latest_quote_batch_instant(batch=batch)
        if instant is None:
            raise unittest.SkipTest(f"本地无行情归档{('批次 ' + batch) if batch else ''}，跳过依赖行情的用例")
        stack = ExitStack()
        stack.enter_context(frozen_market_clock(instant))
        klass._frozen_clock_stack = stack
        try:
            original_setup.__func__(klass)
        except BaseException:
            stack.close()
            raise

    def tearDownClass(klass) -> None:
        try:
            original_teardown.__func__(klass)
        finally:
            klass._frozen_clock_stack.close()

    cls.setUpClass = classmethod(setUpClass)
    cls.tearDownClass = classmethod(tearDownClass)
    return cls
