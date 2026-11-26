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
