# -*- coding: utf-8 -*-
"""水源分析终端领域 Mixin 公共常量与边界工具函数."""

from __future__ import annotations

from datetime import datetime, timezone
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
    "GOLD": "巴里克黄金 (Barrick Gold)",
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
    window_beta: int = 120,
) -> Dict[str, Any]:
    """从真实日线收盘序列计算年化已实现波动率与日线 CAPM 实证 Beta."""
    closes = [
        float(b["close"])
        for b in (ticker_bars or [])
        if isinstance(b, dict) and isinstance(b.get("close"), (int, float)) and math.isfinite(b["close"]) and b["close"] > 0
    ]
    eff_vol_window = min(window_vol, len(closes) - 1) if len(closes) >= 22 else window_vol
    realized_vol = compute_realized_volatility_pct(closes, window=eff_vol_window) if len(closes) >= 22 else None

    empirical_beta: Optional[float] = None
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
                if math.isfinite(ri) and math.isfinite(rm):
                    r_i.append(ri)
                    r_m.append(rm)
            matched_days = len(r_m)
            if matched_days >= 30:
                mean_i = sum(r_i) / matched_days
                mean_m = sum(r_m) / matched_days
                var_m = sum((x - mean_m) ** 2 for x in r_m)
                if var_m > 1e-12:
                    cov_im = sum((r_i[j] - mean_i) * (r_m[j] - mean_m) for j in range(matched_days))
                    raw_beta = cov_im / var_m
                    if math.isfinite(raw_beta):
                        empirical_beta = round(max(0.40, min(2.50, raw_beta)), 2)

    return {
        "realized_vol_60d_pct": realized_vol,
        "empirical_beta": empirical_beta,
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

    bench_sym = "1306" if market == "JP" else "SPY"
    bench_bars: List[Dict[str, Any]] = []
    if clean_ticker not in ("SPY", "1306", "^GSPC", "^N225") and hasattr(svc, "_load_single_ticker_ohlcv"):
        b_entry = svc._load_single_ticker_ohlcv(bench_sym)
        if not b_entry and market == "JP":
            bench_sym = "^N225"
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
