# -*- coding: utf-8 -*-
"""水源分析终端领域 Mixin 公共常量与边界工具函数."""

from __future__ import annotations

from datetime import date, datetime, time, timezone
import email.utils
import json
import math
from pathlib import Path
from statistics import stdev
import sys
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines.market_calibration_math import ols_beta  # noqa: E402

PIPELINE_STATES = (
    "IDLE",
    "QUEUED",
    "RUNNING",
    "STOPPING",
    "STOPPED",
    "SUCCESS",
    "FAILED",
    "PARTIAL_SUCCESS",
)

US_INDEX_TICKERS = ("SPY", "QQQ", "DIA", "SMH", "^VIX", "^TNX", "DXY")
JP_INDEX_TICKERS = ("1306", "^N225VI", "USDJPY")
JP_CORE_EQUITIES = ("8035", "6857", "9984")

# deprecated（2026-12-07）：已无代码读取。页面公司名统一查 finance_tools/governance_and_pipeline/company_names.py，
# 名称在 config/company_names.json 维护。本表待用户确认后删除，不要再新增引用。
TICKER_ZH_FALLBACK: Dict[str, str] = {
    "SPY": "标普500指数 ETF",
    "QQQ": "纳斯达克100 ETF",
    "DIA": "道琼斯工业 ETF",
    "IWM": "罗素2000小型股 ETF",
    "SMH": "半导体行业 ETF",
    "XLK": "科技精选行业 SPDR ETF",
    "XLE": "能源精选行业 SPDR ETF",
    "XBI": "标普生物科技 ETF",
    "SCHD": "嘉信美国高股息 ETF",
    "VIG": "先锋股利增长 ETF",
    "TLT": "20年期以上美债 ETF",
    "IEF": "7-10年期美债 ETF",
    "HYG": "高收益公司债 ETF",
    "GLD": "SPDR 黄金信托 (实物黄金ETF)",
    "IAU": "安硕黄金信托 (iShares Gold Trust)",
    "SLV": "安硕白银信托 (iShares Silver Trust)",
    "NEM": "纽蒙特矿业 (Newmont)",
    "B": "巴里克矿业 (Barrick Mining，原代码 GOLD)",
    "GOLD": "Gold.com（贵金属交易与零售商，非金矿）",
    "AEM": "阿格尼科老鹰矿业 (Agnico Eagle)",
    "WPM": "惠顿贵金属 (Wheaton Precious Metals)",
    "GDX": "梵艾克黄金矿业 ETF (VanEck Gold Miners)",
    "^VIX": "标普500波动率指数",
    "^TNX": "美国10年期国债收益率",
    "DXY": "美元指数",
    "1306": "东证股价指数 ETF (TOPIX)",
    "^N225VI": "日经225波动率指数",
    "USDJPY": "美元兑日元汇率",
    "8035": "东京电子 (Tokyo Electron)",
    "6857": "爱德万测试 (Advantest)",
    "9984": "软银集团 (SoftBank Group)",
    "7203": "丰田汽车 (Toyota)",
    "6501": "日立制作所 (Hitachi)",
    "7974": "任天堂 (Nintendo)",
    "NVDA": "英伟达 (NVIDIA)",
    "AAPL": "苹果公司 (Apple)",
    "MSFT": "微软 (Microsoft)",
    "AMD": "超威半导体 (AMD)",
    "AVGO": "博通 (Broadcom)",
    "GOOGL": "谷歌母公司 (Alphabet)",
    "META": "Meta Platforms",
    "PLTR": "Palantir Technologies",
    "STX": "希捷科技 (Seagate)",
    "TSM": "台积电 (TSMC)",
    "IREN": "Iris Energy",
    "ARM": "安谋控股 (Arm Holdings)",
    "VRT": "维谛技术 (Vertiv)",
    "CRWD": "CrowdStrike",
    "NET": "Cloudflare",
    "DDOG": "Datadog",
    "MSTR": "微策投资 (MicroStrategy)",
    "ASTS": "AST SpaceMobile",
    "JOBY": "Joby Aviation (低空飞行汽车)",
    "RKLB": "火箭实验室 (Rocket Lab)",
    "MELI": "美客多 (MercadoLibre)",
    "IONQ": "IonQ 量子计算",
    "RDDT": "Reddit",
    "CAVA": "CAVA Group",
    "DUOL": "多邻国 (Duolingo)",
    "LLY": "礼来制药 (Eli Lilly)",
    "RXRX": "Recursion 医药",
    "INTU": "直觉软件 (Intuit)",
}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _safe_read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _parse_json_list(raw: Any) -> List[str]:
    if isinstance(raw, list):
        return [str(x) for x in raw]
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return [str(x) for x in parsed]
        except Exception:
            return [raw]
    return []


_UNIVERSE_COUNTS_CACHE: Dict[Tuple[str, int, int, int], Dict[str, Any]] = {}


def universe_counts(data_dir: Path) -> Dict[str, Any]:
    """标的池底账与官方财报覆盖的家数（各页面统一读这里，不再各自写死数字）。

    - 美股：SEC 登记的股票代码数，以及去重后的公司数（同一公司可有多个代码，按 CIK 去重）；
    - 日股：东证挂牌公司数；
    - 美股官方财报覆盖：已归档 SEC 财报原档、且公司在标的池里的家数，分母是美股公司数。
    按三个文件的修改时间缓存。
    """
    sec_p = data_dir / "universe" / "sec_company_tickers.json"
    jp_p = data_dir / "universe" / "jpx_company_tickers.json"
    filings_dir = data_dir / "official_filings" / "sec"

    def mtime(p: Path) -> int:
        try:
            return p.stat().st_mtime_ns
        except OSError:
            return 0

    key = (str(data_dir), mtime(sec_p), mtime(jp_p), mtime(filings_dir))
    if key not in _UNIVERSE_COUNTS_CACHE:
        sec_raw = _safe_read_json(sec_p, {})
        jp_raw = _safe_read_json(jp_p, [])
        sec_rows = list(sec_raw.values()) if isinstance(sec_raw, dict) else []
        us_ciks = {str(r.get("cik_str", "")).zfill(10) for r in sec_rows if r.get("cik_str")}
        filed = {p.stem[3:13] for p in filings_dir.glob("CIK*.json")} if filings_dir.is_dir() else set()
        covered = len(filed & us_ciks)
        jp_count = len(jp_raw) if isinstance(jp_raw, list) else 0
        _UNIVERSE_COUNTS_CACHE.clear()
        _UNIVERSE_COUNTS_CACHE[key] = {
            "us_tickers": len(sec_rows),
            "us_companies": len(us_ciks),
            "jp_companies": jp_count,
            "total_tickers": len(sec_rows) + jp_count,
            "us_filings_covered": covered,
            "us_filing_files": len(filed),
            "us_filings_coverage_pct": round(covered / len(us_ciks) * 100.0, 1) if us_ciks else 0.0,
        }
    return _UNIVERSE_COUNTS_CACHE[key]


def _parse_event_datetime(dt_str: Optional[str]) -> Tuple[str, str, str, datetime]:
    """解析多种格式时间戳，产出 (published_date YYYY-MM-DD, published_time HH:MM:SS, iso_ts, dt_obj)."""
    if not dt_str:
        epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
        return "", "", "", epoch
    try:
        clean_str = dt_str.replace("Z", "+00:00")
        dt = datetime.fromisoformat(clean_str)
        dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
        return dt.strftime("%Y-%m-%d"), dt.strftime("%H:%M:%S"), dt.isoformat(), dt
    except Exception:
        pass
    try:
        dt = email.utils.parsedate_to_datetime(dt_str)
        dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
        return dt.strftime("%Y-%m-%d"), dt.strftime("%H:%M:%S"), dt.isoformat(), dt
    except Exception:
        pass
    first_10 = dt_str[:10] if len(dt_str) >= 10 else dt_str
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    return first_10, "", dt_str, epoch


def compute_realized_volatility_pct(closes: List[float], window: int = 21) -> Optional[float]:
    """根据连续正向收盘价计算年化已实现波动率（百分比），样本不足返回 None."""
    clean = [float(c) for c in closes if isinstance(c, (int, float)) and math.isfinite(c) and c > 0]
    if len(clean) < window + 1:
        return None
    tail = clean[-(window + 1):]
    log_rets = [math.log(tail[i] / tail[i - 1]) for i in range(1, len(tail))]
    if len(log_rets) < max(2, window - 1):
        return None
    vol = stdev(log_rets) * math.sqrt(252.0) * 100.0
    return round(vol, 2) if math.isfinite(vol) and vol > 0 else None


def compute_empirical_beta_and_vol(
    ticker_bars: List[Dict[str, Any]],
    benchmark_bars: Optional[List[Dict[str, Any]]] = None,
    window_vol: int = 60,
    window_beta: int = 250,
) -> Dict[str, Any]:
    """从真实日线收盘序列计算年化已实现波动率与近一年 Blume 均值回归修正 CAPM Beta."""
    closes = [
        float(b["close"])
        for b in (ticker_bars or [])
        if isinstance(b, dict) and isinstance(b.get("close"), (int, float)) and math.isfinite(b["close"]) and b["close"] > 0
    ]
    eff_vol_window = min(window_vol, len(closes) - 1) if len(closes) >= 22 else window_vol
    realized_vol = compute_realized_volatility_pct(closes, window=eff_vol_window) if len(closes) >= 22 else None

    empirical_beta: Optional[float] = None
    estimate = None
    matched_days = 0
    if benchmark_bars:
        asset_map = {
            str(b.get("date") or "")[:10]: float(b["close"])
            for b in ticker_bars
            if isinstance(b, dict) and isinstance(b.get("close"), (int, float)) and b["close"] > 0 and str(b.get("date") or "")[:10]
        }
        bench_map = {
            str(b.get("date") or "")[:10]: float(b["close"])
            for b in benchmark_bars
            if isinstance(b, dict) and isinstance(b.get("close"), (int, float)) and b["close"] > 0 and str(b.get("date") or "")[:10]
        }
        common_dates = sorted(set(asset_map) & set(bench_map))
        if len(common_dates) >= 31:
            tail_dates = common_dates[-(window_beta + 1):]
            r_i: List[float] = []
            r_m: List[float] = []
            for idx in range(1, len(tail_dates)):
                d0, d1 = tail_dates[idx - 1], tail_dates[idx]
                ri = math.log(asset_map[d1] / asset_map[d0])
                rm = math.log(bench_map[d1] / bench_map[d0])
                # 剔除未复权拆股/合股引致的单日极端跳变，避免方差爆炸压扁 Beta
                if math.isfinite(ri) and math.isfinite(rm) and abs(ri) < 0.65 and abs(rm) < 0.35:
                    r_i.append(ri)
                    r_m.append(rm)
            matched_days = len(r_m)
            estimate = ols_beta(r_i, r_m)
            if estimate is not None:
                # 行情展示用的 Blume 调整贝塔（0.67 × 回归值 + 0.33 × 1.0）；
                # 估值改用 raw_beta + raw_beta_se 向行业收缩，见 market_calibration_math.shrink_beta
                blume_beta = 0.67 * max(0.0, estimate.raw) + 0.33 * 1.0
                empirical_beta = round(max(0.55, min(1.95, blume_beta)), 2)

    return {
        "realized_vol_60d_pct": realized_vol,
        "empirical_beta": empirical_beta,
        "raw_beta": round(estimate.raw, 4) if estimate else None,
        "raw_beta_se": round(estimate.standard_error, 4) if estimate else None,
        "matched_days": matched_days,
        "volatility_basis": "REALIZED_60D_OHLCV" if realized_vol is not None else "DEFAULT_35PCT_NO_OHLCV",
    }


def resolve_empirical_risk_profile(
    svc: Any,
    clean_ticker: str,
    market: str,
    preloaded_bars: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """联合标的与同市场基准指数历史 OHLCV，解析实证波动率与 CAPM Beta."""
    t_bars = preloaded_bars
    if t_bars is None and hasattr(svc, "_load_single_ticker_ohlcv"):
        entry = svc._load_single_ticker_ohlcv(clean_ticker)
        t_bars = entry[1] if entry else []
    t_bars = t_bars or []

    bench_sym = "^N225" if market == "JP" else "SPY"
    bench_bars: List[Dict[str, Any]] = []
    if clean_ticker not in ("SPY", "1306", "^GSPC", "^N225") and hasattr(svc, "_load_single_ticker_ohlcv"):
        b_entry = svc._load_single_ticker_ohlcv(bench_sym)
        if not b_entry and market == "JP":
            bench_sym = "1306"
            b_entry = svc._load_single_ticker_ohlcv(bench_sym)
        bench_bars = b_entry[1] if b_entry else []

    stats = compute_empirical_beta_and_vol(t_bars, bench_bars)
    if clean_ticker in ("SPY", "1306", "^GSPC", "^N225"):
        stats["empirical_beta"] = 1.0
        stats["beta_basis"] = "BENCHMARK_SELF"
    elif stats["empirical_beta"] is not None:
        stats["beta_basis"] = f"EMPIRICAL_CAPM_VS_{bench_sym.lstrip('^')}"
    else:
        stats["beta_basis"] = "CURATED_HEURISTIC"
    stats["benchmark_symbol"] = bench_sym
    return stats


def resolve_verified_archive_quote_fallback(
    svc: Any,
    clean_ticker: str,
    market: str,
    currency: str,
    quotes_map: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    """当实时行情映射非空（非测试空载）且未收录该标的时，从日线归档验证最近收盘报价."""
    if not quotes_map or not hasattr(svc, "_load_single_ticker_ohlcv"):
        return None
    hist_entry = svc._load_single_ticker_ohlcv(clean_ticker)
    if not hist_entry or not hist_entry[1]:
        return None
    from financial_core.engines.exchange_calendar_engine import ExchangeCalendarEngine
    from financial_reporting.data_collection_gateway import UnifiedDataCollectionGateway

    # 只取“目标交易日（最近一个已收盘交易日）及以前”的最后一根日线：
    # 晚于目标日的K线是尚未收盘的当日数据，或按历史时点回看时的未来数据，都不能当收盘价用
    target_day = ExchangeCalendarEngine.resolve_target_trading_day(market)
    last_bar = next((b for b in reversed(hist_entry[1]) if str(b.get("date") or "")[:10] <= target_day.isoformat()), None)
    if last_bar is None:
        return None
    bar_close = float(last_bar.get("close") or 0.0)
    bar_date = str(last_bar.get("date") or "")[:10]
    if bar_close <= 0 or not bar_date:
        return None
    try:
        session_day = date.fromisoformat(bar_date)
    except ValueError:
        return None
    if (target_day - session_day).days > 4:
        return None
    close_clock = ExchangeCalendarEngine.regular_close_clock(market, session_day)
    close_iso = datetime.combine(
        session_day, time(close_clock // 100, close_clock % 100),
        ExchangeCalendarEngine.get_market_tz(market),
    ).isoformat()
    verified = UnifiedDataCollectionGateway.verify_and_prepare_quote(
        clean_ticker, market, bar_close, close_iso, currency=currency, max_staleness_hours=96.0
    )
    if not (verified.get("is_valid") and verified.get("price")):
        return None
    return {
        "price": float(verified["price"]),
        "is_valid": True,
        "timestamp_iso": close_iso,
        "data_status": verified.get("data_status") or "PREVIOUS_CLOSE",
    }


def detect_sec_foreign_filing_currency_mismatch(
    data_dir: Path,
    clean_ticker: str,
    expected_currency: str,
    source_filing: str,
    dossier: Optional[Dict[str, Any]] = None,
    raw_table: Optional[Dict[str, Any]] = None,
) -> Optional[str]:
    """检测海外 20-F/40-F 年报披露币种是否与交易币种冲突（代理至 core SSOT 检测器）."""
    from financial_core.engines.company_facts_normalizer import detect_foreign_reporting_currency

    return detect_foreign_reporting_currency(
        data_dir=data_dir,
        clean_ticker=clean_ticker,
        expected_currency=expected_currency,
        source_filing=source_filing,
        dossier=dossier,
        raw_table=raw_table,
    )


_SEC_LISTING_CACHE: Dict[Tuple[str, int], Dict[str, Dict[str, Any]]] = {}


def sec_listing_registry(data_dir: Path) -> Dict[str, Dict[str, Any]]:
    """股票代码 → {cik, exchanges}（SEC 行业登记底账），按文件修改时间缓存。"""
    path = data_dir / "universe" / "sec_sic_registry.json"
    try:
        key = (str(path), path.stat().st_mtime_ns)
    except OSError:
        return {}
    if key not in _SEC_LISTING_CACHE:
        records = (_safe_read_json(path, {}) or {}).get("records") or {}
        _SEC_LISTING_CACHE.clear()
        _SEC_LISTING_CACHE[key] = {
            str(t).upper(): {"cik": r.get("cik"), "exchanges": list(r.get("exchanges") or [])}
            for t, r in records.items() if isinstance(r, dict)
        }
    return _SEC_LISTING_CACHE[key]


_sec_listing_registry = sec_listing_registry  # 旧名，模块内调用沿用

_PRIMARY_LISTING_CACHE: Dict[Tuple[str, int], Dict[str, str]] = {}


def sec_primary_listing(data_dir: Path) -> Dict[str, str]:
    """股票代码 → 同一家公司（CIK）的主交易代码。

    主交易代码取 SEC 官方 company_tickers 名单里该公司排在最前的代码（SEC 按市值排序，普通股在前；
    优先股、票据、场外重复挂牌如 F-PB、T-PA、BHPLF 排在后面）。按文件修改时间缓存。
    """
    path = data_dir / "universe" / "sec_company_tickers.json"
    try:
        key = (str(path), path.stat().st_mtime_ns)
    except OSError:
        return {}
    if key not in _PRIMARY_LISTING_CACHE:
        first: Dict[Any, str] = {}
        mapping: Dict[str, str] = {}
        for row in (_safe_read_json(path, {}) or {}).values():
            if isinstance(row, dict) and row.get("ticker") and row.get("cik_str") is not None:
                ticker = str(row["ticker"]).upper()
                mapping[ticker] = first.setdefault(row["cik_str"], ticker)
        _PRIMARY_LISTING_CACHE.clear()
        _PRIMARY_LISTING_CACHE[key] = mapping
    return _PRIMARY_LISTING_CACHE[key]


_SIZE_RANK_CACHE: Dict[Tuple[str, int], Dict[str, int]] = {}


def sec_size_rank(data_dir: Path) -> Dict[str, int]:
    """股票代码 → 公司规模名次（0 最大）。

    取 SEC 官方 company_tickers 名单的公司顺序（SEC 按市值排序），同一家公司（CIK）的各个代码用同一个名次。
    只是名次，不是市值本身；按文件修改时间缓存。
    """
    path = data_dir / "universe" / "sec_company_tickers.json"
    try:
        key = (str(path), path.stat().st_mtime_ns)
    except OSError:
        return {}
    if key not in _SIZE_RANK_CACHE:
        rank_of_cik: Dict[Any, int] = {}
        ranks: Dict[str, int] = {}
        for row in (_safe_read_json(path, {}) or {}).values():
            if isinstance(row, dict) and row.get("ticker") and row.get("cik_str") is not None:
                ranks[str(row["ticker"]).upper()] = rank_of_cik.setdefault(row["cik_str"], len(rank_of_cik))
        _SIZE_RANK_CACHE.clear()
        _SIZE_RANK_CACHE[key] = ranks
    return _SIZE_RANK_CACHE[key]


_TICKER_CIK_CACHE: Dict[Tuple[str, int], Dict[str, int]] = {}
_LATEST_YEAR_CACHE: Dict[Tuple[str, int], Optional[Dict[str, Any]]] = {}


def sec_ticker_cik(data_dir: Path) -> Dict[str, int]:
    """股票代码 → CIK（SEC 官方 company_tickers 名单），按文件修改时间缓存。

    控股载体更迭的公司（例如埃克森美孚 2026 年新设控股公司，新 CIK 名下暂无年报）改指向报送年报的主体，
    与 TieredUniverseManager.CIK_OVERRIDES 同一份名单。
    """
    from financial_core.engines.tiered_universe_manager import TieredUniverseManager

    path = data_dir / "universe" / "sec_company_tickers.json"
    try:
        key = (str(path), path.stat().st_mtime_ns)
    except OSError:
        return {}
    if key not in _TICKER_CIK_CACHE:
        _TICKER_CIK_CACHE.clear()
        _TICKER_CIK_CACHE[key] = {
            str(row["ticker"]).upper(): int(row["cik_str"])
            for row in (_safe_read_json(path, {}) or {}).values()
            if isinstance(row, dict) and row.get("ticker") and row.get("cik_str") is not None
        }
        for tk, cik in TieredUniverseManager.CIK_OVERRIDES.items():
            _TICKER_CIK_CACHE[key][tk.upper()] = int(cik)
    return _TICKER_CIK_CACHE[key]


def latest_annual_metrics(data_dir: Path, ticker: str) -> Optional[Dict[str, Any]]:
    """该公司最近一个完整财年的官方年报走势行（sec_history_extractor，与公司页“近几年走势”同一来源）。

    按财报文件修改时间缓存；没有归档的官方财报返回 None。
    """
    from financial_core.engines.sec_edgar_collector import OfficialSecEdgarCollector
    from financial_core.engines.sec_history_extractor import extract_multi_year_history

    cik = sec_ticker_cik(data_dir).get(str(ticker).upper())
    if cik is None:
        return None
    path = data_dir / "official_filings" / "sec" / f"CIK{cik:010d}.json"
    try:
        key = (str(path), path.stat().st_mtime_ns)
    except OSError:
        return None
    if key not in _LATEST_YEAR_CACHE:
        try:
            rows = extract_multi_year_history(OfficialSecEdgarCollector, _safe_read_json(path, {}) or {})
        except Exception:  # 单家同行财报解析失败不影响公司页，跳过这一家
            rows = []
        _LATEST_YEAR_CACHE[key] = rows[-1] if rows else None
    return _LATEST_YEAR_CACHE[key]


def build_peer_metric_comparison(
    data_dir: Path,
    clean_ticker: str,
    industry_id: str,
    candidates: List[str],
    config: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    """本公司与规模最接近的同行逐项比较（同行规则见 config/industry_peer_exclusions.json 的 peer_metrics）。

    candidates 已按规模由近到远排好；取前 max_peers 家有官方年报的同行，各项取中位数，只标高于、低于或持平，
    不下结论。同行不足 min_peers 家的项不比较。
    """
    import statistics

    own = latest_annual_metrics(data_dir, clean_ticker)
    if not own or not config:
        return None
    omit = set((config.get("omit_by_industry") or {}).get(industry_id) or [])
    metrics = [m for m in config["metrics"] if m["key"] not in omit]
    peers: Dict[str, Dict[str, Any]] = {}
    # 同行最近年报比本公司早太多年的不比（如已退市、多年没交年报的公司），见 peer_metrics.max_fiscal_year_lag
    max_lag = config.get("max_fiscal_year_lag")
    own_year = own.get("fiscal_year")
    for tk in candidates:
        if len(peers) >= int(config["max_peers"]):
            break
        row = latest_annual_metrics(data_dir, tk)
        if row and isinstance(max_lag, (int, float)) and max_lag >= 0 and isinstance(own_year, int):
            peer_year = row.get("fiscal_year")
            if not isinstance(peer_year, int) or own_year - peer_year > max_lag:
                continue
        if row:
            peers[tk] = row
    if len(peers) < int(config["min_peers"]):
        return None
    tol = float(config["equal_tolerance_points"])
    rows: List[Dict[str, Any]] = []
    for m in metrics:
        values = [float(r[m["key"]]) for r in peers.values() if isinstance(r.get(m["key"]), (int, float))]
        mine = own.get(m["key"])
        median = round(statistics.median(values), 1) if len(values) >= int(config["min_peers"]) else None
        if not isinstance(mine, (int, float)) and median is None:
            continue  # 本公司与同行都没有这项数，不列空行
        position = None
        if isinstance(mine, (int, float)) and median is not None:
            position = "EQUAL" if abs(mine - median) <= tol else ("ABOVE" if mine > median else "BELOW")
        rows.append({"key": m["key"], "label_zh": m["label_zh"],
                     "company": round(float(mine), 1) if isinstance(mine, (int, float)) else None,
                     "peer_median": median, "peer_count": len(values), "position": position})
    return {
        "peer_tickers": list(peers),
        "company_fiscal_year": own.get("fiscal_year"),
        "rows": rows,
        "basis_zh": config["basis_zh"].format(n=len(peers)),
    }


def build_industry_peers_and_benchmark(
    svc: Any,
    clean_ticker: str,
    market: str,
    ind_rep: Any,
    rev: Optional[float],
    cogs: Optional[float],
    dio_days: Optional[float],
    limit: int = 8,
    cost_basis: Optional[str] = None,
    revenue_basis: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """抽取同细分行业可比竞对公司快照，并将标的实际毛利/DIO与行业经济基线对标.

    gross_margin_status：ABOVE 高于常态带、WITHIN 带内、BELOW 低于下沿、CYCLICAL 周期行业（只列数不判断）、
    UNDISCLOSED 营业成本未披露、NOT_APPLICABLE 主营在知识库里没有合适基准或该行业主要成本不记在营业成本里（config/industry_peer_exclusions.json）；dio_status：HEALTHY、SLOW、WARNING、PROCESS_INVENTORY（矿山工艺库存，不按积压判断）。
    周期行业名单与说明取估值参数 cyclical 节（与周期估值规则同一份名单）。
    """
    from financial_core.engines.industry_taxonomy_bridge import IndustryTaxonomyBridge
    from financial_core.engines.sec_xbrl_tags import (
        COGS_BASIS_EXCL_DA, COGS_BASIS_FILING_STATEMENT_EXCERPT, COGS_BASIS_SAME_LINE_OPERATING_COSTS,
        REVENUE_BASIS_CONTRACT_PLUS_LEASE,
    )
    from financial_core.engines.valuation_params import load_valuation_params

    exclusions = _safe_read_json(ROOT / "config" / "industry_peer_exclusions.json", {})
    no_benchmark = ((exclusions.get("benchmark_not_applicable") or {}).get("tickers") or {}).get(clean_ticker)
    if no_benchmark:  # 主营在知识库里没有合适基准：不列同行、不做对比
        return [], {"gross_margin_status": "NOT_APPLICABLE", "dio_status": None, "actual_gross_margin_pct": None,
                    "actual_dio_days": None, "dio_verdict": None, "industry_gross_margin_range_pct": None,
                    "industry_dio_warning_days": None, "cost_of_revenue_basis": None,
                    "gross_margin_verdict": f"主营为{no_benchmark}，行业知识库没有合适基准，不做行业对比"}

    bridge = IndustryTaxonomyBridge()
    rep_tickers = set(bridge.get_representative_tickers(ind_rep.industry_id, limit=None))
    peers: List[Dict[str, Any]] = []
    size_ranked_tickers: List[str] = []
    if hasattr(svc, "_get_full_universe_index") and rep_tickers:
        universe = svc._get_full_universe_index() or []
        listing = _sec_listing_registry(Path(svc.data_dir))
        excl = (exclusions.get("industries") or {}).get(ind_rep.industry_id) or {}
        excl_tickers = {str(t).upper() for t in excl.get("tickers") or []}
        excl_words = [str(w).lower() for w in excl.get("name_keywords") or []]
        seen_companies = {listing.get(clean_ticker, {}).get("cik") or clean_ticker}
        for item in universe:
            tk = str(item.get("ticker") or "").upper()
            if tk == clean_ticker or tk not in rep_tickers:
                continue
            reg = listing.get(tk, {})
            name_low = str(item.get("company_name") or "").lower()
            # 只在场外市场挂牌的代码（多为海外公司的存托凭证或普通股）不作同行；同一家公司只保留一个代码；
            # 行业排除配置里列明不可比的公司剔除
            if reg.get("exchanges") and all(str(x).upper() == "OTC" for x in reg["exchanges"]):
                continue
            company_key = reg.get("cik") or tk
            if company_key in seen_companies or tk in excl_tickers or any(w in name_low for w in excl_words):
                continue
            seen_companies.add(company_key)
            peers.append({
                "ticker": tk,
                "company_name": item.get("company_name") or tk,
                "market": item.get("market") or "US",
                "currency": item.get("currency") or "USD",
                "latest_price": item.get("latest_price"),
                "change_percent": item.get("change_percent"),
                "rs_rank": item.get("rs_rank"),
                "sepa_stage": item.get("sepa_stage") or "NONE",
                "dist_to_pivot_pct": item.get("dist_to_pivot_pct"),
                "has_sec_filing": bool(item.get("has_sec_filing")),
            })
        peers.sort(
            key=lambda p: (
                p.get("market") != market,
                not p.get("has_sec_filing"),
                p.get("sepa_stage") != "PIVOT_READY",
                -(float(p.get("rs_rank") or 0.0)),
                p["ticker"],
            )
        )
        # 一半是规模最接近的同行（按 SEC 名单的市值名次，名次之比越接近 1 越近），一半是高 RS 二阶段突破挑战者。
        # 原来“标杆”取行业代表名单的前 8 个，而那份名单按字母排，可口可乐的同行里没有百事、杜克能源的没有新纪元能源。
        # 没有名次（日股、标的本身不在名单）时沿用行业代表名单
        size_rank = sec_size_rank(Path(svc.data_dir))
        own_rank = size_rank.get(clean_ticker)
        if own_rank is not None:
            ranked = [p for p in peers if p["market"] == market and p["ticker"] in size_rank]
            ranked.sort(key=lambda p: (abs(math.log((size_rank[p["ticker"]] + 1) / (own_rank + 1))), p["ticker"]))
            size_ranked_tickers = [p["ticker"] for p in ranked]
            bench_peers = ranked[: max(1, limit // 2)]
        else:
            bench_set = set(getattr(ind_rep, "representative_tickers", ()) or ())
            bench_peers = [p for p in peers if p["ticker"] in bench_set][: max(1, limit // 2)]
        used = {p["ticker"] for p in bench_peers}
        extra_peers = [p for p in peers if p["ticker"] not in used][: max(0, limit - len(bench_peers))]
        peers = (bench_peers + extra_peers)[:limit]

    eco = getattr(ind_rep, "economic_structure", None) or {}
    guard = getattr(ind_rep, "financial_guardrails", None) or {}
    gm_rng = eco.get("typical_gross_margin_range_pct") or [20.0, 50.0]
    cyclical = load_valuation_params()["cyclical"]
    industry_id = getattr(ind_rep, "industry_id", "") or ""
    # 区间与存货线的来源（scripts/refresh_industry_benchmarks.py 写入知识库）：同行几家哪年年报，或未经财报核对
    kb_source = (_safe_read_json(ROOT / "data" / "industry_knowledge" / f"{industry_id}.json", {}) or {}).get("benchmark_source") or {}
    actual_gm_pct: Optional[float] = None
    gm_verdict: Optional[str] = None
    gm_status: Optional[str] = None
    gm_not_applicable = ((exclusions.get("gross_margin_not_applicable") or {}).get("industries") or {}).get(industry_id)
    if gm_not_applicable and rev is not None and rev > 0:
        gm_status, gm_verdict = "NOT_APPLICABLE", gm_not_applicable
    elif rev is not None and rev > 0 and cogs is None:
        gm_status, gm_verdict = "UNDISCLOSED", "营业成本未披露，无法与行业对比"
    elif rev is not None and rev > 0 and cogs is not None and cogs >= 0:
        actual_gm_pct = round(((rev - cogs) / rev) * 100.0, 1)
        if industry_id in cyclical["industries"]:
            gm_status = "CYCLICAL"
            gm_verdict = (f"{actual_gm_pct:.1f}%，行业常态 {gm_rng[0]:.0f}%~{gm_rng[1]:.0f}%；"
                          f"{cyclical['benchmark_gross_margin_note_zh']}")
        elif actual_gm_pct > gm_rng[1]:  # 区间两端都算区间内
            gm_status = "ABOVE"
            gm_verdict = f"高于行业常态区间上沿 ({actual_gm_pct:.1f}% vs {gm_rng[0]:.0f}%~{gm_rng[1]:.0f}%，区间仅供参考)"
        elif actual_gm_pct >= gm_rng[0]:
            gm_status = "WITHIN"
            gm_verdict = f"处于行业常态区间内 ({actual_gm_pct:.1f}% vs {gm_rng[0]:.0f}%~{gm_rng[1]:.0f}%，区间仅供参考)"
        else:
            gm_status = "BELOW"
            gm_verdict = f"低于行业常态区间下沿 ({actual_gm_pct:.1f}% vs {gm_rng[0]:.0f}%~{gm_rng[1]:.0f}%，区间仅供参考)"
        if cost_basis == COGS_BASIS_EXCL_DA:
            gm_verdict += "（营业成本不含折旧摊销，毛利率比常规口径偏高）"
        if cost_basis == COGS_BASIS_SAME_LINE_OPERATING_COSTS:
            gm_verdict += "（本年年报把营业成本列在“营业成本与费用”名下，往年两者是同一个数）"
        if cost_basis == COGS_BASIS_FILING_STATEMENT_EXCERPT:
            gm_verdict += "（SEC 汇总数据只有分段成本，营业成本按官方年报利润表页面摘录的分段成本合计）"
        if revenue_basis == REVENUE_BASIS_CONTRACT_PLUS_LEASE:
            gm_verdict += "（年报没有总营收，营业收入按客户合同收入加租金收入合计）"

    dio_verdict: Optional[str] = None
    dio_status: Optional[str] = None
    dio_ok = float(guard.get("dio_healthy_days") or 0.0)
    dio_warn = float(guard.get("dio_warning_days") or 0.0)
    if dio_days is not None and dio_days > 0 and dio_warn > 0:
        if industry_id in cyclical["process_inventory_industries"]:
            dio_status = "PROCESS_INVENTORY"
            dio_verdict = f"{dio_days:.0f} 天；{cyclical['benchmark_inventory_note_zh']}"
        elif dio_days <= dio_ok:
            dio_status = "HEALTHY"
            dio_verdict = f"周转健康 ({dio_days:.0f} 天 <= 行业健康线 {dio_ok:.0f} 天)"
        elif dio_days <= dio_warn:
            dio_status = "SLOW"
            dio_verdict = f"周转偏慢 ({dio_days:.0f} 天，接近警戒线 {dio_warn:.0f} 天)"
        else:
            dio_status = "WARNING"
            dio_verdict = f"库存积压预警 ({dio_days:.0f} 天 > 警戒线 {dio_warn:.0f} 天)"

    peer_comparison = build_peer_metric_comparison(
        Path(svc.data_dir), clean_ticker, industry_id, size_ranked_tickers, exclusions.get("peer_metrics") or {},
    ) if size_ranked_tickers else None
    benchmark = {
        "peer_comparison": peer_comparison,
        "actual_gross_margin_pct": actual_gm_pct,
        "gross_margin_verdict": gm_verdict,
        "gross_margin_status": gm_status,
        "industry_gross_margin_range_pct": None if gm_status == "NOT_APPLICABLE" else [gm_rng[0], gm_rng[1]],
        "cost_of_revenue_basis": cost_basis,
        "revenue_basis": revenue_basis,
        "actual_dio_days": round(dio_days, 1) if dio_days is not None else None,
        "dio_verdict": dio_verdict,
        "dio_status": dio_status,
        "industry_dio_warning_days": dio_warn or None,
        "gross_margin_range_basis_zh": (kb_source.get("gross_margin") or {}).get("basis_zh"),
        "dio_benchmark_basis_zh": (kb_source.get("inventory") or {}).get("basis_zh") if dio_warn else None,
    } if (gm_status is not None or dio_days is not None or peer_comparison is not None) else None
    return peers, benchmark


def detect_sec_adr_share_mismatch(
    source_filing: str,
    market_equity: float,
    cash: float,
    revenue: float,
    fcf: float,
    is_financial: bool = False,
) -> Optional[str]:
    """检测 20-F/40-F 海外存托凭证底层普通股股本与 ADR 交易市价之间的量级错配.

    银行、保险的现金和经营现金流本来就是业务的一部分，常超过市值，只比营收。
    """
    is_adr_form = any(tag in str(source_filing or "").upper() for tag in ("20-F", "40-F"))
    if not is_adr_form or market_equity <= 0:
        return None
    if is_financial:
        if revenue > market_equity * 6.0:
            return f"推算市值 (${market_equity / 1e6:.1f}M) 与营收 (${revenue / 1e6:.1f}M) 量级悬殊"
        return None
    if cash > market_equity * 1.25 or revenue > market_equity * 6.0 or abs(fcf) > market_equity * 0.55:
        return (
            f"推算市值 (${market_equity / 1e6:.1f}M) 与现金 (${cash / 1e6:.1f}M) / 营收 (${revenue / 1e6:.1f}M) 量级悬殊"
        )
    return None


def load_sec_history_and_quarter(
    data_dir: Path,
    ticker: str,
    max_years: int = 4,
) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """一次读取本地 SEC CIK 归档，同步提取近 3-4 年连续年报走势与最新单季 (10-Q) 同比动量."""
    from financial_reporting.data_collection_gateway import load_sec_history_and_quarter as _impl

    return _impl(data_dir, ticker, max_years=max_years)


def load_sec_multi_year_history(
    data_dir: Path,
    ticker: str,
    max_years: int = 4,
) -> List[Dict[str, Any]]:
    """从本地 SEC CIK 归档提取近 3-4 年连续财报历史走势（含 YoY、毛利率、ROIC、股本变化）."""
    return load_sec_history_and_quarter(data_dir, ticker, max_years=max_years)[0]
