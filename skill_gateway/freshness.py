"""时效性与交易时段硬核验门禁 (Quote Freshness & Session Gatekeeper).

解决工程整改清单 Task 05 & Task 06:
1. 真实解析行情时间戳与时区 (涵盖美股 America/New_York、A股 Asia/Shanghai、日股 Asia/Tokyo);
2. 自动处理美股夏令时 (EDT/EST) 与日历交易日/周末;
3. 严禁未来时间、旧日缓存获得实时徽标;
4. 超过 20 分钟延迟强制降级为 DELAYED_QUOTE;
5. 封装不可拆分的不可变 QuoteSnapshot 报价对象，全链路共用同一检验凭据。
"""

from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from typing import Optional, Dict, Any, Tuple
import re
from zoneinfo import ZoneInfo

from financial_core.engines.exchange_calendar_engine import ExchangeCalendarEngine


@dataclass(frozen=True)
class QuoteSnapshot:
    """不可拆分的不可变行情报价凭证 (Immutable Quote Snapshot)."""
    ticker: str
    price: float
    currency: str                          # USD, CNY, JPY
    quote_timestamp_str: str               # 原始入参时间戳文本
    market: str                            # US, CN, JP
    market_session: str                    # regular_trading, pre_market, after_hours, closed
    is_live: bool                          # 是否为可采信的盘中实时行情
    freshness_grade: str                   # LIVE_REALTIME, DELAYED_QUOTE, PREVIOUS_CLOSE, STALE_EXPIRED, INVALID_FUTURE_TIME, INVALID_FORMAT
    delay_minutes: Optional[float]         # 较当前时刻的延迟分钟数
    as_of_local_time: str                  # 交易所当地规范化时间 (YYYY-MM-DD HH:MM:SS TZ)
    display_badge: str                     # 前端徽标
    session_notice: str                    # 时效与时段强制披露说明

    @property
    def is_live_session(self) -> bool:
        """向后兼容属性：是否为盘中实时时段."""
        return self.is_live


# 向后兼容别名
FreshnessAudit = QuoteSnapshot


class QuoteFreshnessVerifier:
    """买方级行情时效性与时区核验器."""

    # 可以成交的时段；午间休市、夜间、周末、休市日都归为闭市。时段由交易所日历判断，这里不写时刻
    TRADABLE_PHASES = ("PRE_MARKET", "REGULAR_TRADING", "AFTER_HOURS")

    CURRENCY_SYMBOLS = {
        "USD": "$",
        "CNY": "¥",
        "JPY": "¥",
    }

    @classmethod
    def infer_market(cls, ticker: str, market_hint: Optional[str] = None) -> Tuple[str, str]:
        """根据标的代码推断市场归属与基准币种."""
        if market_hint and ExchangeCalendarEngine.has_market(market_hint):
            m = market_hint.upper()
            curr = "USD" if m == "US" else ("CNY" if m == "CN" else "JPY")
            return m, curr

        t = ticker.strip().upper()
        if t.isdigit() and len(t) == 6:
            return "CN", "CNY"
        elif t.isdigit() and len(t) == 4:
            return "JP", "JPY"
        elif t.startswith("TYO:") or t.endswith(".T"):
            return "JP", "JPY"
        elif t.startswith("SH:") or t.startswith("SZ:") or t.endswith(".SS") or t.endswith(".SZ"):
            return "CN", "CNY"
        return "US", "USD"

    @classmethod
    def parse_timestamp_with_tz(
        cls, ts_str: str, default_tz: ZoneInfo
    ) -> Optional[datetime]:
        """解析多样化时间戳并统一绑定目标时区."""
        s = ts_str.strip()
        # 1. 尝试 ISO 格式
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                return dt.replace(tzinfo=default_tz)
            return dt.astimezone(default_tz)
        except Exception:
            pass

        # 2. 尝试标准 "YYYY-MM-DD HH:MM:SS TZ" 格式
        # 常见时区名映射
        tz_aliases = {
            "EDT": ZoneInfo("America/New_York"),
            "EST": ZoneInfo("America/New_York"),
            "CST": ZoneInfo("Asia/Shanghai"),
            "JST": ZoneInfo("Asia/Tokyo"),
            "UTC": timezone.utc,
        }
        for alias, tz_obj in tz_aliases.items():
            if s.endswith(f" {alias}"):
                base_str = s[:-len(alias)-1].strip()
                for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M:%S"):
                    try:
                        naive = datetime.strptime(base_str, fmt)
                        return naive.replace(tzinfo=tz_obj).astimezone(default_tz)
                    except ValueError:
                        continue

        # 3. 朴素格式 (假定为交易所当地时区)
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%Y/%m/%d %H:%M:%S"):
            try:
                naive = datetime.strptime(s, fmt)
                return naive.replace(tzinfo=default_tz)
            except ValueError:
                continue

        return None

    @classmethod
    def verify_quote(
        cls,
        quote_timestamp: str,
        market_session: str = "closed",
        ticker: str = "BENCHMARK",
        price: float = 0.0,
        clock_override: Optional[datetime] = None,
    ) -> QuoteSnapshot:
        """向后兼容的便捷核验入口."""
        return cls.verify_and_build_snapshot(
            ticker=ticker,
            price=price,
            quote_timestamp_str=quote_timestamp,
            market_session=market_session,
            clock_override=clock_override,
        )

    @classmethod
    def get_actual_market_session(cls, market: str, moment: datetime) -> Tuple[str, str]:
        """某一时刻该市场的真实交易时段，由交易所日历作答（节假日、提前收盘日、夏令时都以日历为准）.

        Returns:
            (session_type, reason_desc)
            session_type 可取: 'regular_trading', 'pre_market', 'after_hours', 'closed'
        """
        status = ExchangeCalendarEngine.get_session_status(market, moment)
        name = ExchangeCalendarEngine.market_hours(market)["name_zh"]
        session = status.session_phase.lower() if status.session_phase in cls.TRADABLE_PHASES else "closed"
        return session, f"{name}{status.session_label_zh}（交易所当地时间 {status.local_time_str}）"

    @classmethod
    def verify_and_build_snapshot(
        cls,
        ticker: str,
        price: float,
        quote_timestamp_str: str,
        market_session: str = "closed",
        market_hint: Optional[str] = None,
        clock_override: Optional[datetime] = None,
    ) -> QuoteSnapshot:
        """核心方法：严格核验并构建不可变的行情凭据 (QuoteSnapshot)."""
        market, currency = cls.infer_market(ticker, market_hint)
        tz = ExchangeCalendarEngine.get_market_tz(market)

        # 当前时刻 (允许注入模拟时钟用于单元测试)
        now_dt = clock_override or datetime.now(timezone.utc)
        if now_dt.tzinfo is None:
            now_dt = now_dt.replace(tzinfo=timezone.utc)
        now_local = now_dt.astimezone(tz)

        parsed_quote_dt = cls.parse_timestamp_with_tz(quote_timestamp_str, tz)
        session_clean = market_session.lower().strip()

        # 异常 1: 时间格式无法解析
        if parsed_quote_dt is None:
            return QuoteSnapshot(
                ticker=ticker,
                price=price,
                currency=currency,
                quote_timestamp_str=quote_timestamp_str,
                market=market,
                market_session=market_session,
                is_live=False,
                freshness_grade="INVALID_FORMAT",
                delay_minutes=None,
                as_of_local_time=quote_timestamp_str,
                display_badge="【时间非法·阻断实时】",
                session_notice=f"致命错误：行情时间戳 '{quote_timestamp_str}' 格式无法解析，已阻断作为实时现价！",
            )

        # 异常 2: 未来时间穿越 (超过当前时钟 5 分钟容差)
        diff_seconds = (now_local - parsed_quote_dt).total_seconds()
        if diff_seconds < -300:
            return QuoteSnapshot(
                ticker=ticker,
                price=price,
                currency=currency,
                quote_timestamp_str=quote_timestamp_str,
                market=market,
                market_session=market_session,
                is_live=False,
                freshness_grade="INVALID_FUTURE_TIME",
                delay_minutes=round(diff_seconds / 60.0, 1),
                as_of_local_time=parsed_quote_dt.strftime("%Y-%m-%d %H:%M:%S %Z"),
                display_badge="【时钟穿越·未来时间】",
                session_notice=f"致命安全报警：行情时间戳处于未来 ({quote_timestamp_str} > 当前 {now_local.strftime('%Y-%m-%d %H:%M:%S %Z')})，已阻断！",
            )

        delay_mins = max(0.0, diff_seconds / 60.0)
        is_same_day = (parsed_quote_dt.date() == now_local.date())
        is_weekend = (now_local.weekday() in (5, 6))

        # 行情采样时刻与此刻各自所处的时段，都由交易所日历作答
        actual_quote_session, actual_quote_reason = cls.get_actual_market_session(market, parsed_quote_dt)
        actual_now_session, actual_now_reason = cls.get_actual_market_session(market, now_local)

        # 判定 1: 非同一交易日或周末 -> 严格为前收盘基准
        if not is_same_day or is_weekend:
            badge = "【前收盘基准·休市】"
            notice = (
                f"时效说明：行情时间戳为 {parsed_quote_dt.strftime('%Y-%m-%d %H:%M:%S %Z')}，"
                f"早于当前交易时段或当前为休市（周末/夜间）。本分析严格基于前一交易日收盘价基准，"
                f"已阻断将历史旧缓存包装成盘中最新价误导决策。"
            )
            return QuoteSnapshot(
                ticker=ticker,
                price=price,
                currency=currency,
                quote_timestamp_str=quote_timestamp_str,
                market=market,
                market_session="closed",
                is_live=False,
                freshness_grade="PREVIOUS_CLOSE",
                delay_minutes=round(delay_mins, 1),
                as_of_local_time=parsed_quote_dt.strftime("%Y-%m-%d %H:%M:%S %Z"),
                display_badge=badge,
                session_notice=notice,
            )

        # 判定 2: 时间戳自身处于闭市时段 (例如凌晨3点宣称常规交易) -> 刚性纠偏为闭市
        if actual_quote_session == "closed":
            badge = "【前收盘基准·休市】"
            notice = (
                f"时效与营业钟点纠偏：行情时间戳 {parsed_quote_dt.strftime('%Y-%m-%d %H:%M:%S %Z')} "
                f"处于 {actual_quote_reason}。交易所实际处于休市状态，入参声称的常规交易时段不成立，"
                f"系统已自动纠偏并以收盘结算价格基准开展分析。"
            )
            return QuoteSnapshot(
                ticker=ticker,
                price=price,
                currency=currency,
                quote_timestamp_str=quote_timestamp_str,
                market=market,
                market_session="closed",
                is_live=False,
                freshness_grade="PREVIOUS_CLOSE",
                delay_minutes=round(delay_mins, 1),
                as_of_local_time=parsed_quote_dt.strftime("%Y-%m-%d %H:%M:%S %Z"),
                display_badge=badge,
                session_notice=notice,
            )

        # 判定 3: 行情所在的时段已经结束（此刻处在另一时段或已闭市）-> 只能作为收盘基准。
        # 收盘整点的报价属于盘中；收盘之后再看到它，它就是当日收盘价，不是延迟的盘中行情
        if actual_now_session != actual_quote_session:
            return QuoteSnapshot(
                ticker=ticker,
                price=price,
                currency=currency,
                quote_timestamp_str=quote_timestamp_str,
                market=market,
                market_session="closed",
                is_live=False,
                freshness_grade="PREVIOUS_CLOSE",
                delay_minutes=round(delay_mins, 1),
                as_of_local_time=parsed_quote_dt.strftime("%Y-%m-%d %H:%M:%S %Z"),
                display_badge="【前收盘基准·时段已结束】",
                session_notice=(
                    f"时效说明：行情时间戳 {parsed_quote_dt.strftime('%Y-%m-%d %H:%M:%S %Z')} 采自{actual_quote_reason}，"
                    f"此刻为{actual_now_reason}，该时段已经结束。本分析以这笔报价作为收盘基准，不作为实时行情。"
                ),
            )

        # 判定 4: 行情与此刻同处一个可成交的时段 (盘中常规、盘前、盘后)
        effective_session = actual_quote_session
        if delay_mins <= 20.0:
            sess_label = {
                "regular_trading": "盘中常规交易",
                "pre_market": "盘前交易",
                "after_hours": "盘后交易",
            }.get(effective_session, effective_session)
            badge = f"【实时行情·{sess_label}】"
            notice = f"行情核验通过：时间戳 {parsed_quote_dt.strftime('%Y-%m-%d %H:%M:%S %Z')}，处于 {sess_label} ({actual_quote_reason})，延迟 {delay_mins:.1f} 分钟。"
            return QuoteSnapshot(
                ticker=ticker,
                price=price,
                currency=currency,
                quote_timestamp_str=quote_timestamp_str,
                market=market,
                market_session=effective_session,
                is_live=True,
                freshness_grade="LIVE_REALTIME",
                delay_minutes=round(delay_mins, 1),
                as_of_local_time=parsed_quote_dt.strftime("%Y-%m-%d %H:%M:%S %Z"),
                display_badge=badge,
                session_notice=notice,
            )
        else:
            # 超过20分钟延迟行情
            badge = f"【延迟行情·延迟{int(delay_mins)}分】"
            notice = (
                f"行情提示：时间戳 {parsed_quote_dt.strftime('%Y-%m-%d %H:%M:%S %Z')}，"
                f"较当前时刻已延迟 {delay_mins:.1f} 分钟，交易决策请注意盘中波动拉开的时差。"
            )
            return QuoteSnapshot(
                ticker=ticker,
                price=price,
                currency=currency,
                quote_timestamp_str=quote_timestamp_str,
                market=market,
                market_session=effective_session,
                is_live=False,
                freshness_grade="DELAYED_QUOTE",
                delay_minutes=round(delay_mins, 1),
                as_of_local_time=parsed_quote_dt.strftime("%Y-%m-%d %H:%M:%S %Z"),
                display_badge=badge,
                session_notice=notice,
            )
