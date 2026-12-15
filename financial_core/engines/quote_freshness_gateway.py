"""行情时效性与时区/交易时段感知门禁网关 (Quote Freshness & Session Gateway).

遵循 Google Python 编程风格指南与《SPEC-11 云端无头每日行情与研报自动化调度流水线规格书》，
贯彻 2026-10-14 行情数据时效性与当日新鲜度强制核验硬约束：
1. 毫秒级时区感知 (UTC, EDT, EST, JST, CST) 与时间戳解析；
2. 交易时段状态识别：pre_market, regular_trading, after_hours, previous_close_baseline；
3. 超期阻断断路器：超 24 小时数据严禁充当盘中实时市价；
4. 规范化买方行情标签渲染 (例如: [2026-10-14 16:00 EDT 前收盘基准] $132.80)。
"""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math
import re
from typing import Optional, Tuple

from .exchange_calendar_engine import ExchangeCalendarEngine

try:
    import zoneinfo

    NYC_TZ = zoneinfo.ZoneInfo("America/New_York")
    TYO_TZ = zoneinfo.ZoneInfo("Asia/Tokyo")
    SHA_TZ = zoneinfo.ZoneInfo("Asia/Shanghai")
except Exception:
    NYC_TZ = None
    TYO_TZ = None
    SHA_TZ = None


_JP_ALNUM_CODE = re.compile(r"\d[0-9A-Z]{3}")


@dataclass(frozen=True)
class MarketSessionInfo:
    """动态判定的最新市场交易会话信息 (消除静态硬编码)."""
    market: str
    current_system_date: str
    trading_date: str
    session_status: str
    session_label_zh: str
    timestamp_iso: str
    formatted_label: str


@dataclass(frozen=True)
class QuoteVerificationResult:
    """行情时效核验结果数据类.

    Attributes:
        is_valid: 行情数据是否合法有效且未超期被阻断.
        is_fresh_today: 行情是否产生于当前交易日 (日期匹配).
        session_status: 交易时段状态标识代号 (pre_market, regular_trading, after_hours,
            previous_close_baseline, stale_blocked).
        formatted_label: 符合买方机构展示标准的去工程符号化富文本标签 (例如: $132.80
            [2026-10-14 16:00 EDT 前收盘基准]).
        age_hours: 采样时间距离当前基准时间的滞后小时数 (浮点数).
        message: 核验说明或超期阻断详细警示信息.
    """

    is_valid: bool
    is_fresh_today: bool
    session_status: str
    formatted_label: str
    age_hours: float
    message: str


class QuoteFreshnessGateway:
    """买方机构级行情时效性与交易时段门禁网关 (Google Python Style Guide 架构设计)."""

    MAX_STALENESS_HOURS: float = 24.0

    # 按东京时段报价的非数字代码（日经指数、日经波动率、美元兑日元）
    JP_SESSION_SYMBOLS = frozenset({"^N225", "^N225VI", "USDJPY"})

    @staticmethod
    def is_jp_stock_code(ticker: Optional[str]) -> bool:
        """是否为不带前后缀的东证股票代码：纯数字，或首位数字、其余含字母的新式四位代码（如 130A）。"""
        t = (ticker or "").strip().upper()
        return t.isdigit() or bool(_JP_ALNUM_CODE.fullmatch(t))

    @classmethod
    def market_of_ticker(cls, ticker: str) -> str:
        """标的所属交易时段：日股代码与东京时段报价的指数/汇率为 JP，其余为 US。

        日股代码为四位数字，或东证 2024 年起的新式代码（首位数字、其余含字母，如 130A）；美股代码不以数字开头。
        全系统判断“这个代码是日股还是美股”只用这一个函数，不要再各处写“是否纯数字”。
        """
        t = ticker.strip().upper()
        if t.startswith("TYO:"):
            return "JP"
        if t.endswith((".T", ".JP")):
            return "JP"
        return "JP" if (cls.is_jp_stock_code(t) or t in cls.JP_SESSION_SYMBOLS) else "US"

    @classmethod
    def listing_market(cls, ticker: Optional[str], market_hint: Optional[str] = None) -> str:
        """标的的上市地：JP（日股）/ CN（A 股）/ US（其余）。

        调用方已明确给出 JP 或 CN 时以其为准；否则按代码判断：六位数字、SH:/SZ: 前缀、.SS/.SZ 后缀为 A 股，
        其余交给 market_of_ticker 区分日股与美股。货币符号、注册地等凡是“按代码猜市场”的地方都走这里。
        """
        hint = (market_hint or "").strip().upper()
        if hint in ("JP", "CN"):
            return hint
        t = (ticker or "").strip().upper()
        if (t.isdigit() and len(t) == 6) or t.startswith(("SH:", "SZ:")) or t.endswith((".SS", ".SZ")):
            return "CN"
        return cls.market_of_ticker(t)

    @classmethod
    def currency_symbol(cls, ticker: Optional[str], market_hint: Optional[str] = None) -> str:
        """按上市地给出报价货币符号：日元、人民币为“¥”，其余为“$”。"""
        return "$" if cls.listing_market(ticker, market_hint) == "US" else "¥"

    @classmethod
    def get_current_system_date(cls, now_dt: Optional[datetime] = None) -> str:
        """纯函数动态获取系统权威当前日期 (YYYY-MM-DD)，彻底废除静态硬编码."""
        if now_dt is None:
            now_dt = datetime.now(timezone.utc)
        return now_dt.strftime("%Y-%m-%d")

    @classmethod
    def resolve_latest_market_session(
        cls,
        market: str = "US",
        now_dt: Optional[datetime] = None,
    ) -> MarketSessionInfo:
        """动态解析目标市场（美股 US / 日股 JP）最新交易日时段与有效基准时间戳.

        处理逻辑：
        1. 动态获取当前时间并转入交易所当地时区；
        2. 若当前为周末（周六/周日），自动回退至周五有效交易日收盘；
        3. 若为工作日开盘前，自动以上一工作日收盘价作为基准；
        4. 统一产出符合买方门禁契约的 ISO 时间戳与去工程符号化中文标签。
        """
        if now_dt is None:
            now_dt = datetime.now(timezone.utc)
        elif now_dt.tzinfo is None:
            now_dt = now_dt.replace(tzinfo=timezone.utc)

        current_sys_date = cls.get_current_system_date(now_dt)
        orig_tz = "EDT" if market == "US" else ("JST" if market == "JP" else "UTC")
        market_tz = cls._get_market_tz(market, orig_tz)
        local_now = now_dt.astimezone(market_tz)

        weekday = local_now.weekday()  # 0=Monday, 4=Friday, 5=Saturday, 6=Sunday
        local_hour = local_now.hour + local_now.minute / 60.0

        if market == "US":
            # 美股收盘时间为 16:00 EDT
            if weekday == 5:  # 周六 -> 对应周五收盘
                days_back = 1
                trading_dt = local_now - timedelta(days=days_back)
                trading_dt = trading_dt.replace(hour=16, minute=0, second=0, microsecond=0)
                session_status = "previous_close_baseline"
                session_zh = "前收盘基准"
            elif weekday == 6:  # 周日 -> 对应周五收盘
                days_back = 2
                trading_dt = local_now - timedelta(days=days_back)
                trading_dt = trading_dt.replace(hour=16, minute=0, second=0, microsecond=0)
                session_status = "previous_close_baseline"
                session_zh = "前收盘基准"
            elif local_hour < 9.5:  # 工作日开盘前
                days_back = 3 if weekday == 0 else 1
                trading_dt = local_now - timedelta(days=days_back)
                trading_dt = trading_dt.replace(hour=16, minute=0, second=0, microsecond=0)
                session_status = "previous_close_baseline"
                session_zh = "前收盘基准"
            elif local_hour <= 16.0:  # 盘中
                trading_dt = local_now
                session_status = "regular_trading"
                session_zh = "盘中现价"
            elif local_hour <= 20.0:  # 盘后
                trading_dt = local_now
                session_status = "after_hours"
                session_zh = "盘后基准"
            else:  # 当日夜间
                trading_dt = local_now.replace(hour=16, minute=0, second=0, microsecond=0)
                session_status = "previous_close_baseline"
                session_zh = "前收盘基准"

            tz_str = "EDT" if (local_now.dst() and local_now.dst().total_seconds() != 0) else "EST"
            trading_date_str = trading_dt.strftime("%Y-%m-%d")
            time_label = f"{trading_date_str} {trading_dt.strftime('%H:%M')} {tz_str} {session_zh}"
            iso_ts = trading_dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")

        elif market == "JP":
            # 东京市场收盘时间为 15:30 JST
            if weekday == 5:  # 周六 -> 对应周五收盘
                days_back = 1
                trading_dt = local_now - timedelta(days=days_back)
                trading_dt = trading_dt.replace(hour=15, minute=30, second=0, microsecond=0)
                session_status = "previous_close_baseline"
                session_zh = "收盘基准"
            elif weekday == 6:  # 周日 -> 对应周五收盘
                days_back = 2
                trading_dt = local_now - timedelta(days=days_back)
                trading_dt = trading_dt.replace(hour=15, minute=30, second=0, microsecond=0)
                session_status = "previous_close_baseline"
                session_zh = "收盘基准"
            elif local_hour < 9.0:  # 工作日开盘前
                days_back = 3 if weekday == 0 else 1
                trading_dt = local_now - timedelta(days=days_back)
                trading_dt = trading_dt.replace(hour=15, minute=30, second=0, microsecond=0)
                session_status = "previous_close_baseline"
                session_zh = "收盘基准"
            elif (9.0 <= local_hour <= 11.5) or (12.5 <= local_hour <= 15.5):
                trading_dt = local_now
                session_status = "regular_trading"
                session_zh = "盘中现价"
            elif 11.5 < local_hour < 12.5:
                trading_dt = local_now
                session_status = "lunch_break"
                session_zh = "午间休市"
            elif 15.5 < local_hour <= 17.0:
                trading_dt = local_now
                session_status = "after_hours"
                session_zh = "盘后基准"
            else:
                trading_dt = local_now.replace(hour=15, minute=30, second=0, microsecond=0)
                session_status = "previous_close_baseline"
                session_zh = "收盘基准"

            trading_date_str = trading_dt.strftime("%Y-%m-%d")
            time_label = f"{trading_date_str} {trading_dt.strftime('%H:%M')} JST {session_zh}"
            iso_ts = trading_dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")

        else:
            trading_date_str = local_now.strftime("%Y-%m-%d")
            time_label = f"{trading_date_str} {local_now.strftime('%H:%M')} UTC 基准"
            iso_ts = local_now.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
            session_status = "previous_close_baseline"
            session_zh = "前收盘基准"

        return MarketSessionInfo(
            market=market,
            current_system_date=current_sys_date,
            trading_date=trading_date_str,
            session_status=session_status,
            session_label_zh=session_zh,
            timestamp_iso=iso_ts,
            formatted_label=time_label,
        )

    @classmethod
    def parse_iso_or_tz_timestamp(cls, timestamp_str: str) -> Tuple[datetime, str]:
        """解析多时区时间戳字符串，返回带有时区信息的 UTC datetime 及原始时区标签.

        Args:
            timestamp_str: 待解析的时间戳字符串 (如 '2026-10-15 16:00 EDT' 或
                '2026-10-15T20:00:00Z').

        Returns:
            Tuple[datetime, str]: (UTC 对应 aware datetime, 原始时区标签字符串).

        Raises:
            ValueError: 当时间戳格式无法被任何已知规则解析时抛出.
        """
        clean_str = timestamp_str.strip()
        tz_label = "UTC"

        match_tz = re.search(r"\b(EDT|EST|JST|CST|UTC|GMT)\b", clean_str)
        if match_tz:
            tz_label = match_tz.group(1)
            time_part = re.sub(r"\b(EDT|EST|JST|CST|UTC|GMT)\b", "", clean_str).strip()

            dt_naive = None
            known_formats = (
                "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%d %H:%M",
                "%Y-%m-%dT%H:%M:%S",
                "%Y-%m-%dT%H:%M",
            )
            for fmt in known_formats:
                try:
                    dt_naive = datetime.strptime(time_part, fmt)
                    break
                except ValueError:
                    continue

            if dt_naive is None:
                dt_naive = datetime.fromisoformat(time_part)

            offset_hours = 0
            if tz_label == "EDT":
                offset_hours = -4
            elif tz_label == "EST":
                offset_hours = -5
            elif tz_label == "JST":
                offset_hours = 9
            elif tz_label == "CST":
                offset_hours = 8

            tz = timezone(timedelta(hours=offset_hours))
            dt_aware = dt_naive.replace(tzinfo=tz)
            return dt_aware.astimezone(timezone.utc), tz_label

        # 检查是否包含显式时区（如 Z 或 +00:00, -04:00）
        if not (clean_str.endswith("Z") or re.search(r"[+-]\d{2}:?\d{2}$", clean_str)):
            raise ValueError(f"时间戳缺少明确时区标识: {timestamp_str}")

        iso_formatted = clean_str.replace("Z", "+00:00")
        dt_aware = datetime.fromisoformat(iso_formatted)
        if dt_aware.tzinfo is None:
            raise ValueError(f"时间戳未包含有效时区信息: {timestamp_str}")
        return dt_aware.astimezone(timezone.utc), "UTC"

    @classmethod
    def _get_market_tz(cls, market: str, orig_tz: str) -> timezone:
        """获取市场所在交易所当地时区 (私有辅助方法)."""
        if market == "US":
            if NYC_TZ:
                return NYC_TZ
            offset = -5 if orig_tz == "EST" else -4
            return timezone(timedelta(hours=offset))
        if market == "JP":
            return TYO_TZ or timezone(timedelta(hours=9))
        if market == "CN":
            return SHA_TZ or timezone(timedelta(hours=8))
        return timezone.utc

    @classmethod
    def verify_quote(
        cls,
        price: float,
        currency: str,
        quote_timestamp: str,
        market: str = "US",
        current_time_iso: Optional[str] = None,
        max_staleness_hours: Optional[float] = None,
    ) -> QuoteVerificationResult:
        """【时效硬约束】全面核验行情时效性与所在市场交易时段状态.

        Args:
            price: 标的证券报价金额 (如 132.80).
            currency: 货币符号 (如 '$' 或 '¥').
            quote_timestamp: 原始行情采样时间戳 (如 '2026-10-15 16:00 EDT').
            market: 标的所属交易市场代码，支持 'US', 'JP', 'CN' (默认 'US').
            current_time_iso: 当前基准时间戳 (ISO 格式，留空则自动取当前 UTC 时间).
            max_staleness_hours: 允许的最大滞后小时数 (默认取类属性 MAX_STALENESS_HOURS
                24.0h).

        Returns:
            QuoteVerificationResult 结构化核验结果.

        Raises:
            ValueError: 当价格非法 (<= 0 或 NaN/Inf) 或时间戳无时区时抛出.
        """
        # 1. 严格价格数值校验 (拒绝 <= 0, NaN, Inf)
        if isinstance(price, bool) or not isinstance(price, (int, float)) or not math.isfinite(price) or price <= 0:
            raise ValueError(f"非法价格输入: {price}")

        if current_time_iso:
            now_dt = datetime.fromisoformat(current_time_iso.replace("Z", "+00:00"))
        else:
            now_dt = datetime.now(timezone.utc)
        if now_dt.tzinfo is None:
            now_dt = now_dt.replace(tzinfo=timezone.utc)

        try:
            q_dt_utc, orig_tz = cls.parse_iso_or_tz_timestamp(quote_timestamp)
        except Exception as err:
            return QuoteVerificationResult(
                is_valid=False,
                is_fresh_today=False,
                session_status="invalid_timestamp",
                formatted_label=f"{currency}{price:.2f} (时间戳格式非法)",
                age_hours=999.0,
                message=f"时间戳解析失败: {err}",
            )

        age_seconds = (now_dt - q_dt_utc).total_seconds()
        # 未来行情硬阻断 (超前 60 秒以上)
        if age_seconds < -60.0:
            return QuoteVerificationResult(
                is_valid=False,
                is_fresh_today=False,
                session_status="future_quote_blocked",
                formatted_label=f"【阻断】{currency}{price:.2f} [未来时间戳阻断]",
                age_hours=age_seconds / 3600.0,
                message=f"行情时间戳早于当前系统基准时间 (未来时间 {abs(age_seconds)/60:.1f} 分钟)，已被安全阻断！",
            )

        age_hours = max(0.0, age_seconds / 3600.0)

        market_tz = cls._get_market_tz(market, orig_tz)
        q_local = q_dt_utc.astimezone(market_tz)
        now_local = now_dt.astimezone(market_tz)
        # 交易日以交易所当地日期为准，纽约盘后可能跨越 UTC 零点。
        is_today = q_local.date() == now_local.date()

        session_status = cls._determine_session_status(
            q_dt_utc=q_dt_utc,
            is_today=is_today,
            market=market,
            orig_tz=orig_tz,
            now_dt_utc=now_dt,
        )

        # 动态判定允许的最大滞后时间：
        # 1. 仅当当前处于周末或周一开盘前，且行情来自于周五（最近交易日）时，允许放宽至 96 小时 (周五收盘到周一盘前)；
        # 2. 若交易所日历认定行情当地日期 >= 当前权威最近已完成交易日（如感恩节/法定假日休市期间的前收盘），放宽至 120 小时；
        # 3. 其它情况（如周中交易日或更早的历史报价），坚决执行 24 小时硬门禁。
        if max_staleness_hours is not None:
            limit_hours = max_staleness_hours
        else:
            is_weekend_session = (now_local.weekday() in (5, 6)) or (now_local.weekday() == 0 and now_local.hour < 9)
            is_friday_quote = (q_local.weekday() == 4)
            limit_hours = cls.MAX_STALENESS_HOURS
            if is_weekend_session and is_friday_quote:
                limit_hours = 96.0
            elif market.upper() in ("US", "JP"):
                target_day = ExchangeCalendarEngine.resolve_target_trading_day(market, now_dt)
                if q_local.date() >= target_day:
                    limit_hours = 120.0

        if not math.isfinite(limit_hours) or limit_hours <= 0:
            raise ValueError("行情最大滞后时长必须为有限正数")

        # 超过有效时效上限硬阻断
        if age_hours > limit_hours:
            return QuoteVerificationResult(
                is_valid=False,
                is_fresh_today=False,
                session_status="stale_blocked",
                formatted_label=f"【阻断】{currency}{price:.2f} [超期 {age_hours:.1f}h]",
                age_hours=age_hours,
                message=(
                    f"【严重超期阻断】行情数据滞后 {age_hours:.1f} 小时 "
                    f"(阈值 {limit_hours:.0f}h)，严禁冒充实时市价！"
                ),
            )

        # 同一自然日内进入新的交易时段后，旧时段报价只能作为历史基准。
        if session_status == "previous_close_baseline":
            is_today = False

        status_zh_map = {
            "pre_market": "盘前最新",
            "regular_trading": "盘中现价",
            "lunch_break": "午间休市",
            "after_hours": "盘后基准",
            "previous_close_baseline": "前收盘基准",
        }
        status_zh = status_zh_map.get(session_status, "前收盘基准")
        formatted_label = (
            f"{currency}{price:,.2f} [{quote_timestamp.strip()} {status_zh}]"
        )

        return QuoteVerificationResult(
            is_valid=True,
            is_fresh_today=is_today,
            session_status=session_status,
            formatted_label=formatted_label,
            age_hours=age_hours,
            message=f"时效核验通过 ({status_zh}, 采样于 {age_hours:.1f} 小时前)",
        )

    # 某一时刻不在任何交易时段内（夜间、凌晨）。只在内部判断用，不作为报价状态对外输出
    _SESSION_CLOSED = "closed"

    @classmethod
    def _clock_session(cls, local_dt: datetime, market: str) -> str:
        """某一时刻（交易所当地时间）处在哪个交易时段；不在任何时段内返回 _SESSION_CLOSED。

        “已闭市”单独用一个值表示，不与报价状态“前收盘基准”共用：两者混用时，
        收盘后的夜间会被当成“没有进入新时段”，当天的盘中报价就一直标成盘中。
        """
        h = local_dt.hour + local_dt.minute / 60.0

        if market == "US":
            close_clock = ExchangeCalendarEngine.regular_close_clock(market, local_dt.date())
            close_hour = close_clock // 100 + (close_clock % 100) / 60
            if 4.0 <= h < 9.5:
                return "pre_market"
            if 9.5 <= h <= close_hour:
                return "regular_trading"
            if close_hour < h <= 20.0:
                return "after_hours"
            return cls._SESSION_CLOSED

        if market == "JP":
            # 东京市场：9:00~11:30 早盘，11:30~12:30 午休，12:30~15:30 午盘，15:30~17:00 盘后
            if 11.5 < h < 12.5:
                return "lunch_break"
            if 8.0 <= h < 9.0:
                return "pre_market"
            if (9.0 <= h <= 11.5) or (12.5 <= h <= 15.5):
                return "regular_trading"
            if 15.5 < h <= 17.0:
                return "after_hours"
            return cls._SESSION_CLOSED

        if market == "CN":
            if 11.5 < h < 13.0:
                return "lunch_break"
            if 9.0 <= h < 9.5:
                return "pre_market"
            if (9.5 <= h <= 11.5) or (13.0 <= h <= 15.0):
                return "regular_trading"
            if 15.0 < h <= 15.5:
                return "after_hours"
            return cls._SESSION_CLOSED

        return cls._SESSION_CLOSED

    @classmethod
    def _determine_session_status(
        cls,
        q_dt_utc: datetime,
        is_today: bool,
        market: str,
        orig_tz: str,
        now_dt_utc: Optional[datetime] = None,
    ) -> str:
        """判定一笔报价现在应标注的时段状态 (私有辅助方法).

        以下情况一律是前收盘基准：报价不是交易所当地今天的；报价落在周末；采样时刻不在任何交易时段内；
        报价所在的时段已经结束——现在处在另一个时段，或者已经闭市。
        其余情况返回报价采样时所处的时段（盘前、盘中、午间休市、盘后）。
        """
        if not is_today:
            return "previous_close_baseline"

        market_tz = cls._get_market_tz(market, orig_tz)
        q_local = q_dt_utc.astimezone(market_tz)

        if q_local.weekday() >= 5:
            return "previous_close_baseline"

        quote_session = cls._clock_session(q_local, market)
        if quote_session == cls._SESSION_CLOSED:
            return "previous_close_baseline"

        if now_dt_utc is not None:
            now_local = now_dt_utc.astimezone(market_tz)
            # 报价所在的时段已经过去（进入下一时段或已闭市），旧时段的报价只能作为收盘基准
            if now_local > q_local and cls._clock_session(now_local, market) != quote_session:
                return "previous_close_baseline"

        return quote_session
